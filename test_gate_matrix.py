"""Gate matrix: the cases of the tracking directive, each through the real unified decision path. Alerts only; nothing here can place an order."""
import pytest

import market_review as mr
import selective
import unified_engine as ue
from test_unified_engine import CHECKS, NOW, PULSE, SCALP, SETUP, SMC, ev, main, vote_all


@pytest.fixture(autouse=True)
def clean():
    ue.FEED_BAD.clear(); ue.NEWS_NOW.clear()
    yield
    ue.FEED_BAD.clear(); ue.NEWS_NOW.clear()


def test_smc_prime_has_the_veto():
    for n in (SCALP, PULSE):
        ue.on_event("XAUUSD", ev(n), "up", NOW - 120)
    main()
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] != "CONFIRMED BUY" and r["reasons"][0].startswith("Level 1") and ue.run_market("XAUUSD", NOW) is None


def test_scalper_and_pulse_alone_never_confirm_and_pulse_never_vetoes():
    vote_all(); main()
    ue.on_event("XAUUSD", ev(PULSE, "short"), "up", NOW - 30)           # Pulse against: costs points, does not cancel
    assert ue.decide("XAUUSD", NOW)["levels"] == {"smc": "CONFIRMED", "scalper": "CONFIRMED"}


def test_conflicting_directions_block():
    vote_all(); main()
    ue.on_event("XAUUSD", ev(SMC, "short"), "up", NOW - 30)             # SMC Prime itself flips against the main chain: a hard conflict
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "NO TRADE"
    vote_all(); main(sid="sid3")
    ue.on_event("XAUUSD", ev(SCALP, "short"), "up", NOW - 30)           # an opposing Scalper only costs points: no NO TRADE, no CONFIRMED veto
    assert ue.decide("XAUUSD", NOW)["decision"] != "NO TRADE"


def test_stale_data_never_confirms():
    vote_all(); main()
    ue.FEED_BAD["XAUUSD"] = "newest candle 3 h old"
    assert ue.run_market("XAUUSD", NOW) is None
    assert ue.run_market("XAUUSD", NOW, fresh=False) is None


def test_news_block_keeps_the_entry_out(tmp_path):
    vote_all(); main()
    ue.NEWS_NOW["XAUUSD"] = "USD CPI"
    assert ue.run_market("XAUUSD", NOW) is None


def test_counter_trend_is_stricter_than_aligned():
    import strategy_skills
    assert strategy_skills.counter_trend_need(True) > strategy_skills.counter_trend_need(False) >= 75


def test_wide_spread_blocks_through_net_rr():
    vote_all(); main(setup=dict(SETUP, spread=6.0))                    # 6 on a 10 stop: the net reward/risk collapses
    r = ue.decide("XAUUSD", NOW)
    assert not r["decision"].startswith("CONFIRMED")
    assert selective.spread_vs_invalidation(3.0, 10.0) and selective.spread_vs_invalidation(0.5, 10.0) == ""


def test_confirmation_candle_must_be_a_clean_closed_one():
    good = {"open": 100.0, "high": 106.0, "low": 99.5, "close": 105.5}
    doji = {"open": 100.0, "high": 106.0, "low": 94.0, "close": 100.5}
    assert selective.confirm_candle_quality(good, "buy") == "" and selective.confirm_candle_quality(doji, "buy")


def test_session_filter_has_an_answer_for_every_market():
    import session_engine
    for m in session_engine.TABLE:
        st = session_engine.status(m, NOW)
        assert set(("session", "mode", "allowed")) <= set(st)


def test_no_duplicate_confirmation():
    vote_all(); main()
    assert ue.run_market("XAUUSD", NOW) and ue.run_market("XAUUSD", NOW + 30) is None


def test_analysis_and_estimate_are_not_promoted():
    ue.on_event("XAUUSD", ev(PULSE), "up", NOW - 100)                  # an ESTIMATE alone
    main()
    assert ue.run_market("XAUUSD", NOW) is None
    ue.on_event("XAUUSD", ev(SMC, event="WATCH"), "up", NOW - 100)       # an analysis-style event without the level modules
    assert ue.run_market("XAUUSD", NOW) is None


# ---- Claude market review: structured, checkable, advisory ---------------------------------------------------------------------------
GOOD = {"market_bias": "BUY", "structure_analysis": "M15 CHoCH up", "liquidity_analysis": "SSL swept", "entry_conditions": "retest + M5 close",
        "contradictions": ["H1 down"], "reasons_to_reject": [], "confidence": {"level": "MEDIUM", "note": "not a proven probability of profit"}}


def test_review_package_and_validator():
    import json
    pkg = mr.build("XAUUSD", "CONFIRMATION", main={"trends": {"h4": "up", "h1": "up"}}, bars=[{"time": 1, "open": 1, "high": 2, "low": 0, "close": 1}] * 12)
    assert len(pkg["closed_candles"]) == 8 and "CANNOT approve" in pkg["prompt"] and pkg["trend"]["h1"] == "up"
    assert mr.worth_reviewing("LIQUIDITY SWEEP") and not mr.worth_reviewing("PRICE_TICK")
    ok, rev, problems = mr.parse("```json\n" + json.dumps(GOOD) + "\n```")
    assert ok and rev["market_bias"] == "BUY" and problems == []
    bad = dict(GOOD, confidence={"level": "HIGH", "note": "certain win"})
    assert mr.parse(json.dumps(bad))[0] is False and mr.parse("no json")[0] is False
    assert mr.parse(json.dumps({k: v for k, v in GOOD.items() if k != "structure_analysis"}))[0] is False


def test_review_can_never_change_the_decision():
    res = {"decision": "WAIT", "score": 60.0, "side": "buy"}
    out = mr.apply(res, dict(GOOD, market_bias="SELL", reasons_to_reject=["x"], confidence={"level": "HIGH", "note": "not a probability"}))
    assert out["decision"] == "WAIT" and out["score"] == 60.0 and out["advisory_only"] and out["ai_note"] == "CAUTION" and out["warnings"]
    assert res == {"decision": "WAIT", "score": 60.0, "side": "buy"}
    src = open(ue.__file__).read()
    assert "market_review" not in src                                   # the gate does not read the review at all


def test_adaptive_session_report_and_manual_rollback(tmp_path):
    import adaptive_learning_engine as ale
    rows = [{"market": "XAUUSD", "session": "London", "agree": ["smc"], "R": r} for r in (1.0, -1.0, 2.0)] + [{"market": "XAUUSD", "agree": ["smc"], "R": 1.0}]
    ps = ale.per_session(rows)
    assert ps["XAUUSD"]["London"]["smc"]["n"] == 3 and ps["XAUUSD"]["UNKNOWN"]["smc"]["n"] == 1
    assert ale.factor([1.0, -1.0, 2.0])[0] == 1.0                       # a small sample changes no weight
    assert ale.rollback_to(7) is False and ale.rollback_to(0) is True
