"""Performance intelligence (Phase C): analyse a market when something CHANGED, not on every timer tick, and measure what that costs.

A market is analysed when ONE of these is true (reason is logged):
  FIRST_RUN       nothing known yet (also after a restart with no / unreadable state)
  NEW_M5          a new CLOSED M5 candle exists since the last completed analysis (the boundary is computed from the clock, no download needed)
  NEW_M15         a new closed M15 candle (the confirmation timeframe of BTCUSD / GBPJPY)
  EVENT:<name>    news window, market re-opened / feed recovered, BTC intensive event, price-level event ...
  PERIODIC_FULL   the safety net: a full analysis at least every PERF_FULL_S seconds (default 600) whatever else is true
  RESTART_GAP     the bot was down for more than one candle: one catch-up analysis
Otherwise the scan is SKIPPED (NO_NEW_CANDLE): the engines read closed candles only, so a second scan inside the same candle sees the same data.

An analysis is marked done only when it really completed (`done`): a "waiting for the latest candle to be listed" answer leaves the market due, so a late
feed never makes the bot skip a candle.

PERF_GATE:  observe (default) = count what WOULD be skipped, change nothing | enforce = really skip | off = module inert.
PERF_MONITOR=1 adds CPU / memory / request / byte counters to perf_metrics.jsonl every PERF_LOG_S seconds (default 600).
State: perf_state.json (PERF_STATE_FILE), atomic, restart-safe. Never raises, never trades, never deletes.
"""
import json
import os
import time

M5, M15 = 300, 900
_ST = {}                      # market -> {"m5","m15","full","seen"}
_STATS = {"run": 0, "skip": 0, "reasons": {}, "skip_reasons": {}, "scan_s": 0.0, "scans_timed": 0}
_LAST_SAVE = [0.0]
_LAST_METRIC = [0.0]
_BYTES = {"n": 0}


def mode():
    v = str(os.environ.get("PERF_GATE", "observe")).strip().lower()
    return v if v in ("off", "observe", "enforce") else "observe"


def _num(env, default):
    try:
        return float(os.environ.get(env) or default)
    except ValueError:
        return float(default)


def _file():
    return os.environ.get("PERF_STATE_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "perf_state.json")


def _metrics_file():
    return os.environ.get("PERF_METRICS_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "perf_metrics.jsonl")


def reset():
    _ST.clear()
    _STATS.update(run=0, skip=0, reasons={}, skip_reasons={}, scan_s=0.0, scans_timed=0)
    _LAST_SAVE[0] = 0.0
    _LAST_METRIC[0] = 0.0
    _BYTES["n"] = 0


def boundaries(now_ts):
    """Open time of the newest CLOSED candle's successor for M5 / M15 = the latest candle boundary already passed."""
    now_ts = int(now_ts)
    return now_ts - now_ts % M5, now_ts - now_ts % M15


def decide(market, now_ts, events=(), confirm_tf="m5"):
    """(run: bool, reason: str). `events` = iterable of event names that force an analysis. Pure: does not change the state (call `done` after a
    completed analysis). In observe mode the caller still runs everything; `account` counts the verdict."""
    now_ts = int(now_ts)
    st = _ST.get(market)
    b5, b15 = boundaries(now_ts)
    if st is None:
        return True, "FIRST_RUN"
    if now_ts - st.get("full", 0) >= _num("PERF_FULL_S", 600):
        return True, "PERIODIC_FULL"
    if now_ts - st.get("seen", now_ts) > 2 * M5:
        return True, "RESTART_GAP"
    ev = sorted(set(events or ()))
    if ev:
        return True, "EVENT:" + ",".join(ev)
    if b5 != st.get("m5"):
        return True, "NEW_M5"
    if str(confirm_tf).lower() == "m15" and b15 != st.get("m15"):
        return True, "NEW_M15"
    return False, "NO_NEW_CANDLE"


def account(market, now_ts, run, reason):
    """Count one verdict and refresh the 'seen' stamp (the bot was alive and looked at this market)."""
    if mode() == "off":
        return
    key = "run" if run else "skip"
    _STATS[key] += 1
    bucket = "reasons" if run else "skip_reasons"
    r = reason.split(":")[0]
    _STATS[bucket][r] = _STATS[bucket].get(r, 0) + 1
    _ST.setdefault(market, {})["seen"] = int(now_ts)


def done(market, now_ts, elapsed=None):
    """An analysis of this market COMPLETED for the candles closed at now_ts. Not called for a transient wait (late candle) or an error."""
    if mode() == "off":
        return
    b5, b15 = boundaries(now_ts)
    _ST[market] = {"m5": b5, "m15": b15, "full": int(now_ts), "seen": int(now_ts)}
    if elapsed is not None:
        _STATS["scan_s"] += float(elapsed)
        _STATS["scans_timed"] += 1
    save()


def save(force=False):
    if mode() == "off" or (not force and time.time() - _LAST_SAVE[0] < 20):
        return
    _LAST_SAVE[0] = time.time()
    try:
        tmp = _file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"saved": int(time.time()), "markets": _ST}, f)
        os.replace(tmp, _file())
    except Exception:                                              # noqa: BLE001
        pass


def load():
    """Restore the per-market state after a restart. An unreadable file = first run (everything is analysed once). The restored 'seen' stamp is the
    time the bot last looked, so a long stop shows up as RESTART_GAP."""
    try:
        with open(_file(), encoding="utf-8") as f:
            d = json.load(f)
        for k, v in (d.get("markets") or {}).items():
            if isinstance(v, dict):
                _ST[k] = {a: int(v.get(a) or 0) for a in ("m5", "m15", "full", "seen")}
        return True
    except Exception:                                              # noqa: BLE001
        return False


# ----- resource measurement (optional, stdlib only: works in Termux) -----

def add_bytes(n):
    _BYTES["n"] += int(n or 0)


def resources():
    out = {"cpu_s": round(time.process_time(), 3), "bytes_in": _BYTES["n"]}
    try:
        import resource
        out["rss_kb"] = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)     # peak, KB on Linux / Android
    except Exception:                                              # noqa: BLE001
        out["rss_kb"] = None
    try:
        import feed_guard
        out["requests"] = sum(v["ok"] + v["err"] for v in feed_guard._S.values())
    except Exception:                                              # noqa: BLE001
        out["requests"] = None
    return out


def summary():
    s = dict(_STATS)
    tot = s["run"] + s["skip"]
    s["skip_ratio"] = round(s["skip"] / tot, 3) if tot else 0.0
    s["avg_scan_s"] = round(s["scan_s"] / s["scans_timed"], 4) if s["scans_timed"] else None
    s["mode"] = mode()
    s.update(resources())
    return s


def maybe_log_metrics(now_ts):
    """PERF_MONITOR=1 only: one line with the counters every PERF_LOG_S seconds."""
    if os.environ.get("PERF_MONITOR", "0") != "1" or mode() == "off":
        return None
    if time.time() - _LAST_METRIC[0] < _num("PERF_LOG_S", 600):
        return None
    _LAST_METRIC[0] = time.time()
    rec = dict(summary(), ts=int(now_ts))
    try:
        with open(_metrics_file(), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except Exception:                                              # noqa: BLE001
        pass
    return rec
