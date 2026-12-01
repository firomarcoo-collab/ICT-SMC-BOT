"""ICT/SMC concept features measured on top of the existing structure engine (structure.py). SHADOW ONLY: nothing here sends an alert, changes a confirmation or
creates a new signal; snapshots are logged to concepts_shadow.jsonl so they can be compared with outcomes before any of them is allowed to count.
All inputs are CLOSED candles, oldest first. Every threshold is an assumption of this project (written next to it), not a measured edge.
Concepts: daily bias, FVG fill % / strength, OB fresh vs mitigated / strength, FVG+OB overlap, breaker blocks, sweep quality."""
from __future__ import annotations

import json
import os

import structure as st

FVG_STRONG_ATR, FVG_NORMAL_ATR = 0.8, 0.4          # gap size / ATR at the bar that completed it
OB_STRONG_ATR, OB_NORMAL_ATR = 3.0, 1.5            # push away from the block within 5 bars / ATR
SWEEP_DEEP_ATR = 1.5                               # a wick deeper than this is a breakout, not a sweep
MIN_ZONE_SCORE = 60                                # a zone below this is "weak"


def enabled():
    return os.environ.get("CONCEPT_FEATURES", "1") != "0"


def log_file():
    return os.environ.get("CONCEPTS_SHADOW_FILE", "concepts_shadow.jsonl")


# ------------------------------------------------------------------ daily candle bias --------------------------------------------------------
def daily_bias(d1):
    """Bias from the last two CLOSED daily candles. bull: the last close is above the previous high, or it closed in the top third of its range with a bullish body
    above the previous close; bear is the mirror; otherwise neutral. Returns {'bias', 'reason'} or None with fewer than 2 candles. Never uses the forming day."""
    if len(d1) < 2:
        return None
    p, c = d1[-2], d1[-1]
    rng = c["high"] - c["low"]
    pos = (c["close"] - c["low"]) / rng if rng > 0 else 0.5
    body_up = c["close"] > c["open"]
    if c["close"] > p["high"]:
        return {"bias": "bull", "reason": "daily close above the previous day's high"}
    if c["close"] < p["low"]:
        return {"bias": "bear", "reason": "daily close below the previous day's low"}
    if body_up and pos >= 0.67 and c["close"] > p["close"]:
        return {"bias": "bull", "reason": "bullish daily body closing in the top third, above the previous close"}
    if (not body_up) and pos <= 0.33 and c["close"] < p["close"]:
        return {"bias": "bear", "reason": "bearish daily body closing in the bottom third, below the previous close"}
    return {"bias": "neutral", "reason": "daily close inside the previous range without a decisive body"}


# ------------------------------------------------------------------ FVG ----------------------------------------------------------------------
def fvg_features(fvg, bars):
    """{'fill_pct','ce','size_atr','strength','state'}: fill_pct = deepest penetration of the gap by later closed candles (0-100)."""
    lo, hi = fvg["low"], fvg["high"]
    gap = hi - lo
    if gap <= 0:
        return None
    depth = 0.0
    for b in bars[fvg["idx"] + 1:]:
        d = (hi - b["low"]) if fvg["side"] == "bull" else (b["high"] - lo)
        depth = max(depth, min(max(d, 0.0), gap))
    atr = st.atr_at(bars, fvg["idx"])
    size = gap / atr if atr > 0 else 0.0
    fill = 100.0 * depth / gap
    return {"fill_pct": round(fill, 1), "ce": (lo + hi) / 2, "size_atr": round(size, 2),
            "strength": "strong" if size >= FVG_STRONG_ATR else "normal" if size >= FVG_NORMAL_ATR else "weak",
            "state": "fresh" if fill == 0 else "partially filled" if fill < 100 else "filled"}


# ------------------------------------------------------------------ order blocks and breakers -----------------------------------------------------
def ob_features(ob, bars):
    """{'state': fresh|mitigated|broken, 'push_atr', 'strength'}; push = how far price travelled away from the block in the 5 bars after the break."""
    atr = st.atr_at(bars, ob.get("break_idx", ob["idx"]) or 1)
    t = ob.get("break_idx", ob["idx"])
    seg = bars[t:t + 5]
    if not seg or atr <= 0:
        return None
    push = (max(b["high"] for b in seg) - ob["low"]) if ob["side"] == "bull" else (ob["high"] - min(b["low"] for b in seg))
    p = push / atr
    return {"state": {"valid": "fresh"}.get(ob["status"], ob["status"]), "push_atr": round(p, 2),
            "strength": "strong" if p >= OB_STRONG_ATR else "normal" if p >= OB_NORMAL_ATR else "weak"}


def overlap(a, b):
    """True when two zones (dicts with low/high) share price."""
    return min(a["high"], b["high"]) > max(a["low"], b["low"])


def zone_quality(zone, fvgs_, obs, bars):
    """0-100 quality of an OB or FVG zone: freshness 35, strength 30, FVG+OB overlap 25, gap midpoint (CE) untouched 10. Returns (score, parts)."""
    parts = {}
    if zone.get("kind") in ("OB", "BREAKER"):
        f = ob_features(zone, bars) if zone["kind"] == "OB" else {"state": "fresh" if zone["status"] == "valid" else "broken", "strength": "normal"}
        if not f:
            return None, {}
        parts["freshness"] = {"fresh": 35, "mitigated": 15}.get(f["state"], 0)
        parts["strength"] = {"strong": 30, "normal": 18}.get(f["strength"], 6)
        other = [x for x in fvgs_ if x["side"] == zone["side"] and overlap(x, zone)]
        ce_ok = True
    else:
        f = fvg_features(zone, bars)
        if not f:
            return None, {}
        parts["freshness"] = {"fresh": 35, "partially filled": 20}.get(f["state"], 0)
        parts["strength"] = {"strong": 30, "normal": 18}.get(f["strength"], 6)
        other = [x for x in obs if x["side"] == zone["side"] and x["kind"] == "OB" and x["status"] != "broken" and overlap(x, zone)]
        ce_ok = f["fill_pct"] < 50
    parts["fvg_ob_overlap"] = 25 if other else 0
    parts["ce_untouched"] = 10 if ce_ok else 0
    return sum(parts.values()), parts


# ------------------------------------------------------------------ liquidity sweep quality --------------------------------------------------------
def sweep_quality(sweep, bars):
    """0-100: wick depth in a sane range 25, close back inside (always true for a detected sweep) 20, displacement away within 3 bars 35,
    major level (previous day / week / Asia range) 20. A wick deeper than 1.5 ATR is flagged as a breakout, not a sweep (score capped at 40)."""
    i = sweep["idx"]
    c = bars[i]
    atr = st.atr_at(bars, i)
    if atr <= 0:
        return None, {}
    depth = (c["high"] - sweep["price"]) if sweep["side"] == "sell" else (sweep["price"] - c["low"])
    d_atr = depth / atr
    parts = {"depth": 25 if 0.05 <= d_atr <= SWEEP_DEEP_ATR else 5, "closed_inside": 20}
    want_up = sweep["side"] == "buy"
    away = any(st.is_displacement(bars, j) and ((bars[j]["close"] > bars[j]["open"]) == want_up) for j in range(i, min(len(bars), i + 4)))
    parts["displacement_after"] = 35 if away else 0
    parts["major_level"] = 20 if sweep.get("scope") == "external" else 8
    score = sum(parts.values())
    if d_atr > SWEEP_DEEP_ATR:
        score, parts["note"] = min(score, 40), "wick deeper than 1.5 ATR: breakout risk, not a clean sweep"
    return score, dict(parts, depth_atr=round(d_atr, 2))


# ------------------------------------------------------------------ snapshot + shadow log -----------------------------------------------------------
def snapshot(market, data, now_ts):
    """Features of the latest zones / sweeps on M15 plus the daily bias. data keys: m15, d1 (closed candles). Returns a dict, or None without enough data."""
    m15, d1 = data.get("m15") or [], data.get("d1") or []
    if len(m15) < 60:
        return None
    events = st.structure_events(m15)
    fv = st.fvgs(m15)
    obs = st.order_blocks(m15, events)
    out = {"market": market, "ts": int(now_ts), "bar_time": str(m15[-1]["time"]), "daily_bias": daily_bias(d1), "zones": [], "sweeps": []}
    for z in sorted([dict(f, kind="FVG") for f in fv] + [o for o in obs if o["status"] != "broken"], key=lambda x: x["idx"])[-4:]:
        score, parts = zone_quality(z, fv, obs, m15)
        if score is not None:
            out["zones"].append({"kind": z["kind"], "side": z["side"], "low": z["low"], "high": z["high"], "score": score, "weak": score < MIN_ZONE_SCORE, "parts": parts})
    for s in st.find_sweeps(m15, recent=3):
        score, parts = sweep_quality(s, m15)
        if score is not None:
            out["sweeps"].append({"side": s["side"], "level": s["level"], "score": score, "parts": parts})
    return out


def log(snap):
    """One line per (market, bar) and only when something was found. Never raises."""
    try:
        if not snap or not (snap["zones"] or snap["sweeps"]):
            return False
        key = (snap["market"], snap["bar_time"])
        try:
            with open(log_file()) as f:
                for line in f:
                    r = json.loads(line)
                    if (r["market"], r["bar_time"]) == key:
                        return False
        except (OSError, ValueError):
            pass
        with open(log_file(), "a") as f:
            f.write(json.dumps(snap) + "\n")
        return True
    except Exception:                                              # noqa: BLE001
        return False


def latest(market, now_ts, max_age=1800):
    """The newest logged snapshot of this market that is not older than max_age seconds, else None."""
    best = None
    try:
        with open(log_file()) as f:
            for line in f:
                r = json.loads(line)
                if r["market"] == market and now_ts - r["ts"] <= max_age:
                    best = r
    except (OSError, ValueError):
        pass
    return best


def line(snap, side=None):
    """One information line: daily bias (and whether it agrees with `side`) + the best zone / sweep score. Information only, it never blocks anything."""
    if not snap:
        return "Concepts: no fresh snapshot"
    parts = []
    db = snap.get("daily_bias")
    if db:
        agree = "" if not side or db["bias"] == "neutral" else (" (agrees)" if (db["bias"] == "bull") == (side == "buy") else " (AGAINST this trade)")
        parts.append(f"daily bias {db['bias']}{agree}")
    if snap.get("zones"):
        z = max(snap["zones"], key=lambda x: x["score"])
        parts.append(f"best zone {z['kind']} quality {z['score']}/100" + (" (weak)" if z["weak"] else ""))
    if snap.get("sweeps"):
        parts.append(f"sweep quality {max(s['score'] for s in snap['sweeps'])}/100")
    return "Concepts (information only): " + ("; ".join(parts) or "nothing notable")
