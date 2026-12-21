"""Price sanity and the live / cache / stale stamp. Synthetic candles; nothing here says anything about real feeds."""
import datetime as dt
import json

import pytest

import data_integrity as di
from test_unified_engine import NOW

T0 = NOW - NOW % 300


def candles(last_open, n=5, price=2000.0):
    return [{"time": dt.datetime.fromtimestamp(last_open - 300 * (n - 1 - i), tz=dt.timezone.utc), "open": price, "high": price + 1, "low": price - 1, "close": price} for i in range(n)]


def test_live_cache_and_stale_stamps():
    live = di.assess("XAUUSD", candles(T0), T0 + 30, "binance:PAXGUSDT", T0 + 28, False)
    assert (live["status"], live["ok"], live["problems"]) == ("live", True, []) and live["price"] == 2000.0 and live["age_s"] == 0
    cached = di.assess("XAUUSD", candles(T0), T0 + 40, "binance:PAXGUSDT", T0 + 5, True)
    assert cached["status"] == "cache" and cached["ok"]
    old = di.assess("XAUUSD", candles(T0 - 3600), T0 + 30, "yahoo:GC=F", T0, False)
    assert old["status"] == "stale" and not old["ok"] and old["problems"][0].startswith("STALE_DATA")
    assert di.assess("US100", candles(T0 - 3600), T0 + 30, "yahoo:NQ=F", T0, False, lag_s=3600 + 600)["ok"]      # a known provider delay is allowed
    assert di.assess("XAUUSD", [], T0, "x")["status"] == "missing"


def test_implausible_prices_are_marked_like_stale_data():
    jump = di.assess("BTCUSD", candles(T0, price=63000.0), T0 + 30, "binance:BTCUSDT", T0, False, prev={"price": 60000.0, "ts": T0 - 300})
    assert not jump["ok"] and jump["status"] == "stale" and jump["problems"][0].startswith("PRICE_JUMP")
    assert di.assess("BTCUSD", candles(T0, price=60500.0), T0 + 30, "b", T0, False, prev={"price": 60000.0, "ts": T0 - 300})["ok"]               # 0.8%: normal
    assert di.assess("BTCUSD", candles(T0, price=63000.0), T0 + 30, "b", T0, False, prev={"price": 60000.0, "ts": T0 - 7200})["ok"]               # old reference: no jump test
    bad = di.assess("XAUUSD", candles(T0, price=20.0), T0 + 30, "b", T0, False)
    assert not bad["ok"] and bad["problems"][0].startswith("PRICE_OUT_OF_RANGE")


def test_closed_market_is_not_called_stale_and_fallback_is_a_warning():
    closed = di.assess("XAUUSD", candles(T0 - 86400), T0, "yahoo:GC=F", T0, False, open_now=False)
    assert closed["status"] == "closed" and closed["ok"]
    fb = di.assess("XAUUSD", candles(T0), T0 + 30, "binance:PAXGUSDT", T0, False, fallback=True)
    assert fb["ok"] and "stand-in" in fb["warnings"][0]


def test_label_text():
    ok = di.label(di.assess("BTCUSD", candles(T0, price=60000.0), T0 + 30, "binance:BTCUSDT", T0, False))
    assert ok.startswith("Data: LIVE | binance:BTCUSDT | candle ") and "WARNING" not in ok
    bad = di.label(di.assess("BTCUSD", candles(T0 - 3600, price=60000.0), T0 + 30, "binance:BTCUSDT", T0, False))
    assert "DATA WARNING" in bad and "بيانات قديمة" in bad and "NOT a valid signal" in bad


def test_stale_feed_keeps_a_confirmed_out_of_open_and_notify_downgrades_it(monkeypatch, tmp_path):
    import alert_backend
    import ict_alerts
    import unified_engine as ue
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "s.json"))
    monkeypatch.setenv("OPP_AUDIT_FILE", str(tmp_path / "a.jsonl"))
    res = {"main": {"entry": 2000.0, "sl": 1990.0, "tp2": 2020.0, "early_exit": 1995.0, "trends": {"h4": "up"}}, "side": "buy", "score": 80, "counter_trend": False}
    ue.FEED_BAD["XAUUSD"] = "STALE_DATA: 60 min old"
    try:
        g = ue._final_gate(res, "XAUUSD", NOW, True)
        assert g[0] == "FEED_LATE" and "stale" in g[1]
    finally:
        ue.FEED_BAD.clear()
    ict_alerts.DATA_HEALTH["XAUUSD"] = di.assess("XAUUSD", candles(T0 - 3600), T0 + 30, "yahoo:GC=F", T0, False)
    monkeypatch.setenv("INFO_NOTIFY", "1")                                                    # so the downgraded message is still delivered, as information
    got = []
    alert_backend.register(got.append)
    try:
        ict_alerts.notify("[UNIFIED CONFIRMED BUY] XAUUSD entry", entry=True, side="buy", decision_id="d9", target_id="XAUUSD-UNI-1")
    finally:
        alert_backend.register(None)
        ict_alerts.DATA_HEALTH.clear()
    assert len(got) == 1 and "DATA WARNING" in json.dumps(got[0], ensure_ascii=False)
    assert not any(g_.get("kind") == "CONFIRMED" for g_ in got)                               # a stale-data alert is never an entry
    assert not any(b for g_ in got for b in (g_.get("buttons") or []))                         # and carries no ENTER button


def test_snapshot_keeps_the_newest_price_with_its_stamp(monkeypatch, tmp_path):
    import app_snapshot
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "s.json"))
    st = di.assess("BTCUSD", candles(T0, price=61000.0), T0 + 30, "binance:BTCUSDT", T0, False)
    app_snapshot.record_feed("BTCUSD", st)
    m15 = [{"time": dt.datetime.fromtimestamp(T0 - 900 * (50 - i), tz=dt.timezone.utc), "open": 60000.0, "high": 60100.0, "low": 59900.0, "close": 60000.0} for i in range(50)]
    app_snapshot.record_price("BTCUSD", m15, T0 + 30, st)
    p = json.load(open(tmp_path / "s.json"))["prices"]["BTCUSD"]
    assert p["price"] == 61000.0 and p["feed"]["status"] == "live" and p["feed"]["source"] == "binance:BTCUSDT" and p["price_ts"] == T0       # not the M15 close
    app_snapshot.record_price("BTCUSD", m15, T0 + 30)                                          # without a stamp: the old behaviour
    assert json.load(open(tmp_path / "s.json"))["prices"]["BTCUSD"]["price"] == 60000.0
