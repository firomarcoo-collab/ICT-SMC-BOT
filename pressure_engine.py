"""BUY / SELL PRESSURE (phase F, analysis only: a bias, never an entry confirmation - `can_confirm_alone` is always False).

Two scores 0-100 (BUY_PRESSURE_SCORE, SELL_PRESSURE_SCORE), the trend strength, the momentum state, RSI divergences and a bias label.
REUSES indicators.rsi / macd / ema / adx / rvol, indicators_quant.rsi / session_vwap, trend_strategies.stoch_rsi, structure.pivots, volume_intelligence.
Correlated indicators are NOT added up. Five FAMILIES each give one reading from -1 (bearish) to +1 (bullish):
  oscillators   RSI(14) and Stochastic RSI (both derived from the same closes): their mean, halved when both are exhausted (RSI > 75 and StochRSI > 85, or mirrored)
  trend_ma      EMA 20/50/200 stack and MACD (MACD is built from EMAs): 0.6 EMA + 0.4 MACD line side (the histogram only feeds the momentum state)
  directional   +DI / -DI direction scaled by ADX / 30
  volume        candle-direction volume imbalance (a proxy), only when volume_intelligence says the volume is usable; otherwise the family is left out
  vwap          close against the session VWAP in sigma (above = bullish), the same VWAP the quant matrix uses
Buy score = 100 x sum(weight x max(reading, 0)) / sum(weights of the families that exist); sell score likewise with max(-reading, 0).
Weights 25 / 25 / 20 / 15 / 15 and the thresholds are first-observation estimates, not tuned on results. UNVERIFIED with fewer than 3 families.
Closed candles only. Any error returns UNVERIFIED."""
from __future__ import annotations

import indicators
import indicators_quant as iq
import structure
import trend_strategies
import volume_intelligence

WEIGHTS = {"oscillators": 25, "trend_ma": 25, "directional": 20, "volume": 15, "vwap": 15}
MIN_BARS, MIN_FAMILIES = 60, 3
BIAS_MIN, BIAS_GAP, STRONG_MIN, STRONG_GAP, CONFLICT_BOTH = 55, 20, 70, 40, 40
LABELS = ("STRONG_BUY_BIAS", "BUY_BIAS", "NEUTRAL", "SELL_BIAS", "STRONG_SELL_BIAS", "CONFLICT", "UNVERIFIED")


def _clip(x, lo=-1.0, hi=1.0):
    return max(lo, min(hi, x))


def _divergence(bars, rsis, k=2):
    """'bullish' (price lower low, RSI higher low), 'bearish' (price higher high, RSI lower high) or None, on the last two CONFIRMED swing pivots."""
    pv = structure.pivots(bars, k)
    lows, highs = [p for p in pv if p[1] == "L"][-2:], [p for p in pv if p[1] == "H"][-2:]
    if len(lows) == 2 and rsis[lows[0][0]] is not None and rsis[lows[1][0]] is not None and lows[1][2] < lows[0][2] and rsis[lows[1][0]] > rsis[lows[0][0]]:
        return "bullish"
    if len(highs) == 2 and rsis[highs[0][0]] is not None and rsis[highs[1][0]] is not None and highs[1][2] > highs[0][2] and rsis[highs[1][0]] < rsis[highs[0][0]]:
        return "bearish"
    return None


def bias_label(b, s):
    return ("CONFLICT" if b >= CONFLICT_BOTH and s >= CONFLICT_BOTH else
            "STRONG_BUY_BIAS" if b >= STRONG_MIN and b - s >= STRONG_GAP else "BUY_BIAS" if b >= BIAS_MIN and b - s >= BIAS_GAP else
            "STRONG_SELL_BIAS" if s >= STRONG_MIN and s - b >= STRONG_GAP else "SELL_BIAS" if s >= BIAS_MIN and s - b >= BIAS_GAP else "NEUTRAL")


def analyse(market, bars_by_tf, now_ts=None, source_name=None):
    out = {"market": market, "bias": "UNVERIFIED", "buy_score": None, "sell_score": None, "trend_strength": None, "adx": None, "momentum": "UNVERIFIED",
           "divergence": None, "families": {}, "missing": [], "why": "", "can_confirm_alone": False}
    try:
        bars = list(bars_by_tf.get("m15") or [])
        if len(bars) < MIN_BARS:
            out["why"] = f"{len(bars)} closed M15 candles (need {MIN_BARS})"
            return out
        closes = [b["close"] for b in bars]
        fam = {}
        rsis = iq.rsi(closes)
        r = rsis[-1]
        k_list, _ = trend_strategies.stoch_rsi(bars)
        sk = k_list[-1] if k_list else None
        osc = [x for x in (None if r is None else _clip((r - 50) / 25), None if sk is None else _clip((sk - 50) / 40)) if x is not None]
        if osc:
            c = sum(osc) / len(osc)
            if r is not None and sk is not None and ((r > 75 and sk > 85) or (r < 25 and sk < 15)):
                c *= 0.5                                                  # both oscillators exhausted: the push is likely to fade, the reading is halved
            fam["oscillators"] = round(c, 3)
        e20, e50 = indicators.ema(closes, 20)[-1], indicators.ema(closes, 50)[-1]
        if len(closes) >= 200:
            e200 = indicators.ema(closes, 200)[-1]
            stack = 1.0 if e20 > e50 > e200 else -1.0 if e20 < e50 < e200 else 0.0
        else:
            stack = 1.0 if e20 > e50 and closes[-1] > e50 else -1.0 if e20 < e50 and closes[-1] < e50 else 0.0
        m = indicators.macd(bars)
        msign = 0.0 if not m else 1.0 if m[0] > 0 else -1.0 if m[0] < 0 else 0.0           # the MACD LINE gives the trend side; its histogram (acceleration) goes to the momentum state
        fam["trend_ma"] = round(0.6 * stack + 0.4 * msign, 3)
        a = indicators.adx(bars)
        if a:
            adx, pdi, mdi = a
            fam["directional"] = round(_clip((pdi - mdi) / max(pdi + mdi, 1e-9)) * min(1.0, adx / 30.0), 3)
            out["adx"], out["trend_strength"] = round(adx, 1), ("strong" if adx >= 30 else "normal" if adx >= 20 else "weak")
        vol = volume_intelligence.analyse(market, bars_by_tf, source_name)
        if vol.get("usable") and vol["metrics"].get("imbalance_proxy") is not None:
            rv = vol["metrics"].get("rvol")
            fam["volume"] = round(_clip(vol["metrics"]["imbalance_proxy"]) * (1.0 if (rv or 0) >= 1.0 else 0.5), 3)
        if now_ts is not None:
            vb = iq.session_vwap(bars, now_ts, market)
            if vb:
                fam["vwap"] = round(_clip(vb["z"] / 2.0), 3)
        out["families"] = fam
        out["missing"] = [f for f in WEIGHTS if f not in fam]
        if len(fam) < MIN_FAMILIES:
            out["why"] = f"only {len(fam)} indicator families available (need {MIN_FAMILIES}): missing {', '.join(out['missing'])}"
            return out
        wsum = sum(WEIGHTS[f] for f in fam)
        out["buy_score"] = round(100 * sum(WEIGHTS[f] * max(v, 0) for f, v in fam.items()) / wsum, 1)
        out["sell_score"] = round(100 * sum(WEIGHTS[f] * max(-v, 0) for f, v in fam.items()) / wsum, 1)
        b, s = out["buy_score"], out["sell_score"]
        out["bias"] = bias_label(b, s)
        if m:
            hist, prev = m[2], m[3]
            out["momentum"] = ("FLAT" if hist == 0 else "BULLISH_ACCELERATING" if hist > 0 and hist > prev else "BULLISH_FADING" if hist > 0 else
                               "BEARISH_ACCELERATING" if hist < prev else "BEARISH_FADING")
        out["divergence"] = _divergence(bars, rsis)
        return out
    except Exception as e:                                           # noqa: BLE001
        out["bias"], out["why"] = "UNVERIFIED", f"error: {type(e).__name__}"
        return out


def line(res):
    if res.get("buy_score") is None:
        return f"Pressure UNVERIFIED: {res.get('why')}"
    return (f"Pressure {res['bias']} | Buy {res['buy_score']:.0f} Sell {res['sell_score']:.0f} | trend {res['trend_strength']} (ADX {res['adx']}) | {res['momentum']}"
            + (f" | {res['divergence']} divergence" if res.get("divergence") else "") + " | analysis only")
