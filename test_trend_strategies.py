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


# ---- CRT (Candle Range Theory) -----------------------------------------------------------------------------------------------------------
def _crt_h4(c2):
    """14 flat H4 bars, candle 1 = 100..110 (range 10), then candle 2 = c2 (o, h, l, c)."""
    base = [bar(i, 105, 106, 104, 105, step=14400) for i in range(14)]
    base.append(bar(14, 102, 110, 100, 105, step=14400))             # candle 1: high 110, low 100
    base.append(bar(15, *c2, step=14400))
    return base


def _crt_m15(h4, rows):
    """20 quiet M15 bars before candle 2 closes, then the given (o, h, l, c) rows starting right after it."""
    t_close = h4[-1]["time"] + dt.timedelta(hours=4)
    pre = [{"time": t_close - dt.timedelta(minutes=15 * (20 - i)), "open": 105, "high": 105.5, "low": 104.5, "close": 105, "volume": 1} for i in range(20)]
    post = [{"time": t_close + dt.timedelta(minutes=15 * i), "open": o, "high": h, "low": l, "close": c, "volume": 1} for i, (o, h, l, c) in enumerate(rows)]
    return pre + post


def test_crt_bearish_sweep_of_the_high_then_m15_confirmation():
    h4 = _crt_h4((107, 112, 106, 108))                               # swept 110 by 2, closed back inside
    m15 = _crt_m15(h4, [(108, 108.4, 107.4, 107.6)])                 # first bearish close below the previous low (104.5) is NOT this: previous bar low
    m15[-2]["low"] = 107.8                                           # make the previous low sit above the confirmation close
    ev = ts.crt(h4, m15)
    assert ev and ev["strategy"] == "CRT" and ev["side"] == "sell"
    assert ev["sl"] > 112 and ev["sl"] > ev["entry"] > ev["tp1"] > ev["tp2"] and ev["tp2"] == 100
    assert abs((ev["entry"] - ev["tp1"]) - (ev["sl"] - ev["entry"])) < 1e-9          # TP1 = 1R


def test_crt_bullish_sweep_of_the_low():
    h4 = _crt_h4((103, 104, 98, 102))
    m15 = _crt_m15(h4, [(102, 102.6, 101.9, 102.5)])
    m15[-2]["high"] = 102.2
    ev = ts.crt(h4, m15)
    assert ev and ev["side"] == "buy" and ev["sl"] < 98 and ev["tp2"] == 110 and ev["sl"] < ev["entry"] < ev["tp1"] < ev["tp2"]


def test_crt_close_beyond_the_range_is_a_breakout_not_crt():
    assert ts.crt(_crt_h4((107, 113, 106, 111)), _crt_m15(_crt_h4((107, 113, 106, 111)), [(111, 111, 110, 110.5)])) is None   # closed above candle 1
    assert ts.crt(_crt_h4((107, 109, 101, 108)), _crt_m15(_crt_h4((107, 109, 101, 108)), [(108, 108, 107, 107.5)])) is None   # no sweep at all


def test_crt_needs_the_confirmation_candle_to_be_the_latest_and_the_first():
    h4 = _crt_h4((107, 112, 106, 108))
    m15 = _crt_m15(h4, [(108, 108.2, 107.9, 108.1)])                 # candle 2 just closed, no bearish confirmation yet
    assert ts.crt(h4, m15) is None
    m15 = _crt_m15(h4, [(108, 108.4, 107.4, 107.6), (107.6, 107.7, 107.0, 107.1)])
    m15[-3]["low"] = 107.8
    assert ts.crt(h4, m15) is None                                   # the first confirmation was the earlier bar: nothing new now


def test_crt_vetoes_chasing_past_the_midpoint_and_low_rr():
    h4 = _crt_h4((107, 112, 106, 108))
    m15 = _crt_m15(h4, [(108, 108.3, 103.0, 104.0)])                 # already dropped under the midpoint (105)
    m15[-2]["low"] = 107.8
    ev = ts.crt(h4, m15)
    assert ev and any("midpoint" in v for v in ev["vetoes"])


def test_crt_tiny_candle_one_or_short_history_gives_no_verdict():
    assert ts.crt(_crt_h4((107, 112, 106, 108))[-5:], _crt_m15(_crt_h4((107, 112, 106, 108)), [(108, 108.4, 107.4, 107.6)])) is None
    h4 = _crt_h4((100.6, 100.9, 100.3, 100.5))
    h4[-2] = bar(14, 100.4, 100.7, 100.2, 100.5, step=14400)         # candle 1 range 0.5 < 0.5 x ATR(H4)
    assert ts.crt(h4, _crt_m15(h4, [(100.5, 100.5, 100.0, 100.1)])) is None


def test_crt_is_part_of_scan_and_the_names():
    assert "CRT" in ts.NAMES and ts.TF_SEC["CRT"] == 900
    h4 = _crt_h4((107, 112, 106, 108))
    m15 = _crt_m15(h4, [(108, 108.4, 107.4, 107.6)])
    m15[-2]["low"] = 107.8
    evs = ts.scan("XAUUSD", {"h4": h4, "m15": m15, "m5": []}, int(m15[-1]["time"].timestamp()) + 900, True)
    assert any(e["strategy"] == "CRT" and e["market"] == "XAUUSD" for e in evs)
    assert "CANDLE RANGE THEORY" in ts.format_analysis([e for e in evs if e["strategy"] == "CRT"][0])


# ---- VP (Volume Profile) -----------------------------------------------------------------------------------------------------------------
def _vp_bars(extra):
    """96 M15 bars oscillating 100..104 with the heaviest volume around 102, then the given (o, h, l, c) rows; 12 earlier flat bars so the history is long enough."""
    rows = []
    for i in range(110 - len(extra)):
        c = 102 + (1 if i % 4 == 1 else -1 if i % 4 == 3 else 0) * 1.0
        rows.append((c, c + 1.0, c - 1.0, c, 500 if 101 <= c <= 103 else 50))
    out = [bar(i, o, h, l, c, v) for i, (o, h, l, c, v) in enumerate(rows)]
    n = len(out)
    out += [bar(n + j, o, h, l, c, 100) for j, (o, h, l, c) in enumerate(extra)]
    return out


def test_volume_profile_poc_and_value_area():
    prof = ts.volume_profile(_vp_bars([(102, 102.5, 101.5, 102)] * 2)[:-2])
    assert prof and 100.5 < prof[0] < 103.5 and prof[2] < prof[0] < prof[1] and prof[1] - prof[2] <= 5
    assert ts.volume_profile(series([100] * 30, vol=0)) is None                       # no volume data: no profile, never a guess
    assert ts.volume_profile([]) is None


def test_vp_sell_after_closing_above_value_area_and_back_inside():
    bars = _vp_bars([(104.5, 105.5, 104.4, 105.2), (105.0, 105.1, 102.2, 102.4)])
    prof = ts.volume_profile(bars[-98:-2])
    assert prof[1] < 105.2 and prof[2] < 102.4 < prof[1] and 102.4 > prof[0] - 3
    ev = ts.volume_profile_reversion(bars)
    assert ev and ev["side"] == "sell" and ev["strategy"] == "VP" and ev["tp2"] == prof[0] and ev["sl"] > ev["entry"] > ev["tp1"]
    assert abs((ev["entry"] - ev["tp1"]) - (ev["sl"] - ev["entry"])) < 1e-9


def test_vp_buy_mirror():
    bars = _vp_bars([(100.5, 100.6, 99.6, 99.8), (100.0, 102.0, 99.9, 101.9)])
    ev = ts.volume_profile_reversion(bars)
    assert ev and ev["side"] == "buy" and ev["sl"] < ev["entry"] < ev["tp1"] and ev["tp2"] > ev["entry"]
    assert any("R:R" in v for v in ev["vetoes"])                                       # the POC is too close for 1:2: shadow-logged but vetoed


def test_vp_needs_both_the_exit_and_the_return_and_volume():
    bars = _vp_bars([(102, 102.5, 101.5, 102)] * 2)
    assert ts.volume_profile_reversion(bars) is None                                  # never left the value area
    assert ts.volume_profile_reversion(bars[:50]) is None                             # short history
    flat = series([100] * 130, vol=0)
    assert ts.volume_profile_reversion(flat) is None                                  # no volume feed


def test_vp_is_part_of_scan_and_the_names():
    assert "VP" in ts.NAMES and ts.TF_SEC["VP"] == 900


# ---- CRT / VP merged into the unified view as information only ---------------------------------------------------------------------------
def _log_idea(strategy, side, bar_time, vetoes=None, market="XAUUSD"):
    import json
    with open(ts.log_file(), "a") as f:
        f.write(json.dumps({"market": market, "strategy": strategy, "side": side, "bar_time": str(bar_time), "vetoes": vetoes or []}) + "\n")


def test_ideas_line_shows_aligned_and_against_and_ignores_old_or_vetoed(tmp_path):
    now = int((T0 + dt.timedelta(hours=10)).timestamp())
    _log_idea("CRT", "sell", T0 + dt.timedelta(hours=9, minutes=30))                   # candle closed 15 min ago
    _log_idea("VP", "buy", T0 + dt.timedelta(hours=9, minutes=15))                     # closed 30 min ago
    _log_idea("VP", "sell", T0 + dt.timedelta(hours=9, minutes=45), vetoes=["R:R"])    # vetoed: never shown
    _log_idea("CRT", "buy", T0 + dt.timedelta(hours=1))                                # far too old
    _log_idea("CRT", "buy", T0 + dt.timedelta(hours=9, minutes=40), market="US30")     # another market
    ideas = ts.latest_ideas("XAUUSD", now)
    assert set(ideas) == {"CRT", "VP"} and ideas["CRT"]["side"] == "sell" and ideas["VP"]["side"] == "buy"
    line = ts.ideas_line("XAUUSD", "SELL", now)
    assert "CRT SELL aligned" in line and "VP BUY AGAINST" in line and "not in the score" in line
    assert "no recent idea" in ts.ideas_line("NAS100", "buy", now)


def test_ideas_line_never_raises_and_the_unified_alert_carries_it(tmp_path):
    import unified_engine as ue
    assert "no recent idea" in ue._ideas_line("XAUUSD", "buy", 0)
    assert "Extra strategies" in ue._ideas_line("XAUUSD", "sell", int(T0.timestamp()))
    import inspect
    assert "_ideas_line(res[\"market\"], side, now_ts)" in inspect.getsource(ue.format_alert)


def test_agreement_counter_is_information_only(monkeypatch):
    import trend_strategies as ts_
    monkeypatch.setattr(ts_, "latest_ideas", lambda m, n: {"CRT": {"side": "buy", "age": 60, "age_min": 1}, "VP": {"side": "sell", "age": 60, "age_min": 1}})
    a, total, txt = ts_.agreement("XAUUSD", "buy", {"smc": {"side": "buy"}, "scalper": {"side": "sell"}}, 0)
    assert a == 2 and total == 2 + len(ts_.NAMES) and "CRT" in txt and "smc" in txt and "against: VP, scalper" in txt and "not in the score" in txt
    monkeypatch.setattr(ts_, "latest_ideas", lambda m, n: {})
    assert ts_.agreement("XAUUSD", "sell", {}, 0)[0] == 0
