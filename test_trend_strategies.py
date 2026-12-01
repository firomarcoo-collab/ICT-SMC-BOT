import datetime as dt
import math

import trend_strategies as ts

T0 = dt.datetime(2026, 12, 1, 0, 0, tzinfo=dt.timezone.utc)
NOW = int((T0 + dt.timedelta(hours=20)).timestamp())


def bar(i, o, h, l, c, v=100, step=900):
    return {"time": T0 + dt.timedelta(seconds=step * i), "open": o, "high": h, "low": l, "close": c, "volume": v}


def series(closes, vol=100, rng=0.3, step=900):
    out, p = [], closes[0]
    for i, c in enumerate(closes):
        out.append(bar(i, p, max(p, c) + rng, min(p, c) - rng, c, vol, step))
        p = c
    return out


def h4_up():
    return series([100 + 0.5 * i + math.sin(i) * 0.3 for i in range(260)], rng=0.4, step=14400)


def h4_down():
    return series([300 - 0.5 * i + math.sin(i) * 0.3 for i in range(260)], rng=0.4, step=14400)


def m15_pullback(up=True):
    cl = [100 + 0.05 * i for i in range(60)]
    for _ in range(14):
        cl.append(cl[-1] - 0.4)
    for _ in range(3):
        cl.append(cl[-1] + 0.5)
    if not up:
        cl = [200 - x for x in cl]
    m = series(cl)
    for b in m[-3:]:
        b["volume"] = 300
    return m[:-2]


def test_supertrend_directions():
    assert ts.supertrend(h4_up())[-1] == 1 and ts.supertrend(h4_down())[-1] == -1
    assert ts.supertrend(h4_up()[:5])[-1] is None


def test_smart_trend_long_with_atr_stop_and_two_r():
    ev = ts.smart_trend(h4_up(), m15_pullback())
    assert ev and ev["side"] == "buy" and ev["strategy"] == "SMART_TREND" and not ev["vetoes"]
    assert ev["sl"] < ev["entry"] < ev["tp1"] < ev["tp2"] and ev["rr"] >= 2.0
    assert abs((ev["tp1"] - ev["entry"]) - (ev["entry"] - ev["sl"])) < 1e-9          # TP1 = 1R


def test_smart_trend_short_needs_the_down_trend():
    ev = ts.smart_trend(h4_down(), m15_pullback(up=False))
    assert ev and ev["side"] == "sell" and ev["sl"] > ev["entry"] > ev["tp1"] > ev["tp2"]
    assert ts.smart_trend(h4_down(), m15_pullback()) is None                          # an oversold bounce against a 4H down-trend: nothing


def test_smart_trend_refuses_without_enough_h4_or_volume():
    assert ts.smart_trend(h4_up()[:100], m15_pullback()) is None                      # no EMA200 possible: no guess
    flat = m15_pullback()
    for b in flat:
        b["volume"] = 0
    assert ts.smart_trend(h4_up(), flat) is None                                      # no volume data: no volume strategy


def squeeze_bars(breakout=True, vol=300):
    cl = [100 + (1.0 if i % 2 else -1.0) * 1.5 for i in range(110)] + [100.0 + (0.03 if i % 2 else -0.03) for i in range(24)]
    m = series(cl, rng=0.05)
    last = 101.5 if breakout else 100.0
    m.append(bar(len(m), 100.0, last + 0.1, 99.95, last, vol))
    return m


def test_volume_breakout_needs_double_volume():
    ev = ts.volume_breakout(squeeze_bars())
    assert ev and ev["side"] == "buy" and "squeeze" in ev["reason"]
    assert ts.volume_breakout(squeeze_bars(vol=150)) is None                          # only 1.5x: no institutional liquidity
    assert ts.volume_breakout(squeeze_bars(breakout=False)) is None                   # no close outside the band


def test_volume_breakout_without_a_squeeze_is_ignored():
    cl = [100 + (1.0 if i % 2 else -1.0) * 1.5 for i in range(134)]
    m = series(cl, rng=0.05)
    m.append(bar(len(m), 100, 108.1, 99.9, 108, 300))
    assert ts.volume_breakout(m) is None


def vwap_day(side="buy"):
    cl = [100 + (0.3 if i % 2 else -0.3) for i in range(30)]
    m = series(cl, rng=0.1, step=300)
    if side == "buy":
        m.append(bar(30, 99.7, 99.8, 98.0, 98.2, 100, 300))                           # stretched far below VWAP
        m.append(bar(31, 98.3, 99.9, 98.2, 99.8, 100, 300))                           # reversal candle back inside
    else:
        m.append(bar(30, 100.3, 102.0, 100.2, 101.8, 100, 300))
        m.append(bar(31, 101.7, 101.8, 100.1, 100.2, 100, 300))
    return m


def test_vwap_reversion_both_sides_and_target_is_vwap():
    b = ts.vwap_reversion(vwap_day("buy"))
    assert b and b["side"] == "buy" and abs(b["tp2"] - 100.0) < 0.5 and b["sl"] < 98.0
    s = ts.vwap_reversion(vwap_day("sell"))
    assert s and s["side"] == "sell" and s["sl"] > 102.0


def test_low_reward_to_vwap_is_vetoed():
    ev = ts.vwap_reversion(vwap_day("buy"))
    assert (ev["rr"] < 2) == any("R:R" in v for v in ev["vetoes"])


def test_vwap_without_a_stretch_or_too_few_bars():
    assert ts.vwap_reversion(vwap_day("buy")[:8]) is None
    calm = series([100 + (0.3 if i % 2 else -0.3) for i in range(34)], rng=0.1, step=300)
    assert ts.vwap_reversion(calm) is None


def test_scan_marks_the_session_veto_and_log_dedupes(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATEGY_SHADOW_FILE", str(tmp_path / "s.jsonl"))
    data = {"m5": vwap_day("buy"), "m15": [], "h4": []}
    evs = ts.scan("XAUUSD", data, int(T0.timestamp()) + 3600 * 3, session_ok=False)
    assert evs and any("liquid session" in v for v in evs[0]["vetoes"])
    assert ts.log(evs) == len(evs) and ts.log(evs) == 0                               # once per bar


def test_rel_volume_and_vwap_bands():
    m = series([100] * 25)
    assert ts.rel_volume(m) == 1.0
    assert ts.rel_volume(series([100] * 25, vol=0)) is None
    assert ts.vwap_bands(m[:5]) is None
