"""Opportunity history (Phase G): one append-only line per STATUS CHANGE of an opportunity (WATCH, AWAITING_CONFIRMATION, CONFIRMED_ENTRY, INVALIDATED,
EXPIRED ...), stamped with the run context. This is what the performance report counts, so the funnel is measured once per opportunity id and status,
not once per scan. File: opportunity_history.jsonl (OPP_HISTORY_FILE). Never raises, never deletes."""
import json
import os

_LAST = {}          # id -> last status written
_LOADED = [False]


def _file():
    return os.environ.get("OPP_HISTORY_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "opportunity_history.jsonl")


def reset():
    _LAST.clear()
    _LOADED[0] = False


def _load_last():
    if _LOADED[0]:
        return
    _LOADED[0] = True
    import safe_io
    for r in safe_io.read_jsonl(_file()):
        if r.get("id") is not None and r.get("status"):
            _LAST[r["id"]] = r["status"]


def observe(items, now_ts):
    """items: {id: opportunity dict} (the snapshot's 'opps'). Writes the changes since the last call; returns how many lines were written."""
    try:
        _load_last()
        rows = []
        for k, it in items.items():
            st = it.get("status")
            if not st or _LAST.get(k) == st:
                continue
            rows.append({"ts": int(now_ts), "id": k, "market": it.get("market"), "side": it.get("side"), "status": st, "prev": _LAST.get(k),
                         "tf": it.get("tf"), "ctx": _ctx()})
            _LAST[k] = st
        if rows:
            with open(_file(), "a", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
        return len(rows)
    except Exception:                                              # noqa: BLE001
        return 0


def _ctx():
    try:
        import run_context
        return run_context.stamp()
    except Exception:                                              # noqa: BLE001
        return "unknown"


def read():
    """Valid history rows (dicts with an id and a status); damaged lines are skipped."""
    import safe_io
    return [r for r in safe_io.read_jsonl(_file()) if r.get("id") is not None and r.get("status")]
