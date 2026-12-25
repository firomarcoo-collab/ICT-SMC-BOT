"""Market evidence ledger: one record per opportunity (market, side, bar) listing every piece of evidence with its source, timeframe and formation time.
Correlated evidence (FVG / IFVG / OB; Wyckoff + breakout) is grouped so it is counted once. Append-only JSON lines in EVIDENCE_LEDGER_FILE
(default evidence_ledger.jsonl). A record is written once per (market, side, bar_ts, regime); after a restart the tail of the file is read to avoid a repeat."""
import json
import os
import time

CORE_GROUPS = {"liquidity": "liquidity", "bos_mss": "structure", "choch": "structure", "mss": "structure", "fvg_ob": "imbalance", "fvg": "imbalance", "ifvg": "imbalance",
               "ob": "imbalance"}
_SEEN = set()
_LOADED = False


def _path():
    return os.environ.get("EVIDENCE_LEDGER_FILE") or "evidence_ledger.jsonl"


def _load_tail():
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    try:
        with open(_path(), encoding="utf-8") as f:
            for line in f.readlines()[-300:]:
                try:
                    _SEEN.add(json.loads(line)["key"])
                except Exception:                                  # noqa: BLE001
                    continue
    except OSError:
        pass


def reset():
    global _LOADED
    _SEEN.clear()
    _LOADED = False


def build(market, side, now_ts, regime, verdict, results, core=None, bias=None, bar_ts=None):
    """core: {'checks': {...}, 'smc': 'CONFIRMED'/..., 'scalper': {...}, 'pulse': '...'}; bias: {'h4','h1'}. Returns the record dict."""
    core = core or {}
    ev = []
    for k, v in (core.get("checks") or {}).items():
        ev.append({"family": k, "group": CORE_GROUPS.get(k, k), "source": "unified_engine.main", "tf": "M15/M5", "formed_ts": None, "state": bool(v), "available": True})
    for name, r in (results or {}).items():
        ev.append({"family": name, "group": __import__("strategy_selector").GROUP.get(name, name), "source": f"strategy_engines.{name}", "tf": r.get("tf"),
                   "formed_ts": r.get("formed_ts"), "state": r.get("state"), "side": r.get("side"), "available": r.get("available"), "reason": r.get("reason", "")[:160]})
    groups = {}
    for e in ev:
        if e.get("available") and (e.get("state") is True or (isinstance(e.get("state"), str) and e.get("side"))):     # only evidence that points somewhere counts
            groups.setdefault(e["group"], []).append(e["family"])
    return {"ts": int(now_ts), "market": market, "side": side, "bar_ts": bar_ts, "key": f"{market}|{side}|{bar_ts}|{regime.get('regime')}",
            "regime": {"name": regime.get("regime"), "confidence": regime.get("confidence"), "data_quality": regime.get("data_quality"), "reasons": regime.get("reasons")},
            "bias": bias or {}, "evidence": ev, "independent_groups": {g: m for g, m in groups.items()},
            "smc": core.get("smc"), "scalper": core.get("scalper"), "pulse": core.get("pulse"),
            "addon_verdict": {k: verdict.get(k) for k in ("used", "neutral", "support_groups", "oppose_groups", "need", "met", "block", "code")}}


def write(rec):
    """Appends the record once. Returns True when written. Never raises."""
    try:
        _load_tail()
        if rec["key"] in _SEEN:
            return False
        _SEEN.add(rec["key"])
        with open(_path(), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        return True
    except Exception:                                              # noqa: BLE001
        return False
