"""Add-on strategy engines (Wyckoff, Volume Profile, VWAP anchored / deviation, Breakout & Retest, Momentum, Ichimoku, Volatility).

Every engine is a pure function of CLOSED candles (oldest first; the caller removes the forming bar) and returns the same small dict:
  {engine, available, side ('buy'|'sell'|None), state, strength (0..1), reason, tf, formed_ts, detail}
available=False means "no valid reading" (missing / stale / unusable data): such an engine is NEUTRAL, never a confirmation.
None of them can give an entry on its own: they are evidence for strategy_selector / the evidence ledger. Existing code is reused, not copied:
indicators (VWAP, ADX, RSI, MACD), indicators_quant.rsi_divergence, trend_strategies.volume_profile, volatility_engine.regime, structure.
Thresholds are estimates for an observation phase, not tuned on results."""
import os
from statistics import median

import indicators
import indicators_quant
import regime_classifier as rc
import structure


def _out(engine, available, side=None, state="NONE", strength=0.0, reason="", tf="M15", formed_ts=None, **detail):
    return {"engine": engine, "available": bool(available), "side": side if available else None, "state": state, "strength": round(float(strength), 2),
            "reason": reason, "tf": tf, "formed_ts": formed_ts, "detail": detail}


def _unavailable(engine, why, tf="M15"):
    return _out(engine, False, None, "UNAVAILABLE", 0.0, why, tf)


def _ts(bar):
    try:
        return int(bar["time"].timestamp())
    except Exception:                                              # noqa: BLE001
        return None


def _atr(bars):
    a = rc._atr_list(bars)
    return a[-1] if a else None


# ------------------------------------------------------------------------------------------------------------------------ A. Wyckoff
def wyckoff(bars):
    """Accumulation / Distribution inside a base range: Spring, Upthrust, SOS, SOW, LPS, LPSY. COMPLETE = trap + break + last point of support/supply seen
    in that order; PROBABLE = only the trap or only the break. FAILED = price closed back through the trap level after the break. Closed bars only."""
    if len(bars) < 130:
        return _unavailable("wyckoff", f"needs 130 closed candles, has {len(bars)}")
    atr = _atr(bars)
    if not atr:
        return _unavailable("wyckoff", "ATR unavailable")
    base = bars[-70:-5]
    S0, R0 = min(b["low"] for b in base[:40]), max(b["high"] for b in base[:40])
    height = (R0 - S0) / atr
    if not 1.5 <= height <= 6.0:
        return _out("wyckoff", True, None, "NO_RANGE", 0.0, f"no trading range ({height:.1f} ATR high; needs 1.5-6)")
    ev = []                                                        # (kind, absolute index)
    off = len(bars) - 70
    for j in range(40, 65):
        b = base[j]
        i = off + j
        if b["low"] < S0 and b["close"] > S0 and S0 - b["low"] <= atr:
            ev.append(("SPRING", i))
        if b["high"] > R0 and b["close"] < R0 and b["high"] - R0 <= atr:
            ev.append(("UPTHRUST", i))
    first = off + 40
    for i in range(first, len(bars)):
        b = bars[i]
        prev_c = bars[i - 1]["close"]
        if b["close"] > R0 + 0.1 * atr and prev_c <= R0 + 0.1 * atr and (b["high"] - b["low"]) >= 1.1 * atr:       # the FIRST big close beyond the range
            ev.append(("SOS", i))
        if b["close"] < S0 - 0.1 * atr and prev_c >= S0 - 0.1 * atr and (b["high"] - b["low"]) >= 1.1 * atr:
            ev.append(("SOW", i))
    ev.sort(key=lambda e: e[1])
    kinds = [k for k, _ in ev]
    sos = next((i for k, i in ev if k == "SOS"), None)
    sow = next((i for k, i in ev if k == "SOW"), None)
    if sos is not None:
        for i in range(sos + 1, len(bars)):
            if bars[i]["low"] <= R0 + 0.5 * atr and bars[i]["low"] >= R0 - 0.5 * atr and bars[i]["close"] > R0:
                ev.append(("LPS", i))
                break
    if sow is not None:
        for i in range(sow + 1, len(bars)):
            if bars[i]["high"] >= S0 - 0.5 * atr and bars[i]["high"] <= S0 + 0.5 * atr and bars[i]["close"] < S0:
                ev.append(("LPSY", i))
                break
    ev.sort(key=lambda e: e[1])
    names = [k for k, _ in ev]
    detail = {"support": S0, "resistance": R0, "events": [(k, _ts(bars[i])) for k, i in ev]}
    if not ev:
        return _out("wyckoff", True, None, "RANGE_NO_EVENT", 0.0, "a range exists but no spring / upthrust / SOS / SOW yet", **detail)
    buy_ev = [e for e in ev if e[0] in ("SPRING", "SOS", "LPS")]
    sell_ev = [e for e in ev if e[0] in ("UPTHRUST", "SOW", "LPSY")]
    last = ev[-1]
    if buy_ev and sell_ev and abs(buy_ev[-1][1] - sell_ev[-1][1]) < 8:
        return _out("wyckoff", True, None, "CONFLICT", 0.0, "accumulation and distribution events are mixed", **detail)
    if buy_ev and bars[-1]["close"] < S0 - 0.1 * atr:
        return _out("wyckoff", True, None, "FAILED", 0.0, "price closed back below the support after bullish events: accumulation failed", **detail)
    if sell_ev and bars[-1]["close"] > R0 + 0.1 * atr:
        return _out("wyckoff", True, None, "FAILED", 0.0, "price closed back above the resistance after bearish events: distribution failed", **detail)
    side = "buy" if last[0] in ("SPRING", "SOS", "LPS") else "sell"
    mine = buy_ev if side == "buy" else sell_ev
    order = ["SPRING", "SOS", "LPS"] if side == "buy" else ["UPTHRUST", "SOW", "LPSY"]
    got = [k for k, _ in mine]
    seq = [got.index(k) if k in got else None for k in order]
    complete = None not in seq and seq == sorted(seq)
    phase = "ACCUMULATION" if side == "buy" else "DISTRIBUTION"
    if complete:
        return _out("wyckoff", True, side, f"{phase}_COMPLETE", 1.0, f"{'/'.join(order)} seen in order", formed_ts=_ts(bars[last[1]]), **detail)
    return _out("wyckoff", True, side, f"{phase}_PROBABLE", 0.5, f"only {', '.join(got)} seen (not the full sequence)", formed_ts=_ts(bars[last[1]]), **detail)


# ------------------------------------------------------------------------------------------------------------------------ B. Volume Profile
def volume_source(market, bars):
    """(ok, kind, why). Forex tick volume is NOT central traded volume: unusable unless VP_ALLOW_TICK_VOLUME=1 (then labelled a proxy)."""
    if not bars:
        return False, "none", "no candles"
    have = sum(1 for b in bars if float(b.get("volume") or 0) > 0) / len(bars)
    if have < 0.8:
        return False, "none", f"only {have:.0%} of the candles carry volume"
    k = rc.market_class(market)
    if k == "forex":
        if os.environ.get("VP_ALLOW_TICK_VOLUME") == "1":
            return True, "tick_proxy", "forex tick volume (a proxy, not centralised volume) - allowed by VP_ALLOW_TICK_VOLUME=1"
        return False, "tick", "forex volume is tick volume, not centralised traded volume: Volume Profile switched off for this market"
    return True, {"gold": "futures_or_cfd", "index": "futures_or_cfd", "crypto": "exchange"}[k], ""


def volume_profile_view(market, bars, nbins=50):
    """POC / VAH / VAL (trend_strategies.volume_profile) + HVN / LVN from the same kind of histogram, and where the last close sits. Unavailable without valid volume."""
    ok, kind, why = volume_source(market, bars[-96:])
    if not ok:
        return _unavailable("volume_profile", why)
    if len(bars) < 100:
        return _unavailable("volume_profile", f"needs 100 closed candles, has {len(bars)}")
    import trend_strategies
    seg = bars[-97:-1]                                             # the previous 96 closed bars form the profile; the last closed bar is judged against it
    prof = trend_strategies.volume_profile(seg, nbins)
    if not prof:
        return _unavailable("volume_profile", "flat range or no volume in the window")
    poc, vah, val = prof
    lo, hi = min(b["low"] for b in seg), max(b["high"] for b in seg)
    step = (hi - lo) / nbins
    h = [0.0] * nbins
    for b in seg:
        v = float(b.get("volume") or 0)
        i0, i1 = min(int((b["low"] - lo) / step), nbins - 1), min(int((b["high"] - lo) / step), nbins - 1)
        for i in range(i0, i1 + 1):
            h[i] += v / (i1 - i0 + 1)
    avg = sum(h) / nbins
    hvn = [round(lo + (i + .5) * step, 6) for i in range(1, nbins - 1) if h[i] > 1.5 * avg and h[i] >= h[i - 1] and h[i] >= h[i + 1]]
    lvn = [round(lo + (i + .5) * step, 6) for i in range(1, nbins - 1) if h[i] < 0.5 * avg and h[i] <= h[i - 1] and h[i] <= h[i + 1]]
    last, prev = bars[-1]["close"], bars[-2]["close"]
    detail = {"poc": poc, "vah": vah, "val": val, "hvn": hvn[:4], "lvn": lvn[:4], "volume_kind": kind}
    side, state, reason, strength = None, "INSIDE_VALUE", "price inside the value area", 0.0
    if prev < val and val <= last <= vah and bars[-1]["close"] > bars[-1]["open"]:
        side, state, reason, strength = "buy", "REJECT_VAL", "closed back inside the value area from below (mean reversion to the POC)", 0.6
    elif prev > vah and val <= last <= vah and bars[-1]["close"] < bars[-1]["open"]:
        side, state, reason, strength = "sell", "REJECT_VAH", "closed back inside the value area from above (mean reversion to the POC)", 0.6
    elif last > vah and prev > vah:
        side, state, reason, strength = "buy", "ACCEPTED_ABOVE", "two closes above the value area (acceptance)", 0.4
    elif last < val and prev < val:
        side, state, reason, strength = "sell", "ACCEPTED_BELOW", "two closes below the value area (acceptance)", 0.4
    return _out("volume_profile", True, side, state, strength, reason, formed_ts=_ts(bars[-1]), **detail) | {"volume_kind": kind}


# ------------------------------------------------------------------------------------------------------------------------ C. VWAP
def vwap_view(market, bars, now_ts, anchor_k=3):
    """Session VWAP (indicators.session_start / vwap_bands, the session anchor of the market) + Anchored VWAP from the last confirmed swing + deviation z.
    Equal-weight VWAP (no volume in the feed, or forex tick volume) is reported as such."""
    if len(bars) < 40:
        return _unavailable("vwap", f"needs 40 closed candles, has {len(bars)}")
    start = indicators.session_start(market, now_ts)
    sess = indicators.vwap_bands(bars, start)
    if not sess:
        return _unavailable("vwap", "fewer than 5 candles in the current session (the session VWAP restarts at the session anchor)")
    last = bars[-1]["close"]
    piv = structure.pivots(bars, anchor_k)                         # only pivots that already have k later bars: no unfinished swing
    anchored = None
    if piv:
        i, kind, price = piv[-1]
        av, wtd = indicators.vwap(bars, _ts(bars[i]))
        if av is not None:
            anchored = {"value": av, "anchor": ("swing high" if kind == "H" else "swing low"), "anchor_ts": _ts(bars[i]), "weighted": wtd}
    z = sess["z"]
    above = last > sess["vwap"]
    side, state, strength = ("buy" if above else "sell"), ("ABOVE_VWAP" if above else "BELOW_VWAP"), 0.4
    reason = f"price {'above' if above else 'below'} the session VWAP (z {z:+.1f})"
    if abs(z) >= 2.0:
        side, state, strength = ("sell" if z > 0 else "buy"), "STRETCHED", 0.3                    # a 2-sigma stretch leans back toward VWAP (mean reversion)
        reason = f"price {abs(z):.1f} sigma {'above' if z > 0 else 'below'} the session VWAP: stretched"
    if anchored and ((last > anchored["value"]) != above):
        strength -= 0.2
        reason += "; anchored VWAP disagrees"
    kind = "weighted" if sess["weighted"] and rc.market_class(market) != "forex" else "equal_weight_or_tick"
    return _out("vwap", True, side, state, max(strength, 0.1), reason, formed_ts=_ts(bars[-1]), session_vwap=sess["vwap"], z=round(z, 2), session_start=start,
                anchored=anchored, weighting=kind)


# ------------------------------------------------------------------------------------------------------------------------ D. Breakout & Retest
def breakout_retest(bars):
    """Range formation -> confirmed breakout (closed body beyond the edge) -> retest that holds. A breakout alone is only BREAKOUT_UNCONFIRMED (never an entry
    condition); a close back inside within 5 bars = FAILED_BREAKOUT; a wick beyond the edge that closes inside = FALSE_BREAKOUT."""
    if len(bars) < 60:
        return _unavailable("breakout", f"needs 60 closed candles, has {len(bars)}")
    atr = _atr(bars)
    if not atr:
        return _unavailable("breakout", "ATR unavailable")
    n = len(bars)
    for back in range(1, 7):                                       # the breakout bar may be up to 6 bars old
        bi = n - back
        box = bars[bi - 30:bi]
        hi, lo = max(b["high"] for b in box), min(b["low"] for b in box)
        if (hi - lo) / atr > 4.5 or (hi - lo) / atr < 0.8:
            continue
        th = sum(1 for b in box if b["high"] >= hi - 0.25 * atr)
        tl = sum(1 for b in box if b["low"] <= lo + 0.25 * atr)
        if th < 2 or tl < 2:
            continue                                               # not a formed range: needs two touches of each edge
        b = bars[bi]
        rng = b["high"] - b["low"]
        body = abs(b["close"] - b["open"])
        for side, level, beyond in (("buy", hi, b["close"] > hi + 0.2 * atr), ("sell", lo, b["close"] < lo - 0.2 * atr)):
            if not beyond or rng < 1.0 * atr or body < 0.5 * rng:
                continue
            after = bars[bi + 1:]
            strength = min(1.0, round(rng / atr / 2.0, 2))
            inside = [x for x in after[:5] if (x["close"] < level if side == "buy" else x["close"] > level)]
            d = {"level": level, "range": (lo, hi), "breakout_ts": _ts(b), "strength_atr": round(rng / atr, 2)}
            if inside:
                return _out("breakout", True, None, "FAILED_BREAKOUT", 0.0, "a close back inside the range after the breakout", formed_ts=_ts(b), **d)
            held = [x for x in after if abs((x["low"] if side == "buy" else x["high"]) - level) <= 0.3 * atr and (x["close"] > level if side == "buy" else x["close"] < level)]
            if held:
                return _out("breakout", True, side, "CONFIRMED_RETEST", strength, "breakout held by a retest of the broken edge", formed_ts=_ts(held[0]), **d)
            return _out("breakout", True, side, "BREAKOUT_UNCONFIRMED", min(strength, 0.3), "closed breakout but no retest yet: not a confirmation",
                        formed_ts=_ts(b), **d)
    last = bars[-1]
    box = bars[-31:-1]
    hi, lo = max(b["high"] for b in box), min(b["low"] for b in box)
    if (hi - lo) / atr <= 4.5:
        if (last["high"] > hi and last["close"] < hi) or (last["low"] < lo and last["close"] > lo):
            return _out("breakout", True, None, "FALSE_BREAKOUT", 0.0, "a wick beyond the range edge that closed inside", formed_ts=_ts(last), range=(lo, hi))
        return _out("breakout", True, None, "RANGE", 0.0, f"range {(hi - lo) / atr:.1f} ATR, no breakout", range=(lo, hi))
    return _out("breakout", True, None, "NO_RANGE", 0.0, "no compact range to break")


# ------------------------------------------------------------------------------------------------------------------------ E. Momentum & divergence
def momentum_view(bars):
    """RSI divergence (indicators_quant.rsi_divergence), MACD histogram, momentum shift and momentum exhaustion. Never an entry by itself:
    exhaustion / divergence are cautions against CONTINUING the current move, a shift is a bias."""
    if len(bars) < 60:
        return _unavailable("momentum", f"needs 60 closed candles, has {len(bars)}")
    r = indicators.rsi(bars)
    r_prev = indicators.rsi(bars[:-3])
    hist = []
    for k in (0, 1, 2, 3):
        m = indicators.macd(bars[:len(bars) - k]) if k else indicators.macd(bars)
        hist.append(m[2] if m else None)
    if r is None or r_prev is None or None in hist:
        return _unavailable("momentum", "RSI / MACD need more candles")
    h0, h1, h2, h3 = hist
    div = indicators_quant.rsi_divergence(bars)
    detail = {"rsi": round(r, 1), "macd_hist": h0, "divergence": div["type"] if div else None}
    shift_up = (h3 <= 0 < h0) or (r_prev < 50 <= r and h0 > h1)
    shift_dn = (h3 >= 0 > h0) or (r_prev > 50 >= r and h0 < h1)
    exh_up = r >= 70 and h0 < h1 < h2                                  # still stretched but each histogram bar is smaller
    exh_dn = r <= 30 and h0 > h1 > h2
    if exh_up or (div and div["type"] == "bearish"):
        return _out("momentum", True, "sell", "EXHAUSTION_UP" if exh_up else "DIVERGENCE_BEARISH", 0.4,
                    "upward momentum is fading (caution against buying the extension; not an entry)", formed_ts=_ts(bars[-1]), **detail)
    if exh_dn or (div and div["type"] == "bullish"):
        return _out("momentum", True, "buy", "EXHAUSTION_DOWN" if exh_dn else "DIVERGENCE_BULLISH", 0.4,
                    "downward momentum is fading (caution against selling the extension; not an entry)", formed_ts=_ts(bars[-1]), **detail)
    if shift_up:
        return _out("momentum", True, "buy", "SHIFT_UP", 0.5, "momentum turned up (MACD histogram / RSI 50)", formed_ts=_ts(bars[-1]), **detail)
    if shift_dn:
        return _out("momentum", True, "sell", "SHIFT_DOWN", 0.5, "momentum turned down (MACD histogram / RSI 50)", formed_ts=_ts(bars[-1]), **detail)
    return _out("momentum", True, None, "NEUTRAL", 0.0, "no shift, exhaustion or divergence", formed_ts=_ts(bars[-1]), **detail)


# ------------------------------------------------------------------------------------------------------------------------ F. Ichimoku
def _mid(bars, i, n):
    seg = bars[i - n + 1:i + 1]
    return (max(b["high"] for b in seg) + min(b["low"] for b in seg)) / 2


def ichimoku(bars):
    """Tenkan 9 / Kijun 26 / Senkou B 52, shift 26. NO FUTURE DATA: the cloud over the last bar is the one computed 26 bars ago (A and B taken at index n-1-26),
    the Chikou comparison uses the last close against the close 26 bars back. Helper only (trend alignment)."""
    n = len(bars)
    if n < 52 + 26 + 1:
        return _unavailable("ichimoku", f"needs {52 + 26 + 1} closed candles, has {n}")
    i = n - 1
    tenkan, kijun = _mid(bars, i, 9), _mid(bars, i, 26)
    j = i - 26                                                     # the cloud now = values computed at j and drawn 26 bars forward
    span_a = (_mid(bars, j, 9) + _mid(bars, j, 26)) / 2
    span_b = _mid(bars, j, 52)
    top, bot = max(span_a, span_b), min(span_a, span_b)
    price = bars[-1]["close"]
    chikou_up = price > bars[i - 26]["close"]
    above, below = price > top, price < bot
    bull = [above, tenkan > kijun, chikou_up]
    bear = [below, tenkan < kijun, not chikou_up]
    detail = {"tenkan": tenkan, "kijun": kijun, "kumo": (bot, top), "chikou_vs_price_26": "above" if chikou_up else "below", "cloud_source_index": j}
    if sum(bull) == 3:
        return _out("ichimoku", True, "buy", "ALIGNED_BULL", 0.6, "above the cloud, Tenkan > Kijun, Chikou above price", formed_ts=_ts(bars[-1]), **detail)
    if sum(bear) == 3:
        return _out("ichimoku", True, "sell", "ALIGNED_BEAR", 0.6, "below the cloud, Tenkan < Kijun, Chikou below price", formed_ts=_ts(bars[-1]), **detail)
    return _out("ichimoku", True, None, "MIXED", 0.0, f"no alignment (bull {sum(bull)}/3, bear {sum(bear)}/3; inside the cloud: {not (above or below)})",
                formed_ts=_ts(bars[-1]), **detail)


# ------------------------------------------------------------------------------------------------------------------------ G. Volatility
def volatility_view(bars):
    """ATR, ADX, relative volatility (volatility_engine.regime) and range expansion. Non-directional: it says what kind of market this is, never a side."""
    if len(bars) < 60:
        return _unavailable("volatility", f"needs 60 closed candles, has {len(bars)}")
    import volatility_engine
    rg = volatility_engine.regime(bars)
    a = indicators.adx(bars)
    atr = _atr(bars)
    if rg.get("ratio") is None or a is None or not atr:
        return _unavailable("volatility", "ATR / ADX history missing")
    last3 = bars[-3:]
    expansion = median([(b["high"] - b["low"]) / atr for b in last3])
    state = "EXPANDING" if expansion >= 1.3 else "CONTRACTING" if expansion <= 0.6 else "NORMAL"
    return _out("volatility", True, None, state, 0.0, f"ATR ratio {rg['ratio']}, ADX {a[0]:.0f}, last-3 range {expansion:.2f} ATR", formed_ts=_ts(bars[-1]),
                atr=atr, adx=a[0], relative=rg["ratio"], atr_regime=rg["regime"], range_expansion=round(expansion, 2))


ENGINES = ("wyckoff", "volume_profile", "vwap", "breakout", "momentum", "ichimoku", "volatility")
