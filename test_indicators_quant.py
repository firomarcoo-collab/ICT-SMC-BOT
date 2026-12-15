"""Tests for the standalone indicators_quant.py (pure Python, no market feed needed)."""
from datetime import datetime, timedelta, timezone

import indicators_quant as q

T0 = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)


def mk(closes, step=15, vol=100.0, spread=1.0):
    bars, prev = [], closes[0]
    for i, c in enumerate(closes):
        o = prev
        bars.append({"time": T0 + timedelta(minutes=step * i), "open": o, "high": max(o, c) + spread / 2, "low": min(o, c) - spread / 2, "close": c, "volume": vol})
        prev = c
    return bars


def test_atr_and_stop():
    bars = mk([100 + (i % 2) for i in range(30)])
    a = q.atr14(bars)
    assert a and a > 0
    assert q.atr14(bars[:10]) is None
    assert q.dynamic_stop("buy", 100.0, 2.0) == 99.5
    assert q.dynamic_stop("sell", 100.0, 2.0) == 100.5
    assert q.dynamic_stop("buy", 100.0, None) is None


def test_displacement():
    assert q.is_displacement({"open": 100, "close": 103}, 2.0) is True
    assert q.is_displacement({"open": 100, "close": 102}, 2.0) is False
    assert q.is_displacement({"open": 100, "close": 102}, None) is None


def test_session_start_is_not_in_future_and_recent():
    now = datetime(2026, 12, 15, 14, 0, tzinfo=timezone.utc).timestamp()
    s = q.session_start(now)
    assert s <= now and now - s <= 86400
    assert q.session_start(now, "BTCUSD") == int(now // 86400 * 86400)


def test_vwap_gate():
    assert q.vwap_gate("buy", None)[0] is True
    assert q.vwap_gate("buy", {"z": 2.3, "zone": "extreme_up"})[0] is False
    assert q.vwap_gate("sell", {"z": -2.3, "zone": "extreme_down"})[0] is False
    assert q.vwap_gate("sell", {"z": 2.3, "zone": "extreme_up"})[0] is True
    assert q.vwap_gate("buy", {"z": -1.0, "zone": "discount"})[0] is True


def test_session_vwap_runs():
    bars = mk([100 + i * 0.1 for i in range(120)])
    now = (bars[-1]["time"] + timedelta(minutes=15)).timestamp()
    vb = q.session_vwap(bars, now)
    assert vb is None or vb["zone"] in ("premium", "discount", "extreme_up", "extreme_down")


def test_regime():
    assert q.regime(mk([100] * 5)) is None
    trend = q.regime(mk([100 + i * 1.5 for i in range(80)]))
    assert trend and trend["regime"] == "trend" and trend["allow_breakout"]
    import random
    rnd = random.Random(7)
    rng = q.regime(mk([100 + rnd.uniform(-0.5, 0.5) for _ in range(120)], spread=1.0))
    assert rng and rng["regime"] == "range" and rng["reversal_only"] and not rng["allow_breakout"]


def test_rvol_same_hour():
    bars = mk([100] * 12 * 96, vol=100.0)          # 12 days of M15
    assert abs(q.rvol_same_hour(bars) - 1.0) < 1e-9
    bars[-1]["volume"] = 180.0
    assert abs(q.rvol_same_hour(bars) - 1.8) < 1e-9
    assert q.rvol_ok(1.8) is True and q.rvol_ok(1.2) is False and q.rvol_ok(None) is None
    assert q.rvol_same_hour(mk([100] * 50, vol=0)) is None      # no volume: never guessed
    assert q.rvol_same_hour(mk([100] * 96 * 2)) is None         # fewer than 3 earlier days


def test_rsi_and_divergence():
    r = q.rsi([100 + i for i in range(40)])
    assert r[:14] == [None] * 14 and r[-1] == 100.0
    c = [100 + i * 1.0 for i in range(21)] + [120 - i * 1.0 for i in range(1, 9)] + [112 + i * 0.4 for i in range(1, 24)] + [121.2 - i * 0.8 for i in range(1, 8)]
    d = q.rsi_divergence(mk(c), k=3)
    assert d and d["type"] == "bearish" and d["rsi"][1] < d["rsi"][0] and d["price"][1] > d["price"][0]
    d2 = q.rsi_divergence(mk([300 - x for x in c]), k=3)
    assert d2 and d2["type"] == "bullish"
    assert q.rsi_divergence(mk(c), k=3, zone=(50, 60)) is None                 # not at the zone: ignored
    assert q.rsi_divergence(mk(c), k=3, zone=(120, 122))["at_zone"] is True
    assert q.rsi_divergence(mk([100] * 10)) is None


def test_ttm_squeeze():
    calm = mk([100 + (0.05 if i % 2 else -0.05) for i in range(60)], spread=1.5)
    s = q.ttm_squeeze(calm)
    assert s and s["on"] is True and s["bars_on"] >= 1
    assert q.ttm_squeeze(mk([100] * 5)) is None
    wild = mk([100 + i * 1.0 for i in range(60)], spread=0.2)
    assert q.ttm_squeeze(wild)["on"] is False


def test_snapshot_and_summary_never_raise():
    bars = mk([100 + (i % 5) * 0.3 for i in range(300)])
    now = (bars[-1]["time"] + timedelta(minutes=15)).timestamp()
    s = q.snapshot(bars, now, "buy", "XAUUSD")
    assert set(s) >= {"atr", "vwap", "regime", "rvol", "squeeze", "divergence"}
    line = q.summary_line(s)
    assert "RVOL" in line and "ADX" in line and "VWAP" in line
    empty = q.snapshot([], 0, "buy")
    assert "n/a" in q.summary_line(empty)
