"""One evaluator for the votes behind a UNIFIED CONFIRMED: SMC Prime, ICT Session Scalper (levels) and Order Flow Pulse (ESTIMATE: support only).

evaluate() is pure and never raises. It returns
  votes_for      who and what agrees with the trade side
  votes_against  who and what points the other way (a vote against is also a conflict when it is a level or the higher timeframe)
  conflicts      texts of the hard conflicts (direction between modules / main chain, H1-H4 opposition)
  families       the INDEPENDENT evidence families that stand (direction, liquidity, structure, imbalance, momentum, location, path, confirmation)
  overlap        what was folded together because it comes from the same wave (counted once)
  skip_zone      modules whose 'zone' check is not counted again (their zone is the same wave as another module's)
  promotion      why an ANALYSIS / ESTIMATE card can not be promoted by itself
Evidence of one wave counts once: the FVG, its CE (50% line), the OB, an IFVG and the displacement candle that made them are ONE 'imbalance' family. Alerts only."""
from __future__ import annotations

import os

LEVEL_KEYS = ("smc", "scalper")                                    # only these can confirm; pulse is an estimate and 'analysis' cards are not votes at all
FAMILIES = ("direction", "liquidity", "structure", "imbalance", "momentum", "location", "path", "confirmation")


def min_families(counter_or_htf_conflict):
    """How many independent families must stand. Observed on aligned entries (VOTE_FAMILIES_ENFORCE=1 enforces them there too); ENFORCED for counter-H1
    and whenever H1 / H4 oppose the side. VOTE_MIN_FAMILIES (default 6) for aligned, VOTE_MIN_FAMILIES_COUNTER (default 7) for the stricter case. The five mandatory facts (sweep, structure,
    FVG/OB zone, retest, confirmation candle) already make five families, so these numbers ask for 1 (aligned) or 2 (counter-H1) MORE independent
    families: direction, momentum, VWAP location or a clear path."""
    try:
        return int(os.environ.get("VOTE_MIN_FAMILIES_COUNTER") or 7) if counter_or_htf_conflict else int(os.environ.get("VOTE_MIN_FAMILIES") or 6)
    except ValueError:
        return 7 if counter_or_htf_conflict else 6


def enforce_aligned():
    return os.environ.get("VOTE_FAMILIES_ENFORCE", "0") == "1"


def _want(side):
    return "up" if str(side).lower() in ("buy", "long") else "down"


def same_wave(a, b, main):
    """Two module votes come from the same wave when they use the same Fibonacci leg or their entries sit within 30% of the main stop distance
    (or 0.1% of price). Their zone / FVG-OB check is then ONE piece of evidence."""
    try:
        if a.get("fib_leg") and a.get("fib_leg") == b.get("fib_leg"):
            return True
        risk = abs(float(main["entry"]) - float(main["sl"]))
        tol = max(0.3 * risk, 0.001 * abs(float(main["entry"])))
        return abs(float(a["entry"]) - float(b["entry"])) <= tol
    except (KeyError, TypeError, ValueError):
        return False


def families(main, side):
    """{family: True/False} from the main chain's own checks and indicator facts. Each family is ONE fact however many names it has."""
    c = main.get("checks") or (main.get("setup") or {}).get("checks") or {}
    q = main.get("qx") or (main.get("setup") or {}).get("qx") or {}
    tr = main.get("trends") or (main.get("setup") or {}).get("trends") or {}
    want = _want(side)
    z = q.get("vwap_z")
    right = z is not None and ((want == "up" and z < 0) or (want == "down" and z > 0))
    return {
        "direction": tr.get("h1") == want or tr.get("h4") == want or (bool(c.get("htf")) and not tr),
        "liquidity": bool(c.get("liquidity")),
        "structure": bool(c.get("bos_mss")),
        "imbalance": bool(c.get("fvg_ob") or q.get("displacement") or main.get("zone") or (main.get("setup") or {}).get("zone")),   # FVG, CE, OB, IFVG, displacement: one wave
        "momentum": bool((q.get("adx") or 0) > 25 or q.get("divergence") or q.get("squeeze") == "fired" or q.get("kalman") == "supports"),
        "location": bool(right and q.get("vwap_ok") is not False) or bool(c.get("retest")),
        "path": q.get("room") is not None and q["room"] >= 1.5,
        "confirmation": bool(c.get("confirm")),
    }


def evaluate(live, pulse_v, main, side, now_ts, structural=None, counter=None, label=None):
    """live: the module votes {key: vote}; pulse_v: the Pulse vote or None; main: the main chain signal; structural: its conflict texts; counter: the counter-H1 dict."""
    label = label or {}
    out = {"votes_for": [], "votes_against": [], "conflicts": list(structural or []), "families": {}, "families_standing": 0, "families_needed": 0,
           "overlap": [], "skip_zone": [], "promotion": [], "ok": True, "evaluated": False}
    try:
        side_l = str(side).lower() if side else None
        for k, v in (live or {}).items():
            name = label.get(k, k)
            if not v.get("side"):
                continue
            (out["votes_for"] if v["side"] == side else out["votes_against"]).append({"module": name, "role": "context" if (k == "scalper" and os.environ.get("SCALPER_ROLE", "context") != "required") else "level" if k in LEVEL_KEYS else "support"})
            if v["side"] != side and side and not (k == "scalper" and os.environ.get("SCALPER_ROLE", "context") != "required"):   # a context vote costs points, it is no conflict
                out["conflicts"].append(f"{name} {str(v['side']).upper()} against the {str(side).upper()} setup")
        if main and side and main.get("side") not in (None, side):
            out["conflicts"].append(f"main chain {str(main['side']).upper()} against {str(side).upper()}")
        if pulse_v is not None:
            tag = {"module": label.get("pulse", "Order Flow Pulse") + " (ESTIMATE)", "role": "support only"}
            (out["votes_for"] if pulse_v.get("side") == side else out["votes_against"]).append(tag)
            out["promotion"].append("Order Flow Pulse is an activity ESTIMATE: it adds or costs points but never confirms, vetoes or sets the direction")
        out["promotion"].append("ANALYSIS cards (IFVG / SETUP / WATCH) are not votes: only the main chain plus the two level modules can become CONFIRMED")
        keys = [k for k in LEVEL_KEYS if k in (live or {})]
        for i, a in enumerate(keys):                               # the same wave seen by two modules is one zone, not two
            for b in keys[i + 1:]:
                if (live[a].get("zone") and live[b].get("zone") and live[a].get("side") == live[b].get("side") and same_wave(live[a], live[b], main or {})):
                    out["skip_zone"].append(b)
                    out["overlap"].append(f"{label.get(a, a)} and {label.get(b, b)} zones are the same wave: counted once")
        if main and side:
            fam = families(main, side)
            out["evaluated"] = True
            out["families"] = fam
            out["families_standing"] = sum(1 for v in fam.values() if v)
            out["overlap"].append("FVG / CE / OB / IFVG / displacement of one wave count as ONE imbalance family")
            tr = main.get("trends") or (main.get("setup") or {}).get("trends") or {}
            opp = "down" if _want(side) == "up" else "up"
            htf_opposes = tr.get("h1") == opp or tr.get("h4") == opp
            hard = bool(counter) or htf_opposes
            out["families_needed"] = min_families(hard)
            out["enforced"] = hard or enforce_aligned()
            if out["families_standing"] < out["families_needed"]:
                missing = [k for k, v in fam.items() if not v]
                out["ok"] = False if out["enforced"] else out["ok"]
                out["shortfall"] = (f"only {out['families_standing']} of {out['families_needed']} independent evidence families stand "
                                    f"(missing: {', '.join(missing)})" + ("" if out["enforced"] else " [observing]"))
        if out["conflicts"]:
            out["ok"] = False
    except Exception as e:                                         # noqa: BLE001  (a broken evaluator never blocks by itself; the old rules still run)
        out["error"] = str(e)[:80]
    return out


def compact(vs):
    """The short form stored on cards and in the audit: names only."""
    if not vs:
        return None
    return {"for": [x["module"] for x in vs.get("votes_for", [])], "against": [x["module"] for x in vs.get("votes_against", [])],
            "conflicts": vs.get("conflicts", [])[:3], "families": vs.get("families_standing") if vs.get("evaluated", True) else None,
            "needed": vs.get("families_needed") if vs.get("evaluated", True) else None,
            "overlap": [o for o in vs.get("overlap", []) if "same wave" in o and "zones" in o][:2]}
