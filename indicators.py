"""Session VWAP and ADX(14) for the signal quality engine. Confirmation only: neither one creates a signal.

VWAP uses the real candle volume when the feed supplies it (Binance does, Yahoo mostly not for forex/indices);
without volume it is the equal-weighted average of the typical price and is labelled that way.
"""
from datetime import datetime, timedelta, timezone

# ===== Config variables for the volume confirmation of a displacement candle (change them here) =====
VOLUME_MULT = 1.5       # the candle's volume must be >= VOLUME_MULT x the average volume of the previous candles
BODY_MULT = 1.2         # the candle's body must be > BODY_MULT x the average body of the previous candles
VOLUME_LOOKBACK = 20    # how many previous candles (the current one is never included) form the averages

try:
    from zoneinfo import ZoneInfo
except ImportError:      # very old Python: fixed winter offsets are used instead
    ZoneInfo = None

# market -> (time zone, local hour, local minute) at which the VWAP session starts
SESSION_ANCHOR = {
    "BTCUSD": ("UTC", 0, 0),                      # crypto: calendar day UTC
    "NAS100": ("America/New_York", 9, 30), "US100": ("America/New_York", 9, 30),
    "US30": ("America/New_York", 9, 30),          # US cash open
    "DAX40": ("Europe/Berlin", 9, 0),             # Xetra open
    "XAUUSD": ("America/New_York", 17, 0), "EURUSD": ("America/New_York", 17, 0),
    "GBPJPY": ("America/New_York", 17, 0), "GBPUSD": ("America/New_York", 17, 0), "USDJPY": ("America/New_York", 17, 0), "JPYGBP": ("America/New_York", 17, 0),   # FX day starts 17:00 New York
}
_WINTER = {"UTC": 0, "America/New_York": -5, "Europe/Berlin": 1}


def session_start(market, now_ts):
    """Unix time of the most recent session start for this market (DST aware)."""
    zone, hh, mm = SESSION_ANCHOR.get(market, ("UTC", 0, 0))
    now = datetime.fromtimestamp(now_ts, tz=timezone.utc)
    if ZoneInfo is not None:
        try:
            local = now.astimezone(ZoneInfo(zone))
            start = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if start > local:
                start -= timedelta(days=1)
            return int(start.timestamp())
        except Exception:
            pass
    local = now + timedelta(hours=_WINTER.get(zone, 0))
    start = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if start > local:
        start -= timedelta(days=1)
    return int((start - timedelta(hours=_WINTER.get(zone, 0))).replace(tzinfo=timezone.utc).timestamp())


def vwap(bars, start_ts):
    """(value, weighted) for the closed bars at or after start_ts; value is None when there are no bars.
    weighted=False means the feed had no volume (equal weights)."""
    rows = [b for b in bars if int(b["time"].timestamp()) >= start_ts]
    if not rows:
        return None, False
    vol = [float(b.get("volume") or 0) for b in rows]
    weighted = sum(vol) > 0
    w = vol if weighted else [1.0] * len(rows)
    typ = [(b["high"] + b["low"] + b["close"]) / 3 for b in rows]
    return sum(t * x for t, x in zip(typ, w)) / sum(w), weighted


def vwap_view(bars, market, now_ts, price, side):
    """Dict for the signal: value, weighted flag, whether price sits on the trade's side, short text."""
    val, weighted = vwap(bars, session_start(market, now_ts))
    if val is None:
        return {"value": None, "agree": None, "text": "VWAP unavailable (no candles in this session yet)"}
    above = price > val
    agree = above if side == "buy" else not above
    note = "" if weighted else " (equal weights: the feed has no volume)"
    return {"value": val, "agree": agree, "weighted": weighted,
            "text": f"{val:.5g}, price {'above' if above else 'below'} VWAP "
                    f"({'agrees with' if agree else 'against'} the {side.upper()}){note}"}


def adx(bars, period=14):
    """Wilder ADX. Returns (adx, plus_di, minus_di) or None when there are fewer than 2*period+1 bars."""
    if len(bars) < 2 * period + 1:
        return None
    tr, pdm, mdm = [], [], []
    for p, c in zip(bars, bars[1:]):
        up, dn = c["high"] - p["high"], p["low"] - c["low"]
        pdm.append(up if up > dn and up > 0 else 0.0)
        mdm.append(dn if dn > up and dn > 0 else 0.0)
        tr.append(max(c["high"] - c["low"], abs(c["high"] - p["close"]), abs(c["low"] - p["close"])))
    atr, p_s, m_s = sum(tr[:period]), sum(pdm[:period]), sum(mdm[:period])
    dxs = []
    for i in range(period, len(tr) + 1):
        if i > period:
            atr = atr - atr / period + tr[i - 1]
            p_s = p_s - p_s / period + pdm[i - 1]
            m_s = m_s - m_s / period + mdm[i - 1]
        if atr == 0:
            dxs.append(0.0)
            continue
        pdi, mdi = 100 * p_s / atr, 100 * m_s / atr
        dxs.append(100 * abs(pdi - mdi) / (pdi + mdi) if pdi + mdi else 0.0)
    if len(dxs) < period:
        return None
    a = sum(dxs[:period]) / period
    for d in dxs[period:]:
        a = (a * (period - 1) + d) / period
    return a, pdi, mdi


def adx_view(bars, side, period=14):
    """Dict for the signal: adx value, DI direction, whether the trend strength supports the trade."""
    r = adx(bars, period)
    if r is None:
        return {"value": None, "agree": None, "text": "ADX unavailable (not enough candles)"}
    a, pdi, mdi = r
    strong = a >= 20
    di_agree = (pdi > mdi) == (side == "buy")
    kind = "trending" if a >= 25 else "developing" if a >= 20 else "weak / ranging"
    return {"value": a, "agree": strong and di_agree, "strong": strong, "text":
            f"ADX {a:.1f} ({kind}), +DI {pdi:.1f} / -DI {mdi:.1f}, "
            f"{'agrees with' if di_agree else 'against'} the {side.upper()}"}


def context_points(vw, ax):
    """Quality points from VWAP and ADX: 3 + 3 at most, added after the base score (capped at 100).
    The two are only context, so they never remove points and never replace a mandatory ICT condition."""
    return (3 if vw.get("agree") else 0) + (3 if ax.get("agree") else 0)


def volume_displacement(bars, idx, mss, fvg_formed, vol_mult=VOLUME_MULT, body_mult=BODY_MULT,
                        lookback=VOLUME_LOOKBACK, require_volume=False):
    """Is the candle at bars[idx] a VALID displacement? All of these must hold when it closes:
      1. volume >= vol_mult x SMA of the volume of the previous `lookback` candles (current candle excluded)
      2. body   >  body_mult x average body of the previous `lookback` candles
      3. the candle broke the structure (MSS / CHoCH, `mss`) and left a fair value gap (`fvg_formed`)
    When the feed has no volume at all (some forex / index data) rule 1 cannot be measured: it is skipped and says so,
    unless require_volume is True (then such a candle is rejected).
    Returns {'valid', 'vol_ratio', 'body_ratio', 'text', 'reasons'}; ratios are None when they cannot be measured."""
    out = {"valid": False, "vol_ratio": None, "body_ratio": None, "text": "", "reasons": []}
    prev = bars[max(0, idx - lookback):idx]
    if idx < 0 or idx >= len(bars) or len(prev) < lookback:
        out["reasons"].append(f"fewer than {lookback} candles before the displacement candle")
        return out
    cur = bars[idx]
    avg_body = sum(abs(b["close"] - b["open"]) for b in prev) / lookback
    body = abs(cur["close"] - cur["open"])
    out["body_ratio"] = body / avg_body if avg_body > 0 else None
    avg_vol = sum(float(b.get("volume") or 0) for b in prev) / lookback
    vol = float(cur.get("volume") or 0)
    if avg_vol > 0 and vol > 0:
        out["vol_ratio"] = vol / avg_vol
    elif avg_vol > 0:
        out["vol_ratio"] = 0.0
    vol_known = avg_vol > 0
    if vol_known:
        if out["vol_ratio"] < vol_mult:
            out["reasons"].append(f"volume {out['vol_ratio']:.2f}x the {lookback}-candle average (needs {vol_mult:g}x)")
    elif require_volume:
        out["reasons"].append("the feed has no volume data and VOLUME_REQUIRED is on")
    if out["body_ratio"] is None or not body > body_mult * avg_body:
        out["reasons"].append(f"body {out['body_ratio'] or 0:.2f}x the average body (needs more than {body_mult:g}x)")
    if not mss:
        out["reasons"].append("the candle did not break the structure (no MSS / CHoCH)")
    if not fvg_formed:
        out["reasons"].append("the candle left no fair value gap (FVG)")
    out["valid"] = not out["reasons"]
    vol_txt = f"Volume Spike: {out['vol_ratio']:.1f}x Avg" if vol_known else "Volume: n/a (feed has no volume)"
    body_txt = f"Body: {out['body_ratio']:.1f}x Avg" if out["body_ratio"] is not None else "Body: n/a"
    out["text"] = f"{vol_txt} | {body_txt}"
    return out


# ===== RSI and MACD: display-only confirmation (they never create, block or score a signal) =====

def ema(values, period):
    """Exponential moving average of a list, same length (seeded with the first value)."""
    if not values:
        return []
    k = 2 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def rsi(bars, period=14):
    """Wilder RSI of the closes, or None with fewer than period + 1 bars."""
    if len(bars) < period + 1:
        return None
    closes = [b["close"] for b in bars]
    gains = [max(c - p, 0.0) for p, c in zip(closes, closes[1:])]
    losses = [max(p - c, 0.0) for p, c in zip(closes, closes[1:])]
    ag, al = sum(gains[:period]) / period, sum(losses[:period]) / period
    for g, l in zip(gains[period:], losses[period:]):
        ag, al = (ag * (period - 1) + g) / period, (al * (period - 1) + l) / period
    if al == 0:
        return 100.0 if ag > 0 else 50.0
    return 100 - 100 / (1 + ag / al)


def macd(bars, fast=12, slow=26, signal=9):
    """(macd line, signal line, histogram, previous histogram) of the closes, or None without slow + signal bars."""
    if len(bars) < slow + signal:
        return None
    closes = [b["close"] for b in bars]
    line = [a - b for a, b in zip(ema(closes, fast), ema(closes, slow))]
    sig = ema(line, signal)
    hist = [m - s for m, s in zip(line, sig)]
    return line[-1], sig[-1], hist[-1], hist[-2]


def momentum_view(bars, side):
    """RSI and MACD text for the signal, and whether each agrees with the side. Information only."""
    out = {"rsi": None, "macd": None, "rsi_text": "RSI unavailable (not enough candles)",
           "macd_text": "MACD unavailable (not enough candles)", "rsi_agree": None, "macd_agree": None}
    r = rsi(bars)
    if r is not None:
        zone = "overbought" if r >= 70 else "oversold" if r <= 30 else "bullish side" if r > 50 else "bearish side"
        agree = r > 50 if side == "buy" else r < 50
        warn = (side == "buy" and r >= 70) or (side == "sell" and r <= 30)
        out.update(rsi=r, rsi_agree=agree and not warn,
                   rsi_text=f"RSI {r:.1f} ({zone}), {'agrees with' if agree else 'against'} the {side.upper()}"
                            + (", stretched: the move may be late" if warn else ""))
    m = macd(bars)
    if m is not None:
        line, sig, hist, prev = m
        agree = hist > 0 if side == "buy" else hist < 0
        rising = hist > prev if side == "buy" else hist < prev
        out.update(macd=hist, macd_agree=agree,
                   macd_text=f"MACD histogram {hist:+.4g} ({'momentum building' if rising else 'momentum fading'}), "
                             f"{'agrees with' if agree else 'against'} the {side.upper()}")
    return out


# ===== Quant extras (15 Dec): Kalman smoothing, VWAP sigma bands, relative volume, absorption. Pure Python (no numpy). Observed only. =====
KALMAN_Q = 0.02          # process noise relative to the measurement noise: a small value = smoother, slower line
STRETCH_ATR = 2.0        # price this many ATR away from the Kalman line = overextended
ABSORB_VOL = 2.5         # absorption proxy: volume >= this x the average ...
ABSORB_BODY = 0.25       # ... with a body smaller than this share of the candle range
RVOL_MIN = 1.5


def atr_simple(bars, period=14):
    """Plain average true range of the last `period` closed bars (None when there are not enough)."""
    if len(bars) < period + 1:
        return None
    tr = [max(c["high"] - c["low"], abs(c["high"] - p["close"]), abs(c["low"] - p["close"])) for p, c in zip(bars[-period - 1:], bars[-period:])]
    return sum(tr) / period


def kalman(values, q=KALMAN_Q):
    """1-D Kalman filter (local level model) on a list of numbers: smooths the price without the lag of a moving average. Returns a list of the same length.
    The measurement variance is estimated from the series itself, so the filter needs no tuning per market."""
    if not values:
        return []
    diffs = [abs(b - a) for a, b in zip(values, values[1:])]
    r = (sum(d * d for d in diffs) / len(diffs)) if diffs else 1.0
    r = r or 1e-12
    x, p, out = float(values[0]), r, []
    for z in values:
        p += q * r                          # predict
        k = p / (p + r)                     # gain
        x += k * (z - x)                    # update
        p *= (1 - k)
        out.append(x)
    return out


def kalman_stretch(bars, atr=None):
    """(stretch in ATR, kalman value): how far the last closed close is from the Kalman line, signed (+ above). None when there is not enough data."""
    if len(bars) < 30:
        return None
    atr = atr or atr_simple(bars)
    if not atr:
        return None
    k = kalman([float(b["close"]) for b in bars])
    return (float(bars[-1]["close"]) - k[-1]) / atr, k[-1]


def vwap_bands(bars, start_ts):
    """Session VWAP with +/-1 and +/-2 standard-deviation bands (volume weighted when the feed has volume, else equal weights) and the z-score of the last close.
    None when the session has fewer than 5 bars."""
    rows = [b for b in bars if int(b["time"].timestamp()) >= start_ts]
    if len(rows) < 5:
        return None
    vol = [float(b.get("volume") or 0) for b in rows]
    weighted = sum(vol) > 0
    w = vol if weighted else [1.0] * len(rows)
    typ = [(b["high"] + b["low"] + b["close"]) / 3 for b in rows]
    sw = sum(w)
    v = sum(t * x for t, x in zip(typ, w)) / sw
    var = sum(x * (t - v) ** 2 for t, x in zip(typ, w)) / sw
    sd = var ** 0.5
    if sd <= 0:
        return None
    last = float(rows[-1]["close"])
    return {"vwap": v, "sd": sd, "p1": v + sd, "m1": v - sd, "p2": v + 2 * sd, "m2": v - 2 * sd, "z": (last - v) / sd, "weighted": weighted}


def rvol(bars, lookback=VOLUME_LOOKBACK):
    """Relative volume of the last closed bar versus the average of the previous `lookback` bars. None when the feed has no volume (never guessed)."""
    if len(bars) < lookback + 1:
        return None
    prev = [float(b.get("volume") or 0) for b in bars[-lookback - 1:-1]]
    last = float(bars[-1].get("volume") or 0)
    avg = sum(prev) / len(prev)
    if avg <= 0 or last <= 0:
        return None
    return last / avg


def absorption(bars, lookback=VOLUME_LOOKBACK):
    """Institutional absorption proxy on the last closed bar: very high volume (>= 2.5x) with a small body (< 25% of the range). A PROXY of absorbed order flow,
    not real order flow. None when there is no volume."""
    rv = rvol(bars, lookback)
    if rv is None:
        return None
    b = bars[-1]
    rng = float(b["high"]) - float(b["low"])
    if rng <= 0:
        return None
    body = abs(float(b["close"]) - float(b["open"])) / rng
    return {"rvol": rv, "body": body, "absorbed": rv >= ABSORB_VOL and body < ABSORB_BODY}


def quant_view(m5, c15, market, now_ts, side):
    """Everything above for a signal, as plain data for the alert and the shadow checks. Never raises; missing data stays None."""
    out = {"stretch": None, "vwap_z": None, "vwap_p2": None, "vwap_m2": None, "rvol": None, "absorbed": None, "adx": None}
    try:
        ks = kalman_stretch(c15)
        if ks:
            out["stretch"] = round(ks[0], 2)
        vb = vwap_bands(m5, session_start(market, now_ts))
        if vb:
            out.update(vwap_z=round(vb["z"], 2), vwap_p2=vb["p2"], vwap_m2=vb["m2"], vwap_weighted=vb["weighted"])
        rv = rvol(c15)
        out["rvol"] = round(rv, 2) if rv is not None else None
        ab = absorption(c15)
        out["absorbed"] = ab["absorbed"] if ab else None
        ax = adx(c15)
        out["adx"] = round(ax[0], 1) if ax else None
    except Exception:                                              # noqa: BLE001
        pass
    return out
