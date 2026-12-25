"""Small JSON file the Android app reads to draw its home screen: last price and 24 h change per market, plus the measured journal numbers.
Everything here is REAL data from the bot's own feeds and journal: nothing is invented, and a small journal is labelled as too small to judge.
The bot never needs this file; if it cannot be written the alerts are not affected."""
from __future__ import annotations

import json
import os
import time


def path():
    return os.environ.get("APP_SNAPSHOT_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "app_snapshot.json")


def _load():
    try:
        with open(path()) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(d):
    tmp = path() + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f)
    os.replace(tmp, path())


def record_feed(market, stamp):
    """The data stamp of a market (data_integrity.assess): kept next to its price so every card can say live / cache / stale and when. Never raises."""
    try:
        d = _load()
        pr = d.setdefault("prices", {}).setdefault(market, {})
        feed = {k: stamp.get(k) for k in ("status", "ok", "source", "candle_ts", "age_s", "fetched_ts", "problems", "warnings", "ts")}
        pr["feed"] = feed
        if stamp.get("price") is not None:
            pr["price"] = stamp["price"]                           # the newest M5 close, not the last M15 close (up to 30 min older)
            pr["price_ts"] = stamp.get("candle_ts")
        _save(d)
    except Exception:                                              # noqa: BLE001
        pass


def record_price(market, m15_closed, now_ts=None, feed=None):
    """Last closed M15 close and the change versus the close 24 h earlier (96 M15 bars; None when there is not enough history). Never raises."""
    try:
        if not m15_closed:
            return
        d = _load()
        last = float(feed["price"]) if feed and feed.get("price") is not None else float(m15_closed[-1]["close"])
        prev = float(m15_closed[-97]["close"]) if len(m15_closed) >= 97 else None
        chg = round(100 * (last - prev) / prev, 2) if prev else None
        d.setdefault("prices", {})[market] = {"price": last, "change_pct": chg, "series": [round(float(b["close"]), 6) for b in m15_closed[-96:]],
                                          "candles": [[round(float(b[k]), 6) for k in ("open", "high", "low", "close")] for b in m15_closed[-60:]], "ts": int(now_ts if now_ts is not None else time.time()),
                                          "feed": ({k: feed.get(k) for k in ("status", "ok", "source", "candle_ts", "age_s", "fetched_ts", "problems", "warnings", "ts")} if feed else None),
                                          "price_ts": feed.get("candle_ts") if feed else None}
        d["updated"] = int(now_ts if now_ts is not None else time.time())
        _save(d)
    except Exception:                                              # noqa: BLE001
        pass


MIN_SAMPLE = 30


def record_stats(results_csv, now_ts=None, min_interval=300):
    """Measured journal numbers (trades, wins, losses, win rate, total R). `enough` is False below 30 trades: the app then says the sample is too small. Never raises."""
    try:
        d = _load()
        now = int(now_ts if now_ts is not None else time.time())
        if now - int(d.get("stats", {}).get("ts", 0)) < min_interval:
            return
        import journal
        rows = journal.load(journal.path_for(results_csv))
        m = journal.metrics(rows)
        wk = {"trades": 0, "wins": 0, "losses": 0, "total_r": 0.0}
        from datetime import datetime, timezone
        for r in rows:                                             # the last 7 days of the journal (time_utc is UTC, 'YYYY-MM-DD HH:MM')
            try:
                t = datetime.strptime(str(r.get("time_utc", ""))[:16], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()
                rr = float(r.get("R"))
            except (ValueError, TypeError):
                continue
            if 0 <= now - t <= 7 * 86400:
                wk["trades"] += 1
                wk["wins"] += 1 if rr > 0 else 0
                wk["losses"] += 1 if rr <= 0 else 0
                wk["total_r"] = round(wk["total_r"] + rr, 2)
        d["stats"] = {"week": wk, "trades": m["trades"], "wins": m["wins"], "losses": m["trades"] - m["wins"], "win_rate": round(m["win_rate"], 1),
                      "total_r": round(m["total_r"], 2), "enough": m["trades"] >= MIN_SAMPLE, "min_sample": MIN_SAMPLE, "ts": now}
        try:
            import review
            d["stats"]["review"] = review.build(rows, lang="ar")        # the performance-review skill, rule based, offline
        except Exception:                                          # noqa: BLE001
            pass
        _save(d)
    except Exception:                                              # noqa: BLE001
        pass


OPEN_STATES = ("CONFIRMED", "WARNING", "ACTIVE_BE")
CLOSED_STATES = {"TP_HIT": "target hit", "LOSS": "stop hit", "INVALIDATED": "cancelled", "EXPIRED": "expired"}


def trade_rows(state, now_ts):
    """(open, closed) lists from the unified engine state. OPEN = a confirmed signal the bot is still following (it cannot know whether you entered it by hand);
    CLOSED = its lifecycle ended (target / stop / cancelled / expired). Every value is copied from the state, nothing is invented."""
    life, op, cl = state.get("life", {}), [], []
    for sid, a in (state.get("active") or {}).items():
        st = (life.get(sid) or {}).get("state") or a.get("status")
        hist = (life.get(sid) or {}).get("history") or []
        row = {"id": sid, "market": a.get("market"), "side": a.get("side"), "entry": a.get("entry"), "sl": a.get("sl"), "tp1": a.get("tp1"), "tp2": a.get("tp2"),
               "ts": a.get("ts"), "expires": a.get("expires"), "state": st, "grade": a.get("grade"), "agree": a.get("agree"), "ladder": a.get("ladder"), "why_ar": a.get("why_ar"),
               "risk_pct": a.get("risk_pct"), "lot": a.get("lot"), "skill": a.get("skill"),
               "score": a.get("score"), "counter_trend": a.get("counter_trend"), "confirm_tf": a.get("confirm_tf"), "ai_verdict": a.get("ai_verdict") or "N/A",
               "ai_score": a.get("ai_score"), "ai_summary": a.get("ai_summary"), "ai_risk_note": a.get("ai_risk_note"),
               "ai_status": a.get("ai_status") or "no_data", "ai_pack": a.get("ai_pack"), "votes": a.get("votes"),
               "closed_ts": hist[-1][1] if hist and st in CLOSED_STATES else None, "text": a.get("text")}
        lt = a.get("lt") or {}
        row["ladder_state"], row["ladder_r"], row["ladder_hits"] = lt.get("state"), lt.get("r"), lt.get("hits")
        if lt.get("state") in ("CLOSED_SL", "CLOSED_BE", "CLOSED_WIN"):
            row["state"] = lt["state"]
            row["closed_ts"] = max((lt.get("hits") or {"x": row["ts"]}).values())
            cl.append(row)
        elif st in OPEN_STATES and a.get("status") not in ("CANCELLED", "EXPIRED"):
            if lt.get("state") in ("TP1_HIT", "TP2_HIT"):
                row["state"] = lt["state"]
            row["valid"] = bool(a.get("expires") and now_ts < a["expires"])
            op.append(row)
        elif st in CLOSED_STATES or a.get("status") in ("CANCELLED", "EXPIRED"):
            row["state"] = st if st in CLOSED_STATES else {"CANCELLED": "INVALIDATED"}.get(a.get("status"), a.get("status"))
            cl.append(row)
    op.sort(key=lambda r: -(r["ts"] or 0))
    cl.sort(key=lambda r: -((r["closed_ts"] or r["ts"]) or 0))
    return op[:20], cl[:40]


def record_trades(results_csv, now_ts=None, min_interval=20):
    """Open / closed trade lists plus the last journal results (with R) for the app's trades tab. Never raises."""
    try:
        d = _load()
        now = int(now_ts if now_ts is not None else time.time())
        if now - int(d.get("trades", {}).get("ts", 0)) < min_interval:
            return
        import unified_engine
        op, cl = trade_rows(unified_engine._load(), now)
        done = []
        try:
            import journal
            for r in journal.load(journal.path_for(results_csv))[-20:][::-1]:
                done.append({k: r.get(k) for k in ("time_utc", "symbol", "side", "result", "R", "entry", "sl", "tp")})
        except Exception:                                          # noqa: BLE001
            pass
        d["trades"] = {"open": op, "closed": cl, "results": done, "ts": now}
        _save(d)
    except Exception:                                              # noqa: BLE001
        pass


def protocol_status(state, now_ts):
    """What the engines see right now, for the app's home card: kill zone (Amman), per-market Asian range and sweeps, today's loss streak, the newest extra-strategy
    ideas per market, and the observing counters. Read-only; every value comes from the bot's own modules."""
    import protocol_grading as pg
    zone, text = pg.killzone(now_ts)
    out = {"ts": int(now_ts), "kill_zone": zone, "kill_zone_text": text, "enforce": pg.enforce(), "markets": {}, "ideas": {}, "breaker": None}
    for mk, c in (pg.CTX or {}).items():
        out["markets"][mk] = {"asian": c.get("asian"), "sweeps": [{"side": s["side"], "level": s["level"]} for s in c.get("sweeps", [])]}
    try:
        import daily_guard
        out["breaker"] = pg.breaker(daily_guard.load_rows(), now_ts)
    except Exception:                                              # noqa: BLE001
        pass
    try:
        import trend_strategies
        for mk in list(out["markets"]) or []:
            ideas = trend_strategies.latest_ideas(mk, now_ts)
            if ideas:
                out["ideas"][mk] = {k: {"side": v["side"], "age_min": v["age_min"]} for k, v in ideas.items()}
    except Exception:                                              # noqa: BLE001
        pass
    st = state.get("stats") or {}
    out["counts"] = {k: st.get("protocol_" + k, 0) for k in ("checked", "aplus", "b", "reject", "blocked")}
    return out


def market_state(state, now_ts):
    """Which tracked markets are open now. Weekend window = forex / gold / indices closed, crypto open (markets.market_open). `scan_ts` is the time of
    this successful scan: the app shows it as «آخر فحص ناجح»."""
    out = {"weekend": False, "open": [], "closed": [], "scan_ts": int(now_ts)}
    try:
        import markets
        names = sorted({markets.canonical(m) for m in list((state.get("decision") or {}))} | {markets.canonical(m) for m in ("XAUUSD", "US100", "US30", "BTCUSD")})
        for n in names:
            (out["open"] if markets.market_open(n, now_ts) else out["closed"]).append(n)
        out["weekend"] = markets.weekend_closed(now_ts)
    except Exception:                                              # noqa: BLE001
        pass
    return out


def record_market_status(rep):
    """The MARKET STATUS block for the app: per market state, reason, data time. Never raises."""
    try:
        import market_availability
        d = _load()
        d["market_status"] = {"ts": rep["ts"], "text": market_availability.render(rep), "open": rep["open"], "closed": rep["closed"], "eligible": rep["eligible"],
                              "invalid_data": rep["invalid_data"], "closing_soon": rep["closing_soon"],
                              "rows": [{k: r.get(k) for k in ("market", "state", "reason", "tradable", "local", "closes_in_min", "opens_in_min")} | {"data_ts": (r.get("data") or {}).get("candle_ts")}
                                       for r in rep["markets"]]}
        _save(d)
    except Exception:                                              # noqa: BLE001
        pass


def record_protocol(now_ts=None, min_interval=20):
    """Writes protocol_status into the snapshot. Never raises."""
    try:
        d = _load()
        now = int(now_ts if now_ts is not None else time.time())
        if now - int(d.get("protocol", {}).get("ts", 0)) < min_interval:
            return
        import unified_engine
        st = unified_engine._load()
        d["protocol"] = protocol_status(st, now)
        d["market_state"] = market_state(st, now)
        d["verdicts"] = verdicts(st, now, unified_engine.min_score() if hasattr(unified_engine, "min_score") else unified_engine.MIN_SCORE)
        _save(d)
    except Exception:                                              # noqa: BLE001
        pass


def verdicts(state, now_ts, threshold=80):
    """One merged reading per market from the unified engine's own decision record: the module votes side by side, the score against the unified threshold,
    the blocking reasons, the extra-strategy ideas, and a plain result: ENTER (a confirmed signal that is still valid, with its entry / stop / targets), WAIT (setup or
    partial agreement, with what is missing) or IGNORE (conflict or nothing). Copied from the state; nothing is invented, and a stale record (30 min) says so."""
    out = {}
    act = (state.get("active") or {})
    life = state.get("life") or {}
    for mk, r in (state.get("decision") or {}).items():
        try:
            side = (r.get("side") or "").lower() or None
            valid = None
            for sid, a in act.items():
                if a.get("market") == mk and (life.get(sid) or {}).get("state") in ("CONFIRMED", "WARNING") and now_ts < a.get("expires", 0):
                    if valid is None or a.get("ts", 0) > valid.get("ts", 0):
                        valid = a
            mods = r.get("modules") or {}
            sides = [v for v in mods.values() if v in ("BUY", "SELL")]
            if valid:
                result, why = "ENTER", ["تنبيه مؤكد ما زال صالحًا: ادخل حسب الخطة بقرارك في MT5"]
            elif str(r.get("decision", "")).startswith("NO TRADE"):
                result, why = "IGNORE", list(r.get("reasons") or [])[:3]
            elif sides or r.get("side"):
                result, why = "WAIT", list(r.get("reasons") or [])[:3]
            else:
                result, why = "IGNORE", list(r.get("reasons") or ["لا إعداد واضح الآن"])[:3]
            ms = (state.get("main_status") or {}).get(mk) or {}
            missing = [k for k, v in (ms.get("checks") or {}).items() if v is False][:4]
            row = {"result": result, "decision": r.get("decision"), "side": side, "score": r.get("score"), "threshold": threshold, "modules": mods,
                   "reasons": why, "missing": missing, "stale": (now_ts - int(r.get("ts", 0))) > 1800, "ts": r.get("ts")}
            if valid:
                row["plan"] = {k: valid.get(k) for k in ("side", "entry", "sl", "tp1", "tp2", "grade", "agree", "expires")}
            out[mk] = row
        except Exception:                                          # noqa: BLE001
            continue
    return out
