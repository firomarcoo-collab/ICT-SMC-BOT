"""ICT Session Scalper as a CONTEXT weight: its absence never blocks, SMC Prime keeps the veto, the session changes its weight (BTCUSD exempt), and
no threshold or safety gate (NEWS_BLOCK, stale data, spread, counter-trend) moves. Alerts only."""
from datetime import datetime, timezone

import pytest

import strategy_skills
import unified_engine as ue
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


def test_an_opposing_scalper_is_still_a_direction_conflict():
    smc_only(); ue.on_event("XAUUSD", ev(SCALP, "short"), "up", NOW - 100); main()
    assert not ue.decide("XAUUSD", NOW)["decision"].startswith("CONFIRMED")      # opposition is not absence: unchanged


def test_scalper_weight_follows_the_session_and_btc_is_exempt():
    f = ue.scalper_factor
    assert f("XAUUSD", LONDON) == 1.0 and f("XAUUSD", ASIA) == 0.6 and f("XAUUSD", OFF) == 0.5
    overlap = int(datetime(2026, 12, 16, 14, 0, tzinfo=timezone.utc).timestamp())    # 09:00 New York: London / NY overlap
    assert f("XAUUSD", overlap) == 1.2
    assert f("BTCUSD", ASIA) == f("BTCUSD", OFF) == f("BTCUSD", LONDON) == 1.0
    assert f("XAUUSD", None) == 0.5                                      # no clock: the lowest factor, never a boost


def test_scalper_adds_or_costs_weight_by_session():
    ue.on_event("XAUUSD", ev(SMC, bar=LONDON - 1500), "up", LONDON - 120)
    ue.on_event("XAUUSD", ev(SCALP, zone=None, proxy=True, bar=LONDON - 1500), "up", LONDON - 120)   # a weaker Scalper vote (fewer checks pass)
    main(setup=dict(SETUP, bar_time=LONDON - 1800), at=LONDON - 300)
    weak_session = ue.decide("XAUUSD", LONDON)
    strong = weak_session["legacy_score"]
    # same votes read at an Asia time: the Scalper's weak vote now weighs 0.6 instead of 1.0, so the (imperfect) vote costs less
    ue.on_event("XAUUSD", ev(SMC, bar=ASIA - 1500), "up", ASIA - 120)
    ue.on_event("XAUUSD", ev(SCALP, zone=None, proxy=True, bar=ASIA - 1500), "up", ASIA - 120)
    main(setup=dict(SETUP, bar_time=ASIA - 1800), at=ASIA - 300, sid="sid2")
    asia = ue.decide("XAUUSD", ASIA)["legacy_score"]
    assert asia > strong                                                 # a less-weighted imperfect vote pulls the score down less
    assert weak_session["levels"]["scalper"] == "CONFIRMED"


def test_a_perfect_scalper_never_makes_the_score_worse():
    smc_only(); main()
    alone = ue.decide("XAUUSD", NOW)["legacy_score"]
    ue.on_event("XAUUSD", ev(SCALP), "up", NOW - 100)
    assert ue.decide("XAUUSD", NOW)["legacy_score"] >= alone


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
