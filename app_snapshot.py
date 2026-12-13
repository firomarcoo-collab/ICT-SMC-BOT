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


def record_price(market, m15_closed, now_ts=None):
    """Last closed M15 close and the change versus the close 24 h earlier (96 M15 bars; None when there is not enough history). Never raises."""
    try:
        if not m15_closed:
            return
        d = _load()
        last = float(m15_closed[-1]["close"])
        prev = float(m15_closed[-97]["close"]) if len(m15_closed) >= 97 else None
        chg = round(100 * (last - prev) / prev, 2) if prev else None
        d.setdefault("prices", {})[market] = {"price": last, "change_pct": chg, "series": [round(float(b["close"]), 6) for b in m15_closed[-96:]], "ts": int(now_ts if now_ts is not None else time.time())}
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
               "ts": a.get("ts"), "expires": a.get("expires"), "state": st, "grade": a.get("grade"), "agree": a.get("agree"),
               "closed_ts": hist[-1][1] if hist and st in CLOSED_STATES else None, "text": a.get("text")}
        if st in OPEN_STATES and a.get("status") not in ("CANCELLED", "EXPIRED"):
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


def record_protocol(now_ts=None, min_interval=20):
    """Writes protocol_status into the snapshot. Never raises."""
    try:
        d = _load()
        now = int(now_ts if now_ts is not None else time.time())
        if now - int(d.get("protocol", {}).get("ts", 0)) < min_interval:
            return
        import unified_engine
        d["protocol"] = protocol_status(unified_engine._load(), now)
        _save(d)
    except Exception:                                              # noqa: BLE001
        pass
