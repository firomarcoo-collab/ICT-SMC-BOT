"""Strict signal validation: sweep mandatory, 420 s freshness, net R:R, quality threshold 80. Signals only."""
import selective as sl
import unified_engine as ue
from test_selective import CFG, NOW as SNOW, scenario
from test_unified_engine import NOW, SETUP, CHECKS, vote_all, main

GOOD = dict(SETUP, trends={"h4": "up", "h1": "up", "m15": "up", "fib_leg": "up"})


def fresh_setup(age):
    return dict(GOOD, bar_time=NOW - 900 - age)             # the M15 candle closed `age` seconds before NOW


def test_xauusd_example_627s_vs_420s_score_75_no_sweep_is_rejected(monkeypatch):
    monkeypatch.setenv("CONFIRM_FRESH_S", "420")
    vote_all()
    main(setup=dict(fresh_setup(627), score100=75), checks=dict(CHECKS, liquidity=False))
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "WAIT" and not r["decision"].startswith("CONFIRMED")
    why = " ".join(r["reasons"])
    assert "liquidity sweep" in why                                   # the mandatory sweep is named
    assert ue.run_market("XAUUSD", NOW) is None or ue.run_market("XAUUSD", NOW)["kind"] == "SETUP"
    assert ue._load()["sent"] == {}


def test_expired_confirmation_is_never_issued_even_when_everything_else_is_complete(monkeypatch):
    monkeypatch.setenv("CONFIRM_FRESH_S", "420")
    vote_all(); main(setup=fresh_setup(627))
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "WAIT" and r.get("expired") and "627s" in r["reasons"][0] and "420s" in r["reasons"][0]
    assert ue.run_market("XAUUSD", NOW) is None
    assert ue._load()["sent"] == {}


def test_fresh_setup_with_all_mandatory_conditions_is_confirmed(monkeypatch):
    monkeypatch.setenv("CONFIRM_FRESH_S", "420")
    vote_all(); main(setup=fresh_setup(100), at=NOW - 50)
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "CONFIRMED BUY"
    assert ue.run_market("XAUUSD", NOW)["text"].startswith("KENAN TRADER AI - [UNIFIED CONFIRMED BUY]")


def test_high_score_with_missing_sweep_is_not_an_entry(monkeypatch):
    monkeypatch.setenv("CONFIRM_FRESH_S", "420")
    vote_all(); main(setup=dict(fresh_setup(100), score100=99), checks=dict(CHECKS, liquidity=False), at=NOW - 50)
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "WAIT" and "liquidity sweep" in r["reasons"][0]
    assert ue.run_market("XAUUSD", NOW) is None


def test_duplicate_and_late_repeat_alerts_are_blocked(monkeypatch):
    monkeypatch.setenv("CONFIRM_FRESH_S", "420")
    vote_all(); main(setup=fresh_setup(100), at=NOW - 50)
    assert ue.run_market("XAUUSD", NOW)
    assert ue.run_market("XAUUSD", NOW + 60) is None                  # duplicate
    assert ue.run_market("XAUUSD", NOW + 900) is None                 # the same setup, now expired: never a new entry
    assert ue._load()["stats"]["duplicates_blocked"] >= 1


def test_net_reward_to_risk_after_spread_is_required():
    vote_all(); main(setup=dict(GOOD, tp=2012.0, tp1=2006.0))        # risk 10, reward 12: only 1:1.2
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "WAIT" and "net reward/risk" in r["reasons"][0]
    vote_all(); main(setup=dict(GOOD, tp=2020.0, spread=8.0))         # 20 reward, 10 risk, spread 8: (20-8)/(10+8)=0.67
    assert "net reward/risk" in ue.decide("XAUUSD", NOW)["reasons"][0]


def test_live_threshold_is_80():
    assert ue.min_score() == 80


def test_selective_requires_a_liquidity_sweep_for_every_entry(monkeypatch):
    monkeypatch.setenv("REQUIRE_SWEEP", "1")
    res = sl.evaluate("X", scenario(), SNOW + 100, CFG, spread=.2)
    if res["action"] == "BUY":
        assert res["setup"] and res["checks"]["liquidity"]
    else:
        assert "liquidity sweep" in " ".join(res["reasons"]) or res["reasons"]


def test_selective_default_freshness_is_the_strict_rule():
    assert sl.confirm_max_age_bars() == 0
