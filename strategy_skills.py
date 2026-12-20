"""Trading-skill checks used ONLY by the counter-H1 path of the unified engine (alerts only, nothing here places an order).

A CONFIRMED signal that goes against the H1 trend is allowed, but it has to earn it. Everything below reads facts the main chain already measured
(setup["qx"], the impulse leg, the clock); nothing is recomputed and nothing is invented. A missing fact is reported as a problem, never assumed OK.

    h1_tag(side, h1)                 WITH_H1 / COUNTER_H1 / UNKNOWN
    retest_depth(entry, leg, side)   how deep the retest went into the impulse leg (OTE 0.62-0.79) and the premium / discount half
    counter_trend_problems(main, now_ts, h4_opposes)
                                     the list of reasons a counter-H1 idea is NOT ready (empty = all skill checks passed)
    counter_trend_need(h4_opposes)   the minimum score of the counter-H1 path (85, or 90 when H4 is against the trade as well)

The aligned path keeps its own rule (score >= min_score, default 80); the already-existing AMD / room / premium-discount points of the quant matrix still
count there. Pure Python.
"""
from __future__ import annotations

import os

OTE_LO, OTE_HI = 0.62, 0.79
COUNTER_MIN_RR = 2.0                                                # a counter-H1 entry needs at least this R:R at the final confirmation, whatever MIN_NET_RR says
MIN_ROOM = 1.5                                                      # room to the next liquidity, in multiples of the stop distance


def enabled():
    """COUNTER_TREND_CONFIRM=0 switches the counter-H1 CONFIRMED path off (then an H1 conflict waits, as before)."""
    return os.environ.get("COUNTER_TREND_CONFIRM", "1") != "0"


def counter_trend_need(h4_opposes=False):
    base = float(os.environ.get("COUNTER_TREND_CONFIRM_SCORE") or 85)
    return base + (5.0 if h4_opposes else 0.0)


def h1_tag(side, h1):
    s = str(side).lower()
    want = "up" if s in ("buy", "long") else "down"
    if h1 not in ("up", "down"):
        return "UNKNOWN"
    return "WITH_H1" if h1 == want else "COUNTER_H1"


TAG_TEXT = {"WITH_H1": "with H1", "COUNTER_H1": "COUNTER H1", "UNKNOWN": "H1 unknown"}
TAG_AR = {"WITH_H1": "مع H1", "COUNTER_H1": "عكس H1", "UNKNOWN": "H1 غير معروف"}


def retest_depth(entry, leg, side):
    """Depth of the retest inside the impulse leg: 0 = at the leg's end, 1 = back at its start. ote = 0.62-0.79. zone = premium / discount half.
    ok is False only when the retest sits in the wrong half (BUY in premium, SELL in discount); None when the leg or entry is unknown."""
    try:
        lo, hi = float(leg["low"]), float(leg["high"])
        entry = float(entry)
        if hi <= lo:
            return {"depth": None, "ote": None, "zone": None, "ok": None}
        buy = str(side).lower() in ("buy", "long")
        depth = (hi - entry) / (hi - lo) if buy else (entry - lo) / (hi - lo)
        pos = (entry - lo) / (hi - lo)
        zone = "discount" if pos < 0.5 else "premium"
        ok = (zone == "discount") if buy else (zone == "premium")
        return {"depth": round(depth, 2), "ote": OTE_LO <= depth <= OTE_HI, "zone": zone, "ok": ok}
    except (KeyError, TypeError, ValueError):
        return {"depth": None, "ote": None, "zone": None, "ok": None}


def _qx(main):
    s = main.get("setup") or {}
    return main.get("qx") or s.get("qx") or {}


def counter_trend_problems(main, now_ts, h4_opposes=False):
    """Why a counter-H1 idea is not ready. Needs: a kill zone (London / New York), room >= 1.5x the stop to the next liquidity, the sweep on the right side
    of the Asian range (AMD) when an Asian range exists, and a retest in the right premium / discount half."""
    out = []
    try:
        import protocol_grading
        if protocol_grading.killzone(now_ts)[0] is None:
            out.append("outside the London / New York kill zones (a counter-H1 entry needs one)")
    except Exception:                                              # noqa: BLE001
        out.append("kill zone could not be checked")
    q = _qx(main)
    room = q.get("room")
    if room is None:
        out.append("room to the next liquidity is unknown (needs a clear liquidity target >= %.1fx the stop)" % COUNTER_MIN_RR)
    elif room >= 99:
        out.append("no clear liquidity target ahead (open path): a counter-H1 entry needs a named pool to aim at")
    elif room < COUNTER_MIN_RR:
        out.append("the next liquidity is %.1fx the stop away (a counter-H1 entry needs >= %.1fx)" % (room, COUNTER_MIN_RR))
    try:
        e, sl, tp2 = main.get("entry"), main.get("sl"), main.get("tp2")
        rr = abs(float(tp2) - float(e)) / abs(float(e) - float(sl))
        if rr < COUNTER_MIN_RR:
            out.append("R:R to TP2 is 1:%.1f (a counter-H1 entry needs >= 1:%.1f)" % (rr, COUNTER_MIN_RR))
    except (TypeError, ValueError, ZeroDivisionError):
        out.append("R:R to TP2 could not be computed")
    amd = q.get("amd")
    if isinstance(amd, str) and amd.split("/")[0] in ("manipulation", "distribution") and not amd.endswith("/aligned"):
        out.append("AMD: the Asian range was swept on the wrong side for this direction")
    s = main.get("setup") or {}
    leg = main.get("leg") or s.get("leg")
    d = retest_depth(main.get("entry"), leg, main.get("side")) if leg else {"ok": None}
    if d["ok"] is False:
        out.append(f"retest in the wrong half of the leg ({d['zone']}): a {str(main.get('side')).upper()} needs "
                   f"{'discount' if str(main.get('side')).lower() == 'buy' else 'premium'}")
    return out


# ===================================================================================================================== deterministic skills (alerts only)
# Everything below is pure Python, reads CLOSED candles only (bars[-1] is the last closed one), never raises and never invents a value: a missing fact is None.
SESSIONS_UTC = (("Asia", 0, 7), ("London", 7, 12), ("Overlap", 12, 16), ("NY", 16, 21))     # approximate winter hours; Overlap = London + New York


def session_label(ts):
    """Asia / London / Overlap (London+NY) / NY, or 'Off' (21:00-24:00 UTC). Used as a label and as an input of the AI package."""
    try:
        h = (int(ts) % 86400) // 3600
        for name, a, b in SESSIONS_UTC:
            if a <= h < b:
                return name
    except (TypeError, ValueError):
        pass
    return "Off"


def fvg_scan(bars, lookback=60, min_atr=None):
    """3-candle fair value gaps in the last `lookback` closed bars. Bullish gap: low[i+1] > high[i-1]; bearish: high[i+1] < low[i-1].
    Each gap: dict(side 'buy'|'sell', lo, hi, ce (the 50% line), index, state 'open' | 'mitigated' (price traded into the CE) | 'inverted' (a candle BODY closed
    through the whole gap -> an IFVG, which now acts in the opposite direction), ifvg_side). Newest first."""
    out = []
    try:
        import indicators_quant as _q
        atr = _q.atr14(bars) or 0.0
        floor = atr * (float(os.environ.get("FVG_MIN_ATR") or 0.15) if min_atr is None else min_atr)       # a gap of a few cents is noise, not an imbalance
        n = len(bars)
        start = max(1, n - lookback)
        for i in range(start, n - 1):
            a, c = bars[i - 1], bars[i + 1]
            if float(c["low"]) > float(a["high"]):
                side, lo, hi = "buy", float(a["high"]), float(c["low"])
            elif float(c["high"]) < float(a["low"]):
                side, lo, hi = "sell", float(c["high"]), float(a["low"])
            else:
                continue
            if hi - lo < floor:
                continue
            ce = (lo + hi) / 2
            state = "open"
            for b in bars[i + 2:]:
                cl = float(b["close"])
                if (side == "buy" and cl < lo) or (side == "sell" and cl > hi):
                    state = "inverted"
                    break
                if (side == "buy" and float(b["low"]) <= ce) or (side == "sell" and float(b["high"]) >= ce):
                    state = "mitigated"
            out.append({"side": side, "lo": lo, "hi": hi, "ce": ce, "index": i, "state": state,
                        "ifvg_side": ("sell" if side == "buy" else "buy") if state == "inverted" else None})
    except (KeyError, TypeError, ValueError):
        return []
    return out[::-1]


def structure_view(bars):
    """BOS / CHoCH (= MSS) of the last closed candle, from chart_structure. None when there is not enough structure."""
    try:
        import chart_structure
        s = chart_structure.structure(bars)
        if not s:
            return None
        return dict(s, mss=s["event"] == "CHoCH")
    except Exception:                                              # noqa: BLE001
        return None


def classical_view(bars, side=None, entry=None):
    """Classical school: support / resistance pools, a trendline through the last two swing lows (rising) or highs (falling) with its channel width, and a
    false breakout on the last closed candle (wick beyond the latest swing, body back inside). Missing data -> empty parts."""
    out = {"levels": [], "trendline": None, "false_breakout": None}
    try:
        import chart_structure
        import indicators_quant as q
        atr = q.atr14(bars)
        out["levels"] = [{"price": l["price"], "kind": l["kind"], "strength": l["strength"]} for l in chart_structure.liquidity_levels(bars, atr)]
        pv = [p for p in chart_structure.zigzag(bars, atr) if p["confirmed"]]
        lows, highs = [p for p in pv if p["kind"] == "low"], [p for p in pv if p["kind"] == "high"]
        for pts, kind in ((lows, "support"), (highs, "resistance")):
            if len(pts) >= 2 and pts[-1]["i"] != pts[-2]["i"]:
                a, b = pts[-2], pts[-1]
                slope = (b["price"] - a["price"]) / (b["i"] - a["i"])
                at_now = b["price"] + slope * (len(bars) - 1 - b["i"])
                other = highs if kind == "support" else lows
                width = None
                if other:
                    o = other[-1]
                    width = abs(o["price"] - (a["price"] + slope * (o["i"] - a["i"])))
                if out["trendline"] is None or kind == ("support" if slope > 0 else "resistance"):
                    out["trendline"] = {"kind": kind, "slope": slope, "now": at_now, "channel_width": width, "direction": "up" if slope > 0 else "down"}
        last = bars[-1]
        for p in reversed(pv[:-1] if pv and pv[-1]["i"] >= len(bars) - 1 else pv):
            if p["i"] >= len(bars) - 1:
                continue
            hi, lo, cl, op = float(last["high"]), float(last["low"]), float(last["close"]), float(last["open"])
            if p["kind"] == "high" and hi > p["price"] and cl < p["price"] and max(cl, op) < p["price"]:
                out["false_breakout"] = {"type": "bull_trap", "level": p["price"], "favours": "sell"}
            elif p["kind"] == "low" and lo < p["price"] and cl > p["price"] and min(cl, op) > p["price"]:
                out["false_breakout"] = {"type": "bear_trap", "level": p["price"], "favours": "buy"}
            break
    except Exception:                                              # noqa: BLE001
        pass
    return out


def rsi_state(bars, side=None):
    """RSI(14) on the confirmation candle: value, zone (overbought >= 70 / oversold <= 30 / neutral), divergence, and whether it SUPPORTS or OPPOSES the side
    (a buy into overbought, or against a bearish divergence, opposes)."""
    try:
        import indicators_quant as q
        r = q.rsi([float(b["close"]) for b in bars])
        v = r[-1] if r else None
        if v is None:
            return None
        zone = "overbought" if v >= 70 else "oversold" if v <= 30 else "neutral"
        div = q.rsi_divergence(bars)
        d = div["type"] if div else None
        verdict = None
        if side:
            bad = (side == "buy" and (zone == "overbought" or d == "bearish")) or (side == "sell" and (zone == "oversold" or d == "bullish"))
            good = (side == "buy" and (zone == "oversold" or d == "bullish")) or (side == "sell" and (zone == "overbought" or d == "bearish"))
            verdict = "opposes" if bad else "supports" if good else "neutral"
        return {"value": round(v, 1), "zone": zone, "divergence": d, "verdict": verdict}
    except Exception:                                              # noqa: BLE001
        return None


def practical_rr(entry, sl, tp):
    """Practical R:R = distance to the target over the stop distance (None when a number is missing). The practical floor is MIN_PRACTICAL_RR (1.5)."""
    try:
        risk = abs(float(entry) - float(sl))
        return abs(float(tp) - float(entry)) / risk if risk else None
    except (TypeError, ValueError):
        return None


def min_rr():
    """ONE R:R floor for the whole bot: the MIN_NET_RR setting (default 2.0), the same number unified_engine.min_net_rr() uses for the confirmation. Lowering it
    (e.g. MIN_NET_RR=1.5) lowers both together; nothing can pass here and fail there."""
    try:
        return float(os.environ.get("MIN_NET_RR") or 2.0)
    except ValueError:
        return 2.0


MIN_PRACTICAL_RR = 1.5                                              # kept only as the documented old value; use min_rr()


def confluence_verdict(score, counter_trend, rr, news_blocked=False, h4_opposes=False):
    """The unified rule in one place: Aligned >= 75, Counter-Trend >= 85 (90 when H4 also opposes) with the warning, practical R:R >= min_rr() (MIN_NET_RR, default 2.0, the same floor as the confirmation).
    Returns (ok, [codes]) with codes from LOW_SCORE / COUNTER_H1_GATED / LOW_RR / NEWS_BLOCK."""
    codes = []
    need = counter_trend_need(h4_opposes) if counter_trend else int(os.environ.get("CONFIRM_MIN_SCORE") or 75)
    if score is None or score < need:
        codes.append("COUNTER_H1_GATED" if counter_trend else "LOW_SCORE")
    if rr is None or rr < (max(min_rr(), COUNTER_MIN_RR) if counter_trend else min_rr()):
        codes.append("LOW_RR")
    if news_blocked:
        codes.append("NEWS_BLOCK")
    return (not codes), codes


COUNTER_WARNING_AR = "عكس H1 - مخاطرة مخفّفة"


def ai_input_package(market, side, bars, now_ts, entry=None, sl=None, tp=None, score=None, counter_trend=False, news=None):
    """The free local AI's input: everything the engine, the indicators and the skills measured, as one plain dict. A missing part is None, never invented.
    ai_review turns it into a verdict; with no network and no key it still answers (status 'local')."""
    side = side if side in ("buy", "sell") else None
    gaps = fvg_scan(bars) if bars else []
    return {
        "market": market, "side": side, "session": session_label(now_ts), "score": score, "counter_trend": bool(counter_trend),
        "warning": COUNTER_WARNING_AR if counter_trend else "",
        "rr": practical_rr(entry, sl, tp), "structure": structure_view(bars) if bars else None,
        "fvg": [g for g in gaps if g["state"] != "mitigated"][:3], "classical": classical_view(bars, side, entry) if bars else None,
        "rsi": rsi_state(bars, side) if bars else None, "news": news, "status": "local",
    }
