"""Daily loss circuit breaker (signals only). It does NOT close or cancel anything: when the finished trades of today (UTC day) lose DAILY_MAX_LOSS_PCT of the
account in total, the bot stops sending NEW confirmed signals and setups for the rest of the day and tells you once. Open trades stay in your hands.
It sees only trades finished in the journal (R multiples x your risk per trade); the floating profit or loss of open trades and the real MT5 equity are NOT known to the bot."""
from __future__ import annotations

import os
from datetime import datetime, timezone

DEFAULT_LIMIT_PCT = 3.0


def enabled():
    return os.environ.get("DAILY_GUARD", "1") != "0"


def limit_pct():
    try:
        return float(os.environ.get("DAILY_MAX_LOSS_PCT") or DEFAULT_LIMIT_PCT)
    except ValueError:
        return DEFAULT_LIMIT_PCT


def risk_pct():
    try:
        return float(os.environ.get("RISK_PERCENT") or 0.5)
    except ValueError:
        return 0.5


def status(rows, now_ts, risk=None, limit=None):
    """{tripped, net_r, loss_pct, limit_pct, trades, day}. loss_pct = net R of today's finished trades x risk per trade (a loss is positive)."""
    risk = risk_pct() if risk is None else risk
    limit = limit_pct() if limit is None else limit
    day = datetime.fromtimestamp(now_ts, tz=timezone.utc).strftime("%Y-%m-%d")
    net = n = 0
    for r in rows or []:
        if (r.get("time_utc") or "")[:10] == day:
            try:
                net += float(r.get("R"))
                n += 1
            except (TypeError, ValueError):
                continue
    loss = max(0.0, -net * risk)
    return {"tripped": bool(enabled() and n and loss >= limit), "net_r": net, "loss_pct": loss, "limit_pct": limit, "trades": n, "day": day}


def load_rows():
    try:
        import journal
        return journal.load(os.environ.get("JOURNAL_FILE") or journal.path_for(journal.DEFAULT_CSV))
    except Exception:                                              # noqa: BLE001
        return []


def notice(st):
    return (f"KENAN TRADER AI - DAILY LOSS LIMIT\nToday's finished trades: {st['trades']}, net {st['net_r']:+.1f}R = about {st['loss_pct']:.1f}% of the account "
            f"(limit {st['limit_pct']:.1f}%).\nNo new signals or setups until tomorrow (UTC). Your open trades are not touched: manage them yourself.\n"
            "Based on finished journal trades only; floating P/L is not included. Signal only.")
