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


# ---- promotion: analysis alerts, outcome tracking, concept line ---------------------------------------------------------------------------
def _ev(**kw):
    e = {"market": "XAUUSD", "strategy": "SMART_TREND", "side": "buy", "entry": 100.0, "sl": 99.0, "tp1": 101.0, "tp2": 102.0, "rr": 2.0,
         "reason": "why", "bar_time": T0 + dt.timedelta(minutes=15), "vetoes": []}
    e.update(kw)
    return e


def test_analysis_text_is_not_an_entry_instruction():
    t = ts.format_analysis(_ev())
    assert "not an entry signal" in t and "Do not place an order" in t and "TP1" in t and "no measured results" in t
    assert "SMART TREND CONTINUATION" in t


def test_log_new_returns_only_new_events(tmp_path):
    e = _ev()
    assert ts.log_new([e]) == [e] and ts.log_new([e]) == []


def _m5(start_min, rows):
    return [{"time": T0 + dt.timedelta(minutes=start_min + 5 * i), "open": o, "high": h, "low": l, "close": c, "volume": 1}
            for i, (o, h, l, c) in enumerate(rows)]


def test_outcome_tracking_tp1_stop_same_candle_and_expiry():
    ts.log_new([_ev()])                                              # signal candle 00:15, closes 00:30
    # a candle BEFORE the signal candle closed (touching the stop) must be ignored, then TP1 is touched first
    cs = _m5(15, [(100, 100.2, 98.0, 98.5)]) + _m5(30, [(100, 100.5, 99.8, 100.4), (100.4, 101.2, 100.3, 101.0)])
    out = ts.track("XAUUSD", cs, int(T0.timestamp()) + 3600)
    assert out and out[0]["result"] == "tp1" and out[0]["r"] == 1.0
    assert ts.track("XAUUSD", cs, int(T0.timestamp()) + 3600) == []   # resolved once


def test_stop_first_and_same_candle_counts_as_stop():
    ts.log_new([_ev(bar_time=T0 + dt.timedelta(minutes=15))])
    cs = _m5(30, [(100, 101.5, 98.5, 100.5)])                          # touches both TP1 and the stop in one candle
    out = ts.track("XAUUSD", cs, int(T0.timestamp()) + 3600)
    assert out[0]["result"] == "stop" and out[0]["r"] == -1.0


def test_vetoed_setups_are_not_tracked_and_old_unresolved_expire():
    ts.log_new([_ev(vetoes=["R:R"]), _ev(strategy="VWAP_REVERSION", bar_time=T0 + dt.timedelta(minutes=5))])
    flat = _m5(10, [(100, 100.2, 99.8, 100.0)])
    out = ts.track("XAUUSD", flat, int(T0.timestamp()) + 50 * 3600)
    assert [o["strategy"] for o in out] == ["VWAP_REVERSION"] and out[0]["result"] == "expired" and out[0]["r"] == 0.0


def test_summary_text_warns_about_small_samples():
    ts.log_new([_ev()])
    ts.track("XAUUSD", _m5(30, [(100, 101.5, 99.9, 101.0)]), int(T0.timestamp()) + 3600)
    txt = ts.summary_text()
    assert "SMART_TREND: 1 setups" in txt and "TP1 before stop 100% of 1 resolved" in txt and "too few to judge" in txt


def test_concept_line_and_latest(tmp_path, monkeypatch):
    import concept_features as cf
    snap = {"market": "XAUUSD", "ts": 1000, "bar_time": "x", "daily_bias": {"bias": "bull", "reason": ""},
            "zones": [{"kind": "FVG", "score": 80, "weak": False}, {"kind": "OB", "score": 40, "weak": True}], "sweeps": [{"score": 70}]}
    assert "daily bias bull (agrees)" in cf.line(snap, "buy") and "AGAINST this trade" in cf.line(snap, "sell")
    assert "FVG quality 80/100" in cf.line(snap) and "sweep quality 70/100" in cf.line(snap)
    assert cf.line(None) == "Concepts: no fresh snapshot"
    cf.log(dict(snap, bar_time="b1"))
    assert cf.latest("XAUUSD", 1500)["bar_time"] == "b1" and cf.latest("XAUUSD", 9999) is None
