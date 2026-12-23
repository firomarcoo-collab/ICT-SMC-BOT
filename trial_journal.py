"""XAUUSD trial journal: ONE record per opportunity, from the first WATCH to its end, in an append-only file (xauusd_trial.jsonl).

Alerts only. Nothing here trades, changes a score, a weight or a threshold: it reads the opportunity cards (opportunities.py) and the unified decision
(unified_engine.py) and WRITES a log. Every line carries the stable opportunity id (the card key), so an update or a notification never creates a new one.

Events (one JSON object per line):
  OPEN       first sight of the idea (price, direction, H4 / H1, session, modules, score / threshold, news, spread, data, source)
  STAGE      the card moved (WATCH -> AWAITING_CONFIRMATION (ARMED) -> ...)
  NOTE       the refusal reason changed (reason kind + the text of the first reason)
  CONFIRMED  the unified engine issued CONFIRMED BUY / SELL: entry, stop, target of the VIRTUAL trade, scores and votes
  CLOSE      the idea ended without or after a trade (INVALIDATED / EXPIRED) with the reason
  RESULT     the virtual trade reached its stop or target (R), or timed out (no R) / was never entered

The file is the single source of truth: it is replayed after a restart (Termux closed, phone rebooted, bot stopped), so open ideas and open virtual trades
continue, and a result is written only once per opportunity. The virtual trade is followed here on CLOSED M5 candles that opened AFTER the confirmation,
stop first (like tracker.py). The price basis (Yahoo spot / PAXG stand-in / futures) is stored with every event: results are never mixed across bases and
none of them is an MT5 price. Never raises into the alert loop."""
from __future__ import annotations

import json
import os
import time

SYMBOL = os.environ.get("TRIAL_SYMBOL", "XAUUSD")
FINAL = ("INVALIDATED", "EXPIRED")
_SOURCE = {}                                                       # market -> {"basis", "source", "stand_in", "offset", "ts"}
_CACHE = {}                                                        # path -> (stamp, index)


def path():
    return os.environ.get("XAUUSD_TRIAL_FILE") or "xauusd_trial.jsonl"


def enabled(market):
    return os.environ.get("TRIAL_JOURNAL", "1") != "0" and str(market).upper() == SYMBOL.upper()


def max_hours():
    try:
        return float(os.environ.get("TRIAL_MAX_HOURS") or 72)
    except ValueError:
        return 72.0


# ---- price basis ---------------------------------------------------------------------------------------------------------------------------
def basis_of(source_id):
    """('YAHOO_SPOT' | 'PAXG_STANDIN' | 'FUTURES_GC' | other, human warning or None) for the symbol id that actually serves the candles."""
    s = str(source_id or "")
    if "PAXG" in s.upper():
        return "PAXG_STANDIN", "PAXG (a tokenised-gold crypto pair) is a STAND-IN: its price differs from the MT5 gold price and it trades 24/7"
    if s.upper().startswith("GC=F") or s == "GC=F":
        return "FUTURES_GC", "GC=F is the gold FUTURES price: it differs from the MT5 spot price"
    if s.upper().startswith("XAUUSD"):
        return "YAHOO_SPOT", "Yahoo XAUUSD=X spot quote: close to, but not the same as, the MT5 broker price"
    return (s or "UNKNOWN"), "unknown price source"


def set_source(market, source_id, offset=0.0, now_ts=None):
    """Called by the scan with the symbol id that really served the data (the configured one, or the active fallback). Never raises."""
    try:
        b, warn = basis_of(source_id)
        _SOURCE[str(market).upper()] = {"basis": b, "source": str(source_id), "stand_in": b != "YAHOO_SPOT", "warning": warn, "offset": float(offset or 0.0),
                                        "ts": int(now_ts or time.time())}
    except Exception:                                              # noqa: BLE001
        pass


def source(market):
    return dict(_SOURCE.get(str(market).upper()) or {"basis": "UNKNOWN", "source": None, "stand_in": True, "warning": "price source not reported yet", "offset": 0.0})


# ---- file ------------------------------------------------------------------------------------------------------------------------------------
def _append(row):
    p = path()
    with open(p, "a") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    _CACHE.pop(p, None)


def load_events(p=None):
    p = p or path()
    out = []
    try:
        with open(p) as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:                             # a half-written last line (power loss) is skipped, never fatal
                        continue
    except OSError:
        pass
    return out


def index(p=None):
    """{oid: record} rebuilt from the file (cached until the file changes)."""
    p = p or path()
    try:
        st = os.stat(p)
        stamp = (st.st_size, st.st_mtime_ns)
    except OSError:
        return {}
    hit = _CACHE.get(p)
    if hit and hit[0] == stamp:
        return hit[1]
    idx = {}
    for e in load_events(p):
        oid = e.get("oid")
        if not oid:
            continue
        r = idx.setdefault(oid, {"oid": oid, "stage": None, "events": 0, "first": e.get("ts"), "closed": None, "confirmed": None, "result": None,
                                 "note": None, "side": e.get("direction"), "open": None, "stages": []})
        r["events"] += 1
        ev = e.get("ev")
        if e.get("stage"):
            r["stage"] = e["stage"]
            if e["stage"] not in r["stages"]:
                r["stages"].append(e["stage"])
        if e.get("direction"):
            r["side"] = e["direction"]
        if ev == "OPEN":
            r["open"] = e
        elif ev == "NOTE":
            r["note"] = e.get("reason_kind")
        elif ev == "CONFIRMED" and not r["confirmed"]:
            r["confirmed"] = e
        elif ev == "CLOSE" and not r["closed"]:
            r["closed"] = e
        elif ev == "RESULT" and not r["result"]:
            r["result"] = e
    _CACHE[p] = (stamp, idx)
    return idx


# ---- context of one opportunity ---------------------------------------------------------------------------------------------------------------
def _decision(market):
    try:
        import unified_engine
        st = unified_engine._load()
        return st, (st.get("decision") or {}).get(market) or {}
    except Exception:                                              # noqa: BLE001
        return {}, {}


def _price(market):
    try:
        import app_snapshot
        return ((app_snapshot._load().get("prices") or {}).get(market) or {})
    except Exception:                                              # noqa: BLE001
        return {}


def _ctx(market, card, now_ts):
    """Everything worth reviewing later, read from the live state. Missing parts stay None (never invented)."""
    st, dec = _decision(market)
    pr = _price(market)
    feed = pr.get("feed") or {}
    side = str(card.get("side") or "").lower()
    norm = {"long": "buy", "short": "sell"}
    if dec.get("side") and norm.get(str(dec["side"]).lower(), str(dec["side"]).lower()) != norm.get(side, side):
        dec = {}                                                   # the saved decision belongs to the OTHER direction: its votes and score are not this idea's
    main = (st.get("main") or {}).get(market) or {}
    if main.get("side") and norm.get(str(main["side"]).lower(), str(main["side"]).lower()) != norm.get(side, side):
        main = {}
    tr = main.get("trends") or {}
    votes = dec.get("votes") or {}
    sc = votes.get("scalper") or {}
    need, counter = None, bool(card.get("counter_trend"))
    try:
        import strategy_skills
        import unified_engine
        opposes = (str(tr.get("h4") or "").lower() in ("down", "bear", "bearish")) if side in ("buy", "long") else \
                  (str(tr.get("h4") or "").lower() in ("up", "bull", "bullish")) if side in ("sell", "short") else False
        need = strategy_skills.counter_trend_need(opposes) if counter else unified_engine.min_score()
    except Exception:                                              # noqa: BLE001
        pass
    news = None
    try:
        import unified_engine
        news = unified_engine.NEWS_NOW.get(market) or None
    except Exception:                                              # noqa: BLE001
        pass
    modules = dec.get("modules") or {}
    src = source(market)
    return {"price": pr.get("price"), "price_ts": pr.get("price_ts"), "h4": tr.get("h4"), "h1": card.get("h1") or tr.get("h1"),
            "confirm_tf": card.get("confirm_tf") or dec.get("confirm_tf"), "session": card.get("session"),
            "smc_prime": {"vote": modules.get("smc"), "state": _vstate(modules.get("smc"), side, "CONFIRMED")},
            "scalper": {"state": sc.get("state") or _vstate(modules.get("scalper"), side, "SUPPORT"), "points": sc.get("points"), "factor": sc.get("factor"),
                        "vote": modules.get("scalper")},
            "pulse": {"state": _vstate(modules.get("pulse"), side), "vote": modules.get("pulse")},
            "score": dec.get("score"), "threshold": need, "counter_trend": counter, "decision": dec.get("decision"),
            "news": news, "spread": (main.get("setup") or {}).get("spread"), "data": {"status": feed.get("status"), "ok": feed.get("ok"), "age_s": feed.get("age_s"),
                                                                                  "problems": feed.get("problems")},
            "price_basis": src["basis"], "source": src["source"], "stand_in": src["stand_in"], "price_offset": src["offset"], "mt5_price": False}


def _vstate(vote, side, support="SUPPORTIVE"):
    """State of a module relative to the opportunity's side, from its saved vote (BUY / SELL / None)."""
    v, sd = str(vote or "").upper(), {"long": "BUY", "short": "SELL"}.get(str(side or "").lower(), str(side or "").upper())
    return "ABSENT" if not v else support if v == sd else "AGAINST"


def _reason(market):
    st, dec = _decision(market)
    rs = dec.get("reasons") or []
    return (str(rs[0])[:200] if rs else None), dec


def _row(ev, oid, market, card, now_ts, **extra):
    return dict({"v": 1, "ev": ev, "oid": oid, "ts": int(now_ts), "symbol": market, "direction": card.get("side"), "stage": card.get("status")}, **extra)


# ---- the sync: cards -> events ---------------------------------------------------------------------------------------------------------------
def sync(market, now_ts=None):
    """Writes the events that happened since the last call for this market. Idempotent: a second call with unchanged cards writes nothing."""
    if not enabled(market):
        return 0
    wrote = 0
    try:
        import opportunities
        now_ts = int(now_ts or time.time())
        _mod, d = opportunities._snap()
        idx = index()
        for card in list(opportunities._items(d).values()):
            if opportunities._canon(card.get("market")) != str(market).upper():
                continue
            oid, status = card["key"], card.get("status")
            rec = idx.get(oid)
            if rec is None:
                _append(_row("OPEN", oid, market, card, card.get("first") or now_ts, anchor=card.get("anchor"), zone=card.get("zone"), tf=card.get("tf"),
                             **_ctx(market, card, now_ts)))
                wrote += 1
                idx = index()
                rec = idx[oid]
            elif status and status != rec.get("stage") and not rec.get("closed"):
                _append(_row("STAGE", oid, market, card, now_ts, previous=rec.get("stage")))
                wrote += 1
            if status == "CONFIRMED_ENTRY" and not rec.get("confirmed") and card.get("entry") is not None and card.get("sl") is not None:
                tg = card.get("targets") or []
                act = (_decision(market)[0].get("active") or {}).get(card.get("uid")) or {}
                tp = act.get("tp2")                                # the main target, the one tracker.py follows (TP1 is the 1R break-even note)
                if tp is None and tg:
                    tp = tg[-1].get("price") if isinstance(tg[-1], dict) else tg[-1]
                _append(_row("CONFIRMED", oid, market, card, card.get("confirmed_ts") or now_ts, uid=card.get("uid"), entry=card.get("entry"), sl=card.get("sl"),
                             tp=tp, tp1=act.get("tp1"), targets=tg, reason="unified CONFIRMED: every condition of the gate passed", **_ctx(market, card, now_ts)))
                wrote += 1
            if status in FINAL and not rec.get("closed"):
                _append(_row("CLOSE", oid, market, card, now_ts, close_reason=card.get("why") or status, had_trade=bool(rec.get("confirmed")), **_ctx(market, card, now_ts)))
                wrote += 1
            elif status in ("WATCH", "AWAITING_CONFIRMATION") and not rec.get("closed"):
                reason, dec = _reason(market)
                try:
                    import opportunities as op
                    kind = op.reason_kind(reason or "") if reason else None
                except Exception:                                  # noqa: BLE001
                    kind = None
                if kind and kind != rec.get("note"):
                    _append(_row("NOTE", oid, market, card, now_ts, reason_kind=kind, reason=reason, score=dec.get("score")))
                    wrote += 1
            idx = index()
    except Exception:                                              # noqa: BLE001
        return wrote
    return wrote


# ---- the virtual trade ---------------------------------------------------------------------------------------------------------------------------
def planned_r(side, entry, sl, tp):
    risk = abs(float(entry) - float(sl))
    return round(abs(float(tp) - float(entry)) / risk, 2) if risk else None


def resolve(plan, candles, until_ts=None):
    """(outcome, R, exit_price, mfe, mae, exit_ts) for the virtual trade of `plan`, or None while it is still open.
    Closed candles that opened at or after the confirmation only; the stop is checked first (a candle touching both counts as the loss)."""
    side = str(plan.get("direction") or plan.get("side") or "").lower()
    buy = side in ("buy", "long")
    entry, sl, tp = float(plan["entry"]), float(plan["sl"]), float(plan["tp"])
    risk = abs(entry - sl)
    if not risk:
        return None
    mfe = mae = 0.0
    for c in candles:
        if float(c["time"]) < float(plan["ts"]):
            continue
        hi, lo = float(c["high"]), float(c["low"])
        fav = ((hi - entry) if buy else (entry - lo)) / risk
        adv = ((entry - lo) if buy else (hi - entry)) / risk
        if (buy and lo <= sl) or (not buy and hi >= sl):
            return "loss", -1.0, sl, round(mfe, 2), round(min(max(mae, adv), 1.0), 2), c["time"]
        mfe, mae = max(mfe, fav), max(mae, adv)
        if (buy and hi >= tp) or (not buy and lo <= tp):
            return "win", planned_r(side, entry, sl, tp), tp, round(max(mfe, fav), 2), round(mae, 2), c["time"]
    return None


def follow(market, closed_m5, now_ts=None):
    """Advances every open virtual trade of this market with the closed M5 candles. Writes one RESULT per opportunity, ever. Never raises."""
    if not enabled(market):
        return 0
    wrote = 0
    try:
        now_ts = int(now_ts or time.time())
        for oid, rec in list(index().items()):
            c = rec.get("confirmed")
            if not c or rec.get("result"):
                continue
            plan = {"direction": c.get("direction"), "entry": c.get("entry"), "sl": c.get("sl"), "tp": c.get("tp"), "ts": c.get("ts")}
            if None in (plan["entry"], plan["sl"], plan["tp"]):
                _append({"v": 1, "ev": "RESULT", "oid": oid, "ts": now_ts, "symbol": market, "direction": c.get("direction"), "outcome": "unresolved", "R": None,
                         "reason": "the confirmation had no complete entry / stop / target", "price_basis": c.get("price_basis")})
                wrote += 1
                continue
            res = resolve(plan, closed_m5 or [], now_ts)
            if res:
                outcome, r, px, mfe, mae, xts = res
                _append({"v": 1, "ev": "RESULT", "oid": oid, "ts": now_ts, "symbol": market, "direction": c.get("direction"), "outcome": outcome, "R": r,
                         "entry": plan["entry"], "sl": plan["sl"], "tp": plan["tp"], "exit_price": px, "exit_candle": xts, "mfe_r": mfe, "mae_r": mae,
                         "price_basis": c.get("price_basis"), "session": (rec.get("open") or {}).get("session"), "score": c.get("score"),
                         "scalper": c.get("scalper"), "pulse": c.get("pulse"), "smc_prime": c.get("smc_prime"), "close_reason": "target hit" if outcome == "win" else "stop hit"})
                wrote += 1
            elif now_ts - float(plan["ts"]) > max_hours() * 3600:
                _append({"v": 1, "ev": "RESULT", "oid": oid, "ts": now_ts, "symbol": market, "direction": c.get("direction"), "outcome": "timeout", "R": None,
                         "entry": plan["entry"], "sl": plan["sl"], "tp": plan["tp"], "price_basis": c.get("price_basis"),
                         "session": (rec.get("open") or {}).get("session"), "score": c.get("score"), "scalper": c.get("scalper"), "pulse": c.get("pulse"),
                         "smc_prime": c.get("smc_prime"), "close_reason": f"neither stop nor target within {max_hours():g} h: not counted as a win or a loss"})
                wrote += 1
    except Exception:                                              # noqa: BLE001
        return wrote
    return wrote
