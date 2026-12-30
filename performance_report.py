"""Unified performance report (Phase G). READ-ONLY: it only reads the bot's own records and prints / returns a report. Nothing here trades, notifies or
changes a setting.

Honest-measurement rules (all enforced here):
  * VIRTUAL results (the tracker follows each confirmed signal on closed candles: win = target touched, loss = stop touched) are kept apart from
    MANUAL trades you entered yourself (manual_trades.jsonl). They are never added together. A BTCUSD result of the bot is measured on the Binance BTCUSDT
    feed; your MT5 BTCUSD trades live only in the manual section: the two prices are never mixed.
  * A CONFIRMED signal is not a winner. Only signals with a recorded result count; the rest are listed as unresolved.
  * Every row is counted once: duplicate ids, and the same idea repeated (same market, side and entry inside 15 minutes), are dropped.
  * Every figure shows n and the measurement period. Win rate / profit factor are shown only from MIN_RATE_N closed trades (default 30), below that
    the report says "insufficient sample" instead of a misleading percentage.
  * R of a virtual win is the signal's own reward/risk to its target (before spread and slippage); a loss is -1R. Max drawdown is in R on the closed order.
Usage: python performance_report.py [--json] [--manual-add MARKET SIDE R [note]]
"""
import json
import math
import os
import sys
from datetime import datetime, timezone

import adaptive_learning_engine as ale

SESSIONS_UNKNOWN = "UNKNOWN"


def min_rate_n():
    try:
        return int(os.environ.get("MIN_RATE_N") or 30)
    except ValueError:
        return 30


def manual_file():
    return os.environ.get("MANUAL_TRADES_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "manual_trades.jsonl")


# ----- data -----

def _valid(r):
    try:
        return bool(r.get("market")) and math.isfinite(float(r["R"])) and not r.get("untrusted")
    except (KeyError, TypeError, ValueError):
        return False


def _num_ts(r):
    try:
        return float(r.get("closed_ts") or r.get("ts") or 0)
    except (TypeError, ValueError):
        return 0.0


def clean(rows):
    """Chronological, one row per id, one row per repeated idea, only valid and trusted rows. Returns (rows, dropped dict)."""
    drop = {"invalid": 0, "duplicate_id": 0, "repeated_idea": 0}
    out, ids, ideas = [], set(), set()
    rows = [r for r in rows if isinstance(r, dict)]
    for r in sorted(rows, key=lambda x: _num_ts(x)):
        if not _valid(r):
            drop["invalid"] += 1
            continue
        rid = r.get("id")
        if rid is not None and rid in ids:
            drop["duplicate_id"] += 1
            continue
        try:
            idea = (r["market"], str(r.get("side")).lower(), round(float(r["entry"]), 5), int(r["ts"]) // 900)
        except (KeyError, TypeError, ValueError):
            idea = None
        if idea is not None and idea in ideas:
            drop["repeated_idea"] += 1
            continue
        if rid is not None:
            ids.add(rid)
        if idea is not None:
            ideas.add(idea)
        out.append(r)
    return out, drop


def virtual_rows():
    return clean(ale.closed())


def manual_rows():
    import safe_io
    rows = []
    for r in safe_io.read_jsonl(manual_file()):
        try:
            rows.append(dict(r, closed_ts=r.get("ts"), agree=[], R=float(r["R"])))
        except (KeyError, TypeError, ValueError):
            continue
    return clean(rows)


def manual_add(market, side, r, note="", now_ts=None):
    """Append one manual trade you took in MT5 (R multiple). Returns the row; raises ValueError on bad input. Never edits earlier rows."""
    side = str(side).lower()
    if side not in ("buy", "sell"):
        raise ValueError("side must be buy or sell")
    r = float(r)
    if not math.isfinite(r):
        raise ValueError("R must be a number")
    ts = int(now_ts or datetime.now(timezone.utc).timestamp())
    row = {"id": f"manual-{market}-{ts}", "ts": ts, "market": str(market).upper(), "side": side, "R": r, "note": str(note)[:200], "source": "manual"}
    with open(manual_file(), "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


# ----- statistics -----

def measure(rows):
    """Stats of a list of rows with the honesty rules: n and period always, rates only from MIN_RATE_N."""
    rs = [float(r["R"]) for r in rows]
    n = len(rs)
    ts = [r.get("closed_ts") or r.get("ts") for r in rows if (r.get("closed_ts") or r.get("ts"))]
    out = {"n": n, "first": min(ts) if ts else None, "last": max(ts) if ts else None}
    if not n:
        out.update(sufficient=False, note="no closed trades")
        return out
    s = ale.stats(rs)
    ok = n >= min_rate_n()
    out.update(sufficient=ok, avg_r=s["expectancy"], expectancy=s["expectancy"], max_dd=s["max_dd"], wins=s["wins"], losses=n - s["wins"],
               win_rate=s["win_rate"] if ok else None, pf=s["pf"] if ok else None,
               note="" if ok else f"insufficient sample ({n}/{min_rate_n()}): win rate and profit factor withheld")
    return out


def group(rows, keyfn, many=False):
    d = {}
    for r in rows:
        for k in (keyfn(r) if many else [keyfn(r)]):
            d.setdefault(k, []).append(r)
    return {k: measure(v) for k, v in sorted(d.items(), key=lambda kv: str(kv[0]))}


def _version(ctxs, r):
    return (ctxs.get(r.get("ctx")) or {}).get("program_version", "unknown")


def _weights(ctxs, r):
    return (ctxs.get(r.get("ctx")) or {}).get("weights_fp", "unknown")


def version_comparison(rows, ctxs, minimum=10):
    """Each strategy (and 'ALL') per program version, in order of first appearance, with the change between consecutive versions. Not comparable when
    either side has fewer than `minimum` closed trades."""
    order = []
    for r in rows:
        v = _version(ctxs, r)
        if v not in order:
            order.append(v)
    out = {}
    for strat in ("ALL",) + ale.STRATS:
        per = {}
        for v in order:
            sel = [r for r in rows if _version(ctxs, r) == v and (strat == "ALL" or strat in r.get("agree", []))]
            per[v] = measure(sel)
        steps = []
        for a, b in zip(order, order[1:]):
            pa, pb = per[a], per[b]
            comparable = pa["n"] >= minimum and pb["n"] >= minimum
            steps.append({"from": a, "to": b, "comparable": comparable,
                          "delta_avg_r": round(pb["avg_r"] - pa["avg_r"], 3) if comparable else None,
                          "note": "" if comparable else f"not comparable: needs {minimum}+ closed trades on both sides (n {pa['n']} / {pb['n']})"})
        out[strat] = {"versions": per, "steps": steps}
    return out


def funnel():
    """Opportunities counted ONCE per id and status (opportunity_history.jsonl), per market, plus the rejection reasons of the audit log. Damaged / incomplete
    rows are skipped."""
    import opportunity_history
    import safe_io
    seen, counts, ts = set(), {}, []
    for r in opportunity_history.read():
        k = (r.get("id"), r.get("status"))
        if k in seen:
            continue
        seen.add(k)
        ts.append(_num_ts(r))
        mk = str(r.get("market") or "?")
        counts.setdefault(mk, {}).setdefault(r["status"], 0)
        counts[mk][r["status"]] += 1
    reasons, rts = {}, []
    for a in safe_io.read_jsonl(os.environ.get("OPP_AUDIT_FILE") or "opportunity_audit.jsonl"):
        if a.get("category") in ("CONTEXT",) or not a.get("code"):
            continue
        key = (str(a.get("code")), str(a.get("category")))
        reasons[key] = reasons.get(key, 0) + 1
        rts.append(_num_ts(a))
    top = sorted(reasons.items(), key=lambda kv: -kv[1])[:15]
    return {"per_market": counts, "period": [min(ts), max(ts)] if ts else None, "n_status_changes": len(seen),
            "rejections": [{"code": c, "category": cat, "count": n} for (c, cat), n in top],
            "rejection_period": [min(rts), max(rts)] if rts else None}


def _safe(fn, default, errors, label):
    """One damaged source must not take the whole report down: the section is replaced by `default` and the problem is listed under report['errors']."""
    try:
        return fn()
    except Exception as e:                                         # noqa: BLE001
        errors.append(f"{label}: {type(e).__name__}")
        return default


_EMPTY = {"n": 0, "first": None, "last": None, "sufficient": False, "note": "no closed trades"}


def build():
    errors = []
    rows, dropped = _safe(virtual_rows, ([], {"invalid": 0, "duplicate_id": 0, "repeated_idea": 0}), errors, "virtual results")
    manual, mdropped = _safe(manual_rows, ([], {"invalid": 0, "duplicate_id": 0, "repeated_idea": 0}), errors, "manual trades")
    ctxs = {}
    try:
        import run_context
        ctxs = _safe(run_context.load_all, {}, errors, "run context")
    except Exception:                                              # noqa: BLE001
        pass
    allrows = _safe(lambda: ale._read(ale.signals_file()), [], errors, "signals file")
    sigs = [r for r in allrows if r.get("type") == "signal"]
    closed_ids = {r.get("id") for r in allrows if r.get("type") == "result"}      # a signal with NO result yet (dropped duplicates still have theirs)
    g = lambda fn, label: _safe(fn, {}, errors, label)
    virtual = {
        "overall": _safe(lambda: measure(rows), dict(_EMPTY), errors, "overall"), "dropped": dropped,
        "per_market": g(lambda: group(rows, lambda r: r["market"]), "per market"),
        "per_side": g(lambda: group(rows, lambda r: str(r.get("side")).lower()), "per side"),
        "per_market_side": g(lambda: group(rows, lambda r: f"{r['market']} {str(r.get('side')).lower()}"), "per market and side"),
        "per_session": g(lambda: group(rows, lambda r: r.get("session") or SESSIONS_UNKNOWN), "per session"),
        "per_regime": g(lambda: group(rows, lambda r: r.get("regime") or "UNKNOWN"), "per regime"),
        "per_strategy": g(lambda: group(rows, lambda r: [x for x in r.get("agree", []) if x in ale.STRATS] or ["none"], many=True), "per strategy"),
        "per_program_version": g(lambda: group(rows, lambda r: _version(ctxs, r)), "per program version"),
        "per_weights": g(lambda: group(rows, lambda r: _weights(ctxs, r)), "per weights"),
        "version_comparison": g(lambda: version_comparison(rows, ctxs), "version comparison"),
        "confirmed_recorded": len(sigs), "unresolved": len([x for x in sigs if x.get("id") not in closed_ids]),
        "feed_note": "BTCUSD results use the Binance BTCUSDT feed, not the MT5 BTCUSD price",
    }
    return {
        "generated": int(datetime.now(timezone.utc).timestamp()), "errors": errors, "virtual": virtual,
        "manual": {"overall": _safe(lambda: measure(manual), dict(_EMPTY), errors, "manual overall"), "dropped": mdropped,
                   "per_market": g(lambda: group(manual, lambda r: r["market"]), "manual per market"),
                   "note": "trades you entered yourself (MT5 prices); never added to the virtual results"},
        "funnel": _safe(funnel, {"per_market": {}, "period": None, "n_status_changes": 0, "rejections": [], "rejection_period": None}, errors, "funnel"),
    }


# ----- text -----

def _d(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d") if ts else "-"


def _line(name, m):
    per = f"{_d(m['first'])}..{_d(m['last'])}"
    if not m["n"]:
        return f"  {name}: n=0 (no closed trades)"
    base = f"  {name}: n={m['n']} ({per}) avg R {m['avg_r']:+.2f} | max DD {m['max_dd']}R"
    if m["sufficient"]:
        return base + f" | win rate {m['win_rate']}% | PF {m['pf']}"
    return base + f" | {m['note']}"


def render(rep):
    v, man, fu = rep["virtual"], rep["manual"], rep["funnel"]
    L = ["KENAN TRADER AI - UNIFIED PERFORMANCE REPORT (alerts only; virtual results are NOT executed trades)",
         f"Measurement: virtual results = signals followed on closed candles. Manual = trades you entered. Never mixed. {v['feed_note']}.",
         f"Dropped as duplicates / invalid: {v['dropped']}", "", "VIRTUAL - overall", _line("all", v["overall"]),
         f"  confirmed signals recorded: {v['confirmed_recorded']} | closed with a result: {v['overall']['n']} | unresolved: {v['unresolved']} (not counted as wins)"]
    for title, key in (("per market", "per_market"), ("per strategy (a trade counts under every strategy that agreed: not additive)", "per_strategy"),
                       ("per session", "per_session"), ("per side", "per_side"), ("per market and side", "per_market_side"), ("per regime", "per_regime"),
                       ("per program version", "per_program_version"), ("per weights fingerprint", "per_weights")):
        L += ["", f"VIRTUAL - {title}"] + [_line(k, m) for k, m in v[key].items()]
    L += ["", "VIRTUAL - version comparison (before / after)"]
    for strat, d in v["version_comparison"].items():
        for st in d["steps"]:
            L.append(f"  {strat}: {st['from']} -> {st['to']}: " + (f"avg R change {st['delta_avg_r']:+.3f}" if st["comparable"] else st["note"]))
    if not any(d["steps"] for d in v["version_comparison"].values()):
        L.append("  only one program version recorded so far: nothing to compare")
    L += ["", "MANUAL (your own MT5 trades)", _line("all", man["overall"])] + [_line(k, m) for k, m in man["per_market"].items()]
    L += ["", f"OPPORTUNITY FUNNEL (each id counted once per status; period {_d(fu['period'][0]) if fu['period'] else '-'}..{_d(fu['period'][1]) if fu['period'] else '-'})"]
    for mk, c in sorted(fu["per_market"].items()):
        L.append(f"  {mk}: " + ", ".join(f"{s} {n}" for s, n in sorted(c.items())))
    if not fu["per_market"]:
        L.append("  no opportunity history recorded yet")
    L += ["", "REJECTION REASONS (audit log)"] + [f"  {r['code']} ({r['category']}): {r['count']}" for r in fu["rejections"]]
    if not fu["rejections"]:
        L.append("  none recorded")
    if rep.get("errors"):
        L += ["", "DATA PROBLEMS (those sections were skipped, nothing else was affected): " + "; ".join(rep["errors"])]
    L += ["", "Small samples prove nothing. No figure here is a promise or a win probability."]
    return "\n".join(L)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--manual-add"] and len(a) >= 4:
        print(json.dumps(manual_add(a[1], a[2], a[3], " ".join(a[4:]))))
    else:
        rep = build()
        print(json.dumps(rep, indent=1, default=str) if "--json" in a else render(rep))
