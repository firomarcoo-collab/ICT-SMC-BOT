"""Chart-reading algorithms for the SMC / ICT engine: ZigZag swings, BOS / CHoCH, liquidity-cluster levels (EQH / EQL / S-R by price density), barrier room, the AMD
(Accumulation - Manipulation - Distribution) view and Kalman / absorption views. Signals only: nothing here places an order.

Pure Python (no numpy / pandas / scipy), the same code runs in Termux and in the free APK build. It REUSES the existing, tested pieces instead of copying them:
indicators.kalman / kalman_stretch / absorption, protocol_grading.asian_range / detect_liquidity_sweep, indicators_quant.atr14. Closed candles only; unknown data
returns None, nothing is guessed. Bars: dicts with time (datetime, UTC), open, high, low, close, optionally volume, oldest first.
"""
from __future__ import annotations

import indicators as _ind
import indicators_quant as _q

ZZ_ATR_MULT = 1.5          # a ZigZag reversal needs this many ATR against the last pivot
CLUSTER_ATR = 0.15         # price levels within 0.15 x ATR belong to the same liquidity pool
MIN_TOUCHES = 2            # 2 or more pivots in a pool = equal highs / equal lows
KALMAN_OVEREXT = 2.0       # |close - Kalman| above this many ATR = over-extended
ROOM_MIN = 1.5             # clear path: room to the next barrier >= 1.5 x the stop distance


# ----------------------------------------------------------------------------------------------------------------------------------------- ZigZag
def zigzag(bars, atr=None, mult=ZZ_ATR_MULT):
    """Structural pivots: alternating highs / lows, a new pivot is only confirmed when price reverses `mult` x ATR from the running extreme. Returns a list of
    {'i': index, 'price': float, 'kind': 'high' | 'low', 'confirmed': bool}; the last pivot is the running (unconfirmed) extreme. [] without an ATR."""
    atr = atr or _q.atr14(bars)
    if not atr or len(bars) < 5:
        return []
    thr = mult * atr
    piv = []
    hi_i, hi = 0, float(bars[0]["high"])
    lo_i, lo = 0, float(bars[0]["low"])
    direction = 0                                                  # 1 = rising leg, -1 = falling leg, 0 = not decided yet
    for i, b in enumerate(bars):
        h, l = float(b["high"]), float(b["low"])
        if direction >= 0 and h > hi:
            hi_i, hi = i, h
        if direction <= 0 and l < lo:
            lo_i, lo = i, l
        if direction == 0:
            if hi - l >= thr and hi_i >= lo_i:
                piv.append({"i": lo_i, "price": lo, "kind": "low", "confirmed": True})
                direction, lo_i, lo = 1, i, l
            elif h - lo >= thr and lo_i >= hi_i:
                piv.append({"i": hi_i, "price": hi, "kind": "high", "confirmed": True})
                direction, hi_i, hi = -1, i, h
        elif direction == 1 and hi - l >= thr:
            piv.append({"i": hi_i, "price": hi, "kind": "high", "confirmed": True})
            direction, lo_i, lo = -1, i, l
        elif direction == -1 and h - lo >= thr:
            piv.append({"i": lo_i, "price": lo, "kind": "low", "confirmed": True})
            direction, hi_i, hi = 1, i, h
    if direction == 1:
        piv.append({"i": hi_i, "price": hi, "kind": "high", "confirmed": False})
    elif direction == -1:
        piv.append({"i": lo_i, "price": lo, "kind": "low", "confirmed": False})
    return piv


def structure(bars, atr=None, mult=ZZ_ATR_MULT):
    """Market structure from the confirmed ZigZag pivots and the last CLOSED candle. dict(trend 'up' | 'down' | 'range', event 'BOS' | 'CHoCH' | None,
    direction 'up' | 'down' | None, level, index) or None when there are fewer than 4 confirmed pivots.
      up trend   = higher high + higher low; BOS up = close above the last swing high; CHoCH down (= MSS) = close below the last higher low.
      down trend = lower high + lower low; BOS down = close below the last swing low; CHoCH up (= MSS) = close above the last lower high."""
    pv = [p for p in zigzag(bars, atr, mult) if p["confirmed"] and p["i"] < len(bars) - 1]     # the candle being judged cannot be its own swing level
    highs = [p for p in pv if p["kind"] == "high"]
    lows = [p for p in pv if p["kind"] == "low"]
    if len(highs) < 2 or len(lows) < 2:
        return None
    hh, hl = highs[-1]["price"] > highs[-2]["price"], lows[-1]["price"] > lows[-2]["price"]
    lh, ll = highs[-1]["price"] < highs[-2]["price"], lows[-1]["price"] < lows[-2]["price"]
    trend = "up" if hh and hl else "down" if lh and ll else "range"
    close = float(bars[-1]["close"])
    event = direction = level = None
    if trend == "up":
        if close > highs[-1]["price"]:
            event, direction, level = "BOS", "up", highs[-1]["price"]
        elif close < lows[-1]["price"]:
            event, direction, level = "CHoCH", "down", lows[-1]["price"]
    elif trend == "down":
        if close < lows[-1]["price"]:
            event, direction, level = "BOS", "down", lows[-1]["price"]
        elif close > highs[-1]["price"]:
            event, direction, level = "CHoCH", "up", highs[-1]["price"]
    return {"trend": trend, "event": event, "direction": direction, "level": level, "index": len(bars) - 1}


# ----------------------------------------------------------------------------------------------------------------------------------------- liquidity pools
def _kde_peaks(prices, bw):
    """Local maxima of a Gaussian kernel density of the prices (bandwidth bw): the prices where pivots pile up. Pure Python, O(n^2) on a few dozen pivots."""
    if not prices:
        return []
    dens = [sum(2.718281828 ** (-0.5 * ((p - q) / bw) ** 2) for q in prices) for p in prices]
    out = []
    for i, p in enumerate(prices):
        near = [d for q, d in zip(prices, dens) if abs(q - p) <= bw]
        if dens[i] >= max(near) and not any(abs(p - o) <= bw for o in out):
            out.append(p)
    return out


def liquidity_levels(bars, atr=None, tol=CLUSTER_ATR, mult=ZZ_ATR_MULT):
    """Liquidity pools from the ZigZag pivots, grouped by price density within tol x ATR. Each level:
    {'price', 'kind': 'EQH' (>= 2 highs) | 'EQL' (>= 2 lows) | 'SR' (mixed highs and lows), 'touches', 'strength': 'strong' (>= 3) | 'weak'}.
    The pool price is the density peak (KDE) of its members. [] when there are no pivots or no ATR."""
    atr = atr or _q.atr14(bars)
    pv = zigzag(bars, atr, mult)
    if not atr or not pv:
        return []
    bw = tol * atr
    pts = sorted(pv, key=lambda p: p["price"])
    groups, cur = [], [pts[0]]
    for p in pts[1:]:
        if p["price"] - cur[-1]["price"] <= bw:
            cur.append(p)
        else:
            groups.append(cur)
            cur = [p]
    groups.append(cur)
    out = []
    for g in groups:
        if len(g) < MIN_TOUCHES:
            continue
        kinds = {p["kind"] for p in g}
        peaks = _kde_peaks([p["price"] for p in g], bw)
        price = peaks[0] if peaks else sum(p["price"] for p in g) / len(g)
        out.append({"price": price, "kind": "EQH" if kinds == {"high"} else "EQL" if kinds == {"low"} else "SR", "touches": len(g),
                    "strength": "strong" if len(g) >= 3 else "weak"})
    return out


def barrier_room(levels, side, entry, sl, min_room=ROOM_MIN):
    """Room to the NEXT liquidity pool in the trade direction, in multiples of the stop distance: dict(room, level, clear). A BUY looks for the nearest pool above
    the entry, a SELL for the nearest below. No pool ahead = open path (room 99). None when entry / stop are missing."""
    if entry is None or sl is None or entry == sl:
        return None
    risk = abs(entry - sl)
    ahead = [l for l in levels if (l["price"] > entry if side == "buy" else l["price"] < entry)]
    if not ahead:
        return {"room": 99.0, "level": None, "clear": True}
    nxt = min(ahead, key=lambda l: abs(l["price"] - entry))
    room = abs(nxt["price"] - entry) / risk
    return {"room": room, "level": nxt, "clear": room >= min_room}


# ----------------------------------------------------------------------------------------------------------------------------------------- AMD
def amd_view(m15, now_ts, side):
    """Accumulation - Manipulation - Distribution tied to the Asian range, using protocol_grading's Asian window and sweep detector.
      accumulation = the Asian window (03:00-08:00 Amman) is still open or has no sweep yet;
      manipulation = the Asian high / low was swept (wick beyond, close back inside) in the last 8 M15 bars;
      distribution = that sweep is followed by a close beyond the opposite side of the swept candle (the move away from the trap has started).
    aligned = the sweep side equals the trade side (a swept low supports a BUY, a swept high a SELL). None without an Asian range."""
    import protocol_grading as pg
    ar = pg.asian_range(m15, now_ts)
    if not ar:
        return None
    if not ar["complete"]:
        return {"phase": "accumulation", "aligned": None, "level": None, "range": (ar["low"], ar["high"])}
    sw = [s for s in pg.detect_liquidity_sweep(m15, now_ts) if s.get("kind") == "asian"]
    if not sw:
        return {"phase": "accumulation", "aligned": None, "level": None, "range": (ar["low"], ar["high"])}
    s = sw[-1]
    last = float(m15[-1]["close"])
    away = last > ar["low"] + (ar["high"] - ar["low"]) / 2 if s["side"] == "buy" else last < ar["low"] + (ar["high"] - ar["low"]) / 2
    return {"phase": "distribution" if away else "manipulation", "aligned": s["side"] == side, "level": s.get("level"), "range": (ar["low"], ar["high"])}


# ----------------------------------------------------------------------------------------------------------------------------------------- Kalman / absorption
def kalman_view(bars, side, atr=None):
    """Kalman reading for the trade side: dict(slope 'up' | 'down', stretch in ATR, overextended, supports). supports = the smoothed price moves with the trade
    AND the close is not over-extended (|stretch| < 2 ATR). None without enough data."""
    atr = atr or _q.atr14(bars)
    ks = _ind.kalman_stretch(bars, atr)
    if not ks or len(bars) < 34:
        return None
    k = _ind.kalman([float(b["close"]) for b in bars])
    slope = "up" if k[-1] > k[-4] else "down"
    over = abs(ks[0]) >= KALMAN_OVEREXT
    return {"slope": slope, "stretch": round(ks[0], 2), "overextended": over, "supports": (slope == "up") == (side == "buy") and not over}


def absorption_view(bars, zone=None):
    """indicators.absorption (volume >= 2.5x average with a body under 25% of the range) plus whether the bar touched `zone` = (low, high). None without volume."""
    a = _ind.absorption(bars)
    if a is None:
        return None
    at = None
    if zone:
        lo, hi = min(zone), max(zone)
        at = float(bars[-1]["low"]) <= hi and float(bars[-1]["high"]) >= lo
    return {"absorbed": a["absorbed"], "rvol": round(a["rvol"], 2), "body": round(a["body"], 2), "at_zone": at}
