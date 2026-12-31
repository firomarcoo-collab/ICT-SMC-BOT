"""TREND INTELLIGENCE (phase B, analysis only: it never confirms an entry and never overrides SMC Prime).

One reading of the trend per time frame (H4 main, H1 medium, M15 entry confirmation, M5 early watch only) and one overall state:
STRONG_UPTREND / UPTREND / WEAK_UPTREND / RANGING / WEAK_DOWNTREND / DOWNTREND / STRONG_DOWNTREND / TREND_REVERSAL / TREND_CONFLICT / UNVERIFIED.

It REUSES indicators.ema / indicators.adx / structure.pivots / structure.structure_events / structure.current_trend (nothing is re-implemented).
Four INDEPENDENT readings vote for the direction of a time frame: market structure (BOS/CHoCH), swing sequence (HH-HL / LH-LL), EMA 20/50/200 stack and
+DI/-DI. They are all price-derived, so they are counted as four votes of one family and a direction needs 3 of 4; ADX only measures strength, ATR only
the size of the move. The M5 reading is reported but can never change the overall state. Closed candles only (the caller passes closed bars); too little
data or stale candles give UNVERIFIED, nothing is guessed. The thresholds are first-observation estimates, not tuned on results."""
from __future__ import annotations

import os

import indicators
import structure

STATES = ("STRONG_UPTREND", "UPTREND", "WEAK_UPTREND", "RANGING", "WEAK_DOWNTREND", "DOWNTREND", "STRONG_DOWNTREND", "TREND_REVERSAL", "TREND_CONFLICT", "UNVERIFIED")
TF_SECONDS = {"m5": 300, "m15": 900, "h1": 3600, "h4": 14400}
MIN_BARS = {"m5": 60, "m15": 60, "h1": 60, "h4": 40}                 # enough for ADX(14) and the swing structure; EMA200 needs 200 and is skipped without them
ADX_TREND, ADX_STRONG = 20.0, 30.0
STALE_BARS = 3                                                      # the last closed candle may not be older than this many bars of its time frame


def _num(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)


def _pivot_seq(bars, k=2):
    """HH-HL / LH-LL from the last two swing highs and lows (confirmed pivots only): 'up' / 'down' / None."""
    pv = structure.pivots(bars, k)
    hi = [p[2] for p in pv if p[1] == "H"][-2:]
    lo = [p[2] for p in pv if p[1] == "L"][-2:]
    if len(hi) < 2 or len(lo) < 2:
        return None
    if hi[1] > hi[0] and lo[1] > lo[0]:
        return "up"
    if hi[1] < hi[0] and lo[1] < lo[0]:
        return "down"
    return None


def _atr(bars, n=14):
    if len(bars) < n + 1:
        return None
    tr = [max(c["high"] - c["low"], abs(c["high"] - p["close"]), abs(c["low"] - p["close"])) for p, c in zip(bars, bars[1:])]
    return sum(tr[-n:]) / n


def read_tf(bars, tf, now_ts=None, k=2):
    """One time-frame reading (dict). `ok` False means UNVERIFIED for this time frame, with the reason in `why`."""
    out = {"tf": tf, "ok": False, "dir": None, "votes": {}, "strength": None, "adx": None, "plus_di": None, "minus_di": None, "ema": {}, "atr": None,
           "last_bar": None, "why": ""}
    bars = list(bars or [])
    if len(bars) < MIN_BARS.get(tf, 60):
        out["why"] = f"{len(bars)} closed candles (need {MIN_BARS.get(tf, 60)})"
        return out
    step = TF_SECONDS.get(tf, 900)
    last_ts = int(bars[-1]["time"].timestamp())
    out["last_bar"] = last_ts
    if now_ts is not None and int(now_ts) - (last_ts + step) > STALE_BARS * step:
        out["why"] = f"last closed candle is {(int(now_ts) - last_ts - step) // 60} min old (stale)"
        return out
    closes = [b["close"] for b in bars]
    votes = {}
    ev = structure.structure_events(bars, k)
    votes["structure"] = structure.current_trend(ev)
    votes["swings"] = _pivot_seq(bars, k)
    e20, e50 = indicators.ema(closes, 20)[-1], indicators.ema(closes, 50)[-1]
    out["ema"] = {"20": e20, "50": e50}
    if len(closes) >= 200:
        e200 = indicators.ema(closes, 200)[-1]
        out["ema"]["200"] = e200
        votes["ema_stack"] = "up" if e20 > e50 > e200 else "down" if e20 < e50 < e200 else None
    else:                                                            # without 200 candles the long average does not exist: the stack is judged on 20 / 50 only
        votes["ema_stack"] = "up" if e20 > e50 and closes[-1] > e50 else "down" if e20 < e50 and closes[-1] < e50 else None
    a = indicators.adx(bars)
    if a:
        out["adx"], out["plus_di"], out["minus_di"] = a
        votes["di"] = "up" if a[1] > a[2] else "down" if a[2] > a[1] else None
    else:
        votes["di"] = None
    out["votes"] = votes
    out["atr"] = _atr(bars)
    up, dn = sum(1 for v in votes.values() if v == "up"), sum(1 for v in votes.values() if v == "down")
    out["ok"] = True
    out["dir"] = "up" if up >= 3 and up > dn else "down" if dn >= 3 and dn > up else "mixed"
    adx = out["adx"]
    out["strength"] = None if adx is None else "strong" if adx >= ADX_STRONG else "normal" if adx >= ADX_TREND else "weak"
    out["structure_last"] = ev[-1] if ev else None
    return out


def assess(readings):
    """Overall state from the per-time-frame readings {'h4','h1','m15','m5'}; M5 never changes it. Returns the state, the reasons and the readings."""
    r4, r1, r15, r5 = (readings.get(k) or {} for k in ("h4", "h1", "m15", "m5"))
    out = {"state": "UNVERIFIED", "reasons": [], "tf": {k: (readings.get(k) or {}).get("dir") if (readings.get(k) or {}).get("ok") else "unverified"
                                                       for k in ("h4", "h1", "m15", "m5")},
           "strength": None, "m5_note": None, "readings": readings}
    for need, r in (("H4", r4), ("H1", r1)):
        if not r.get("ok"):
            out["reasons"].append(f"{need}: {r.get('why') or 'not available'}")
    if out["reasons"]:
        return out                                                    # the main trend cannot be stated without H4 and H1
    d4, d1, d15 = r4["dir"], r1["dir"], (r15.get("dir") if r15.get("ok") else None)
    out["strength"] = r4.get("strength")
    if r5.get("ok") and d15 and r5["dir"] in ("up", "down") and d15 in ("up", "down") and r5["dir"] != d15:
        out["m5_note"] = f"M5 is {r5['dir']} against M15 {d15}: early watch only, the trend is unchanged"
    if d4 in ("up", "down") and d1 in ("up", "down") and d4 != d1:
        out["state"] = "TREND_CONFLICT"
        out["reasons"].append(f"H4 {d4} against H1 {d1}")
        return out
    # a reversal candidate: the last H1 structure break is a CHoCH against H4, and M15 already agrees with it (H4 has not turned yet)
    last = r1.get("structure_last") or {}
    if d4 in ("up", "down") and last.get("type") == "CHoCH" and structure.current_trend([last]) in ("up", "down"):
        new = structure.current_trend([last])
        if new != d4 and d15 == new:
            out["state"] = "TREND_REVERSAL"
            out["reasons"].append(f"H1 CHoCH {new} against H4 {d4}, M15 agrees (candidate: H4 has not confirmed)")
            return out
    if d4 == "mixed" or (d4 in ("up", "down") and d1 == "mixed" and (r4.get("adx") or 0) < ADX_TREND):
        out["state"] = "RANGING"
        out["reasons"].append("H4 has no clear direction" if d4 == "mixed" else "H1 mixed and H4 ADX weak")
        return out
    side = d4
    if d1 == "mixed":
        level = "WEAK"
        out["reasons"].append("H1 is mixed")
    else:
        s = r4.get("strength")
        level = "STRONG" if s == "strong" else "" if s == "normal" else "WEAK"
        if d15 and d15 != side:
            out["reasons"].append(f"M15 {d15} against the trend: a pullback, strength capped")
            level = {"STRONG": "", "": "WEAK"}.get(level, "WEAK")
    name = ("STRONG_" if level == "STRONG" else "WEAK_" if level == "WEAK" else "") + ("UPTREND" if side == "up" else "DOWNTREND")
    out["state"] = name
    out["reasons"].append(f"H4 {d4} (ADX {r4.get('adx') and round(r4['adx'], 1)}), H1 {d1}, M15 {d15 or 'n/a'}")
    return out


def analyse(market, bars_by_tf, now_ts=None, k=2):
    """bars_by_tf: {'h4': [...], 'h1': [...], 'm15': [...], 'm5': [...]} of CLOSED candles, oldest first. Never raises."""
    try:
        readings = {tf: read_tf(bars_by_tf.get(tf), tf, now_ts, k) for tf in ("h4", "h1", "m15", "m5")}
        res = assess(readings)
        res["market"] = market
        return res
    except Exception as e:                                           # noqa: BLE001
        return {"market": market, "state": "UNVERIFIED", "reasons": [f"error: {type(e).__name__}"], "tf": {}, "strength": None, "m5_note": None, "readings": {}}


def alignment(res, side):
    """How a BUY / SELL sits against the trend: ALIGNED / AGAINST / NEUTRAL / UNVERIFIED. Information only, never a confirmation."""
    st = (res or {}).get("state", "UNVERIFIED")
    if st in ("UNVERIFIED", "TREND_CONFLICT"):
        return "UNVERIFIED"
    if st == "RANGING" or st == "TREND_REVERSAL":
        return "NEUTRAL"
    want = "UPTREND" if side == "buy" else "DOWNTREND"
    return "ALIGNED" if st.endswith(want) else "AGAINST"


def line(res):
    t = res.get("tf", {})
    return (f"Trend {res.get('state')} | H4 {t.get('h4')} H1 {t.get('h1')} M15 {t.get('m15')} M5 {t.get('m5')} (early watch)"
            + (f" | {res['reasons'][0]}" if res.get("reasons") else ""))
