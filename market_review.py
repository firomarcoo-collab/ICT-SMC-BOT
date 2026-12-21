"""Claude Market Review: a structured request for an EXTERNAL review at important events only, and a validator for the answer.

The review is advisory. Nothing here can create, confirm, upgrade or cancel a signal: apply() can only ADD a warning and may only DOWNGRADE the
AI note; the unified decision gate never reads it. No network call is made here (no key is stored): build() gives the request (text + dict)
that the user may paste into Claude, and parse() checks that the answer has every required part before it is shown. Alerts only."""
from __future__ import annotations

import json
import re

IMPORTANT = ("LIQUIDITY_SWEEP", "CHOCH", "MSS", "IFVG", "RETEST", "ZONE_ENTRY", "CONFIRMATION", "INVALIDATION", "CONFIRMED")   # events worth a review
SECTIONS = ("market_bias", "structure_analysis", "liquidity_analysis", "entry_conditions", "contradictions", "reasons_to_reject", "confidence")
CONF = ("LOW", "MEDIUM", "HIGH")
DISCLAIMER = "Confidence is a qualitative assessment, NOT a proven probability of profit."


def worth_reviewing(event):
    e = str(event or "").upper().replace(" ", "_")
    return any(k in e for k in IMPORTANT)


def build(market, event, main=None, pack=None, bars=None, spread=None, news=None, session=None, feed=None, card=None, now_ts=None):
    """The structured package. Closed candles only (the caller passes closed bars); a missing part is None, never invented."""
    pack = pack or {}
    tr = (main or {}).get("trends") or {}
    last = [{k: b.get(k) for k in ("time", "open", "high", "low", "close")} for b in (bars or [])[-8:]]
    pkg = {"market": market, "event": event, "timeframes": {"trend": "H4/H1", "setup": "M15", "confirmation": (card or {}).get("confirm_tf") or "M5"},
           "trend": {"h4": tr.get("h4"), "h1": tr.get("h1"), "m15": tr.get("m15")}, "closed_candles": last,
           "structure": pack.get("structure"), "fvg": pack.get("fvg"), "liquidity": (main or {}).get("liquidity_levels") or (main or {}).get("room"),
           "rsi14": (pack.get("rsi") or {}).get("value") if isinstance(pack.get("rsi"), dict) else pack.get("rsi"),
           "atr": (main or {}).get("atr"), "spread": spread, "news": news, "session": session or pack.get("session"),
           "data": feed, "opportunity": {k: (card or {}).get(k) for k in ("id", "status", "side", "anchor", "blocked_kind", "votes")},
           "as_of": now_ts}
    pkg["prompt"] = prompt(pkg)
    return pkg


def prompt(pkg):
    body = {k: v for k, v in pkg.items() if k != "prompt"}
    return ("You are a reviewer for a signals-only ICT/SMC tool. You CANNOT approve or cancel a trade; the decision gate is separate and you must not "
            "claim otherwise. Use only the data below; if something is missing say 'unknown', never invent it.\n"
            "Answer with ONE JSON object with exactly these keys: "
            + ", ".join(SECTIONS) + ". market_bias is BUY, SELL or NEUTRAL; contradictions and reasons_to_reject are lists of strings; "
            "confidence is {\"level\": \"LOW|MEDIUM|HIGH\", \"note\": text} and must state it is not a proven probability of profit.\n\nDATA:\n"
            + json.dumps(body, ensure_ascii=False, default=str))


def parse(text):
    """(ok, review_or_None, problems). Accepts a JSON object (also inside a code fence). Every section must exist and have the right type;
    the wording of a verdict is never trusted to change anything."""
    problems = []
    try:
        m = re.search(r"\{.*\}", str(text), re.S)
        r = json.loads(m.group(0)) if m else None
    except ValueError:
        r = None
    if not isinstance(r, dict):
        return False, None, ["no JSON object in the answer"]
    for k in SECTIONS:
        if k not in r or r[k] in (None, "", [], {}) and k not in ("contradictions", "reasons_to_reject"):
            problems.append(f"missing {k}")
    if str(r.get("market_bias", "")).upper() not in ("BUY", "SELL", "NEUTRAL"):
        problems.append("market_bias must be BUY, SELL or NEUTRAL")
    for k in ("contradictions", "reasons_to_reject"):
        if not isinstance(r.get(k), list):
            problems.append(f"{k} must be a list")
    c = r.get("confidence")
    if not isinstance(c, dict) or str(c.get("level", "")).upper() not in CONF:
        problems.append("confidence.level must be LOW, MEDIUM or HIGH")
    elif not re.search(r"not (a )?(proven )?probab|ليست احتمال", str(c.get("note", "")), re.I):
        problems.append("confidence.note must say it is not a proven probability of profit")
    return (not problems), (r if not problems else None), problems


def apply(res, review):
    """The only effect a review can have: a warning list and a possible downgrade of the AI note. It NEVER changes the decision, the score, the
    side, the levels or the status of a card. Returns a new dict; `res` is not modified."""
    out = {"decision": res.get("decision"), "score": res.get("score"), "side": res.get("side"), "warnings": [], "ai_note": None, "advisory_only": True}
    if not review:
        return out
    bias, side = str(review.get("market_bias", "")).upper(), str(res.get("side") or "").upper()
    if side and bias in ("BUY", "SELL") and bias != side:
        out["warnings"].append(f"review bias {bias} is against the {side} setup")
    out["warnings"] += [str(x)[:120] for x in (review.get("contradictions") or [])[:3]]
    if str(review["confidence"]["level"]).upper() == "LOW" or review.get("reasons_to_reject"):
        out["ai_note"] = "CAUTION"
    return out
