"""Live status of a confirmed trade against the protocol ladder (TP1 1:2, TP2 1:3.5, TP3 1:5). SIGNALS ONLY: it only watches closed M5 candles, it never trades.

Market orders only: the trade is assumed OPEN at `entry` from the first M5 candle that opens at or after the signal time (the bot cannot know whether you really
entered; the app says so). Per closed candle at most ONE step is taken, and when a candle touches both the stop and a target the STOP counts first (same
conservative rule as tracker.py / backtest.py):

    OPEN      stop touched -> CLOSED_SL (-1R)         | TP1 (1:2) touched -> TP1_HIT   (close 50%, stop to break-even by hand)
    TP1_HIT   entry touched -> CLOSED_BE (+1.00R)     | TP2 (1:3.5) touched -> TP2_HIT (close 30%)
    TP2_HIT   entry touched -> CLOSED_BE (+2.05R)     | TP3 (1:5) touched -> CLOSED_WIN (+3.05R)

R values assume you followed the ladder (50% / 30% / 20%) and kept the stop at break-even after TP1. The existing results journal (tracker.py) is unchanged:
it still records its own WIN at 1:2 / LOSS at -1R.
"""
from __future__ import annotations

from datetime import datetime, timezone

SHARES = (0.50, 0.30, 0.20)
R_MULT = (2.0, 3.5, 5.0)
FINAL = ("CLOSED_SL", "CLOSED_BE", "CLOSED_WIN")
EXPIRE_SEC = 3 * 86400                                              # a signal older than this is no longer followed


def realized(state):
    """R realised by the ladder for a state under the management above (CLOSED_BE depends on how many targets were taken: read lt["r"])."""
    return {"OPEN": 0.0, "TP1_HIT": _be_r(1), "TP2_HIT": _be_r(2), "CLOSED_WIN": _be_r(3), "CLOSED_SL": -1.0}.get(state, 0.0)


def _be_r(hits):
    return sum(SHARES[i] * R_MULT[i] for i in range(hits))


def step(a, candle):
    """Advances the trade dict `a` (side, entry, sl, ladder, lt) by ONE closed candle. Returns the event name or None."""
    lt = a.setdefault("lt", {"state": "OPEN", "last": 0, "r": 0.0, "hits": {}})
    if lt["state"] in FINAL:
        return None
    buy = a["side"] == "buy"
    lad = a["ladder"]
    hi, lo = float(candle["high"]), float(candle["low"])
    t = int(candle["time"].timestamp()) if hasattr(candle["time"], "timestamp") else int(candle["time"])

    def touched_up(level):
        return hi >= level if buy else lo <= level

    def touched_down(level):
        return lo <= level if buy else hi >= level

    st = lt["state"]
    ev = None
    if st == "OPEN":
        if touched_down(a["sl"]):
            lt.update(state="CLOSED_SL", r=-1.0)
            ev = "SL"
        elif touched_up(lad[0]):
            lt.update(state="TP1_HIT", r=_be_r(1))
            ev = "TP1"
    elif st == "TP1_HIT":
        if touched_down(a["entry"]):
            lt.update(state="CLOSED_BE", r=_be_r(1))
            ev = "BE"
        elif touched_up(lad[1]):
            lt.update(state="TP2_HIT", r=_be_r(2))
            ev = "TP2"
    elif st == "TP2_HIT":
        if touched_down(a["entry"]):
            lt.update(state="CLOSED_BE", r=_be_r(2))
            ev = "BE"
        elif touched_up(lad[2]):
            lt.update(state="CLOSED_WIN", r=_be_r(3))
            ev = "TP3"
    if ev:
        lt["hits"][ev] = t
    return ev


def follow(a, closed_candles, now_ts):
    """Feeds the closed candles (any order) that opened at or after the signal and after the last processed one. Returns the list of events."""
    if not a.get("ladder") or len(a["ladder"]) < 3 or a.get("entry") is None or a.get("sl") is None or not a.get("ts"):
        return []
    lt = a.setdefault("lt", {"state": "OPEN", "last": 0, "r": 0.0, "hits": {}})
    if lt["state"] in FINAL or now_ts - a["ts"] > EXPIRE_SEC:
        return []
    out = []
    for c in sorted(closed_candles, key=lambda c: c["time"]):
        t = int(c["time"].timestamp()) if hasattr(c["time"], "timestamp") else int(c["time"])
        if t < a["ts"] or t <= lt["last"]:
            continue
        lt["last"] = t
        ev = step(a, c)
        if ev:
            out.append(ev)
        if lt["state"] in FINAL:
            break
    return out


def message(a, ev, digits=2):
    f = lambda v: f"{v:.{digits}f}"                                  # noqa: E731
    head = f"{a.get('market')} {str(a['side']).upper()}"
    lad = a["ladder"]
    if ev == "TP1":
        return (f"🎯 TP1 HIT (1:2) | {head} | price reached {f(lad[0])}\nClose 50% and move the stop to the entry {f(a['entry'])} by hand. "
                f"Next: TP2 {f(lad[1])}.")
    if ev == "TP2":
        return f"🎯 TP2 HIT (1:3.5) | {head} | price reached {f(lad[1])}\nClose 30%. The last 20% targets TP3 {f(lad[2])}; the stop stays at the entry."
    if ev == "TP3":
        return f"✅ TP3 HIT (1:5) | {head} | price reached {f(lad[2])}\nLadder complete: about +{realized('CLOSED_WIN'):.2f}R if you followed it."
    if ev == "SL":
        return f"⛔ STOP LOSS | {head} | price touched {f(a['sl'])}\nThe ladder trade is closed at -1R (before any target)."
    if ev == "BE":
        return f"➖ BACK AT ENTRY | {head} | price returned to {f(a['entry'])}\nClosed at break-even on the rest: about +{a['lt']['r']:.2f}R from the partials already taken."
    return ""


def run(market, candles_newest_first, now_ts=None, digits=2):
    """Bot-loop hook: follows every confirmed signal of `market` on the closed M5 candles (index 0 is the forming candle and is skipped).
    Saves the state and returns the messages to send. Never raises."""
    try:
        import unified_engine
        now = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
        closed = list(candles_newest_first)[1:]
        d = unified_engine._load()
        notes = []
        changed = False
        for sid, a in (d.get("active") or {}).items():
            if a.get("market") != market:
                continue
            for ev in follow(a, closed, now):
                changed = True
                k = "ladder_" + ev.lower()
                st = d.setdefault("stats", {})
                st[k] = st.get(k, 0) + 1
                notes.append(message(a, ev, digits))
            if a.get("lt", {}).get("last"):
                changed = True
        if changed:
            unified_engine._save(d)
        return notes
    except Exception:                                              # noqa: BLE001
        return []
