"""Three extra strategies, SHADOW ONLY: they are logged to strategy_shadow.jsonl for comparison and never send an alert or change a confirmation.
  1. Smart Trend Continuation: 4H SuperTrend + EMA200 trend, 15m Stochastic RSI exits the pullback zone, volume above its average.
  2. Volume Breakout: Bollinger squeeze, then a CLOSED candle outside the band with volume above 2 x the 20-bar average.
  3. VWAP Mean Reversion: M5 price closed 2 standard deviations away from the day's VWAP, then a closed reversal candle back inside.
Rules shared by all: closed candles only, ATR stop (1.5 x ATR), TP1 = 1R, TP2 = 2R at least, a setup with R:R below 2 is vetoed, no volume data = no volume strategy
(never guessed). Only the logic is here; whether any of them earns its place must be measured first."""
from __future__ import annotations

import json
import os

import indicators as ind

MIN_RR = 2.0


def enabled():
    return os.environ.get("TREND_STRATEGIES", "1") != "0"


def log_file():
    return os.environ.get("STRATEGY_SHADOW_FILE", "strategy_shadow.jsonl")


# ---------------------------------------------------------------- indicators (pure, closed candles, oldest first) ------------------------
def true_ranges(bars):
    return [max(b["high"] - b["low"], abs(b["high"] - bars[i - 1]["close"]), abs(b["low"] - bars[i - 1]["close"])) if i else b["high"] - b["low"]
            for i, b in enumerate(bars)]


def atr(bars, n=14):
    tr = true_ranges(bars)
    return sum(tr[-n:]) / n if len(tr) >= n else None


def supertrend(bars, period=10, mult=3.0):
    """List of directions (+1 up-trend, -1 down-trend, None while warming up), same length as bars (classic SuperTrend)."""
    n = len(bars)
    tr = true_ranges(bars)
    out = [None] * n
    fu = fl = None
    d = 1
    for i in range(n):
        if i + 1 < period:
            continue
        a = sum(tr[i + 1 - period:i + 1]) / period
        hl2 = (bars[i]["high"] + bars[i]["low"]) / 2
        bu, bl = hl2 + mult * a, hl2 - mult * a
        if fu is None:
            fu, fl = bu, bl
        else:
            pc = bars[i - 1]["close"]
            fu = bu if (bu < fu or pc > fu) else fu
            fl = bl if (bl > fl or pc < fl) else fl
            if d == 1 and bars[i]["close"] < fl:
                d = -1
            elif d == -1 and bars[i]["close"] > fu:
                d = 1
        out[i] = d
    return out


def rsi_series(closes, period=14):
    out = [None] * len(closes)
    if len(closes) <= period:
        return out
    g = [max(b - a, 0.0) for a, b in zip(closes, closes[1:])]
    l = [max(a - b, 0.0) for a, b in zip(closes, closes[1:])]
    ag, al = sum(g[:period]) / period, sum(l[:period]) / period
    out[period] = 100.0 if al == 0 and ag > 0 else (50.0 if al == 0 else 100 - 100 / (1 + ag / al))
    for i in range(period, len(g)):
        ag, al = (ag * (period - 1) + g[i]) / period, (al * (period - 1) + l[i]) / period
        out[i + 1] = 100.0 if al == 0 and ag > 0 else (50.0 if al == 0 else 100 - 100 / (1 + ag / al))
    return out


def stoch_rsi(bars, rsi_len=14, stoch_len=14, k_len=3, d_len=3):
    """(K list, D list) of the Stochastic RSI (0-100), None where not available."""
    r = rsi_series([b["close"] for b in bars], rsi_len)
    raw = []
    for i in range(len(r)):
        w = r[i - stoch_len + 1:i + 1] if i + 1 >= stoch_len else []
        if len(w) == stoch_len and all(x is not None for x in w):
            lo, hi = min(w), max(w)
            raw.append(100.0 * (r[i] - lo) / (hi - lo) if hi > lo else 50.0)
        else:
            raw.append(None)

    def sma(xs, n):
        return [sum(xs[i - n + 1:i + 1]) / n if i + 1 >= n and all(v is not None for v in xs[i - n + 1:i + 1]) else None for i in range(len(xs))]
    k = sma(raw, k_len)
    return k, sma(k, d_len)


def rel_volume(bars, n=20):
    """Last bar volume / mean volume of the n bars BEFORE it; None when the feed has no volume."""
    if len(bars) < n + 1:
        return None
    base = [float(b.get("volume") or 0) for b in bars[-n - 1:-1]]
    m = sum(base) / n
    last = float(bars[-1].get("volume") or 0)
    return None if m <= 0 or last <= 0 else last / m


def vwap_bands(day_bars, k=2.0):
    """(vwap, upper, lower) of the day's bars (volume weighted; equal weights when the feed has no volume), or None."""
    if len(day_bars) < 10:
        return None
    vol = [float(b.get("volume") or 0) for b in day_bars]
    w = vol if sum(vol) > 0 else [1.0] * len(day_bars)
    typ = [(b["high"] + b["low"] + b["close"]) / 3 for b in day_bars]
    tw = sum(w)
    v = sum(t * x for t, x in zip(typ, w)) / tw
    sd = (sum(x * (t - v) ** 2 for t, x in zip(typ, w)) / tw) ** 0.5
    return None if sd <= 0 else (v, v + k * sd, v - k * sd)


def _event(strategy, side, entry, sl, tp1, tp2, reason, bar_time):
    risk = abs(entry - sl)
    rr = abs(tp2 - entry) / risk if risk else 0.0
    ev = {"strategy": strategy, "side": side, "entry": entry, "sl": sl, "tp1": tp1, "tp2": tp2, "rr": round(rr, 2), "reason": reason,
          "bar_time": bar_time, "vetoes": []}
    if rr < MIN_RR:
        ev["vetoes"].append(f"R:R 1:{rr:.1f} is below 1:{MIN_RR:.0f}")
    return ev


def _levels(side, entry, a, stop_ref=None, mult=1.5):
    risk = mult * a
    sl = (stop_ref if stop_ref is not None else (entry - risk if side == "buy" else entry + risk))
    r = abs(entry - sl)
    sgn = 1 if side == "buy" else -1
    return sl, entry + sgn * r, entry + sgn * MIN_RR * r


# ---------------------------------------------------------------- strategies ---------------------------------------------------------------
def smart_trend(h4, m15):
    """Strategy 1. Needs 200+ closed H4 bars for the EMA200 (fewer = no verdict, never a guess)."""
    if len(h4) < 210 or len(m15) < 60:
        return None
    d = supertrend(h4)[-1]
    ema200 = ind.ema([b["close"] for b in h4], 200)[-1]
    c4 = h4[-1]["close"]
    up, down = d == 1 and c4 > ema200, d == -1 and c4 < ema200
    k, dd = stoch_rsi(m15)
    if None in (k[-1], k[-2], dd[-1], dd[-2]) or not (up or down):
        return None
    rv = rel_volume(m15)
    if rv is None or rv < 1.0:
        return None
    a = atr(m15)
    px = m15[-1]["close"]
    if up and k[-2] < 20 and k[-2] <= dd[-2] and k[-1] > dd[-1]:
        sl, t1, t2 = _levels("buy", px, a)
        return _event("SMART_TREND", "buy", px, sl, t1, t2, f"4H up-trend, Stoch RSI left oversold, volume {rv:.1f}x average", m15[-1]["time"])
    if down and k[-2] > 80 and k[-2] >= dd[-2] and k[-1] < dd[-1]:
        sl, t1, t2 = _levels("sell", px, a)
        return _event("SMART_TREND", "sell", px, sl, t1, t2, f"4H down-trend, Stoch RSI left overbought, volume {rv:.1f}x average", m15[-1]["time"])
    return None


def volume_breakout(bars):
    """Strategy 2 on the entry timeframe bars. Squeeze = Bollinger bandwidth in the lowest 20% of the last 100 values within the last 5 bars before the break."""
    if len(bars) < 130:
        return None
    rv = rel_volume(bars)
    if rv is None or rv <= 2.0:                                   # no institutional liquidity (or no volume data): disqualified
        return None
    bw = []
    for i in range(len(bars) - 105, len(bars)):
        b = ind_bb(bars[:i + 1])
        bw.append(b[4] if b else None)
    hist = sorted(x for x in bw[:-1] if x is not None)
    if len(hist) < 80:
        return None
    thr = min(hist[int(len(hist) * 0.2)], 0.7 * hist[len(hist) // 2])   # a real squeeze: lowest 20% AND clearly narrower than the median
    if not any(x is not None and x <= thr for x in bw[-6:-1]):
        return None
    mid, up, lo, *_ = ind_bb(bars[:-1])                            # the bands BEFORE the breakout candle
    last = bars[-1]
    a = atr(bars)
    if last["close"] > up:
        sl, t1, t2 = _levels("buy", last["close"], a, stop_ref=min(mid, last["low"]) - 0.25 * a)
        return _event("VOLUME_BREAKOUT", "buy", last["close"], sl, t1, t2, f"squeeze then close above the band, volume {rv:.1f}x average", last["time"])
    if last["close"] < lo:
        sl, t1, t2 = _levels("sell", last["close"], a, stop_ref=max(mid, last["high"]) + 0.25 * a)
        return _event("VOLUME_BREAKOUT", "sell", last["close"], sl, t1, t2, f"squeeze then close below the band, volume {rv:.1f}x average", last["time"])
    return None


def ind_bb(bars, n=20, k=2.0):
    if len(bars) < n:
        return None
    c = [b["close"] for b in bars[-n:]]
    mid = sum(c) / n
    sd = (sum((x - mid) ** 2 for x in c) / n) ** 0.5
    up, lo = mid + k * sd, mid - k * sd
    return mid, up, lo, 0.0, (up - lo) / mid * 100 if mid else 0.0


def vwap_reversion(m5_day):
    """Strategy 3 on today's closed M5 bars: the previous bar closed beyond VWAP +/- 2 SD, the last bar closed back inside with a reversal body."""
    if len(m5_day) < 12:
        return None
    vb = vwap_bands(m5_day[:-2])                                   # the day so far BEFORE the stretched bar
    if not vb:
        return None
    v, up, lo = vb
    prev, last = m5_day[-2], m5_day[-1]
    a = atr(m5_day)
    if a is None:
        return None
    if abs(prev["close"] - v) < a:                                 # a stretch must also be bigger than one ATR, not only 2 SD of a quiet day
        return None
    if prev["close"] < lo and last["close"] > lo and last["close"] > last["open"] and last["close"] > prev["high"] - (prev["high"] - prev["low"]) * 0.5:
        sl = min(prev["low"], last["low"]) - 0.5 * a
        r = last["close"] - sl
        return _event("VWAP_REVERSION", "buy", last["close"], sl, last["close"] + r, v, "closed below VWAP-2SD, reversal candle back inside", last["time"])
    if prev["close"] > up and last["close"] < up and last["close"] < last["open"] and last["close"] < prev["low"] + (prev["high"] - prev["low"]) * 0.5:
        sl = max(prev["high"], last["high"]) + 0.5 * a
        r = sl - last["close"]
        return _event("VWAP_REVERSION", "sell", last["close"], sl, last["close"] - r, v, "closed above VWAP+2SD, reversal candle back inside", last["time"])
    return None


# ---------------------------------------------------------------- scan + shadow log ---------------------------------------------------------
def scan(market, data, now_ts, session_ok=None):
    """All three strategies for one market from closed candles in `data` (keys m5, m15, h4). Session / weekend filter applied as a veto when known."""
    out = []
    day0 = int(now_ts) - int(now_ts) % 86400
    m5 = [b for b in (data.get("m5") or [])]
    day = [b for b in m5 if int(b["time"].timestamp()) >= day0]
    for fn, arg in ((smart_trend, (data.get("h4") or [], data.get("m15") or [])), (volume_breakout, (data.get("m15") or [],)), (vwap_reversion, (day,))):
        try:
            ev = fn(*arg)
        except Exception:                                          # noqa: BLE001
            ev = None
        if ev:
            ev["market"] = market
            if session_ok is False:
                ev["vetoes"].append("outside the liquid session / weekend")
            out.append(ev)
    return out


def log(events):
    """One line per (market, strategy, bar). Never raises. Returns how many lines were written."""
    n = 0
    try:
        seen = set()
        try:
            with open(log_file()) as f:
                for line in f:
                    r = json.loads(line)
                    seen.add((r["market"], r["strategy"], r["bar_time"]))
        except (OSError, ValueError):
            pass
        with open(log_file(), "a") as f:
            for e in events:
                key = (e["market"], e["strategy"], str(e["bar_time"]))
                if key in seen:
                    continue
                f.write(json.dumps(dict(e, bar_time=str(e["bar_time"]))) + "\n")
                seen.add(key)
                n += 1
    except Exception:                                              # noqa: BLE001
        pass
    return n


def summary(limit=5000):
    """Counts per strategy from the shadow log: how many setups, how many vetoed. NOT a performance figure: outcomes are not tracked here."""
    rows = []
    try:
        with open(log_file()) as f:
            rows = [json.loads(x) for x in f.readlines()[-limit:]]
    except (OSError, ValueError):
        pass
    out = {}
    for r in rows:
        o = out.setdefault(r["strategy"], {"setups": 0, "vetoed": 0})
        o["setups"] += 1
        o["vetoed"] += 1 if r.get("vetoes") else 0
    return out


if __name__ == "__main__":
    s = summary()
    print("\n".join(f"{k}: {v['setups']} shadow setups, {v['vetoed']} vetoed, {v['setups'] - v['vetoed']} would have passed (outcomes not tracked)"
                    for k, v in s.items()) or "No shadow setups logged yet.")
