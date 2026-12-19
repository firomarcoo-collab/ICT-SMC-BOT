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
        out.append("room to the next liquidity is unknown (needs >= %.1fx the stop)" % MIN_ROOM)
    elif room < MIN_ROOM:
        out.append("room to the next liquidity is %.1fx the stop (needs >= %.1fx)" % (room, MIN_ROOM))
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
