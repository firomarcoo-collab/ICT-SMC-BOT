"""Feed Guard (Phase B): per-source circuit breaker, exponential backoff, request-rate counters, cross-source price comparison and candle quality
observation. It sits BESIDE the existing fetch path and never replaces it.

FEED_GUARD_MODE:
  observe (default)  everything is measured and logged (feed_guard.jsonl / feed_guard.json); live decisions and fetching are NOT changed.
  enforce            an OPEN breaker / active backoff makes `allow(source)` return False so the caller skips that host for now (implemented, OFF by default).
  off                the guard does nothing.

States per source (host): CLOSED -> OPEN after FEED_BREAKER_FAILS consecutive failures -> HALF_OPEN after the cool-down (one probe) -> CLOSED on success.
Backoff: FEED_BACKOFF_BASE * 2^(failures-1), capped at FEED_BACKOFF_MAX; an HTTP 429 / 503 Retry-After header is honoured.
Never raises into the caller, never writes outside FEED_GUARD_FILE / FEED_GUARD_LOG, never trades.
"""
import json
import os
import re
import threading
import time

CLOSED, OPEN, HALF_OPEN = "CLOSED", "OPEN", "HALF_OPEN"
_LOCK = threading.Lock()
_S = {}            # source -> state dict
_PRICES = {}       # market -> {source: (ts, price)}
_LAST_SAVE = [0.0]

TOLERANCE_PCT = {"crypto": 0.30, "forex": 0.05, "gold": 0.15, "us_index": 0.20, "dax": 0.20}   # max price gap between two independent sources


def mode():
    v = str(os.environ.get("FEED_GUARD_MODE", "observe")).strip().lower()
    return v if v in ("off", "observe", "enforce") else "observe"


def _num(env, default):
    try:
        return float(os.environ.get(env) or default)
    except ValueError:
        return float(default)


def _file():
    return os.environ.get("FEED_GUARD_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "feed_guard.json")


def _log_file():
    return os.environ.get("FEED_GUARD_LOG") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "feed_guard.jsonl")


def source_of(url_or_name):
    """Host of a URL ('api.binance.com'), or the name itself."""
    s = str(url_or_name or "")
    if "://" in s:
        s = s.split("://", 1)[1].split("/", 1)[0]
    return s.lower()


def _st(src):
    return _S.setdefault(src, {"state": CLOSED, "fails": 0, "opened_at": None, "next_ok": 0.0, "ok": 0, "err": 0, "last_error": "", "last_ok": None,
                               "reqs": [], "backoff": 0.0})


def _rotate_log(path):
    """Safe rotation of the events log: once it passes FEED_LOG_MAX_BYTES (default 5 MB) it is RENAMED to <log>.<unix time> and a new file starts. Nothing is
    deleted or overwritten (old parts stay for you to archive), the circuit-breaker state lives in feed_guard.json and is not touched, and a failed rename just
    keeps appending to the same file: monitoring never stops because of the log."""
    try:
        if os.path.getsize(path) < _num("FEED_LOG_MAX_BYTES", 5_000_000):
            return
        target = f"{path}.{int(time.time())}"
        n = 0
        while os.path.exists(target):
            n += 1
            target = f"{path}.{int(time.time())}.{n}"
        os.rename(path, target)
    except OSError:
        pass


def _event(kind, src, **kw):
    if mode() == "off":
        return
    try:
        _rotate_log(_log_file())
        with open(_log_file(), "a", encoding="utf-8") as f:
            f.write(json.dumps(dict(ts=int(time.time()), event=kind, source=src, mode=mode(), **kw), ensure_ascii=False) + "\n")
    except Exception:                                              # noqa: BLE001
        pass


def save(force=False):
    if mode() == "off" or (not force and time.time() - _LAST_SAVE[0] < 30):
        return
    _LAST_SAVE[0] = time.time()
    try:
        tmp = _file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"saved": int(time.time()), "sources": {k: {a: b for a, b in v.items() if a != "reqs"} for k, v in _S.items()}}, f, indent=1)
        os.replace(tmp, _file())
    except Exception:                                              # noqa: BLE001
        pass


def load():
    """Restore breaker state after a restart (an OPEN breaker keeps its cool-down)."""
    try:
        with open(_file(), encoding="utf-8") as f:
            d = json.load(f)
        for k, v in (d.get("sources") or {}).items():
            st = _st(k)
            st.update({a: v[a] for a in ("state", "fails", "opened_at", "next_ok", "ok", "err", "last_error", "last_ok", "backoff") if a in v})
    except Exception:                                              # noqa: BLE001
        pass


def reset():
    _S.clear()
    _PRICES.clear()
    _QSEEN.clear()
    _LAST_SAVE[0] = 0.0


# ----- circuit breaker / backoff -----

def allow(src, now=None):
    """True when a request to this source may go out. In observe mode always True (the verdict is only logged)."""
    if mode() == "off":
        return True
    now = time.time() if now is None else now
    try:
        with _LOCK:
            st = _st(src)
            blocked = False
            if st["state"] == OPEN:
                if now >= st["next_ok"]:
                    st["state"] = HALF_OPEN                        # one probe request is allowed
                    _event("half_open", src)
                else:
                    blocked = True
            elif st["next_ok"] and now < st["next_ok"] and st["fails"]:
                blocked = True                                     # backoff window
            if blocked and mode() == "observe":
                st.setdefault("would_block", 0)
                st["would_block"] += 1
                return True
            return not blocked
    except Exception:                                              # noqa: BLE001
        return True


def record(src, ok, error="", retry_after=None, now=None):
    """Result of one request. Updates counters, breaker state and backoff; returns the state name."""
    if mode() == "off":
        return CLOSED
    now = time.time() if now is None else now
    try:
        with _LOCK:
            st = _st(src)
            st["reqs"] = [t for t in st["reqs"] if now - t < 60] + [now]
            if ok:
                if st["state"] != CLOSED:
                    _event("closed", src, after_fails=st["fails"])
                st.update(state=CLOSED, fails=0, next_ok=0.0, opened_at=None, backoff=0.0, last_ok=int(now))
                st["ok"] += 1
            else:
                st["err"] += 1
                st["fails"] += 1
                st["last_error"] = str(error)[:120]
                back = min(_num("FEED_BACKOFF_MAX", 300), _num("FEED_BACKOFF_BASE", 5) * 2 ** (st["fails"] - 1))
                if retry_after:
                    back = max(back, min(float(retry_after), _num("FEED_BACKOFF_MAX", 300)))
                st["backoff"] = back
                st["next_ok"] = now + back
                if st["state"] == HALF_OPEN or st["fails"] >= int(_num("FEED_BREAKER_FAILS", 3)):
                    if st["state"] != OPEN:
                        _event("open", src, fails=st["fails"], error=st["last_error"], cooldown=back)
                    st.update(state=OPEN, opened_at=int(now))
                else:
                    _event("backoff", src, fails=st["fails"], error=st["last_error"], wait=back)
            state = st["state"]
        save()
        return state
    except Exception:                                              # noqa: BLE001
        return CLOSED


def rate_per_min(src, now=None):
    now = time.time() if now is None else now
    return len([t for t in _st(src)["reqs"] if now - t < 60])


def retry_after_of(exc):
    """Retry-After seconds from an HTTPError, else None."""
    try:
        v = exc.headers.get("Retry-After") if getattr(exc, "headers", None) else None
        return float(v) if v is not None else None
    except Exception:                                              # noqa: BLE001
        return None


# ----- cross-source price comparison -----

def observe_price(market, source, price, now=None):
    if mode() == "off":
        return
    try:
        _PRICES.setdefault(market, {})[source] = (now or time.time(), float(price))
    except Exception:                                              # noqa: BLE001
        pass


def compare(market, now=None, max_age=300):
    """Compare the latest prices of one market from DIFFERENT sources. Returns {'sources', 'max_gap_pct', 'tolerance_pct', 'status'} where status is
    'single_source' (nothing to compare: the honest default today), 'ok' or 'DIVERGENT'. A stand-in instrument (e.g. PAXGUSDT for gold) must NOT be
    registered under the market's name: it is a different instrument."""
    now = time.time() if now is None else now
    fresh = {s: p for s, (t, p) in (_PRICES.get(market) or {}).items() if now - t <= max_age and p > 0}
    if len(fresh) < 2:
        return {"sources": sorted(fresh), "max_gap_pct": None, "tolerance_pct": None, "status": "single_source"}
    try:
        import market_availability
        tol = TOLERANCE_PCT.get(market_availability.classify(market)[0], 0.25)
    except Exception:                                              # noqa: BLE001
        tol = 0.25
    lo, hi = min(fresh.values()), max(fresh.values())
    gap = (hi - lo) / lo * 100
    res = {"sources": sorted(fresh), "max_gap_pct": round(gap, 4), "tolerance_pct": tol, "status": "DIVERGENT" if gap > tol else "ok"}
    if res["status"] == "DIVERGENT":
        _event("price_divergence", market, **{k: res[k] for k in ("sources", "max_gap_pct", "tolerance_pct")})
    return res


# ----- candle quality (observation only) -----

def observe_candles(market, tf, candles, now_ts, is_crypto=False):
    """Run the existing data_layer.check_candles on a download and LOG what it finds (duplicates, gaps, OHLC errors). Observe only: returns the
    summary, never alters or drops candles."""
    if mode() == "off":
        return None
    try:
        import data_layer
        q = data_layer.check_candles(candles, tf, now_ts, is_crypto, min_bars=1)
        out = {"blocked": bool(q.blocked), "reason": str(getattr(q, "reason", "") or "")}
        if q.blocked:
            _quality_event(market, tf, out["reason"], now_ts)
        return out
    except Exception:                                              # noqa: BLE001
        return None


_QSEEN = {}        # (market, tf, reason with numbers masked) -> [last logged ts, suppressed repeats since then]


def _quality_event(market, tf, reason, now_ts):
    """candle_quality lines are de-duplicated: the same problem on the same market / timeframe is logged once per FEED_QUALITY_DEDUPE_S (default 1800 s)
    with the number of repeats that were suppressed, so a closed market or a late feed cannot flood the log. The first occurrence is always logged."""
    key = (market, tf, re.sub(r"\d+(?:\.\d+)?", "#", str(reason)))
    ttl = _num("FEED_QUALITY_DEDUPE_S", 1800)
    last = _QSEEN.get(key)
    if last is not None and 0 <= now_ts - last[0] < ttl:
        last[1] += 1
        return False
    suppressed = last[1] if last else 0
    if len(_QSEEN) > 500:
        for k in sorted(_QSEEN, key=lambda k: _QSEEN[k][0])[:250]:
            _QSEEN.pop(k, None)
    _QSEEN[key] = [now_ts, 0]
    _event("candle_quality", market, tf=tf, reason=reason, suppressed_since_last=suppressed)
    return True


def summary():
    now = time.time()
    return {src: {"state": v["state"], "fails": v["fails"], "ok": v["ok"], "err": v["err"], "rate_per_min": rate_per_min(src, now),
                  "backoff_s": v["backoff"], "would_block": v.get("would_block", 0), "last_error": v["last_error"]} for src, v in sorted(_S.items())}


if __name__ == "__main__":
    load()
    print(json.dumps({"mode": mode(), "sources": summary()}, indent=1))
