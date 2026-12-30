"""CONFIRMATION DIAGNOSTICS (read-only, signals only): for one market, the state of every mandatory condition of the main SELECTIVE chain, each with a reason.

  PASS              the condition is met on closed candles
  FAIL              it was evaluated and is not met
  PENDING           it waits for an event that has not happened yet (the retest, the next closed confirmation candle)
  DATA UNAVAILABLE  it could not be evaluated: stale / missing data, a scan that stopped before reaching it, or a fact the chain does not report

It only READS what the engine already stored (unified_state.json: main, main_status, votes). It changes no decision, no threshold, no condition and writes
nothing. Any error returns an empty list (never raises). Used by the opportunity cards (field `diag`), `unified_board.py` and the diagnostic text."""
from __future__ import annotations

PASS, FAIL, PENDING, UNAVAILABLE = "PASS", "FAIL", "PENDING", "DATA UNAVAILABLE"
STALE_STATUS_S = 900                         # a main-chain evaluation older than this says the scan is not running / not reaching the market

CONDITIONS = (("data", "Market open and data fresh"), ("htf", "H1/H4 alignment"), ("liquidity", "Liquidity sweep"), ("bos_mss", "CHoCH/MSS"),
              ("displacement", "Displacement"), ("fvg_ob", "FVG/OB zone"), ("retest", "Zone retest"), ("confirm", "Closed M15 confirmation candle"))
_EVENT_KEYS = ("retest", "confirm")           # conditions that are normally still to come while the earlier ones stand


def _row(key, name, state, reason):
    return {"key": key, "condition": name, "state": state, "reason": str(reason)[:140]}


def _data_problem(reasons):
    """(kind, text): 'data' when the chain stopped on the data, 'late' when only the confirmation candle is old, 'other' / None otherwise."""
    for r in reasons or []:
        t = str(r).lower()
        if "data status" in t or "not enough closed" in t or "stale" in t or "market closed" in t or "feed" in t or "no candles" in t:
            return "data", str(r)
        if "too old" in t or "waiting for the latest" in t:
            return "late", str(r)
    return None, (str(reasons[0]) if reasons else "")


def from_main(main):
    """The main chain HAS a live signal: its own mandatory conditions (unified_engine.mandatory)."""
    c, parts = main.get("checks") or {}, main.get("parts") or {}
    got = {"htf": c.get("htf"), "liquidity": c.get("liquidity"), "bos_mss": c.get("bos_mss"), "displacement": (parts.get("displacement") or 0) > 0,
           "fvg_ob": c.get("fvg_ob"), "retest": c.get("retest"), "confirm": c.get("confirm")}
    rows = [_row("data", dict(CONDITIONS)["data"], PASS, "a live main-chain signal exists")]
    for key, name in CONDITIONS[1:]:
        ok = got.get(key)
        rows.append(_row(key, name, PASS if ok else FAIL, "met on closed candles" if ok else "not met in the live signal"))
    return rows


def from_status(ms, now_ts):
    """No live signal: classify from the latest stored evaluation (main_status). `checks` empty means the chain never reached the conditions."""
    if not ms:
        return [_row(k, n, UNAVAILABLE, "the main chain has not reported this market yet (scan not run or not reaching it)") for k, n in CONDITIONS]
    age = max(0, int(now_ts) - int(ms.get("ts") or 0))
    reasons = ms.get("reasons") or []
    if age > STALE_STATUS_S:
        return [_row(k, n, UNAVAILABLE, f"last evaluation was {age // 60} min ago: the scan is not reaching this market") for k, n in CONDITIONS]
    checks = ms.get("checks") or {}
    kind, text = _data_problem(reasons)
    if not checks:                                                   # the chain stopped before computing any condition
        rows = [_row("data", dict(CONDITIONS)["data"], UNAVAILABLE if kind == "data" else PASS if kind == "late" else PENDING, text or "stopped before the conditions")]
        for key, name in CONDITIONS[1:]:
            if key == "confirm" and kind == "late":
                rows.append(_row(key, name, PENDING, text + " (waits for the next closed candle)"))
            else:
                rows.append(_row(key, name, UNAVAILABLE, "not evaluated: " + (text or "the chain stopped early")))
        return rows
    rows = [_row("data", dict(CONDITIONS)["data"], PASS, "evaluated on live data")]
    earlier = all(checks.get(k) for k in ("liquidity", "bos_mss", "fvg_ob"))
    for key, name in CONDITIONS[1:]:
        if key == "displacement":
            rows.append(_row(key, name, UNAVAILABLE, "the chain does not report displacement separately while it waits"))
        elif key not in checks:
            rows.append(_row(key, name, UNAVAILABLE, "not reported by this evaluation"))
        elif checks[key]:
            rows.append(_row(key, name, PASS, "met on closed candles"))
        elif key in _EVENT_KEYS and earlier:
            rows.append(_row(key, name, PENDING, "structure stands; waiting for " + ("the zone to be retested" if key == "retest" else "a closed confirmation candle")))
        else:
            rows.append(_row(key, name, FAIL, (text or "not met")))
    return rows


def build(market, now_ts, d=None):
    """Rows for one market from the stored engine state. Never raises; [] on any problem."""
    try:
        import unified_engine as ue
        market = ue._canon(market)
        d = d or ue._load()
        _votes, main = ue._live(d, market, int(now_ts))
        if main:
            return from_main(main)
        return from_status((d.get("main_status") or {}).get(market), now_ts)
    except Exception:                                                # noqa: BLE001
        return []


def compact(rows):
    """The short form stored on cards: [[condition name, state, reason], ...]."""
    return [[r["condition"], r["state"], r["reason"][:90]] for r in rows or []]


def text(rows, market=""):
    if not rows:
        return f"CONFIRMATION DIAGNOSTICS {market}: no data"
    out = [f"CONFIRMATION DIAGNOSTICS {market}"]
    out += [f"  {r['state']:<16} {r['condition']}: {r['reason']}" for r in rows]
    return "\n".join(out)
