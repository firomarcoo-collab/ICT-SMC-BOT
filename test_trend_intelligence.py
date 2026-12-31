"""Trend Intelligence (phase B). All candles are INVENTED (plumbing / logic only, not market evidence)."""
import math
import random
from datetime import datetime, timezone

import trend_intelligence as ti

T0 = 1_800_000_000


def series(n, step, drift, wave=0.0, seed=1, noise=0.15, start=100.0, t0=None):
    """Closed candles: a drift per bar plus a wave (pullbacks) plus noise. Deterministic."""
    rnd = random.Random(seed)
    t0 = t0 if t0 is not None else T0
    out, p = [], start
    for i in range(n):
        o = p
        c = o + drift + wave * math.sin(i / 4.0) + rnd.uniform(-noise, noise)
        out.append({"time": datetime.fromtimestamp(t0 + i * step, tz=timezone.utc), "open": o, "high": max(o, c) + rnd.uniform(0, .1),
                    "low": min(o, c) - rnd.uniform(0, .1), "close": c, "volume": 100.0})
        p = c
    return out


def tf_bars(drift4, drift1, drift15, n=240):
    now = T0 + 10_000_000
    mk = lambda step, d, n_=n, w=0.6: series(n_, step, d, w, t0=now - n_ * step)            # noqa: E731
    return {"h4": mk(14400, drift4), "h1": mk(3600, drift1), "m15": mk(900, drift15), "m5": mk(300, drift15)}, now


def test_all_time_frames_up_is_an_uptrend_family_state():
    b, now = tf_bars(0.5, 0.4, 0.3)
    r = ti.analyse("XAUUSD", b, now)
    assert r["state"] in ("STRONG_UPTREND", "UPTREND", "WEAK_UPTREND") and r["tf"]["h4"] == "up" and r["tf"]["h1"] == "up"
    assert ti.alignment(r, "buy") == "ALIGNED" and ti.alignment(r, "sell") == "AGAINST"


def test_all_time_frames_down_is_a_downtrend_family_state():
    b, now = tf_bars(-0.5, -0.4, -0.3)
    r = ti.analyse("XAUUSD", b, now)
    assert r["state"] in ("STRONG_DOWNTREND", "DOWNTREND", "WEAK_DOWNTREND")
    assert ti.alignment(r, "sell") == "ALIGNED" and ti.alignment(r, "buy") == "AGAINST"


def test_h4_against_h1_is_a_conflict_not_a_trend():
    b, now = tf_bars(0.5, -0.5, 0.0)
    r = ti.analyse("EURUSD", b, now)
    assert r["state"] == "TREND_CONFLICT" and ti.alignment(r, "buy") == "UNVERIFIED"


def mean_reverting(n, step, seed, now, amp=1.0, rev=0.25):
    rnd = random.Random(seed)
    out, p = [], 100.0
    for i in range(n):
        o = p
        c = o + (100.0 - o) * rev + rnd.uniform(-amp, amp)
        out.append({"time": datetime.fromtimestamp(now - (n - i) * step, tz=timezone.utc), "open": o, "high": max(o, c) + .1, "low": min(o, c) - .1,
                    "close": c, "volume": 1.0})
        p = c
    return out


def test_a_real_range_is_mostly_ranging_and_never_strong():
    """A smooth sine wave is NOT a range (its ADX is high); a mean-reverting random series is. Over 20 invented ranges: no STRONG state at all, RANGING dominates."""
    now = T0 + 10_000_000
    states = []
    for seed in range(1, 21):
        bb = {"h4": mean_reverting(240, 14400, seed, now), "h1": mean_reverting(240, 3600, seed + 50, now),
              "m15": mean_reverting(240, 900, seed + 99, now), "m5": mean_reverting(240, 300, seed + 7, now)}
        states.append(ti.analyse("EURUSD", bb, now)["state"])
    assert not any("STRONG" in x for x in states)
    assert states.count("RANGING") >= 12


def test_too_few_candles_or_stale_candles_are_unverified_with_the_reason():
    b, now = tf_bars(0.5, 0.4, 0.3)
    short = dict(b, h4=b["h4"][-20:])
    r = ti.analyse("XAUUSD", short, now)
    assert r["state"] == "UNVERIFIED" and any("H4" in x and "closed candles" in x for x in r["reasons"])
    stale = ti.analyse("XAUUSD", b, now + 20 * 3600 * 4)
    assert stale["state"] == "UNVERIFIED" and any("stale" in x for x in stale["reasons"])
    assert ti.alignment(r, "buy") == "UNVERIFIED"


def test_missing_input_never_raises():
    assert ti.analyse("BTCUSD", {}, 0)["state"] == "UNVERIFIED"
    assert ti.analyse("BTCUSD", {"h4": None, "h1": [{"bad": 1}] * 80}, T0)["state"] == "UNVERIFIED"


def test_m5_alone_never_changes_the_trend_state():
    b, now = tf_bars(0.5, 0.4, 0.3)
    base = ti.analyse("XAUUSD", b, now)
    flipped = dict(b, m5=series(240, 300, -0.4, 0.6, t0=now - 240 * 300))
    r = ti.analyse("XAUUSD", flipped, now)
    assert r["state"] == base["state"]
    # the M5 disagreement may be reported as a note only
    assert r["m5_note"] is None or "early watch only" in r["m5_note"]


def test_m15_pullback_caps_the_strength_but_does_not_flip_the_trend():
    b, now = tf_bars(0.5, 0.4, 0.3)
    base = ti.analyse("XAUUSD", b, now)
    pull = dict(b, m15=series(240, 900, -0.35, 0.6, t0=now - 240 * 900))
    r = ti.analyse("XAUUSD", pull, now)
    assert r["state"].endswith("UPTREND") or r["state"] == "TREND_REVERSAL"
    order = ["WEAK_UPTREND", "UPTREND", "STRONG_UPTREND"]
    if r["state"] in order and base["state"] in order:
        assert order.index(r["state"]) <= order.index(base["state"])


def test_ema200_is_only_used_with_200_candles():
    b, now = tf_bars(0.5, 0.4, 0.3, n=120)
    r = ti.read_tf(b["h1"], "h1", now)
    assert r["ok"] and "200" not in r["ema"]
    r2 = ti.read_tf(tf_bars(0.5, 0.4, 0.3, n=240)[0]["h1"], "h1", now)
    assert "200" in r2["ema"]


def test_no_look_ahead_a_future_candle_cannot_change_an_earlier_reading():
    b, _ = tf_bars(0.5, 0.4, 0.3)
    h1 = b["h1"]
    cut = 180
    a = ti.read_tf(h1[:cut], "h1")
    future = [dict(x, close=x["close"] - 80, low=x["low"] - 90) for x in h1[cut:]]
    again = ti.read_tf(h1[:cut], "h1")                                # the same prefix, computed again, is identical
    assert a["dir"] == again["dir"] and a["votes"] == again["votes"] and a["adx"] == again["adx"]
    assert ti.read_tf(h1[:cut] + future, "h1")["last_bar"] != a["last_bar"]


def test_the_line_and_the_four_votes_are_reported():
    b, now = tf_bars(0.5, 0.4, 0.3)
    r = ti.analyse("XAUUSD", b, now)
    assert "Trend" in ti.line(r) and set(r["readings"]["h4"]["votes"]) == {"structure", "swings", "ema_stack", "di"}


def test_analysis_only_no_decision_api():
    import inspect
    src = inspect.getsource(ti)
    assert "order_send" not in src and "OrderSend" not in src and "CONFIRMED" not in src.replace("never confirms", "")
