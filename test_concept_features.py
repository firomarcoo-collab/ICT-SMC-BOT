import datetime as dt

import concept_features as cf
import structure as st

T0 = dt.datetime(2026, 11, 2, 0, 0, tzinfo=dt.timezone.utc)


def b(i, o, h, l, c, step=900):
    return {"time": T0 + dt.timedelta(seconds=step * i), "open": o, "high": h, "low": l, "close": c, "volume": 100}


def day(i, o, h, l, c):
    return b(i, o, h, l, c, 86400)


# ---- daily bias ----------------------------------------------------------------------------------------------------------------------------
def test_daily_bias_rules():
    assert cf.daily_bias([day(0, 100, 105, 98, 103), day(1, 103, 109, 102, 108)])["bias"] == "bull"      # close above previous high
    assert cf.daily_bias([day(0, 100, 105, 98, 103), day(1, 103, 104, 95, 96)])["bias"] == "bear"        # close below previous low
    assert cf.daily_bias([day(0, 100, 110, 90, 100), day(1, 100, 108, 96, 107)])["bias"] == "bull"       # top-third bullish body, above prev close
    assert cf.daily_bias([day(0, 100, 110, 90, 100), day(1, 100, 104, 96, 100.5)])["bias"] == "neutral"
    assert cf.daily_bias([day(0, 100, 105, 98, 103)]) is None


def test_daily_bias_uses_only_the_candles_it_is_given():
    d = [day(0, 100, 105, 98, 103), day(1, 103, 109, 102, 108)]
    assert cf.daily_bias(d)["bias"] == cf.daily_bias(d + [])["bias"]                                      # no hidden extra data


# ---- FVG -----------------------------------------------------------------------------------------------------------------------------------
def gap_bars():
    pre = [b(i, 100, 100.5, 99.5, 100) for i in range(20)]
    a = b(20, 100, 100.6, 99.8, 100.4)
    big = b(21, 100.4, 103.0, 100.3, 102.9)
    c = b(22, 102.9, 104.0, 102.4, 103.8)               # gap 100.6 -> 102.4
    return pre + [a, big, c]


def test_fvg_fill_pct_ce_and_strength():
    bars = gap_bars()
    f = [x for x in st.fvgs(bars) if x["side"] == "bull"][-1]
    ft = cf.fvg_features(f, bars)
    assert ft["state"] == "fresh" and ft["fill_pct"] == 0 and ft["strength"] == "strong"
    assert abs(ft["ce"] - (f["low"] + f["high"]) / 2) < 1e-9
    bars += [b(23, 103.8, 103.9, 101.5, 101.8)]          # dips halfway into the gap
    f = [x for x in st.fvgs(bars) if x["side"] == "bull"][-1]
    ft = cf.fvg_features(f, bars)
    assert 40 < ft["fill_pct"] < 60 and ft["state"] == "partially filled"


def test_fvg_zone_quality_prefers_fresh_strong_zones():
    bars = gap_bars()
    f = dict([x for x in st.fvgs(bars) if x["side"] == "bull"][-1], kind="FVG")
    fresh, parts = cf.zone_quality(f, [f], [], bars)
    assert fresh >= 65 and parts["freshness"] == 35
    bars2 = bars + [b(23, 103.8, 103.9, 101.5, 101.8)]
    f2 = dict([x for x in st.fvgs(bars2) if x["side"] == "bull"][-1], kind="FVG")
    used, _ = cf.zone_quality(f2, [f2], [], bars2)
    assert used < fresh


def test_overlap():
    assert cf.overlap({"low": 1, "high": 3}, {"low": 2, "high": 4}) and not cf.overlap({"low": 1, "high": 2}, {"low": 2, "high": 3})


# ---- order block / breaker -----------------------------------------------------------------------------------------------------------------
def ob_scenario():
    """Lower highs / lower lows with a displacement break down (a bearish OB), then a strong push up that closes back through it: the OB fails and becomes a BREAKER."""
    pts = [100, 96, 101, 95, 100, 94, 99, 93, 98, 92, 97, 91, 96, 102, 108, 114]
    out, prev = [], pts[0]
    for tgt in pts[1:]:
        for k in range(1, 5):
            c = prev + (tgt - prev) * k / 4
            o = out[-1]["close"] if out else prev
            out.append(b(len(out), o, max(o, c) + 0.3, min(o, c) - 0.3, c))
        prev = tgt
    return out


def test_failed_ob_becomes_a_valid_breaker_and_features_are_consistent():
    bars = ob_scenario()
    obs = st.order_blocks(bars, st.structure_events(bars))
    ob = [o for o in obs if o["kind"] == "OB"][0]
    br = [o for o in obs if o["kind"] == "BREAKER"][0]
    assert ob["status"] == "broken" and br["status"] == "valid" and br["side"] == "bull"     # polarity flipped: old resistance, now support
    f = cf.ob_features(ob, bars)
    assert f["state"] == "broken" and f["strength"] in ("strong", "normal", "weak") and f["push_atr"] > 0
    score, parts = cf.zone_quality(br, [], obs, bars)
    assert 0 <= score <= 100 and set(parts) == {"freshness", "strength", "fvg_ob_overlap", "ce_untouched"} and parts["freshness"] == 35
    assert cf.zone_quality(ob, [], obs, bars)[1]["freshness"] == 0                            # a broken OB earns no freshness


# ---- sweep quality -------------------------------------------------------------------------------------------------------------------------
def sweep_data(deep=0.4, displace=True):
    bars = [b(i, 100, 100.5, 99.5, 100) for i in range(40)]
    bars += [b(40, 100, 100.4, 99.5 - deep, 99.9)]                                           # wick under the 99.5 lows, closes back above
    bars += [b(41, 99.9, 101.9, 99.8, 101.7)] if displace else [b(41, 99.9, 100.1, 99.8, 100.0)]
    return bars


def buy_sweep(bars):
    sw = [s for s in st.find_sweeps(bars[:41], recent=2) if s["side"] == "buy"]
    assert sw, "the scenario must contain a sell-side sweep"
    return sw[-1]


def test_clean_sweep_with_displacement_scores_high_and_without_it_lower():
    bars = sweep_data(deep=0.6, displace=True)
    hi, parts = cf.sweep_quality(buy_sweep(bars), bars)
    bars2 = sweep_data(deep=0.6, displace=False)
    lo, parts2 = cf.sweep_quality(buy_sweep(bars2), bars2)
    assert hi >= 80 and parts["displacement_after"] == 35
    assert lo < hi and parts2["displacement_after"] == 0


def test_a_very_deep_wick_is_capped_as_breakout_risk():
    bars = sweep_data(deep=4.0)
    score, parts = cf.sweep_quality(buy_sweep(bars), bars)
    assert score <= 40 and "breakout" in parts["note"] and parts["depth_atr"] > 1.5


# ---- snapshot + log ------------------------------------------------------------------------------------------------------------------------
def test_snapshot_needs_data_and_log_dedupes(tmp_path, monkeypatch):
    monkeypatch.setenv("CONCEPTS_SHADOW_FILE", str(tmp_path / "c.jsonl"))
    assert cf.snapshot("XAUUSD", {"m15": gap_bars()}, 0) is None
    bars = ob_scenario() + [b(60 + i, 114, 114.4, 113.6, 114.1) for i in range(30)]
    snap = cf.snapshot("XAUUSD", {"m15": bars, "d1": [day(0, 100, 105, 98, 103), day(1, 103, 109, 102, 108)]}, 1)
    assert snap and snap["daily_bias"]["bias"] == "bull" and snap["zones"]
    assert all(0 <= z["score"] <= 100 for z in snap["zones"])
    assert cf.log(snap) is True and cf.log(snap) is False
    assert cf.snapshot("XAUUSD", {"m15": bars[:20]}, 1) is None
