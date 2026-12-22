"""ICT Session Scalper as a CONTEXT weight: its absence never blocks, SMC Prime keeps the veto, the session changes its weight (BTCUSD exempt), and
no threshold or safety gate (NEWS_BLOCK, stale data, spread, counter-trend) moves. Alerts only."""
from datetime import datetime, timezone

import pytest

import strategy_skills
import unified_engine as ue
from test_matrix_quant import QX
from test_unified_engine import CHECKS, NOW, PULSE, SCALP, SETUP, SMC, ev, main

LONDON = int(datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc).timestamp())      # London session, before the NY open
ASIA = int(datetime(2026, 12, 16, 3, 0, tzinfo=timezone.utc).timestamp())
OFF = int(datetime(2026, 12, 16, 23, 30, tzinfo=timezone.utc).timestamp())


@pytest.fixture(autouse=True)
def clean():
    ue.FEED_BAD.clear(); ue.NEWS_NOW.clear()
    yield
    ue.FEED_BAD.clear(); ue.NEWS_NOW.clear()


def smc_only(at=NOW - 120):
    ue.on_event("XAUUSD", ev(SMC), "up", at)


def test_a_valid_opportunity_does_not_fail_for_a_missing_scalper():
    smc_only(); main()
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "CONFIRMED BUY" and r["levels"] == {"smc": "CONFIRMED", "scalper": "ABSENT"}
    assert ue.run_market("XAUUSD", NOW)                                  # and it passes the final gate and is issued


def test_required_mode_keeps_the_old_behaviour(monkeypatch):
    monkeypatch.setenv("SCALPER_ROLE", "required")
    smc_only(); main()
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "WAIT" and r["reasons"][0].startswith("Level 2")


def test_smc_prime_veto_holds_even_when_everything_else_agrees():
    for n in (SCALP, PULSE):
        ue.on_event("XAUUSD", ev(n), "up", NOW - 120)
    main()                                                               # perfect main chain, Scalper and Pulse agree, SMC Prime is silent
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] != "CONFIRMED BUY" and r["reasons"][0].startswith("Level 1") and ue.run_market("XAUUSD", NOW) is None


def test_smc_prime_against_the_trade_is_a_conflict_not_a_confirmation():
    ue.on_event("XAUUSD", ev(SMC, "short"), "up", NOW - 120)
    ue.on_event("XAUUSD", ev(SCALP), "up", NOW - 120)
    main()
    assert not ue.decide("XAUUSD", NOW)["decision"].startswith("CONFIRMED")


def test_scalper_weight_follows_the_session_and_btc_is_exempt():
    f = ue.scalper_factor
    assert f("XAUUSD", LONDON) == 1.0 and f("XAUUSD", ASIA) == 0.6 and f("XAUUSD", OFF) == 0.5
    overlap = int(datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc).timestamp())    # 09:00 New York: London / NY overlap
    assert f("XAUUSD", overlap) == 1.2
    assert f("BTCUSD", ASIA) == f("BTCUSD", OFF) == f("BTCUSD", LONDON) == 1.0
    assert f("XAUUSD", None) == 0.5                                      # no clock: the lowest factor, never a boost


@pytest.mark.parametrize("what", ["news", "stale", "lagging"])
def test_safety_gates_still_stop_an_entry_without_the_scalper(what):
    smc_only(); main()
    if what == "news":
        ue.NEWS_NOW["XAUUSD"] = "USD CPI"
    if what == "stale":
        ue.FEED_BAD["XAUUSD"] = "newest candle 3 h old"
    assert ue.run_market("XAUUSD", NOW, fresh=(what != "lagging")) is None


def test_spread_guard_still_blocks_without_the_scalper():
    smc_only(); main(setup=dict(SETUP, spread=6.0))
    assert not ue.decide("XAUUSD", NOW)["decision"].startswith("CONFIRMED")


def test_thresholds_are_unchanged_and_a_weak_smc_only_idea_is_still_refused(monkeypatch):
    assert ue.min_score() == 75.0 and strategy_skills.counter_trend_need(False) >= 85 and strategy_skills.counter_trend_need(True) > strategy_skills.counter_trend_need(False)
    smc_only()
    main(checks=dict(CHECKS, retest=False))                              # a mandatory condition missing
    assert ue.decide("XAUUSD", NOW)["decision"] == "WAIT"
    monkeypatch.setenv("HTF_MODULE_GATE", "0")
    ue.on_event("XAUUSD", ev(SMC, proxy=True, zone=None), "down", NOW - 90)
    main()
    r = ue.decide("XAUUSD", NOW)
    assert not r["decision"].startswith("CONFIRMED") or r["score"] >= ue.min_score()


def test_counter_trend_keeps_its_higher_bar_without_the_scalper():
    counter = dict(SETUP, trends={"h4": "up", "h1": "down", "m15": "up"}, score100=80)
    smc_only(); main(setup=counter)
    r = ue.decide("XAUUSD", NOW)
    assert not r["decision"].startswith("CONFIRMED")                     # 80 is enough aligned (75) but not counter-H1 (85+)


def test_pulse_stays_weighting_only():
    smc_only(); main()
    ue.on_event("XAUUSD", ev(PULSE, "short"), "up", NOW - 30)
    r = ue.decide("XAUUSD", NOW)
    assert r["pulse"] == "CONFLICTED" and r["decision"] != "NO TRADE" and "cannot cancel or create a trade" in " ".join(r["reasons"]) and "pulse" not in r["levels"]


# ---- the default QUANT model: the Scalper moves its score (ESTIMATED points), it never decides alone --------------------------------------
STRONG = dict(SETUP, qx=QX)                                              # quant total 100
MID = dict(SETUP, qx=dict(QX, rvol=1.0, displacement=False))             # quant total 80: just above the 75 bar
LOW = dict(SETUP, qx=dict(QX, rvol=1.0, displacement=False, adx=22))     # quant total 65: a SETUP, below the bar
VETO = dict(SETUP, qx=dict(QX, vwap_z=2.4, vwap_ok=False, vwap_reason="no BUY above +2 sigma"))   # quant veto: total capped at 64


def run(setup, scalper=None, model="quant", now=NOW, market="XAUUSD"):
    ue.on_event(market, ev(SMC), "up", now - 120)
    if scalper:
        ue.on_event(market, ev(SCALP, scalper), "up", now - 120)
    main(setup=setup)
    return ue.decide(market, now)


def test_quant_is_the_default_model_and_ignores_votes_without_the_scalper(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    assert ue.score_model() == "quant"
    r = run(MID)
    assert r["score"] == 80.0 and r["scalper"]["state"] == "ABSENT" and r["scalper"]["points"] == 0.0     # absent = neutral


def test_quant_support_adds_points_by_session_but_cannot_cross_the_bar(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    strong = run(STRONG, "long")
    assert strong["score"] == 100.0 and strong["scalper"]["state"] == "SUPPORT" and strong["scalper"]["points"] > 0
    low = run(LOW, "long")                                               # 65 + bonus: shown higher, still under the 75 bar (WAIT)
    assert 65.0 < low["score"] < 75.0 and low["decision"] == "WAIT"


def test_quant_contrary_costs_points_by_severity_and_session(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    r = run(MID, "short")
    sc = r["scalper"]
    assert sc["state"] == "CONTRARY" and sc["points"] < 0 and r["score"] == round(80.0 + sc["points"], 1)
    assert 7.0 <= -sc["points"] <= 15.0                                  # between half and full SCALPER_PENALTY at factor 1.0
    assert r["decision"] == "WAIT" and any("context weight, not a veto" in x for x in r["reasons"])
    assert r["levels"]["scalper"] == "CONTRARY"


def test_a_contrary_scalper_cannot_veto_a_strong_idea(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    r = run(STRONG, "short")
    assert r["scalper"]["state"] == "CONTRARY" and r["score"] < 100.0 and r["decision"] == "CONFIRMED BUY"     # still above the bar: no independent refusal
    assert ue.run_market("XAUUSD", NOW)                                  # and it passes the final gate


def test_contrary_penalty_is_smaller_in_a_weak_session_and_btc_is_exempt(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    def pts(market, now):
        ue.on_event(market, ev(SMC, bar=now - 1500), "up", now - 120)
        ue.on_event(market, ev(SCALP, "short", bar=now - 1500), "up", now - 120)
        ue.record_main(market, dict(MID, bar_time=now - 1800), {"liquidity": "x", "structure": "x", "reversal": "x", "retest": "x", "confirm": "x"}, now - 300,
                       "s-" + market + str(now), CHECKS, "d")
        return ue.decide(market, now)["scalper"]
    london, asia = pts("XAUUSD", LONDON), pts("XAUUSD", ASIA)
    assert asia["factor"] == 0.6 and london["factor"] == 1.0 and asia["points"] > london["points"]    # both negative: Asia costs less
    assert pts("BTCUSD", ASIA)["factor"] == 1.0                                                   # BTCUSD: no session scaling


def test_a_scalper_bonus_cannot_lift_a_quant_veto(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    r = run(VETO, "long")
    assert r["score"] <= 64.0 and r["decision"] != "CONFIRMED BUY"


def test_scalper_cannot_lift_a_missing_mandatory_condition_or_smc_veto(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    ue.on_event("XAUUSD", ev(SCALP), "up", NOW - 120)                    # perfect Scalper, no SMC Prime
    main(setup=STRONG)
    assert ue.decide("XAUUSD", NOW)["reasons"][0].startswith("Level 1")


def test_mandatory_condition_still_blocks_with_a_supporting_scalper(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    ue.on_event("XAUUSD", ev(SMC), "up", NOW - 120); ue.on_event("XAUUSD", ev(SCALP), "up", NOW - 120)
    main(setup=STRONG, checks=dict(CHECKS, confirm=False))
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "WAIT" and "mandatory" in r["reasons"][0]


def test_scalper_fibonacci_check_is_not_a_veto(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    monkeypatch.setenv("FIB_GATE", "1")
    ue.on_event("XAUUSD", dict(ev(SMC), fib_ok=True, fib="x"), "up", NOW - 120)
    ue.on_event("XAUUSD", dict(ev(SCALP), fib_ok=False, fib="x"), "up", NOW - 120)
    main(setup=STRONG)
    assert ue.decide("XAUUSD", NOW)["decision"] == "CONFIRMED BUY"


def test_news_stale_and_spread_still_win_over_a_supporting_scalper(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    run(STRONG, "long")
    ue.NEWS_NOW["XAUUSD"] = "USD CPI"
    assert ue.run_market("XAUUSD", NOW) is None
    ue.NEWS_NOW.clear(); ue.FEED_BAD["XAUUSD"] = "stale"
    assert ue.run_market("XAUUSD", NOW) is None


def test_scalper_state_reaches_the_audit_the_cards_and_the_open_trade(tmp_path, monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    import json
    import opportunities as op
    monkeypatch.setenv("OPP_AUDIT_FILE", str(tmp_path / "a.jsonl")); monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "s.json"))
    op._SCALPER_SEEN.clear()
    op.observe("XAUUSD", "buy", "RETEST", 1993.0, None, NOW - 300, "up")
    run(MID, "short")
    ue.run_market("XAUUSD", NOW)
    op.note_decision("XAUUSD", NOW); op.note_decision("XAUUSD", NOW + 1)           # the second call must not repeat the line
    rows = [json.loads(x) for x in (tmp_path / "a.jsonl").read_text().splitlines()]
    sc = [x for x in rows if x["code"] == "SCALPER_CONTRARY"]
    assert len(sc) == 1 and sc[0]["category"] == "CONTEXT" and "no veto" in sc[0]["detail"]
    card = [c for c in op._items(op._snap()[1]).values() if c["market"] == "XAUUSD"][0]
    assert card["votes"]["scalper"]["state"] == "CONTRARY"
    assert op.category("SCALPER_ABSENT") == "CONTEXT" and op.category("LOW_SCORE") == "TECHNICAL"
