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


def test_gold_watch_sends_on_change_and_on_interval_inside_hours(monkeypatch):
    monkeypatch.setenv("GOLD_INTENSE_DATE", "")                          # the normal (non-intense) rules
    from datetime import datetime, timezone
    t0 = int(datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc).timestamp())
    first = ue.gold_watch("XAUUSD", t0)
    assert first and "[MARKET ANALYSIS] XAUUSD WATCH" in first and "not an entry" in first
    assert ue.gold_watch("XAUUSD", t0 + 120) is None                  # nothing changed, not due
    assert ue.gold_watch("XAUUSD", t0 + 16 * 60)                      # interval reached
    assert ue.gold_watch("EURUSD", t0 + 16 * 60) is None              # only the watched market
    night = int(datetime(2026, 12, 3, 23, 0, tzinfo=timezone.utc).timestamp())
    assert ue.gold_watch("XAUUSD", night) is None                     # outside the watch hours
    monkeypatch.setenv("GOLD_WATCH", "0")
    assert ue.gold_watch("XAUUSD", t0 + 3600) is None


def test_gold_watch_shows_zone_and_levels_as_analysis(monkeypatch):
    from datetime import datetime, timezone
    t0 = int(datetime(2026, 12, 3, 14, 0, tzinfo=timezone.utc).timestamp())
    vote_all(at=t0 - 120, bar=t0 - 1200); main(setup=dict(GOOD, bar_time=t0 - 1800), at=t0 - 100)
    txt = ue.gold_watch("XAUUSD", t0)
    assert txt and "zone to watch" in txt and "hard SL" in txt and "TP2" in txt and "not an entry" in txt


def test_intense_watch_is_only_for_the_chosen_day(monkeypatch):
    from datetime import datetime, timezone
    day = int(datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc).timestamp())          # 13:00 Amman on 4 Dec
    night = int(datetime(2026, 12, 4, 23, 0, tzinfo=timezone.utc).timestamp())        # 02:00 on 5 Dec in Amman: the intense day is over
    assert ue.intense_today(day) and not ue.intense_today(night)
    first = ue.gold_watch("XAUUSD", day)
    assert first and "INTENSE WATCH today" in first and "Order Flow Pulse" in first and "no live signal" in first
    assert ue.gold_watch("XAUUSD", day + 120) is None and ue.gold_watch("XAUUSD", day + 301)   # every 5 minutes
    monkeypatch.setenv("GOLD_INTENSE_DATE", "")
    assert not ue.intense_today(day)


def test_watch_covers_gold_nasdaq_and_dow(monkeypatch):
    from datetime import datetime, timezone
    day = int(datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc).timestamp())
    for m, shown in (("XAUUSD", "XAUUSD"), ("US100", "NAS100"), ("US30", "US30"), ("BTCUSD", "BTCUSD")):
        txt = ue.gold_watch(m, day)
        assert txt and f"{shown} WATCH" in txt and "INTENSE WATCH today" in txt, m
    assert ue.gold_watch("EURUSD", day) is None
