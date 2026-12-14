"""Dry-run validation report (signals only, nothing is executed). Reads unified_decisions.jsonl, unified_state.json and bot_debug.log.
Usage: python validation_report.py [hours]   (default 24). It reports COUNTS only: it says nothing about accuracy or profit."""
from __future__ import annotations

import json
import os
import sys
import time


def _rows(path, since):
    out = []
    try:
        with open(path) as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("ts", 0) >= since:
                    out.append(r)
    except OSError:
        pass
    return out


def build(hours=24, now=None, log_path=None, state_path=None, debug_path=None):
    now = now or time.time()
    since = now - hours * 3600
    rows = _rows(log_path or os.environ.get("UNIFIED_LOG_FILE", "unified_decisions.jsonl"), since)
    try:
        with open(state_path or os.environ.get("UNIFIED_FILE", "unified_state.json")) as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    sent = {k: t for k, t in (st.get("sent") or {}).items() if t >= since}
    by_main = {}
    for r in rows:
        if r.get("main_id"):
            by_main.setdefault((r["market"], r["main_id"]), []).append(r)
    confirmed_ids = {k for k, v in by_main.items() if any(str(x.get("decision", "")).startswith("CONFIRMED") for x in v)}
    conflicts = {(r["market"], tuple(r.get("reasons") or [])) for r in rows if r.get("decision") == "NO TRADE" or r.get("direction") == "CONFLICTED"}
    reasons = {}
    for k, v in by_main.items():
        if k not in confirmed_ids:
            why = (v[-1].get("reasons") or ["no reason recorded"])[0][:90]
            reasons[why] = reasons.get(why, 0) + 1
    errors = warns = 0
    try:
        with open(debug_path or os.environ.get("BOT_DEBUG_LOG", "bot_debug.log"), errors="replace") as f:
            for line in f:
                errors += " ERROR " in line or "Traceback" in line
                warns += " WARNING " in line
    except OSError:
        pass
    stats = st.get("stats") or {}
    return {"hours": hours, "decision_lines": len(rows), "markets": sorted({r["market"] for r in rows}),
            "analyzed_setups": len(by_main), "rejected_or_waiting_setups": len(by_main) - len(confirmed_ids),
            "conflicts": len(conflicts), "confirmed_buy": sum(1 for k in sent if "-UNI-buy-" in k),
            "confirmed_sell": sum(1 for k in sent if "-UNI-sell-" in k), "duplicates_blocked": stats.get("duplicates_blocked", 0),
            "module_alerts_downgraded": stats.get("module_alerts_downgraded", 0),
            "shadow": {k: stats.get("shadow_" + k, 0) for k in ("checked", "wrong_half", "abnormal_regime", "single_support")}, "errors": errors, "warnings": warns,
            "protocol": {k: stats.get("protocol_" + k, 0) for k in ("checked", "aplus", "b", "reject", "blocked")},
            "ladder": {k: stats.get("ladder_" + k, 0) for k in ("tp1", "tp2", "tp3", "sl", "be")},
            "top_reasons": sorted(reasons.items(), key=lambda x: -x[1])[:5]}


def text(r):
    lines = [f"KENAN TRADER AI - DRY-RUN VALIDATION (last {r['hours']} h, signals only, nothing executed)",
             f"Markets seen: {', '.join(r['markets']) or 'none'} | decision lines: {r['decision_lines']}",
             f"Analyzed setups: {r['analyzed_setups']}", f"Rejected / still waiting: {r['rejected_or_waiting_setups']}",
             f"Conflicts detected: {r['conflicts']}", f"Confirmed BUY: {r['confirmed_buy']} | Confirmed SELL: {r['confirmed_sell']}",
             f"Duplicate confirmations blocked: {r['duplicates_blocked']}",
             f"Module alerts downgraded to information: {r['module_alerts_downgraded']}",
             f"Extra quality checks (observing only) on {r['shadow']['checked']} confirmed signals: would flag wrong half {r['shadow']['wrong_half']}, "
             f"abnormal regime {r['shadow']['abnormal_regime']}, single support {r['shadow']['single_support']}",
             f"Protocol grade (observing only; PROTOCOL_ENFORCE=1 would block rejects) on {r['protocol']['checked']} confirmed signals: A+ {r['protocol']['aplus']}, "
             f"B {r['protocol']['b']}, would reject {r['protocol']['reject']}, blocked {r['protocol']['blocked']}",
             f"Ladder follow-up on confirmed signals (closed M5 candles, stop first): TP1 {r['ladder']['tp1']}, TP2 {r['ladder']['tp2']}, TP3 {r['ladder']['tp3']}, "
             f"stopped {r['ladder']['sl']}, back at entry {r['ladder']['be']}",
             f"Software errors in bot_debug.log: {r['errors']} (warnings: {r['warnings']})"]
    if r["top_reasons"]:
        lines.append("Main reasons for no entry:")
        lines += [f"  {n}x {w}" for w, n in r["top_reasons"]]
    if not r["decision_lines"]:
        lines.append("No data: run the bot first (python ict_alerts.py), then run this again.")
    lines.append("These are counts of a short test. They say nothing about accuracy or profit.")
    return "\n".join(lines)


if __name__ == "__main__":
    print(text(build(float(sys.argv[1]) if len(sys.argv) > 1 else 24)))
