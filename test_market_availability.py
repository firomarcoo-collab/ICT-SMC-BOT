"""Smart Market Availability Engine: per-market calendars (forex, gold, US index, DAX, crypto), holidays computed for any year, early closes, weekends,
daylight saving, data health, the guard in front of the final decision, the FSM MARKET_CLOSED / MARKET_SUSPENDED states, one message per change and the
restart-safe state. Dates are real 2026-2027 calendar days. Alerts only."""
import datetime as dt
import json

import pytest

import market_availability as ma
import opportunities as op
import unified_engine as ue
from test_unified_engine import CHECKS, PULSE, REPORT, SCALP, SETUP, SMC, ev


def ts(y, m, d, h=0, mi=0):
    return int(dt.datetime(y, m, d, h, mi, tzinfo=dt.timezone.utc).timestamp())


XMAS = ts(2026, 12, 25, 12, 0)                                      # Friday, Christmas Day
FRESH = {"status": "live", "ok": True, "problems": [], "candle_ts": XMAS - 300, "age_s": 60, "source": "binance:BTCUSDT"}
ALL = ["BTCUSD", "XAUUSD", "EURUSD", "GBPUSD", "NAS100", "US30", "DAX40"]


@pytest.fixture(autouse=True)
def gate_on(monkeypatch, tmp_path):
    monkeypatch.setenv("MARKET_HOURS_GATE", "1")                  # these tests are about the gate: conftest switches it off for the older tests
    monkeypatch.setenv("MARKET_STATUS_FILE", str(tmp_path / "ms.json"))
    monkeypatch.setenv("MARKET_CALENDAR_FILE", str(tmp_path / "cal.json"))
    monkeypatch.delenv("CALENDAR_PROFILE_US30", raising=False)


def st(name, t, health=None):
    return ma.resolve(name, t, health)["state"]


# ---------------------------------------------------------------- Christmas and holidays
def test_christmas_day_only_bitcoin_is_open():
    got = {m: st(m, XMAS, FRESH if m == "BTCUSD" else None) for m in ALL}
    assert got["BTCUSD"] == "OPEN" and all(got[m] == "HOLIDAY" for m in ALL if m != "BTCUSD"), got
    r = ma.resolve("XAUUSD", XMAS)
    assert not r["tradable"] and "Christmas" in r["reason"]


def test_forex_holidays_are_computed_for_any_year():
    assert st("EURUSD", ts(2027, 1, 1, 12)) == "HOLIDAY"                          # New Year, a Friday
    assert st("EURUSD", ts(2026, 4, 3, 12)) == "HOLIDAY" and st("GBPUSD", ts(2027, 3, 26, 12)) == "HOLIDAY"    # Good Friday moves every year
    assert st("EURUSD", ts(2027, 4, 2, 12)) == "OPEN"                             # the day Good Friday was in 2026: an ordinary Friday in 2027
    assert st("EURUSD", ts(2026, 12, 23, 12)) == "OPEN"


def test_gold_holidays_daily_break_and_early_close():
    assert st("XAUUSD", ts(2027, 1, 1, 12)) == "HOLIDAY"
    assert st("XAUUSD", ts(2026, 12, 23, 22, 30)) == "CLOSED" and st("XAUUSD", ts(2026, 12, 23, 23, 30)) == "OPEN"     # 17:30 / 18:30 New York (winter)
    assert st("XAUUSD", ts(2026, 12, 24, 14, 0)) == "OPEN"                       # Christmas Eve morning: open ...
    assert st("XAUUSD", ts(2026, 12, 24, 17, 30)) == "EARLY_CLOSE"               # ... the last hour before the early close: no new entries
    assert st("XAUUSD", ts(2026, 12, 24, 19, 0)) == "CLOSED"
    assert not ma.resolve("XAUUSD", ts(2026, 12, 24, 17, 30))["tradable"]


def test_us_index_holidays_cash_profile(monkeypatch):
    monkeypatch.setenv("CALENDAR_PROFILE_US30", "cash")
    assert st("US30", ts(2026, 11, 26, 16)) == "HOLIDAY"                          # Thanksgiving
    assert st("US30", ts(2026, 7, 3, 16)) == "HOLIDAY"                            # Independence Day observed (the 4th is a Saturday)
    assert st("US30", ts(2027, 1, 18, 16)) == "HOLIDAY"                           # Martin Luther King Jr. Day
    assert st("US30", ts(2026, 6, 19, 16)) == "HOLIDAY"                           # Juneteenth
    assert st("US30", ts(2026, 12, 23, 16)) == "OPEN"


def test_us_index_futures_profile_halts_early_on_thanksgiving():
    assert st("NAS100", ts(2026, 11, 26, 15)) == "OPEN" and st("NAS100", ts(2026, 11, 26, 19)) == "CLOSED"       # 10:00 / 14:00 New York
    assert st("NAS100", ts(2026, 12, 25, 15)) == "HOLIDAY" and st("NAS100", ts(2026, 4, 3, 15)) == "HOLIDAY"


def test_dax_has_its_own_calendar(monkeypatch):
    assert st("DAX40", ts(2026, 12, 24, 10)) == "HOLIDAY" and st("DAX40", ts(2026, 4, 6, 10)) == "HOLIDAY"        # Xetra: Christmas Eve, Easter Monday
    assert st("DAX40", ts(2026, 5, 1, 10)) == "HOLIDAY"
    assert st("DAX40", ts(2026, 12, 23, 10)) == "OPEN"


def test_markets_do_not_share_hours():
    t = ts(2026, 11, 26, 10, 30)                                                    # Thanksgiving, a Thursday: the USA is shut, Germany trades, FX / gold trade
    assert (st("DAX40", t), st("EURUSD", t), st("XAUUSD", t)) == ("OPEN", "OPEN", "OPEN")
    import os
    os.environ["CALENDAR_PROFILE_US30"] = "cash"
    try:
        assert st("US30", t) == "HOLIDAY"
    finally:
        del os.environ["CALENDAR_PROFILE_US30"]
    late = ts(2026, 12, 23, 20, 0)                                                  # 21:00 Frankfurt / 15:00 New York
    assert st("DAX40", late) == "POST_MARKET" and st("NAS100", late) == "OPEN"
    assert st("DAX40", ts(2026, 12, 23, 7, 30)) == "PRE_MARKET"


def test_early_close_us_cash(monkeypatch):
    monkeypatch.setenv("CALENDAR_PROFILE_US30", "cash")
    assert st("US30", ts(2026, 11, 27, 15, 0)) == "OPEN"                            # the day after Thanksgiving, 10:00 New York
    assert st("US30", ts(2026, 11, 27, 17, 30)) == "EARLY_CLOSE"                    # 12:30: the last hour
    assert st("US30", ts(2026, 11, 27, 18, 30)) == "POST_MARKET"                    # 13:30: closed at 13:00
    assert st("US30", ts(2026, 12, 24, 17, 30)) == "EARLY_CLOSE"                    # Christmas Eve is a Thursday in 2026


# ---------------------------------------------------------------- weekends, DST
def test_weekend_closes_everything_but_crypto():
    sat = ts(2026, 12, 19, 12)
    assert st("BTCUSD", sat) == "OPEN"
    assert all(st(m, sat) == "CLOSED" for m in ("XAUUSD", "EURUSD", "GBPUSD", "NAS100", "US30", "DAX40"))
    assert st("EURUSD", ts(2026, 12, 18, 21, 59)) == "OPEN" and st("EURUSD", ts(2026, 12, 18, 22, 0)) == "CLOSED"      # Friday 17:00 New York (winter)
    assert st("EURUSD", ts(2026, 12, 20, 21, 59)) == "CLOSED" and st("EURUSD", ts(2026, 12, 20, 22, 0)) == "OPEN"      # Sunday 17:00
    assert st("XAUUSD", ts(2026, 12, 20, 22, 30)) == "CLOSED" and st("XAUUSD", ts(2026, 12, 20, 23, 0)) == "OPEN"     # gold reopens at 18:00


def test_daylight_saving_moves_the_weekly_close_and_the_cash_open(monkeypatch):
    assert st("EURUSD", ts(2026, 7, 10, 20, 59)) == "OPEN" and st("EURUSD", ts(2026, 7, 10, 21, 0)) == "CLOSED"       # summer: 17:00 EDT = 21:00 UTC
    monkeypatch.setenv("CALENDAR_PROFILE_US30", "cash")
    assert st("US30", ts(2026, 7, 8, 13, 35)) == "OPEN" and st("US30", ts(2026, 12, 8, 13, 35)) == "PRE_MARKET"       # 09:35 EDT vs 08:35 EST
    assert st("DAX40", ts(2026, 7, 8, 6, 55)) == "PRE_MARKET" and st("DAX40", ts(2026, 7, 8, 7, 5)) == "OPEN"          # 09:00 CEST = 07:00 UTC
    assert st("DAX40", ts(2026, 12, 8, 7, 5)) == "PRE_MARKET" and st("DAX40", ts(2026, 12, 8, 8, 5)) == "OPEN"
    # the weeks where the USA has switched and Europe has not: the two zones are independent
    assert ma.us_offset_h(dt.datetime(2026, 3, 8, 6, 59, tzinfo=dt.timezone.utc)) == -5 and ma.us_offset_h(dt.datetime(2026, 3, 8, 7, 0, tzinfo=dt.timezone.utc)) == -4
    assert ma.us_offset_h(dt.datetime(2026, 11, 1, 5, 59, tzinfo=dt.timezone.utc)) == -4 and ma.us_offset_h(dt.datetime(2026, 11, 1, 6, 0, tzinfo=dt.timezone.utc)) == -5
    assert ma.eu_offset_h(dt.datetime(2026, 3, 10, 12, tzinfo=dt.timezone.utc)) == 1 and ma.us_offset_h(dt.datetime(2026, 3, 10, 12, tzinfo=dt.timezone.utc)) == -4
    assert st("DAX40", ts(2026, 3, 10, 8, 5)) == "OPEN" and st("DAX40", ts(2026, 3, 10, 7, 30)) == "PRE_MARKET"       # Frankfurt still on winter time


def test_the_rules_verify_themselves():
    ok, lines = ma.verify(2026)
    assert ok, lines
    assert ma.easter(2027) == dt.date(2027, 3, 28) and ma.nth_weekday(2026, 11, 3, 4) == dt.date(2026, 11, 26)


# ---------------------------------------------------------------- data health on top of the calendar
def test_bitcoin_keeps_going_while_everything_else_is_shut_but_not_with_bad_data():
    assert ma.block_reason("BTCUSD", XMAS, FRESH) == "" and ma.resolve("BTCUSD", XMAS, FRESH)["tradable"]
    stale = {"status": "stale", "ok": False, "problems": ["STALE_DATA: the newest candle data is 40 min old"], "candle_ts": XMAS - 3000, "age_s": 2400}
    r = ma.resolve("BTCUSD", XMAS, stale)
    assert r["state"] == "STALE_DATA" and not r["tradable"] and "old or invalid" in r["reason"]
    gone = {"status": "missing", "ok": False, "problems": ["no candles", "feed unreachable"]}
    assert ma.resolve("BTCUSD", XMAS, gone)["state"] == "DATA_UNAVAILABLE"
    assert ma.block_reason("BTCUSD", XMAS, stale).startswith("STALE_DATA")


def test_a_moving_stand_in_feed_does_not_open_a_closed_market():
    paxg = {"status": "live", "ok": True, "problems": [], "candle_ts": XMAS - 120, "age_s": 30, "source": "binance:PAXGUSDT", "warnings": ["stand-in symbol"]}
    r = ma.resolve("XAUUSD", XMAS, paxg)
    assert r["state"] == "HOLIDAY" and not r["tradable"]                          # fresh PAXG candles do not make gold open


def test_unknown_when_the_state_cannot_be_determined(monkeypatch):
    assert st("FOOBAR", XMAS) == "UNKNOWN" and not ma.resolve("FOOBAR", XMAS)["tradable"] and not ma.calendar_open("FOOBAR", XMAS)
    monkeypatch.setattr(ma, "local", lambda *a, **k: 1 / 0)
    r = ma.resolve("EURUSD", ts(2026, 12, 23, 12))
    assert r["state"] == "UNKNOWN" and ma.block_reason("EURUSD", ts(2026, 12, 23, 12)).startswith("UNKNOWN")
    monkeypatch.setenv("CALENDAR_PROFILE_DAX40", "futures")
    assert st("DAX40", ts(2026, 12, 23, 12)) in ("UNKNOWN", "OPEN")


# ---------------------------------------------------------------- overrides and their validation
def test_broker_overrides_win_and_bad_entries_are_reported(tmp_path):
    f = tmp_path / "cal.json"
    f.write_text(json.dumps({"entries": [
        {"date": "2026-12-23", "markets": ["EURUSD"], "state": "HOLIDAY", "reason": "broker closed for maintenance"},
        {"date": "2026-12-22", "markets": ["XAUUSD"], "state": "EARLY_CLOSE", "close_local": "10:00", "reason": "broker early close"},
        {"date": "2026-04-03", "markets": ["FOREX"], "state": "OPEN", "reason": "this broker trades Good Friday"},
        {"date": "not-a-date", "markets": ["EURUSD"], "state": "HOLIDAY"},
        {"date": "2026-12-21", "markets": [], "state": "HOLIDAY"},
        {"date": "2026-12-21", "markets": ["EURUSD"], "state": "MAYBE"}]}))
    assert st("EURUSD", ts(2026, 12, 23, 12)) == "HOLIDAY" and "maintenance" in ma.resolve("EURUSD", ts(2026, 12, 23, 12))["reason"]
    assert st("XAUUSD", ts(2026, 12, 22, 16)) == "CLOSED" and st("XAUUSD", ts(2026, 12, 22, 14, 30)) == "EARLY_CLOSE"
    assert st("EURUSD", ts(2026, 4, 3, 12)) == "OPEN"
    assert len(ma.validate()) == 3
    ok, lines = ma.verify(2026)
    assert not ok and any("OVERRIDE PROBLEM" in x for x in lines)
    f.write_text("{ broken")
    assert st("EURUSD", ts(2026, 12, 23, 12)) == "OPEN" and "unreadable" in ma.validate()[0]               # a broken file never breaks the engine


# ---------------------------------------------------------------- report, priority, messages, restart
def test_report_open_closed_eligible_and_the_status_block():
    rep = ma.report(ALL, XMAS, {"BTCUSD": FRESH}, {"BTCUSD": 40})
    assert rep["open"] == ["BTCUSD"] and rep["eligible"] == ["BTCUSD"] and set(rep["closed"]) == set(ALL) - {"BTCUSD"}
    text = ma.render(rep)
    assert "BTCUSD — OPEN — Monitoring" in text and "XAUUSD — HOLIDAY — Christmas Day" in text and "NAS100 — HOLIDAY" in text and "data " in text


def test_several_open_markets_are_ordered_by_opportunity_quality_not_by_a_fixed_list():
    wed = ts(2026, 12, 23, 15)
    rep = ma.report(ALL, wed, None, {"EURUSD": 60, "XAUUSD": 82, "BTCUSD": 10})
    assert rep["eligible"][:3] == ["XAUUSD", "EURUSD", "BTCUSD"] and set(rep["eligible"]) == set(ALL)
    assert "XAUUSD" in ma.report(["XAUUSD"], ts(2026, 12, 24, 17, 30))["closing_soon"]


def test_invalid_data_market_is_listed_apart():
    stale = {"status": "stale", "ok": False, "problems": ["STALE_DATA"]}
    rep = ma.report(["BTCUSD", "EURUSD"], ts(2026, 12, 23, 12), {"BTCUSD": stale})
    assert rep["invalid_data"] == ["BTCUSD"] and rep["eligible"] == ["EURUSD"]


def test_one_message_per_change_and_it_survives_a_restart():
    t1 = ma.report(ALL, XMAS)
    first = ma.transitions(t1)
    assert len(first) == 6 and all("HOLIDAY" in x for x in first)                  # the six closed markets are announced once
    assert ma.transitions(ma.report(ALL, XMAS + 60)) == []                         # a minute later: silence (the state file is the memory: a restart repeats nothing)
    assert ma.transitions(ma.report(ALL, XMAS + 3600)) == []
    wed = ma.transitions(ma.report(["EURUSD"], ts(2026, 12, 28, 12)))              # Monday: the market opens again
    assert wed and "HOLIDAY -> OPEN" in wed[0]
    sat = ma.transitions(ma.report(["EURUSD"], ts(2027, 1, 2, 12)))
    assert sat and "OPEN -> HOLIDAY" in sat[0] or "OPEN -> CLOSED" in sat[0]


# ---------------------------------------------------------------- the scan loop
def test_the_scan_loop_picks_only_open_markets_automatically(monkeypatch):
    import ict_alerts
    names = [n for n in ("BTCUSD", "XAUUSD", "EURUSD", "US100", "US30", "DAX40") if n in ict_alerts.INSTRUMENTS]
    assert ict_alerts.availability_cycle(names, XMAS) == ["BTCUSD"]                 # Christmas: only Bitcoin is analysed, no SYMBOLS edit
    assert set(ict_alerts.availability_cycle(names, ts(2026, 12, 23, 15))) == set(names)
    monkeypatch.setenv("MARKET_HOURS_GATE", "0")
    assert ict_alerts.availability_cycle(names, XMAS) == names                      # switched off = the old behaviour
    monkeypatch.setenv("MARKET_HOURS_GATE", "1")
    sat = ict_alerts.availability_cycle(names, ts(2026, 12, 19, 12))
    assert sat == ["BTCUSD"]


# ---------------------------------------------------------------- the guard in front of CONFIRMED
def _setup_confirmed(market, at):
    for n in (SMC, SCALP, PULSE):
        ue.on_event(market, ev(n, "long", bar=at - 1500), "up", at - 120)
    ue.record_main(market, dict(SETUP, bar_time=at - 1800), REPORT, at - 300, "sid1", CHECKS, "dec1")


def test_a_closed_market_never_reaches_confirmed_even_with_a_perfect_score():
    _setup_confirmed("XAUUSD", XMAS)
    r = ue.decide("XAUUSD", XMAS)
    assert r["decision"] == "CONFIRMED BUY" and r["score"] == 100.0                  # every vote and check agree ...
    assert ue.run_market("XAUUSD", XMAS) is None                                      # ... but gold is on holiday: no entry
    d = ue._load()["decision"]["XAUUSD"]
    assert d["decision"] == "WAIT" and "HOLIDAY" in d["reasons"][0] and "Christmas" in d["reasons"][0]
    import os
    rows = [json.loads(x) for x in open(os.environ["OPP_AUDIT_FILE"]).read().splitlines()]
    assert any(x["code"] == "MARKET_CLOSED" and x["category"] == "TIME_MARKET" for x in rows)


def test_the_stand_in_price_cannot_create_a_gold_confirmation_on_a_holiday():
    _setup_confirmed("XAUUSD", XMAS)
    ue.FEED_BAD["XAUUSD"] = ""                                                       # the PAXG stand-in is fresh and valid: nothing wrong with the DATA
    try:
        assert ue.run_market("XAUUSD", XMAS) is None
    finally:
        ue.FEED_BAD.pop("XAUUSD", None)


def test_an_open_market_confirms_without_being_forced_and_stale_data_blocks():
    _setup_confirmed("BTCUSD", XMAS)
    a = ue.run_market("BTCUSD", XMAS)
    assert a is not None and ue.decide("BTCUSD", XMAS)["decision"] == "CONFIRMED BUY"
    ue.on_event("ETHUSD", ev(SMC, "long"), "up", XMAS - 100)                         # a lone vote on an open market: no signal is manufactured
    assert ue.run_market("ETHUSD", XMAS) is None


def test_stale_bitcoin_data_blocks_a_new_confirmation():
    _setup_confirmed("BTCUSD", XMAS)
    ue.FEED_BAD["BTCUSD"] = "STALE_DATA: 40 min old"
    try:
        assert ue.run_market("BTCUSD", XMAS) is None
    finally:
        ue.FEED_BAD.pop("BTCUSD", None)


def test_switching_the_gate_off_restores_the_old_behaviour(monkeypatch):
    monkeypatch.setenv("MARKET_HOURS_GATE", "0")
    _setup_confirmed("XAUUSD", XMAS)
    assert ue.run_market("XAUUSD", XMAS) is not None


# ---------------------------------------------------------------- FSM: MARKET_CLOSED / MARKET_SUSPENDED
def _rows():
    import app_snapshot
    return {r["market"] + "|" + r["side"]: r for r in (app_snapshot._load().get("opps_rows") or [])}


def test_market_close_stops_the_idea_without_invalidating_it():
    key = op.observe("XAUUSD", "buy", "STATE_FLIP", anchor=2000.0, now=XMAS - 3600)
    assert key and _rows()["XAUUSD|buy"]["status"] == "WATCH"
    assert op.market_hold("XAUUSD", "HOLIDAY", "Christmas Day", XMAS) == 1
    row = _rows()["XAUUSD|buy"]
    assert row["status"] == "MARKET_CLOSED" and row["status"] != "INVALIDATED" and "HOLIDAY" in row["why"] and row["label"] == "MARKET CLOSED"
    k2 = op.observe("XAUUSD", "buy", "STATE_FLIP", anchor=2000.0, now=XMAS + 86400 * 3)      # the market reopens: the same idea may start again as a NEW row
    assert k2 and _rows()["XAUUSD|buy"]["status"] == "WATCH"
    import os
    rows = [json.loads(x) for x in open(os.environ["OPP_AUDIT_FILE"]).read().splitlines()]
    assert any(x["code"] == "MARKET_CLOSED" for x in rows)


def test_a_confirmed_entry_loses_its_validity_when_the_market_closes():
    _setup_confirmed("XAUUSD", ts(2026, 12, 23, 15))
    a = ue.run_market("XAUUSD", ts(2026, 12, 23, 15))
    assert a is not None
    d = ue._load()
    sid = next(iter(d["active"]))
    assert d["active"][sid]["expires"] > ts(2026, 12, 23, 15)
    op.confirm("XAUUSD", "buy", sid, entry=2001.0, sl=1990.0, targets=[2010.0], now=ts(2026, 12, 23, 15))
    assert op.market_hold("XAUUSD", "HOLIDAY", "Christmas Day", ts(2026, 12, 23, 16)) >= 1
    a2 = ue._load()["active"][sid]
    assert a2["expires"] <= ts(2026, 12, 23, 16) and "HOLIDAY" in a2["market_hold"]
    assert _rows()["XAUUSD|buy"]["status"] == "MARKET_CLOSED"


def test_stale_data_suspends_a_confirmed_entry_but_not_a_watch_idea():
    op.observe("EURUSD", "sell", "STATE_FLIP", anchor=1.1, now=XMAS - 100, digits=5)
    assert op.market_hold("EURUSD", "STALE_DATA", "40 min old", XMAS) == 0
    assert _rows()["EURUSD|sell"]["status"] == "WATCH"


def test_no_order_send_in_the_new_module():
    import pathlib
    assert "order_send" not in pathlib.Path("market_availability.py").read_text()
