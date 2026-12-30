"""Target intelligence (Phase E): nearest opposing liquidity, Spread-to-ATR per market, and a liquidity-aware TP. Pure functions, no I/O except the
optional shadow log; never decides alone, never trades.

TARGET_ENGINE: observe (default) = compute and RECORD (setup["target_plan"], target_plan.jsonl, one info line in the alert), nothing changes |
               enforce = (1) a spread above the Spread-to-ATR limit refuses the setup, (2) opposing liquidity closer than the R:R floor refuses it,
                         (3) TP2 moves to a farther valid liquidity target ONLY when that raises the R:R | off = inert.
Safety rules: the stop is never touched; R:R is never lowered (the TP only moves farther, never nearer than the current one); the floor is the
bot's single MIN_NET_RR; a level is used only from CLOSED candles of a LIVE feed; an unknown spread is reported as unknown, never as zero.
"""
import json
import os

import structure as st

MIN_BUFFER_ATR = 0.10          # the target sits this far BEFORE the liquidity (stops cluster at the level itself)
MIN_DIST_ATR = 0.25            # a level closer than this to the entry belongs to the entry zone, not to a target
DEFAULT_MAX_R = 4.0            # a target farther than this is not a realistic take-profit
DEFAULT_SPREAD_ATR_MAX = 0.15  # uncalibrated default (same share as the existing MAX_SPREAD_RISK_FRAC); override SPREAD_ATR_MAX / SPREAD_ATR_MAX_<MARKET>


def mode():
    v = str(os.environ.get("TARGET_ENGINE", "observe")).strip().lower()
    return v if v in ("off", "observe", "enforce") else "observe"


def _f(env, default):
    try:
        return float(os.environ.get(env) or default)
    except ValueError:
        return float(default)


def min_rr():
    try:
        import strategy_skills
        return strategy_skills.min_rr()
    except Exception:                                              # noqa: BLE001
        return _f("MIN_NET_RR", 2.0)


# ----- Spread-to-ATR (independent per market) -----

def spread_limit(market):
    return _f(f"SPREAD_ATR_MAX_{str(market).upper()}", _f("SPREAD_ATR_MAX", DEFAULT_SPREAD_ATR_MAX))


def spread_to_atr(market, spread, atr):
    """{'ratio','limit','status'}: status ok | WIDE | UNKNOWN (spread or ATR missing). Each market has its own limit and its own ATR."""
    lim = spread_limit(market)
    if spread is None or not atr or atr <= 0:
        return {"ratio": None, "limit": lim, "status": "UNKNOWN"}
    r = float(spread) / float(atr)
    return {"ratio": round(r, 4), "limit": lim, "status": "WIDE" if r > lim else "ok"}


# ----- liquidity targets -----

def _swing_targets(bars, side, entry, k=3):
    """Unbroken swing extremes beyond the entry (structure targets): highs above a buy, lows below a sell, not traded through since they formed."""
    out = []
    for i, kind, price in st.pivots(bars, k):
        if side == "buy" and kind == "H" and price > entry:
            if all(b["high"] <= price for b in bars[i + 1:]):
                out.append({"name": "swing high", "price": price, "scope": "structure"})
        if side == "sell" and kind == "L" and price < entry:
            if all(b["low"] >= price for b in bars[i + 1:]):
                out.append({"name": "swing low", "price": price, "scope": "structure"})
    return out


def opposing_liquidity(side, entry, h1, c15, atr):
    """Unswept liquidity AHEAD of the trade, nearest first: BSL above a buy / SSL below a sell (EQH/EQL, PDH/PDL, PWH/PWL, Asia ...) plus unbroken swings.
    Only closed candles are passed in. Levels closer than MIN_DIST_ATR to the entry are ignored."""
    want = "BSL" if side == "buy" else "SSL"
    found = []
    for tf, bars in (("H1", h1), ("M15", c15)):
        if not bars or len(bars) < 10:
            continue
        for lv in st.liquidity_levels(bars):
            if lv["type"] == want and not lv["swept"]:
                found.append({"name": lv["name"], "price": lv["price"], "scope": lv.get("scope"), "tf": tf})
        for sw in _swing_targets(bars, side, entry):
            found.append(dict(sw, tf=tf))
    sgn = 1 if side == "buy" else -1
    found = [lv for lv in found if sgn * (lv["price"] - entry) >= MIN_DIST_ATR * atr]
    found.sort(key=lambda lv: sgn * (lv["price"] - entry))
    return found


def plan(market, side, entry, sl, tp, atr15, spread, h1, c15, data_ok=True):
    """The target plan for one setup. Never raises. Keys: status (OK | UNTRUSTED | NO_LIQUIDITY), spread (spread_to_atr), nearest, blocked (nearest
    liquidity before the R:R floor), tp_current, tp_dynamic (only when it RAISES the R:R, else None), rr_current, rr_dynamic, notes."""
    out = {"status": "UNTRUSTED", "spread": spread_to_atr(market, spread, atr15), "nearest": None, "blocked": False, "tp_current": tp,
           "tp_dynamic": None, "tp_dynamic_rejected": None, "rr_current": None, "rr_dynamic": None, "notes": [], "mode": mode()}
    try:
        risk = abs(entry - sl)
        if not data_ok or not atr15 or atr15 <= 0 or risk <= 0:
            out["notes"].append("data not trusted or ATR / stop missing: no liquidity target computed")
            return out
        sgn = 1 if side == "buy" else -1
        floor = min_rr()
        out["rr_current"] = round(sgn * (tp - entry) / risk, 2)
        if out["rr_current"] < floor - 1e-9:
            out["notes"].append(f"TP_BELOW_FLOOR: the current TP is {out['rr_current']:.2f}R, under the {floor:g}R floor (kept as it is: this module never lowers or raises a target to hide it)")
        if sgn * (tp - entry) < 1.0 * atr15:
            out["notes"].append("TARGET_TOO_CLOSE: the current TP is less than 1 ATR from the entry")
        levels = opposing_liquidity(side, entry, h1, c15, atr15)
        if not levels:
            out["status"] = "NO_LIQUIDITY"
            out["notes"].append("no unswept opposing liquidity found: the current TP is kept")
            return out
        out["status"] = "OK"
        near = levels[0]
        near_r = sgn * (near["price"] - entry) / risk
        out["nearest"] = {"name": near["name"], "tf": near["tf"], "price": near["price"], "r": round(near_r, 2)}
        if near_r < floor:
            out["blocked"] = True
            out["notes"].append(f"LIQUIDITY_IN_PATH: {near['tf']} {near['name']} at {near['price']:g} is only {near_r:.2f}R away (floor {floor:g}R)")
        max_r = _f("TARGET_MAX_R", DEFAULT_MAX_R)
        buf = MIN_BUFFER_ATR * atr15 + (spread or 0.0)
        for lv in levels:                                          # first valid level at or beyond the floor and inside the realistic cap
            r = sgn * (lv["price"] - entry) / risk
            if r < floor:
                continue
            if r > max_r:
                break
            cand = lv["price"] - sgn * buf
            r_c = sgn * (cand - entry) / risk
            if r_c < floor - 1e-9:                                 # after the safety buffer the target no longer meets the R:R floor: NOT offered as valid
                out["tp_dynamic_rejected"] = {"r": round(r_c, 2), "floor": floor, "level": lv["price"]}
                out["notes"].append(f"TP_DYNAMIC_REJECTED: {lv['tf']} {lv['name']} at {lv['price']:g} gives {r_c:.2f}R after the buffer, under the {floor:g}R floor: "
                                    "the original TP is kept")
            elif r_c > out["rr_current"] + 0.05:                   # only a farther target: the R:R can only improve
                out.update(tp_dynamic=cand, rr_dynamic=round(r_c, 2))
                out["notes"].append(f"TP_DYNAMIC: {lv['tf']} {lv['name']} at {lv['price']:g} -> TP {cand:g} ({r_c:.2f}R)")
            break
        return out
    except Exception as e:                                         # noqa: BLE001
        out["notes"].append(f"target plan failed: {e}")
        return out


def info_line(p):
    """One line for the alert ('' when there is nothing to say)."""
    if not p or p.get("status") == "UNTRUSTED":
        return ""
    sp, bits = p.get("spread") or {}, []
    if sp.get("ratio") is not None:
        bits.append(f"spread {sp['ratio']:.0%} of M15 ATR ({sp['status']})")
    elif sp.get("status") == "UNKNOWN":
        bits.append("spread unknown")
    n = p.get("nearest")
    if n:
        bits.append(f"nearest liquidity {n['tf']} {n['name']} {n['price']:g} ({n['r']:g}R)")
    if p.get("blocked"):
        bits.append("LIQUIDITY IN PATH")
    if p.get("tp_dynamic_rejected"):
        bits.append("liquidity TP rejected (under the R:R floor): original TP kept")
    if p.get("tp_dynamic") is not None:
        bits.append(f"liquidity TP {p['tp_dynamic']:g} ({p['rr_dynamic']:g}R)" + ("" if p.get("mode") == "enforce" else " [info only]"))
    return ("Targets: " + " | ".join(bits)) if bits else ""


_LOGGED = set()


def log_plan(market, side, p, now_ts, key=None):
    """Shadow record (target_plan.jsonl, TARGET_PLAN_LOG); append-only."""
    if mode() == "off" or (key is not None and key in _LOGGED):
        return
    if key is not None:
        _LOGGED.add(key)
        if len(_LOGGED) > 2000:
            _LOGGED.clear()
    try:
        path = os.environ.get("TARGET_PLAN_LOG") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "target_plan.jsonl")
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(ts=int(now_ts), market=market, side=side, **{k: p[k] for k in ("status", "spread", "nearest", "blocked", "tp_current",
                               "tp_dynamic", "rr_current", "rr_dynamic", "notes")}, tp_dynamic_rejected=p.get("tp_dynamic_rejected")), default=str) + "\n")
    except Exception:                                              # noqa: BLE001
        pass
