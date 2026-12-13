"""Five extra strategies, SHADOW ONLY: they are logged to strategy_shadow.jsonl for comparison and never send an alert or change a confirmation.
  1. Smart Trend Continuation: 4H SuperTrend + EMA200 trend, 15m Stochastic RSI exits the pullback zone, volume above its average.
  2. Volume Breakout: Bollinger squeeze, then a CLOSED candle outside the band with volume above 2 x the 20-bar average.
  3. VWAP Mean Reversion: M5 price closed 2 standard deviations away from the day's VWAP, then a closed reversal candle back inside.
  4. CRT (Candle Range Theory): on a closed H4 candle pair, candle 2 swept one side of candle 1's range and CLOSED back inside it; the entry candle is the first closed
     M15 candle after that which closes in the opposite direction and breaks the previous M15 extreme. Target = the other end of candle 1's range.
  5. VP (Volume Profile): POC / VAH / VAL (70% value area) from the previous 96 closed M15 bars; the previous M15 bar closed outside the value area, the last closed
     M15 bar closed back inside with a reversal body; target = the POC. No volume data = no verdict (never guessed).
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


def crt(h4, m15):
    """Strategy 4, CRT. Candle 1 = h4[-2] (the range), candle 2 = h4[-1] (closed): its wick passed one extreme of candle 1 by no more than 1.5 H4 ATR and it CLOSED back
    inside the range (a close beyond the other side is a breakout, not CRT). Entry = the FIRST closed M15 candle after candle 2 closed that closes in the trade direction and
    beyond the previous M15 high/low (an assumption of this project, not a measured edge); only emitted while that candle is the latest one. Stop = the swept extreme
    +/- 0.5 M15 ATR, TP1 = 1R, TP2 = the opposite end of candle 1 (vetoed under 1:2, or when price has already travelled past the range midpoint)."""
    if len(h4) < 16 or len(m15) < 20:
        return None
    c1, c2 = h4[-2], h4[-1]
    a4, a15 = atr(h4), atr(m15)
    if not a4 or not a15:
        return None
    rng = c1["high"] - c1["low"]
    if rng < 0.5 * a4:                                             # a tiny candle 1 is noise, not a range worth trading
        return None
    side = None
    if c2["high"] > c1["high"] and c1["low"] < c2["close"] < c1["high"] and c2["high"] - c1["high"] <= 1.5 * a4:
        side = "sell"
    elif c2["low"] < c1["low"] and c1["low"] < c2["close"] < c1["high"] and c1["low"] - c2["low"] <= 1.5 * a4:
        side = "buy"
    if side is None:
        return None
    t0 = c2["time"].timestamp() + 14400                           # candle 2 is closed from here on
    after = [i for i, b in enumerate(m15) if b["time"].timestamp() >= t0]
    first = None
    for i in after:
        if i < 1:
            continue
        b, p = m15[i], m15[i - 1]
        if (side == "sell" and b["close"] < b["open"] and b["close"] < p["low"]) or (side == "buy" and b["close"] > b["open"] and b["close"] > p["high"]):
            first = i
            break
    if first is None or first != len(m15) - 1:                     # only the first confirmation, and only while it is the latest closed candle
        return None
    last = m15[-1]
    mid = (c1["high"] + c1["low"]) / 2
    if side == "sell":
        sl, tp2 = c2["high"] + 0.5 * a15, c1["low"]
        r = sl - last["close"]
        ev = _event("CRT", "sell", last["close"], sl, last["close"] - r, tp2, "", last["time"])
        late = last["close"] <= mid
    else:
        sl, tp2 = c2["low"] - 0.5 * a15, c1["high"]
        r = last["close"] - sl
        ev = _event("CRT", "buy", last["close"], sl, last["close"] + r, tp2, "", last["time"])
        late = last["close"] >= mid
    if r <= 0:
        return None
    ev["reason"] = (f"H4 candle swept the {'high' if side == 'sell' else 'low'} of the previous H4 range and closed back inside; M15 closed candle confirms; "
                    f"range {c1['low']:.2f}-{c1['high']:.2f}, midpoint {mid:.2f}")
    if late:
        ev["vetoes"].append("price is already past the range midpoint (chasing)")
    return ev


def volume_profile(bars, nbins=50, va=0.70):
    """(poc, vah, val) of the closed bars: each bar's volume is spread evenly over the price bins its high-low range covers; the value area grows from the POC bin to the
    neighbouring bin with more volume until it holds `va` of the total. None when the feed has no volume or the range is flat."""
    vol = [float(b.get("volume") or 0) for b in bars]
    if not bars or sum(vol) <= 0:
        return None
    lo, hi = min(b["low"] for b in bars), max(b["high"] for b in bars)
    if hi <= lo:
        return None
    step = (hi - lo) / nbins
    h = [0.0] * nbins
    for b, v in zip(bars, vol):
        i0, i1 = min(int((b["low"] - lo) / step), nbins - 1), min(int((b["high"] - lo) / step), nbins - 1)
        for i in range(i0, i1 + 1):
            h[i] += v / (i1 - i0 + 1)
    k = max(range(nbins), key=lambda i: h[i])
    a = z = k
    got, tot = h[k], sum(h)
    while got < va * tot and (a > 0 or z < nbins - 1):
        up = h[z + 1] if z < nbins - 1 else -1
        dn = h[a - 1] if a > 0 else -1
        if up >= dn:
            z += 1
            got += h[z]
        else:
            a -= 1
            got += h[a]
    return lo + (k + 0.5) * step, lo + (z + 1) * step, lo + a * step


def volume_profile_reversion(m15):
    """Strategy 5, VP. Profile = the 96 closed M15 bars BEFORE the last two. The previous bar closed outside the value area (above VAH or below VAL) and the last bar closed
    back inside with a reversal body: trade back to the POC. Stop = the extreme of those two bars +/- 0.5 ATR, TP1 = 1R; vetoed under 1:2 (the POC too close)."""
    if len(m15) < 110:
        return None
    prof = volume_profile(m15[-98:-2])
    a = atr(m15)
    if not prof or not a:
        return None
    poc, vah, val = prof
    prev, last = m15[-2], m15[-1]
    if prev["close"] > vah and val < last["close"] < vah and last["close"] < last["open"]:
        sl = max(prev["high"], last["high"]) + 0.5 * a
        r = sl - last["close"]
        if r > 0 and poc < last["close"]:
            return _event("VP", "sell", last["close"], sl, last["close"] - r, poc, f"closed above the value area high {vah:.2f}, back inside; target POC {poc:.2f}", last["time"])
    if prev["close"] < val and val < last["close"] < vah and last["close"] > last["open"]:
        sl = min(prev["low"], last["low"]) - 0.5 * a
        r = last["close"] - sl
        if r > 0 and poc > last["close"]:
            return _event("VP", "buy", last["close"], sl, last["close"] + r, poc, f"closed below the value area low {val:.2f}, back inside; target POC {poc:.2f}", last["time"])
    return None


# ---------------------------------------------------------------- scan + shadow log ---------------------------------------------------------
def scan(market, data, now_ts, session_ok=None):
    """All five strategies for one market from closed candles in `data` (keys m5, m15, h4). Session / weekend filter applied as a veto when known."""
    out = []
    day0 = int(now_ts) - int(now_ts) % 86400
    m5 = [b for b in (data.get("m5") or [])]
    day = [b for b in m5 if int(b["time"].timestamp()) >= day0]
    for fn, arg in ((smart_trend, (data.get("h4") or [], data.get("m15") or [])), (volume_breakout, (data.get("m15") or [],)), (vwap_reversion, (day,)), (crt, (data.get("h4") or [], data.get("m15") or [])), (volume_profile_reversion, (data.get("m15") or [],))):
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


def log_new(events):
    """Writes the events not logged before (one per market, strategy and bar) and returns THEM. Never raises."""
    new = []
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
                new.append(e)
    except Exception:                                              # noqa: BLE001
        pass
    return new


def log(events):
    return len(log_new(events))


NAMES = {"SMART_TREND": "SMART TREND CONTINUATION", "VOLUME_BREAKOUT": "VOLUME BREAKOUT", "VWAP_REVERSION": "VWAP MEAN REVERSION", "CRT": "CANDLE RANGE THEORY (CRT)", "VP": "VOLUME PROFILE (VALUE AREA RETURN TO POC)"}


def alerts_on():
    return os.environ.get("STRATEGY_ALERTS", "1") != "0"


def format_analysis(ev, digits=2):
    """Analysis alert for a setup that passed every veto. NOT an entry instruction: the entry signal is the unified CONFIRMED only."""
    f = lambda v: f"{v:.{digits}f}"                                # noqa: E731
    return (f"KENAN TRADER AI - [MARKET ANALYSIS] [ANALYSIS ONLY] Not an entry instruction\nSTRATEGY ANALYSIS (not an entry signal)\n{ev['market']} | {NAMES.get(ev['strategy'], ev['strategy'])} | {ev['side'].upper()} idea\n"
            f"Why: {ev['reason']}\nReference levels: price {f(ev['entry'])}, stop {f(ev['sl'])}, TP1 {f(ev['tp1'])} (then break-even), TP2 {f(ev['tp2'])}, R:R 1:{ev['rr']}\n"
            "Analysis from one strategy that has no measured results yet. Do not place an order from this message; wait for the unified CONFIRMED BUY/SELL. Signal only.")


IDEA_MAX_AGE = {"CRT": 2 * 3600, "VP": 3600, "SMART_TREND": 3600, "VOLUME_BREAKOUT": 3600, "VWAP_REVERSION": 1800}                       # how long a CRT / VP idea is still worth showing next to a unified decision (seconds)


def latest_ideas(market, now_ts):
    """The newest un-vetoed CRT and VP shadow idea of this market that is still recent: {'CRT': {'side','age_min'}, ...}. Read-only, never raises."""
    from datetime import datetime
    out = {}
    try:
        for r in _rows(log_file())[-600:]:
            k = r.get("strategy")
            if r.get("market") != market or k not in IDEA_MAX_AGE or r.get("vetoes"):
                continue
            t = datetime.fromisoformat(r["bar_time"]).timestamp() + TF_SEC.get(k, 900)       # candle closed
            age = now_ts - t
            if 0 <= age <= IDEA_MAX_AGE[k] and (k not in out or age < out[k]["age"]):
                out[k] = {"side": r["side"], "age": age, "age_min": int(age // 60)}
    except Exception:                                              # noqa: BLE001
        return {}
    return out


def ideas_line(market, side, now_ts):
    """One information line for the unified alert / watch / diagnostics. NOT counted in the score and cannot confirm or veto anything (like the Pulse role)."""
    ideas = latest_ideas(market, now_ts)
    if not ideas:
        return "Extra strategies (CRT, Volume Profile; analysis, not in the score): no recent idea"
    want = "buy" if str(side).lower() in ("buy", "long") else "sell"
    parts = [f"{k} {v['side'].upper()} {'aligned' if v['side'] == want else 'AGAINST'} ({v['age_min']} min ago)" for k, v in sorted(ideas.items())]
    return "Extra strategies (analysis, not in the score): " + " | ".join(parts)


def agreement(market, side, votes, now_ts):
    """Agreement counter across ALL systems for the alert: voting engines (unified votes) + the five extra strategies (recent, un-vetoed ideas).
    Information only: it never confirms, blocks or changes the score. Returns (agree, total, text)."""
    want = "buy" if str(side).lower() in ("buy", "long") else "sell"
    voters = {k: str((v or {}).get("side", "")).lower() for k, v in (votes or {}).items()}
    ideas = latest_ideas(market, now_ts)
    agree = [k for k, s in voters.items() if s in (want, "long" if want == "buy" else "short")] + [k for k, v in ideas.items() if v["side"] == want]
    against = [k for k, s in voters.items() if s and s not in (want, "long" if want == "buy" else "short", "none", "wait")] + [k for k, v in ideas.items() if v["side"] != want]
    total = len(voters) + len(NAMES)
    txt = f"Systems agreeing: {len(agree)}/{total} ({', '.join(sorted(agree)) or 'none'})" + (f" | against: {', '.join(sorted(against))}" if against else "") + " (information, not in the score)"
    return len(agree), total, txt


# ---------------------------------------------------------------- outcome tracking (to MEASURE the shadow strategies) --------------------------------
def outcomes_file():
    return os.environ.get("STRATEGY_OUTCOMES_FILE", "strategy_outcomes.jsonl")


TF_SEC = {"SMART_TREND": 900, "VOLUME_BREAKOUT": 900, "VWAP_REVERSION": 300, "CRT": 900, "VP": 900}
EXPIRE_SEC = 48 * 3600


def _rows(path):
    try:
        with open(path) as f:
            return [json.loads(x) for x in f]
    except (OSError, ValueError):
        return []


def track(market, m5_closed, now_ts):
    """Resolves the logged, un-vetoed setups of this market with the CLOSED M5 candles after the signal candle closed: TP1 first = +1R, stop first = -1R, both inside
    one candle = stop (conservative), nothing for 48 h = expired. Costs and the part of the position after TP1 are NOT modelled. Returns the new outcomes."""
    from datetime import datetime
    done = {(r["market"], r["strategy"], r["bar_time"]) for r in _rows(outcomes_file())}
    out = []
    for r in _rows(log_file()):
        key = (r["market"], r["strategy"], r["bar_time"])
        if r["market"] != market or r.get("vetoes") or key in done:
            continue
        try:
            t0 = datetime.fromisoformat(r["bar_time"]).timestamp() + TF_SEC.get(r["strategy"], 900)       # the signal candle is closed from here on
        except ValueError:
            continue
        res = None
        for c in m5_closed:
            if c["time"].timestamp() < t0:
                continue
            hit_sl = c["low"] <= r["sl"] if r["side"] == "buy" else c["high"] >= r["sl"]
            hit_tp = c["high"] >= r["tp1"] if r["side"] == "buy" else c["low"] <= r["tp1"]
            if hit_sl:
                res = "stop"
            elif hit_tp:
                res = "tp1"
            if res:
                break
        if not res and now_ts - t0 > EXPIRE_SEC:
            res = "expired"
        if res:
            row = {"market": market, "strategy": r["strategy"], "bar_time": r["bar_time"], "result": res, "r": {"tp1": 1.0, "stop": -1.0}.get(res, 0.0)}
            out.append(row)
    if out:
        try:
            with open(outcomes_file(), "a") as f:
                for o in out:
                    f.write(json.dumps(o) + "\n")
        except OSError:
            pass
    return out


def summary(limit=5000):
    """Per strategy: shadow setups, vetoed, and the RESOLVED outcomes (tp1 / stop / expired) of the un-vetoed ones. Hit rate only with the sample size next to it."""
    rows = _rows(log_file())[-limit:]
    out = {}
    for r in rows:
        o = out.setdefault(r["strategy"], {"setups": 0, "vetoed": 0, "tp1": 0, "stop": 0, "expired": 0})
        o["setups"] += 1
        o["vetoed"] += 1 if r.get("vetoes") else 0
    for r in _rows(outcomes_file()):
        o = out.setdefault(r["strategy"], {"setups": 0, "vetoed": 0, "tp1": 0, "stop": 0, "expired": 0})
        o[r["result"]] = o.get(r["result"], 0) + 1
    return out


def summary_text():
    s = summary()
    lines = []
    for k, v in s.items():
        n = v["tp1"] + v["stop"]
        rate = f"TP1 before stop {100 * v['tp1'] / n:.0f}% of {n} resolved" if n else "no resolved outcome yet"
        lines.append(f"{k}: {v['setups']} setups, {v['vetoed']} vetoed, {v['setups'] - v['vetoed']} passed | {rate}, {v['expired']} expired"
                     + (" | too few to judge (need 30+)" if n < 30 else ""))
    return "\n".join(lines) or "No shadow setups logged yet."


if __name__ == "__main__":
    print(summary_text())
