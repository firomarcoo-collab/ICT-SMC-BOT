"""Quantitative indicators for the SMC / ICT engine (STANDALONE, not wired into the decision yet). Signals only: nothing here places or manages an order.

Pure Python, no numpy / pandas / scipy: the same code runs in Termux and inside the free Android APK build (which has no pip packages). It REUSES the
existing, tested pieces of `indicators.py` (ADX, the sigma-band VWAP maths, the Kalman filter) and adds what was missing:

    atr14 / dynamic_stop / is_displacement   Wilder ATR(14), a stop `mult` x ATR behind the structure, displacement body > 1.2 x ATR
    session_vwap                              VWAP with +/-1 / +/-2 sigma bands, reset at the London or New York session start; vwap_gate blocks BUY above +2 sigma
    regime                                    ADX(14) market regime: below 20 = range (breakouts off, only reversals after a sweep)
    rvol_same_hour                            volume of the last closed bar vs the mean volume of the SAME clock time on the previous 10 days (>= 1.5 confirms)
    rsi / rsi_divergence                      RSI(14) and classic price-vs-RSI divergence at the last two swing points, optionally at an FVG / OB zone
    ttm_squeeze                               Bollinger(20, 2.0) inside Keltner(20, 1.5 x ATR): squeeze on / just fired

Bars are dicts with time (datetime, UTC), open, high, low, close and optionally volume, oldest first, CLOSED candles only.
Every function returns None (or a dict with None fields) when the data is not enough or has no volume: nothing is ever guessed.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import indicators as _ind

try:
    from zoneinfo import ZoneInfo
except ImportError:                                               # pragma: no cover
    ZoneInfo = None

DISPLACEMENT_MULT = 1.2        # a displacement candle's body must exceed this x ATR(14)
STOP_ATR_MULT = 0.25           # dynamic stop distance behind the structure, in ATR (the existing stop engine uses 0.5: see the README before wiring it in)
SIGMA_BLOCK = 2.0              # no BUY above +2 sigma, no SELL below -2 sigma of the session VWAP
ADX_RANGE = 20.0               # below this the market is ranging
ADX_TREND = 25.0               # above this the trend is strong
RVOL_MIN = 1.5
RVOL_DAYS = 10
BB_PERIOD, BB_MULT = 20, 2.0
KC_PERIOD, KC_MULT = 20, 1.5
RSI_PERIOD = 14


# ----------------------------------------------------------------------------------------------------------------------------------------- ATR / stop
def _tr(p, c):
    return max(c["high"] - c["low"], abs(c["high"] - p["close"]), abs(c["low"] - p["close"]))


def atr14(bars, period=14):
    """Wilder-smoothed ATR of the closed bars (the last value). None when there are fewer than period + 1 bars."""
    if len(bars) < period + 1:
        return None
    trs = [_tr(p, c) for p, c in zip(bars, bars[1:])]
    a = sum(trs[:period]) / period
    for t in trs[period:]:
        a = (a * (period - 1) + t) / period
    return a


def dynamic_stop(side, structure_extreme, atr, mult=STOP_ATR_MULT):
    """Stop price `mult` x ATR BEHIND the structure extreme (the swept wick / swing): below it for a BUY, above it for a SELL. None without an ATR."""
    if atr is None or structure_extreme is None:
        return None
    return structure_extreme - mult * atr if side == "buy" else structure_extreme + mult * atr


def is_displacement(bar, atr, mult=DISPLACEMENT_MULT):
    """True when the candle BODY exceeds mult x ATR. None when the ATR is unknown."""
    if not atr:
        return None
    return abs(float(bar["close"]) - float(bar["open"])) > mult * atr


# ----------------------------------------------------------------------------------------------------------------------------------------- session VWAP
def session_start(now_ts, market=None):
    """Unix time of the start of the CURRENT session for the VWAP reset: the latest of London 08:00 (Europe/London) and New York 08:00 (America/New_York; the US
    indices use the 09:30 cash open), at or before now_ts. Crypto resets at 00:00 UTC. Falls back to 00:00 UTC without a tz database."""
    if market == "BTCUSD":
        return int(now_ts // 86400 * 86400)
    now = datetime.fromtimestamp(now_ts, tz=timezone.utc)
    if ZoneInfo is None:
        return int(now_ts // 86400 * 86400)
    cands = []
    for zone, hh, mm in (("Europe/London", 8, 0), ("America/New_York", 9 if market in ("US100", "NAS100", "US30") else 8, 30 if market in ("US100", "NAS100", "US30") else 0)):
        local = now.astimezone(ZoneInfo(zone))
        start = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if start > local:
            start -= timedelta(days=1)
        cands.append(int(start.timestamp()))
    return max(cands)


def session_vwap(bars, now_ts, market=None):
    """Session VWAP and its bands from the last session reset (see session_start): dict with vwap, sd, p1, m1, p2, m2, z (last close), weighted, zone
    ('premium' z > 0 / 'discount' z < 0, 'extreme_up' / 'extreme_down' beyond 2 sigma). None when the session has fewer than 5 bars."""
    vb = _ind.vwap_bands(bars, session_start(now_ts, market))
    if not vb:
        return None
    z = vb["z"]
    vb["zone"] = "extreme_up" if z >= SIGMA_BLOCK else "extreme_down" if z <= -SIGMA_BLOCK else "premium" if z > 0 else "discount"
    return vb


def vwap_gate(side, vb):
    """(allowed, reason). BUY is refused above +2 sigma, SELL below -2 sigma; unknown VWAP does not block (it is reported as unknown)."""
    if not vb:
        return True, "VWAP unknown"
    if side == "buy" and vb["z"] >= SIGMA_BLOCK:
        return False, f"price is {vb['z']:.1f} sigma above the session VWAP: no BUY (overbought)"
    if side == "sell" and vb["z"] <= -SIGMA_BLOCK:
        return False, f"price is {abs(vb['z']):.1f} sigma below the session VWAP: no SELL (oversold)"
    return True, f"VWAP {vb['zone']} ({vb['z']:+.1f} sigma)"


# ----------------------------------------------------------------------------------------------------------------------------------------- regime
def regime(bars):
    """ADX(14) market regime. dict(adx, plus_di, minus_di, regime 'range' | 'developing' | 'trend', allow_breakout, reversal_only) or None.
    ADX below 20 = range: breakout / trend-continuation setups are OFF and only a reversal after a liquidity sweep is allowed."""
    r = _ind.adx(bars)
    if r is None:
        return None
    a, pdi, mdi = r
    kind = "trend" if a >= ADX_TREND else "developing" if a >= ADX_RANGE else "range"
    return {"adx": a, "plus_di": pdi, "minus_di": mdi, "regime": kind, "allow_breakout": a >= ADX_RANGE, "reversal_only": a < ADX_RANGE}


# ----------------------------------------------------------------------------------------------------------------------------------------- RVOL
def rvol_same_hour(bars, days=RVOL_DAYS, min_samples=3):
    """Relative volume of the last closed bar against the mean volume of the bars at the SAME UTC clock time (hour and minute) on the previous `days` days.
    Returns None when the feed has no volume or there are fewer than `min_samples` earlier days: it never guesses."""
    if len(bars) < 2:
        return None
    last = bars[-1]
    lv = float(last.get("volume") or 0)
    if lv <= 0:
        return None
    t = last["time"]
    oldest = t.date() - timedelta(days=days)
    past = [float(b.get("volume") or 0) for b in bars[:-1]
            if b["time"].hour == t.hour and b["time"].minute == t.minute and oldest <= b["time"].date() < t.date()]
    past = [v for v in past if v > 0]
    if len(past) < min_samples:
        return None
    avg = sum(past) / len(past)
    return lv / avg if avg > 0 else None


def rvol_ok(value, minimum=RVOL_MIN):
    """True / False, or None when the relative volume is unknown."""
    return None if value is None else value >= minimum


# ----------------------------------------------------------------------------------------------------------------------------------------- RSI divergence
def rsi(closes, period=RSI_PERIOD):
    """Wilder RSI series (same length as closes; the first `period` values are None)."""
    out = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains = losses = 0.0
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    ag, al = gains / period, losses / period
    out[period] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (period - 1) + max(d, 0.0)) / period
        al = (al * (period - 1) + max(-d, 0.0)) / period
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def _swings(values, k, kind):
    """Indexes of local highs ('high') or lows ('low'): strictly beyond the k bars on the left, at least equal to the k bars on the right."""
    idx = []
    for i in range(k, len(values) - k):
        win = values[i - k:i + k + 1]
        left = win[:k]
        if kind == "high" and values[i] == max(win) and values[i] > max(left):
            idx.append(i)                                          # ties on the right are allowed, the first of equal highs wins
        if kind == "low" and values[i] == min(win) and values[i] < min(left):
            idx.append(i)
    return idx


def rsi_divergence(bars, k=3, lookback=80, zone=None, period=RSI_PERIOD):
    """Classic divergence between price and RSI at the last two swing points inside `lookback` bars:
      bearish = price makes a HIGHER high while RSI makes a LOWER high; bullish = price LOWER low while RSI HIGHER low.
    `zone` = (low, high) of an FVG / OB: when given, the newest swing must touch it for the divergence to count (at_zone True/False); without it at_zone is None.
    The newest swing needs k later bars to be confirmed, so the signal is never based on an unfinished swing. Returns dict or None."""
    seg = bars[-lookback:]
    if len(seg) < period + 2 * k + 5:
        return None
    rs = rsi([float(b["close"]) for b in seg], period)
    for kind, key, name in (("high", "high", "bearish"), ("low", "low", "bullish")):
        idx = [i for i in _swings([float(b[key]) for b in seg], k, kind) if rs[i] is not None]
        if len(idx) < 2:
            continue
        a, b2 = idx[-2], idx[-1]
        pa, pb = float(seg[a][key]), float(seg[b2][key])
        ra, rb = rs[a], rs[b2]
        ok = (pb > pa and rb < ra) if name == "bearish" else (pb < pa and rb > ra)
        if ok:
            at = None
            if zone:
                lo, hi = min(zone), max(zone)
                at = float(seg[b2]["low"]) <= hi and float(seg[b2]["high"]) >= lo
            if zone and not at:
                continue
            return {"type": name, "price": (pa, pb), "rsi": (round(ra, 1), round(rb, 1)), "at_zone": at, "index": len(bars) - len(seg) + b2}
    return None


# ----------------------------------------------------------------------------------------------------------------------------------------- TTM squeeze
def _sma(v, n):
    return sum(v[-n:]) / n


def ttm_squeeze(bars, bb_period=BB_PERIOD, bb_mult=BB_MULT, kc_period=KC_PERIOD, kc_mult=KC_MULT):
    """TTM-style squeeze: the Bollinger Bands (20, 2.0) sit INSIDE the Keltner Channels (20, 1.5 x ATR). dict(on, fired, bars_on, direction) or None.
      on    = squeeze is on at the last closed bar (energy building)
      fired = it was on at the previous bar and is off now (the breakout started); direction 'up'/'down' = the close vs the midline of the channel."""
    need = max(bb_period, kc_period) + 3
    if len(bars) < need:
        return None

    def state(end):
        seg = bars[:end]
        closes = [float(b["close"]) for b in seg]
        mid = _sma(closes, bb_period)
        sd = (sum((c - mid) ** 2 for c in closes[-bb_period:]) / bb_period) ** 0.5
        a = atr14(seg[-(kc_period + 1):], kc_period)
        if a is None:
            return None
        kmid = _sma(closes, kc_period)
        return (mid + bb_mult * sd < kmid + kc_mult * a) and (mid - bb_mult * sd > kmid - kc_mult * a), closes[-1] - kmid

    now = state(len(bars))
    prev = state(len(bars) - 1)
    if now is None or prev is None:
        return None
    on, delta = now
    count = 0
    if on:
        for e in range(len(bars), need - 1, -1):
            s = state(e)
            if s and s[0]:
                count += 1
            else:
                break
    fired = bool(prev[0] and not on)
    return {"on": on, "fired": fired, "bars_on": count, "direction": ("up" if delta > 0 else "down") if (on or fired) else None}


# ----------------------------------------------------------------------------------------------------------------------------------------- everything for one signal
def snapshot(bars, now_ts, side, market=None, zone=None):
    """All readings for a signal on one timeframe's closed bars, as plain data. Never raises; anything unknown stays None."""
    out = {"atr": None, "displacement": None, "vwap": None, "vwap_ok": None, "regime": None, "rvol": None, "rvol_ok": None, "divergence": None, "squeeze": None}
    try:
        a = atr14(bars)
        out["atr"] = a
        if bars:
            out["displacement"] = is_displacement(bars[-1], a)
        vb = session_vwap(bars, now_ts, market)
        out["vwap"] = vb
        out["vwap_ok"] = vwap_gate(side, vb)[0]
        out["regime"] = regime(bars)
        rv = rvol_same_hour(bars)
        out["rvol"], out["rvol_ok"] = rv, rvol_ok(rv)
        out["divergence"] = rsi_divergence(bars, zone=zone)
        out["squeeze"] = ttm_squeeze(bars)
    except Exception:                                              # noqa: BLE001
        pass
    return out


def summary_line(s):
    """Short text for an alert: RVOL 1.8x | ADX 28 | VWAP discount | squeeze fired up | RSI bullish divergence. Unknown values say n/a."""
    rv = s.get("rvol")
    rg = s.get("regime")
    vb = s.get("vwap")
    sq = s.get("squeeze")
    dv = s.get("divergence")
    parts = [f"RVOL: {rv:.1f}x" if rv is not None else "RVOL: n/a (no volume)",
             f"ADX: {rg['adx']:.0f}" if rg else "ADX: n/a",
             f"VWAP: {vb['zone'].replace('_', ' ')}" if vb else "VWAP: n/a"]
    if sq and (sq["on"] or sq["fired"]):
        parts.append("squeeze " + ("fired " + str(sq["direction"]) if sq["fired"] else f"on ({sq['bars_on']} bars)"))
    if dv:
        parts.append(f"RSI {dv['type']} divergence")
    return " | ".join(parts)
