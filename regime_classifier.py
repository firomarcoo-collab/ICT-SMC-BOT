"""Market Regime Classifier: TRENDING / RANGING / BREAKOUT / HIGH_VOLATILITY / TRANSITIONAL / UNCLEAR.

Context only: it never produces a trade signal and never decides an entry. It needs several independent readings to agree (ADX + efficiency ratio +
structure + ATR behaviour) and says UNCLEAR when the data is thin. It reuses indicators.adx and structure.structure_events (nothing is re-implemented).
Closed candles only (the caller passes closed bars). The numbers below are estimates for a first observation phase, not tuned on results."""
import os
from statistics import median

import indicators
import structure

REGIMES = ("TRENDING", "RANGING", "BREAKOUT", "HIGH_VOLATILITY", "TRANSITIONAL", "UNCLEAR")
MIN_BARS = 80                                                      # ADX 2*14+1, a 30-bar efficiency window and a 40-bar range need history

# per market class: ATR ratio that means HIGH_VOLATILITY, ADX that means a trend / a range. Crypto is noisier, gold/indices/FX differ.
CLASS_PARAMS = {"forex": {"vol_hi": 1.8, "adx_trend": 25.0, "adx_range": 20.0},
                "gold": {"vol_hi": 1.8, "adx_trend": 25.0, "adx_range": 20.0},
                "index": {"vol_hi": 1.9, "adx_trend": 25.0, "adx_range": 20.0},
                "crypto": {"vol_hi": 2.3, "adx_trend": 22.0, "adx_range": 18.0}}


def market_class(market):
    m = str(market or "").upper()
    if m.startswith("BTC") or m.endswith("USDT"):
        return "crypto"
    if m.startswith("XAU"):
        return "gold"
    if m in ("US100", "NAS100", "US30", "DAX40", "US500", "SPX500"):
        return "index"
    return "forex"


def _atr_list(bars, period=14):
    out, prev = [], None
    tr = []
    for i, b in enumerate(bars):
        pc = bars[i - 1]["close"] if i else b["close"]
        tr.append(max(b["high"] - b["low"], abs(b["high"] - pc), abs(b["low"] - pc)))
    if len(tr) < period:
        return []
    a = sum(tr[:period]) / period
    out = [a]
    for x in tr[period:]:
        a = (a * (period - 1) + x) / period
        out.append(a)
    return out                                                     # out[j] is the ATR at bar index period-1+j


def data_quality(bars, step_s=900):
    """0..1: enough candles, no big holes in the time axis, volume present (reported separately)."""
    if not bars:
        return 0.0, {"bars": 0, "gaps": 0, "volume": False}
    n = len(bars)
    gaps = 0
    try:
        ts = [int(b["time"].timestamp()) for b in bars]
        gaps = sum(1 for a, b in zip(ts, ts[1:]) if b - a > 3 * step_s and (b - a) < 36 * 3600)     # weekend / session breaks are not holes
    except Exception:                                              # noqa: BLE001
        gaps = 0
    vol = sum(1 for b in bars if float(b.get("volume") or 0) > 0) / n >= 0.8
    q = min(1.0, n / (MIN_BARS * 1.5)) * (1.0 if gaps <= max(2, n // 40) else 0.6)
    return round(q, 2), {"bars": n, "gaps": gaps, "volume": vol}


def classify(market, bars, h1=None, step_s=900):
    """{'regime','confidence','reasons':[...],'data_quality','quality_detail','metrics',...}. bars: closed M15 candles, oldest first."""
    out = {"regime": "UNCLEAR", "confidence": 0.0, "reasons": [], "data_quality": 0.0, "quality_detail": {}, "metrics": {}, "market": market,
           "klass": market_class(market)}
    q, qd = data_quality(bars, step_s)
    out["data_quality"], out["quality_detail"] = q, qd
    if not bars or len(bars) < MIN_BARS:
        out["reasons"].append(f"not enough closed candles ({len(bars or [])} < {MIN_BARS}): classification refused")
        return out
    if q < 0.5:
        out["reasons"].append(f"data quality {q} too low: classification refused")
        return out
    p = CLASS_PARAMS[out["klass"]]
    try:
        atrs = _atr_list(bars)
        atr = atrs[-1]
        normal = median(atrs[-96:]) if len(atrs) >= 20 else None
        ratio = atr / normal if normal else None
        adx_r = indicators.adx(bars)
        adx, pdi, mdi = adx_r if adx_r else (None, None, None)
        adx_prev = (indicators.adx(bars[:-5]) or (None,))[0]
        w = bars[-31:]
        path = sum(abs(b["close"] - a["close"]) for a, b in zip(w, w[1:]))
        er = abs(w[-1]["close"] - w[0]["close"]) / path if path else 0.0          # Kaufman efficiency ratio: 1 = a straight line
        box = bars[-41:-1]
        hi, lo = max(b["high"] for b in box), min(b["low"] for b in box)
        box_atr = (hi - lo) / atr if atr else None
        ev = structure.structure_events(bars)
        trend = structure.current_trend(ev) if ev else None
        last = bars[-1]
        rng_last = (last["high"] - last["low"]) / atr if atr else 0.0
        prior = bars[-31:-3]
        phi, plo = max(b["high"] for b in prior), min(b["low"] for b in prior)
        pbox_atr = (phi - plo) / atr if atr else None
        up_brk = last["close"] > phi + 0.25 * atr
        dn_brk = last["close"] < plo - 0.25 * atr
    except Exception as e:                                         # noqa: BLE001
        out["reasons"].append(f"calculation failed: {type(e).__name__}")
        return out
    if adx is None or ratio is None or box_atr is None:
        out["reasons"].append("ADX / ATR history missing: classification refused")
        return out
    out["metrics"] = {"atr": round(atr, 6), "atr_ratio": round(ratio, 2), "adx": round(adx, 1), "di": "up" if pdi > mdi else "down", "efficiency": round(er, 2),
                      "box_atr": round(box_atr, 1), "structure": trend, "range_last_atr": round(rng_last, 2)}
    di_dir = "up" if pdi > mdi else "down"
    reasons = []
    if ratio >= p["vol_hi"]:
        out.update(regime="HIGH_VOLATILITY", confidence=min(1.0, 0.5 + (ratio - p["vol_hi"]) / 2))
        reasons.append(f"ATR {ratio:.2f}x its normal (limit {p['vol_hi']})")
    elif (up_brk or dn_brk) and rng_last >= 1.2 and pbox_atr is not None and pbox_atr <= 5.0:
        out.update(regime="BREAKOUT", confidence=0.7)
        reasons.append(f"close {'above' if up_brk else 'below'} the prior {pbox_atr:.1f} ATR range with a {rng_last:.1f} ATR candle")
    else:
        opposed = trend in ("up", "down") and trend != di_dir          # market structure running against the DI direction
        votes_trend = [adx >= p["adx_trend"], er >= 0.30, trend in ("up", "down") and trend == di_dir]
        if votes_trend[0] and votes_trend[1] and not opposed:          # strength (ADX) and efficiency agree and structure does not contradict
            out.update(regime="TRENDING", confidence=round(0.67 + 0.33 * votes_trend[2], 2))
            reasons.append(f"ADX {adx:.0f}, efficiency {er:.2f}, structure {trend}, DI {di_dir}")
        elif er < 0.25 and box_atr <= 5.0 and adx < p["adx_trend"] + 10:
            out.update(regime="RANGING", confidence=round(0.67 + 0.33 * (adx < p["adx_range"]), 2))
            reasons.append(f"efficiency {er:.2f} (choppy), {box_atr:.1f} ATR box, ADX {adx:.0f}")
        elif (p["adx_range"] <= adx < p["adx_trend"]) or (adx_prev is not None and adx_prev >= p["adx_trend"] > adx) or sum(votes_trend) == 1:
            out.update(regime="TRANSITIONAL", confidence=0.5)
            reasons.append(f"ADX {adx:.0f} between the range and trend limits or falling; readings disagree")
        else:
            out["reasons"].append("the readings conflict: no regime")
            reasons.append(f"trend votes {sum(votes_trend)}/3 (structure {trend} vs DI {di_dir}), efficiency {er:.2f}, box {box_atr:.1f} ATR")
    out["confidence"] = round(out["confidence"] * q, 2)
    out["reasons"] += reasons
    if h1:                                                         # an H1 context line only; the regime itself comes from M15
        try:
            a1 = indicators.adx(h1)
            if a1:
                out["metrics"]["h1_adx"] = round(a1[0], 1)
        except Exception:                                          # noqa: BLE001
            pass
    return out


def mode_on():
    return os.environ.get("ADDONS_MODE", "off").lower() in ("observe", "enforce")
