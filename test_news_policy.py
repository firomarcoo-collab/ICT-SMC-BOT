"""Phase A: news protection per market + DST-aware Investing clock. No network, no runtime files."""
from datetime import datetime, timezone
import extras
import news_policy as np_
import unified_engine

MISSING = extras.news_status(None, "boom", 1_000_000, True)
STALE = extras.news_status(1_000_000, None, 1_000_000 + 7 * 3600, True)
OK = extras.news_status(1_000_000, None, 1_000_100, True)
OFF = extras.news_status(None, None, 1_000_000, False)


def test_strict_markets_block_when_calendar_missing_or_stale(monkeypatch):
    monkeypatch.delenv("NEWS_STRICT", raising=False)
    for m in ("EURUSD", "GBPJPY", "XAUUSD", "NAS100", "US100", "US30", "DAX40"):
        for st in (MISSING, STALE):
            a = np_.assess(m, st)
            assert a["policy"] == "strict" and a["block"] and a["code"] == "NEWS_DATA_UNRELIABLE", (m, st)


def test_btc_is_independent_of_the_forex_calendar(monkeypatch):
    monkeypatch.delenv("NEWS_STRICT", raising=False)
    monkeypatch.delenv("NEWS_POLICY_BTCUSD", raising=False)
    for st in (MISSING, STALE):
        a = np_.assess("BTCUSD", st)
        assert a["policy"] == "warn" and not a["block"] and a["warn"] and not a["reliable"]
    monkeypatch.setenv("NEWS_POLICY_BTCUSD", "strict")
    assert np_.assess("BTCUSD", MISSING)["block"]
    monkeypatch.setenv("NEWS_POLICY_BTCUSD", "off")
    assert not np_.assess("BTCUSD", MISSING)["block"]


def test_reliable_or_disabled_calendar_never_blocks(monkeypatch):
    monkeypatch.delenv("NEWS_STRICT", raising=False)
    for m in ("EURUSD", "XAUUSD", "BTCUSD"):
        assert not np_.assess(m, OK)["block"] and np_.assess(m, OK)["reliable"]
        assert not np_.assess(m, OFF)["block"]          # the user switched the news filter off: not a failure
        assert not np_.assess(m, None)["block"]


def test_legacy_switches(monkeypatch):
    monkeypatch.setenv("NEWS_STRICT", "1")              # legacy: strict for every market, BTC included
    assert np_.assess("BTCUSD", MISSING)["block"]
    monkeypatch.setenv("NEWS_STRICT", "0")              # never block on calendar reliability
    assert not np_.assess("EURUSD", MISSING)["block"]


def test_bridge_sets_and_clears_the_unified_flag(monkeypatch):
    monkeypatch.delenv("NEWS_STRICT", raising=False)
    np_.UNRELIABLE.clear()
    assert np_.set_for("NAS100", "US100", MISSING)
    assert np_.UNRELIABLE.get("NAS100")
    assert np_.set_for("NAS100", "US100", OK) is None and not np_.UNRELIABLE
    np_.set_for("BTCUSD", "BTCUSD", MISSING)
    assert "BTCUSD" not in np_.UNRELIABLE


def test_final_gate_blocks_confirmed_with_unreliable_calendar():
    np_.UNRELIABLE.clear()
    res = {"main": {"entry": 100, "sl": 99, "tp2": 103}, "side": "buy", "score": 90}
    np_.UNRELIABLE["EURUSD"] = "NEWS DATA MISSING"
    got = unified_engine._final_gate(res, "EURUSD", 1_000_000, True)
    assert got and got[0] == "NEWS_DATA_UNRELIABLE"
    np_.UNRELIABLE.clear()
    got = unified_engine._final_gate(res, "EURUSD", 1_000_000, True)
    assert not got or got[0] != "NEWS_DATA_UNRELIABLE"


def test_empty_but_successful_calendar_is_not_unreliable():
    assert extras.news_status(1_000_000, None, 1_000_050, True)[0] == "ok"       # a loaded calendar with zero events is a valid answer


_ROW = ('<tr class="js-event-item" data-event-datetime="{d}"><td class="flagCur">USD</td><td class="sentiment" data-img_key="bull3"></td>'
        '<td class="event"><a>CPI</a></td></tr>')


def _ts(utc_str):
    return int(datetime.strptime(utc_str, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp())


def test_investing_ny_clock_follows_dst():
    summer = extras.parse_investing(_ROW.format(d="2026/07/15 08:30:00"), 0.0, "NY")[0]["ts"]
    winter = extras.parse_investing(_ROW.format(d="2026/12/15 08:30:00"), 0.0, "NY")[0]["ts"]
    assert summer == _ts("2026-07-15 12:30")            # EDT = UTC-4
    assert winter == _ts("2026-12-15 13:30")            # EST = UTC-5
    # a fixed offset cannot be right in both seasons
    fixed = [extras.parse_investing(_ROW.format(d=d), -5.0)[0]["ts"] for d in ("2026/07/15 08:30:00",)]
    assert fixed[0] != summer


def test_investing_berlin_and_utc_and_legacy(monkeypatch):
    assert extras.parse_investing(_ROW.format(d="2026/07/15 10:00:00"), 0.0, "BERLIN")[0]["ts"] == _ts("2026-07-15 08:00")
    assert extras.parse_investing(_ROW.format(d="2026/12/15 10:00:00"), 0.0, "BERLIN")[0]["ts"] == _ts("2026-12-15 09:00")
    assert extras.parse_investing(_ROW.format(d="2026/12/15 10:00:00"), 0.0, "UTC")[0]["ts"] == _ts("2026-12-15 10:00")
    assert extras.parse_investing(_ROW.format(d="2026/12/15 10:00:00"), 3.0)[0]["ts"] == _ts("2026-12-15 07:00")   # legacy offset unchanged
    monkeypatch.delenv("INVESTING_TZ_ZONE", raising=False)
    assert extras.investing_zone() is None
    monkeypatch.setenv("INVESTING_TZ_ZONE", "ny")
    assert extras.investing_zone() == "NY"
    monkeypatch.setenv("INVESTING_TZ_ZONE", "mars")
    assert extras.investing_zone() is None
