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
