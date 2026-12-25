"""Strategy Selection Engine: the market regime decides which add-on engines are consulted and how strict the extra evidence must be.

It does NOT replace the Unified Decision Gate: SMC Prime stays the absolute veto, the ICT Session Scalper and Order Flow Pulse stay weighting only, and
no add-on engine can give an entry. An engine that is unavailable / invalid / not selected for the regime is NEUTRAL (not a confirmation, not a veto).
Correlated engines share one evidence group and count once (Wyckoff SOS/SOW and a range breakout are the same range break). Estimates, not tuned."""

# regime -> engines consulted, extra independent groups that must support, tightening note
PLAN = {
    "TRENDING": {"engines": ("vwap", "ichimoku", "momentum"), "need": 1, "block": False, "note": "trend: ICT + SMC + VWAP lead; Ichimoku / momentum help"},
    "RANGING": {"engines": ("wyckoff", "volume_profile", "vwap"), "need": 1, "block": False, "note": "range: Wyckoff + Volume Profile lead"},
    "BREAKOUT": {"engines": ("breakout", "wyckoff", "volatility", "momentum"), "need": 1, "block": False, "note": "breakout: Breakout & Retest + structure; a breakout without a retest is not enough"},
    "HIGH_VOLATILITY": {"engines": ("volatility", "vwap", "momentum", "ichimoku"), "need": 2, "block": False, "note": "high volatility: stricter risk filters, one more independent group needed, smaller risk"},
    "TRANSITIONAL": {"engines": ("vwap", "momentum", "ichimoku", "wyckoff", "breakout"), "need": 2, "block": False, "note": "transitional: wait for additional evidence"},
    "UNCLEAR": {"engines": (), "need": 0, "block": True, "note": "unclear market: no confirmation"},
}
# correlated engines -> one group (an engine appears in one group only)
GROUP = {"wyckoff": "range_break", "breakout": "range_break", "volume_profile": "volume_profile", "vwap": "vwap", "momentum": "momentum",
         "ichimoku": "trend_cloud", "volatility": "volatility"}
DIRECTIONAL_ONLY = ("wyckoff", "volume_profile", "vwap", "breakout", "momentum", "ichimoku")      # volatility describes the market, it has no side


def select(regime):
    return PLAN.get(regime, PLAN["UNCLEAR"])


def weigh(regime_result, results, side):
    """results: {engine: engine dict}. Returns the verdict of the add-on layer for one trade side:
    {regime, plan, used, neutral, support_groups, oppose_groups, need, met, block, code, reasons}."""
    regime = (regime_result or {}).get("regime", "UNCLEAR")
    plan = select(regime)
    side = "buy" if str(side).lower() in ("buy", "long") else "sell"
    used, neutral, sup, opp, reasons = [], [], {}, {}, []
    for name in plan["engines"]:
        r = (results or {}).get(name)
        if not r or not r.get("available"):
            neutral.append(name)
            continue
        used.append(name)
        if name not in DIRECTIONAL_ONLY or not r.get("side"):
            continue
        g = GROUP[name]
        (sup if r["side"] == side else opp)[g] = name
    not_selected = [e for e in (results or {}) if e not in plan["engines"]]
    for g in list(sup):
        if g in opp:                                               # opposition inside one group cancels its support (no double counting, no cherry picking)
            del sup[g]
    out = {"regime": regime, "regime_confidence": (regime_result or {}).get("confidence"), "plan_note": plan["note"], "used": used, "neutral": neutral,
           "not_selected": not_selected, "support_groups": sorted(sup), "oppose_groups": sorted(opp), "need": plan["need"], "side": side,
           "block": False, "code": None, "reasons": reasons}
    if plan["block"]:
        out.update(block=True, code="REGIME_UNCLEAR", met=False)
        reasons.append("; ".join((regime_result or {}).get("reasons") or ["market regime unclear"]))
        return out
    directional_used = [u for u in used if u in DIRECTIONAL_ONLY]
    if not directional_used:                                       # nothing valid to weigh: neutral, never a confirmation and never a veto
        out.update(met=None, code="ADDON_NO_DATA")
        reasons.append("no valid add-on evidence for this regime: neutral")
        return out
    if len(opp) >= 2:
        out.update(block=True, code="ADDON_OPPOSED", met=False)
        reasons.append("independent add-on groups against the trade: " + ", ".join(sorted(opp)))
        return out
    met = len(sup) >= plan["need"]
    out["met"] = met
    if not met:
        out.update(block=True, code="ADDON_EVIDENCE_LOW")
        reasons.append(f"{len(sup)}/{plan['need']} independent add-on groups support the {side.upper()} in a {regime} market")
    else:
        reasons.append(f"{len(sup)}/{plan['need']} independent groups support: {', '.join(sorted(sup))}")
    return out
