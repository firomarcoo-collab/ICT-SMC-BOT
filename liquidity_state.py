"""LIQUIDITY SWEEP STATES (phase D, analysis only: it never confirms an entry).

A level being traded through is NOT a confirmed sweep. Each liquidity level (structure.liquidity_levels: EQH / EQL / PDH / PDL / PWH / PWL / Asian and
session highs and lows, internal or external) goes through a state machine on CLOSED candles:
  LIQUIDITY_APPROACH  untouched, the last close is within 1 ATR of it
  RECLAIM_PENDING     price traded beyond the level and has not closed back inside yet (waits at most RECLAIM_BARS candles)
  LIQUIDITY_TAKEN     it closed back inside, but rejection / displacement / structure break are not all there yet (the missing ones are listed)
  SWEEP_CONFIRMED     level existed before the move + real overrun + close back inside (reclaim) + rejection + displacement + CHoCH/MSS against the sweep
  SWEEP_FAILED        no reclaim in time, two closes 0.5 ATR beyond (acceptance = a breakout), or the confirmations never completed
All four confirmations are required (the strictest model; there is no switch to relax it). The levels are built from the candles BEFORE the candidate
candle, so nothing is looked ahead. Pure Python; any error returns an empty result."""
from __future__ import annotations

import indicators_quant as iq
import structure

STATES = ("LIQUIDITY_APPROACH", "RECLAIM_PENDING", "LIQUIDITY_TAKEN", "SWEEP_CONFIRMED", "SWEEP_FAILED")
RECLAIM_BARS, CONFIRM_BARS, LOOKBACK_BARS = 6, 8, 30
APPROACH_ATR, ACCEPT_ATR, MIN_OVERRUN_ATR, WICK_FRAC, DISP_BODY_ATR = 1.0, 0.5, 0.05, 0.40, 1.0


def classify(bars, level, taken_idx, atr):
    """State of ONE level that was first traded beyond at bar `taken_idx`. bars = closed candles up to now (oldest first)."""
    typ, price, last = level["type"], level["price"], len(bars) - 1
    bsl = typ == "BSL"
    side = "sell" if bsl else "buy"                                   # the trade a confirmed sweep of this level would support
    inside = (lambda b: b["close"] < price) if bsl else (lambda b: b["close"] > price)
    beyond_atr = (lambda b: b["close"] > price + ACCEPT_ATR * atr) if bsl else (lambda b: b["close"] < price - ACCEPT_ATR * atr)
    sb = bars[taken_idx]
    overrun = ((sb["high"] - price) if bsl else (price - sb["low"])) / atr
    out = {"name": level["name"], "type": typ, "price": price, "scope": level.get("scope"), "side": side, "taken_idx": taken_idx, "overrun_atr": round(overrun, 2),
           "checks": {"overrun": overrun >= MIN_OVERRUN_ATR, "reclaim": False, "rejection": False, "displacement": False, "structure": False}, "missing": []}
    window = bars[taken_idx:taken_idx + RECLAIM_BARS + 1]
    r = next((taken_idx + j for j, b in enumerate(window) if inside(b)), None)
    if r is None:
        accepted = sum(1 for b in bars[taken_idx:] if beyond_atr(b)) >= 2
        out["state"] = "SWEEP_FAILED" if accepted or last - taken_idx >= RECLAIM_BARS else "RECLAIM_PENDING"
        out["missing"] = ["reclaim close"]
        out["reason"] = "two closes beyond the level: acceptance, not a sweep" if accepted else ("no close back inside in time" if out["state"] == "SWEEP_FAILED"
                                                                                                   else "price is still beyond the level: waiting for a close back inside")
        return out
    out["checks"]["reclaim"] = True
    rng = (sb["high"] - sb["low"]) or 1e-12
    wick = ((sb["high"] - max(sb["open"], sb["close"])) if bsl else (min(sb["open"], sb["close"]) - sb["low"])) / rng
    rb = bars[r]
    out["checks"]["rejection"] = wick >= WICK_FRAC or ((rb["close"] < rb["open"]) if bsl else (rb["close"] > rb["open"]))
    want = "bear" if bsl else "bull"                                  # the structure break that follows a real sweep goes against it
    ev = [e for e in structure.structure_events(bars[:last + 1]) if e["idx"] >= taken_idx and e["side"] == want]
    ev = ev[0] if ev else None
    out["checks"]["structure"] = bool(ev and (ev["type"] == "CHoCH" or ev.get("mss")))
    out["checks"]["displacement"] = bool(ev and ev.get("displacement")) or any(
        (b["open"] - b["close"] if bsl else b["close"] - b["open"]) >= DISP_BODY_ATR * atr for b in bars[r:r + 4])
    out["missing"] = [k for k in ("rejection", "displacement", "structure") if not out["checks"][k]]
    if not out["missing"] and out["checks"]["overrun"]:
        out["state"], out["reason"] = "SWEEP_CONFIRMED", "level taken, reclaimed, rejected, displaced and the structure broke against it"
    elif last - r > CONFIRM_BARS:
        out["state"], out["reason"] = "SWEEP_FAILED", "reclaimed but the confirmations never completed: " + ", ".join(out["missing"] or ["overrun too small"])
    else:
        out["state"], out["reason"] = "LIQUIDITY_TAKEN", "reclaimed, waiting for: " + ", ".join(out["missing"] or ["a real overrun"])
    return out


def analyse(market, bars, calendar="utc"):
    """All current liquidity states for CLOSED M15 (or any) candles: {'status','why','states':[...],'best':...}. Never raises."""
    out = {"market": market, "status": "UNVERIFIED", "why": "", "states": [], "best": None}
    try:
        bars = list(bars or [])
        if len(bars) < 60:
            out["why"] = f"{len(bars)} closed candles (need 60)"
            return out
        atr = iq.atr14(bars)
        if not atr:
            out["why"] = "ATR unavailable"
            return out
        last, states, seen = len(bars) - 1, [], set()
        for i in range(max(3, len(bars) - LOOKBACK_BARS), len(bars)):
            for lv in structure.liquidity_levels(bars[:i], calendar=calendar):              # levels known BEFORE candle i
                key = (lv["name"], round(lv["price"], 6))
                if key in seen or lv["swept"]:
                    continue
                c = bars[i]
                if (lv["type"] == "BSL" and c["high"] > lv["price"]) or (lv["type"] == "SSL" and c["low"] < lv["price"]):
                    seen.add(key)
                    states.append(classify(bars, lv, i, atr))
        px = bars[-1]["close"]
        for lv in structure.liquidity_levels(bars, calendar=calendar):
            key = (lv["name"], round(lv["price"], 6))
            if lv["swept"] or key in seen:
                continue
            dist = ((lv["price"] - px) if lv["type"] == "BSL" else (px - lv["price"])) / atr
            if 0 <= dist <= APPROACH_ATR:
                states.append({"name": lv["name"], "type": lv["type"], "price": lv["price"], "scope": lv.get("scope"), "side": "sell" if lv["type"] == "BSL" else "buy",
                               "state": "LIQUIDITY_APPROACH", "taken_idx": None, "overrun_atr": 0.0, "checks": {}, "missing": [],
                               "reason": f"{dist:.1f} ATR from the level, untouched"})
        rank = {"SWEEP_CONFIRMED": 0, "LIQUIDITY_TAKEN": 1, "RECLAIM_PENDING": 2, "LIQUIDITY_APPROACH": 3, "SWEEP_FAILED": 4}
        states.sort(key=lambda s: (rank[s["state"]], -(s["taken_idx"] if s["taken_idx"] is not None else last)))
        out.update(status="OK", states=states, best=states[0] if states else None)
        return out
    except Exception as e:                                           # noqa: BLE001
        out["why"] = f"error: {type(e).__name__}"
        return out


def line(res):
    b = res.get("best")
    if res.get("status") != "OK":
        return f"Liquidity UNVERIFIED: {res.get('why')}"
    return "Liquidity: none near" if not b else f"Liquidity {b['state']} {b['name']} {b['price']:.2f} ({b['reason']})"
