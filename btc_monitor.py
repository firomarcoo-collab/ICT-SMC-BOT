"""BTC intensive monitoring (Phase D). CADENCE + RECORD ONLY: this module never decides, never notifies, never trades.

What "intensive" means here (the engines read CLOSED candles only, so scanning the same candle twice adds nothing):
  * BTC is probed on every new closed M5 candle, 24/7 (no session gate), with H4/H1 context and M15 as the confirmation timeframe left to the engines;
  * an EVENT on the closed candles (displacement, liquidity sweep, volatility spike, price at an untouched liquidity level, London / New York open)
    forces an analysis for the next scan and keeps BTC on the 60 s retry cadence for BTC_INTENSIVE_HOLD_S (default 900 s) so a late candle is picked up fast;
  * a Binance outage is logged once (FEED_DOWN), probed with its own backoff (60 s doubling to 300 s), and the return (FEED_RECOVERED) forces one catch-up analysis;
  * every event goes to btc_log.jsonl (separate from all other markets), de-duplicated: the same event key is written once per BTC_DEDUPE_S (default 1800).
More monitoring is NOT more alerts: nothing here sends a notification. A CONFIRMED still needs the unified engine and the SMC Prime veto.

DATA SOURCE (never hidden): Binance spot BTCUSDT (USDT-quoted). It is NOT the price of your MT5 broker's BTCUSD. There is NO automatic conversion
between them; the only adjustment that exists is the manual price offset you measure yourself (calc_offset.py -> offsets.json).

BTC_INTENSIVE: on (default) = log + cadence | observe = log only, cadence unchanged | off = inert.
State: btc_state.json (BTC_STATE_FILE) and btc_log.jsonl (BTC_LOG_FILE). Append-only log, nothing is deleted.
"""
import json
import os
import time

FEED = {"source": "Binance", "symbol": "BTCUSDT", "quote": "USDT (spot)", "broker_price": False, "conversion": "none (manual offsets.json only)"}
_S = {"until": 0, "b5": 0, "pending": [], "down_since": None, "fails": 0, "next_try": 0, "last_ok": None, "seen": {}, "events_total": 0}


def mode():
    v = str(os.environ.get("BTC_INTENSIVE", "on")).strip().lower()
    return v if v in ("on", "observe", "off") else "on"


def _num(env, default):
    try:
        return float(os.environ.get(env) or default)
    except ValueError:
        return float(default)


def _here(n):
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), n)


def _state_file():
    return os.environ.get("BTC_STATE_FILE") or _here("btc_state.json")


def _log_file():
    return os.environ.get("BTC_LOG_FILE") or _here("btc_log.jsonl")


def is_btc(name):
    try:
        import markets
        return markets.canonical(str(name)) == "BTCUSD"
    except Exception:                                              # noqa: BLE001
        return str(name).upper().startswith("BTC")


def source_line():
    """One honest line for every BTC message / report."""
    return "Data: Binance BTCUSDT (USDT spot), NOT your MT5 BTCUSD broker price. No automatic conversion: compare with MT5 before entering."


def reset():
    _S.update(until=0, b5=0, pending=[], down_since=None, fails=0, next_try=0, last_ok=None, seen={}, events_total=0)


def save():
    try:
        tmp = _state_file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({k: _S[k] for k in ("until", "b5", "pending", "down_since", "fails", "next_try", "last_ok", "seen", "events_total")}, f)
        os.replace(tmp, _state_file())
    except Exception:                                              # noqa: BLE001
        pass


def load():
    """Restore after a restart. An unreadable file = clean start. A restored 'pending' event is still analysed on the first scan."""
    try:
        with open(_state_file(), encoding="utf-8") as f:
            d = json.load(f)
        for k in _S:
            if k in d:
                _S[k] = d[k]
        return True
    except Exception:                                              # noqa: BLE001
        return False


def log_event(kind, now_ts, dedupe=None, **kw):
    """Append one BTC record. `dedupe` (a key) suppresses repeats of the same key inside BTC_DEDUPE_S. Returns True when written."""
    if mode() == "off":
        return False
    ttl = _num("BTC_DEDUPE_S", 1800)
    if dedupe is not None:
        last = _S["seen"].get(dedupe)
        if last is not None and now_ts - last < ttl:
            return False
        _S["seen"][dedupe] = int(now_ts)
        if len(_S["seen"]) > 500:                                  # bounded memory: forget the oldest keys only in memory, the log file is never trimmed
            for k in sorted(_S["seen"], key=_S["seen"].get)[:250]:
                _S["seen"].pop(k, None)
    rec = dict(ts=int(now_ts), event=kind, market="BTCUSD", feed=f"{FEED['source']} {FEED['symbol']}", mode=mode(), **kw)
    try:
        with open(_log_file(), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        _S["events_total"] += 1
        return True
    except Exception:                                              # noqa: BLE001
        return False


# ----- event detection on CLOSED candles only -----

def detect(m5, m15, now_ts):
    """Event names for the newest closed candles. m5 / m15: closed candles, oldest first (the caller passes closed_only data)."""
    ev = []
    try:
        import structure
        if len(m5) >= 20:
            t = len(m5) - 1
            atr = structure.atr_at(m5, t)
            last = m5[t]
            if atr > 0:
                if abs(last["close"] - last["open"]) >= atr * _num("BTC_DISP_ATR", 1.5):
                    ev.append("DISPLACEMENT")
                if (last["high"] - last["low"]) >= atr * _num("BTC_SPIKE_ATR", 2.5):
                    ev.append("VOL_SPIKE")
            if structure.find_sweeps(m5, recent=1):
                ev.append("SWEEP_M5")
        if len(m15) >= 20:
            if structure.find_sweeps(m15, recent=1):
                ev.append("SWEEP_M15")
            atr15 = structure.atr_at(m15, len(m15))
            px = m5[-1]["close"] if m5 else m15[-1]["close"]
            if atr15 > 0:
                near = _num("BTC_LEVEL_ATR", 0.5) * atr15
                for lv in structure.liquidity_levels(m15):
                    if not lv["swept"] and abs(lv["price"] - px) <= near:
                        ev.append("AT_LEVEL")
                        break
        import extras
        if set(extras.active_sessions(now_ts)) - set(extras.active_sessions(now_ts - 900)):
            ev.append("SESSION_OPEN")
    except Exception:                                              # noqa: BLE001  (a failed probe is "no event", never an error in the bot)
        pass
    return ev


def observe(now_ts, m5, m15, ok=True, error=""):
    """Feed one probe result. Returns the list of events found now. Handles outage / recovery bookkeeping."""
    if mode() == "off":
        return []
    now_ts = int(now_ts)
    if not ok:
        _S["fails"] += 1
        _S["next_try"] = now_ts + int(min(300, 60 * 2 ** (_S["fails"] - 1)))
        if _S["down_since"] is None:
            _S["down_since"] = now_ts
            log_event("FEED_DOWN", now_ts, error=str(error)[:100])
        save()
        return []
    if _S["down_since"] is not None:
        log_event("FEED_RECOVERED", now_ts, down_s=now_ts - _S["down_since"])
        _S["down_since"] = None
        _push("FEED_RECOVERED")                                    # one catch-up analysis
    _S["fails"], _S["next_try"], _S["last_ok"] = 0, 0, now_ts
    b5 = now_ts - now_ts % 300
    ev = []
    if b5 != _S["b5"]:                                             # new closed M5 candle: probe once
        _S["b5"] = b5
        ev = detect(m5, m15, now_ts)
        for e in ev:
            if log_event("EVENT", now_ts, dedupe=f"{e}:{b5}", type=e, candle=b5 - 300):
                _push("BTC_" + e)
        if ev and mode() == "on":
            _S["until"] = now_ts + int(_num("BTC_INTENSIVE_HOLD_S", 900))
        log_event("PROBE", now_ts, dedupe=f"probe:{b5}", candle=b5 - 300, events=ev, intensive=now_ts < _S["until"])
    save()
    return ev


def _push(name):
    if name not in _S["pending"]:
        _S["pending"].append(name)


def probe_due(now_ts):
    """True when BTC should be probed now: a new closed M5 candle exists and the outage backoff (if any) has passed."""
    if mode() == "off":
        return False
    now_ts = int(now_ts)
    if now_ts < _S["next_try"]:
        return False
    return (now_ts - now_ts % 300) != _S["b5"] or _S["down_since"] is not None


def pending_events():
    """Event names that must force the next BTC analysis (they stay until `consume`)."""
    return list(_S["pending"]) if mode() != "off" else []


def consume():
    _S["pending"] = []
    save()


def is_intensive(now_ts):
    return mode() == "on" and int(now_ts) < _S["until"]


def intensive_markets(now_ts):
    """Canonical market names to add to the 60 s cadence set (cap handled by the caller)."""
    return {"BTCUSD"} if is_intensive(now_ts) else set()


def summary(now_ts=None):
    now_ts = int(now_ts or time.time())
    return {"mode": mode(), "intensive": is_intensive(now_ts), "until": _S["until"], "feed_down_since": _S["down_since"], "last_ok": _S["last_ok"],
            "pending": list(_S["pending"]), "events_logged": _S["events_total"], "source": FEED}
