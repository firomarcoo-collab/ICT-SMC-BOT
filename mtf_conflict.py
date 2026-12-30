"""Unified Multi-Timeframe Conflict Detector (Phase F): H4 / H1 / M15 against the trade, ONE place, with the reason spelled out.

Verdicts:
  ALIGNED      the known higher timeframes agree with the trade
  NORMAL       a natural difference: the lower timeframe pulls back inside a higher-timeframe move that agrees with the trade (H1 against, H4 with it;
               M15 against, H1 and H4 with it); an unknown / range timeframe is neutral and listed as unverified
  COUNTER      the trade is against H1 (and maybe H4) but M15 already turned with it (a confirmed counter-trend reversal): allowed, labelled
  CONFLICT     a REAL conflict: H4 and H1 are both against the trade AND M15 has not turned (or only one independent piece of evidence says so is NOT
               enough: see dedupe) -> `blocks` is True. Points cannot override it when MTF_CONFLICT=enforce.
Evidence is counted once: if the last H4 and H1 structure events sit at the same price level (within 0.25 M15 ATR) they are ONE piece of evidence, so
a "double opposition" is not manufactured from the same swing.
MTF_CONFLICT: observe (default) = verdict recorded and shown, no effect | enforce = CONFLICT keeps the CONFIRMED out of the open list (code MTF_CONFLICT) | off.
Alerts only. Never changes a score, a weight, SMC Prime or the confirmation rules; it can only ADD a reason to wait.
"""
import os


def mode():
    v = str(os.environ.get("MTF_CONFLICT", "observe")).strip().lower()
    return v if v in ("off", "observe", "enforce") else "observe"


def _rel(trend, side):
    """with | against | neutral (unknown, range, None)."""
    if trend not in ("up", "down"):
        return "neutral"
    return "with" if (trend == "up") == (side == "buy") else "against"


def _same_evidence(ev_a, ev_b, atr):
    try:
        return bool(ev_a and ev_b and abs(float(ev_a["level"]) - float(ev_b["level"])) <= 0.25 * float(atr))
    except (KeyError, TypeError, ValueError):
        return False


def assess(side, trends, events=None, atr15=None, mode_name=None):
    """trends = {'h4','h1','m15'} (up/down/unknown); events = optional {'h4': last_event, 'h1': last_event} (dicts with 'level') for the dedupe;
    mode_name = the setup mode ('reversal' / 'continuation'). Returns {'verdict','blocks','reasons','independent','unverified','rel'}."""
    side = "buy" if str(side).lower() in ("buy", "long") else "sell"
    tr = trends or {}
    rel = {tf: _rel(tr.get(tf), side) for tf in ("h4", "h1", "m15")}
    unverified = [tf.upper() for tf in ("h4", "h1", "m15") if rel[tf] == "neutral"]
    against = [tf for tf in ("h4", "h1") if rel[tf] == "against"]
    independent = len(against)
    reasons = []
    if len(against) == 2 and _same_evidence((events or {}).get("h4"), (events or {}).get("h1"), atr15 or 0):
        independent = 1
        reasons.append("H4 and H1 point at the same structure level: counted as ONE piece of evidence")
    out = {"verdict": "ALIGNED", "blocks": False, "reasons": reasons, "independent": independent, "unverified": unverified, "rel": rel}
    if not against:
        if rel["m15"] == "against":
            out["verdict"] = "NORMAL"
            reasons.append("M15 is pulling back against a trade that agrees with the higher timeframes (natural retracement)")
        return out
    if against == ["h1"] and rel["h4"] == "with":
        out["verdict"] = "NORMAL"
        reasons.append("H1 pullback inside an H4 move that agrees with the trade (natural difference between timeframes)")
        return out
    if rel["m15"] == "with":
        out["verdict"] = "COUNTER"
        reasons.append("against " + "/".join(t.upper() for t in against) + " but M15 structure already turned with the trade (counter-trend reversal: allowed, labelled)")
        return out
    if len(against) == 2 and independent >= 2:
        out["verdict"] = "CONFLICT"
        out["blocks"] = True
        reasons.append("H4 and H1 are BOTH against the trade and M15 has not turned: no confirmation while this stands")
        return out
    out["verdict"] = "COUNTER"
    reasons.append("against " + "/".join(t.upper() for t in against) + " and M15 has not turned (single piece of opposing evidence: higher score needed, as before)")
    return out


def info_line(a):
    if not a or a.get("verdict") == "ALIGNED" and not a.get("unverified"):
        return ""
    txt = f"MTF: {a['verdict']}"
    if a.get("reasons"):
        txt += " - " + "; ".join(a["reasons"])
    if a.get("unverified"):
        txt += f" (unverified: {', '.join(a['unverified'])})"
    return txt


def block_reason(a):
    """(code, why) when the verdict blocks and the mode is enforce, else None."""
    if a and a.get("blocks") and mode() == "enforce":
        return "MTF_CONFLICT", "; ".join(a.get("reasons") or ["multi-timeframe conflict"])
    return None
