"""Weekend gate for new CONFIRMED entries, market_state in the snapshot, time-frame aware card merging. Signals only."""
import json

import pytest

import markets
import opportunities as op
import unified_engine as ue
from test_unified_engine import NOW, SETUP, vote_all, main




@pytest.fixture(autouse=True)
def snap(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "snap.json"))


def _day(wd, hour):
    """A timestamp on the given weekday (Monday=0) and UTC hour."""
    import calendar
    base = calendar.timegm((2026, 12, 14, hour, 0, 0))   # 14 Dec 2026 is a Monday
    return base + wd * 86400


def test_weekend_window_and_crypto_exception():
    assert markets.weekend_closed(_day(5, 12)) and markets.weekend_closed(_day(4, 23)) and markets.weekend_closed(_day(6, 10))
    assert not markets.weekend_closed(_day(6, 23)) and not markets.weekend_closed(_day(4, 12)) and not markets.weekend_closed(_day(2, 3))
    sat = _day(5, 12)
    assert markets.market_open("BTCUSD", sat) and markets.market_open("BTCUSDT", sat)
    assert not markets.market_open("XAUUSD", sat) and not markets.market_open("USDJPY.m", sat) and not markets.market_open("US100", sat)


def test_no_new_confirmed_on_a_closed_market_but_crypto_is_fine(monkeypatch):
    monkeypatch.setenv("MARKET_HOURS_GATE", "1")
    monkeypatch.setattr(markets, "weekend_closed", lambda ts: True)
    vote_all(h1="up")
    main(setup=dict(SETUP, trends={"h4": "up", "h1": "up", "m15": "up", "fib_leg": "up"}))
    assert ue.decide("XAUUSD", NOW)["decision"] == "CONFIRMED BUY"
    assert ue.run_market("XAUUSD", NOW) is None
    assert "market closed (weekend)" in ue._load()["decision"]["XAUUSD"]["reasons"][0]
    monkeypatch.setenv("MARKET_HOURS_GATE", "0")
    assert ue.run_market("XAUUSD", NOW) is not None                    # the gate can be switched off


def test_snapshot_market_state(monkeypatch):
    import app_snapshot
    monkeypatch.setattr(markets, "weekend_closed", lambda ts: True)
    st = app_snapshot.market_state({"decision": {"XAUUSD": {}}}, NOW)
    assert st["weekend"] is True and "BTCUSD" in st["open"] and "XAUUSD" in st["closed"] and st["scan_ts"] == NOW


def test_cards_split_by_time_frame_and_merge_inside_one(tmp_path):
    T = 1_800_000_000
    a = op.observe("EURUSD", "buy", "STATE_FLIP", 1.1000, None, T, tf="M15")
    b = op.observe("EURUSD", "buy", "RETEST", 1.1002, None, T + 60, tf="M15")      # same pair, side, frame, anchor within 0.4%: one card
    c = op.observe("EURUSD", "buy", "RETEST", 1.1002, None, T + 90, tf="M5")       # another frame: its own card
    assert a == b and c != a
    rows = json.load(open(tmp_path / "snap.json"))["opps_rows"]
    assert len(rows) == 2


def test_forex_jpy_gold_use_relative_tolerance(tmp_path):
    T = 1_800_000_000
    assert op.observe("USDJPY", "sell", "STATE_FLIP", 150.00, None, T) == op.observe("USDJPY", "sell", "RETEST", 150.30, None, T + 5)   # 0.2%
    assert op.observe("USDJPY", "sell", "RETEST", 152.00, None, T + 9) != op.observe("USDJPY", "sell", "STATE_FLIP", 150.00, None, T + 10)
    assert op.observe("XAUUSD", "buy", "STATE_FLIP", 2000.0, None, T) == op.observe("XAUUSD", "buy", "RETEST", 2006.0, None, T + 5)       # 0.3%
