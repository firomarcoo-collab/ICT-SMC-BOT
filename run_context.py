"""Run context (Phase G): WHICH program version, WHICH weights and WHICH settings produced a result. Every opportunity / confirmed signal carries a short
`ctx` id; the full context is written ONCE per distinct id to run_context.jsonl (append-only), so results can be compared per version.

Contains: program version (git commit read from the .git folder without running git, or APP_VERSION / version.txt, else 'unknown'), a fingerprint of the
weights (strategy weights, score maxima, the adaptive version that is active) and the values of a WHITELIST of setting names. Secrets can never appear:
only the names listed in SETTING_NAMES are read, nothing else from the environment.
"""
import hashlib
import json
import os
import time

SETTING_NAMES = ("NEWS_STRICT", "NEWS_BLOCK", "NEWS_POLICY_BTCUSD", "TARGET_ENGINE", "MTF_CONFLICT", "PERF_GATE", "FEED_GUARD_MODE", "BTC_INTENSIVE",
                 "ADDONS_MODE", "ADAPTIVE_MODE", "ADAPTIVE_AUTO_ACTIVATE", "SCORE_MODEL", "CONFIRM_MIN_SCORE", "MIN_NET_RR", "MARKET_HOURS_GATE",
                 "REQUIRE_SWEEP", "FIB_GATE", "SCALPER_ROLE", "KENAN_V2", "SIGNAL_TTL_HOURS", "MAX_SPREAD_RISK_FRAC", "SPREAD_ATR_MAX")
_HERE = os.path.dirname(os.path.abspath(__file__))
_CACHE = {"ts": 0.0, "ctx": None}
_WRITTEN = set()


def _file():
    return os.environ.get("RUN_CONTEXT_FILE") or os.path.join(_HERE, "run_context.jsonl")


def program_version():
    v = os.environ.get("APP_VERSION")
    if v:
        return str(v)[:40]
    try:
        with open(os.path.join(_HERE, "version.txt"), encoding="utf-8") as f:
            t = f.read().strip()
            if t:
                return t[:40]
    except OSError:
        pass
    try:
        head = open(os.path.join(_HERE, ".git", "HEAD"), encoding="utf-8").read().strip()
        if head.startswith("ref:"):
            ref = head.split(" ", 1)[1]
            try:
                return open(os.path.join(_HERE, ".git", *ref.split("/")), encoding="utf-8").read().strip()[:7]
            except OSError:
                for line in open(os.path.join(_HERE, ".git", "packed-refs"), encoding="utf-8"):
                    if line.strip().endswith(ref):
                        return line.split()[0][:7]
        return head[:7]
    except OSError:
        return "unknown"


def weights_info():
    info = {"strategy_weights": None, "score_max": None, "adaptive_active": None, "adaptive_mode": None}
    try:
        import unified_engine
        info["strategy_weights"] = dict(unified_engine.WEIGHTS)
    except Exception:                                              # noqa: BLE001
        pass
    try:
        import selective
        info["score_max"] = {"main": dict(selective.SCORE_MAX), "forex": dict(selective.FOREX_SCORE_MAX)}
    except Exception:                                              # noqa: BLE001
        pass
    try:
        import adaptive_learning_engine as ale
        info["adaptive_active"] = ale._load_w().get("active", 0)
        info["adaptive_mode"] = ale.mode()
    except Exception:                                              # noqa: BLE001
        pass
    return info


def settings():
    return {n: os.environ.get(n) for n in SETTING_NAMES if os.environ.get(n) not in (None, "")}


def context():
    """The full context dict with its ctx id. Cached for 60 s (a setting changed in the shell is picked up within a minute)."""
    now = time.time()
    if _CACHE["ctx"] is not None and now - _CACHE["ts"] < 60:
        return _CACHE["ctx"]
    body = {"program_version": program_version(), "weights": weights_info(), "settings": settings()}
    raw = json.dumps(body, sort_keys=True, default=str)
    ctx = dict(body, ctx=hashlib.sha1(raw.encode()).hexdigest()[:12], weights_fp=hashlib.sha1(json.dumps(body["weights"], sort_keys=True, default=str).encode()).hexdigest()[:8])
    _CACHE.update(ts=now, ctx=ctx)
    return ctx


def stamp():
    """ctx id of the running configuration; writes its full description once. Never raises ('unknown' on any failure)."""
    try:
        c = context()
        if c["ctx"] not in _WRITTEN:
            _WRITTEN.add(c["ctx"])
            seen = False
            try:
                with open(_file(), encoding="utf-8", errors="replace") as f:
                    seen = any(f'"ctx": "{c["ctx"]}"' in line for line in f)
            except OSError:
                pass
            if not seen:
                with open(_file(), "a", encoding="utf-8") as f:
                    f.write(json.dumps(dict(c, ts=int(now_ts())), default=str) + "\n")
        return c["ctx"]
    except Exception:                                              # noqa: BLE001
        return "unknown"


def now_ts():
    return time.time()


def load_all():
    """{ctx id: context dict} from run_context.jsonl (damaged lines / rows without a ctx id are skipped)."""
    import safe_io
    return {r["ctx"]: r for r in safe_io.read_jsonl(_file()) if isinstance(r.get("ctx"), str)}


def reset_cache():
    _CACHE.update(ts=0.0, ctx=None)
    _WRITTEN.clear()
