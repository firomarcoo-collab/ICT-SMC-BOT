"""Pluggable phone-side delivery. On Termux nothing changes (termux-notification / termux-tts-speak / termux-media-player are used, exactly as before).
The Android app registers ONE Python callback with register(); from then on every notification, tone, vibration and spoken label is handed to that callback
instead of the termux-* commands. The callback gets a plain dict and must return quickly (it only posts a notification). Signals only: nothing here places an order."""
from __future__ import annotations

import re

_cb = None

_FIELDS = (("entry", r"(?:Entry Zone|Entry|Reference \(analysis level\))"), ("sl", r"(?:Hard Stop Loss|Hard SL|Stop Loss|Stop)"),
           ("tp1", r"(?:Take Profit 1|TP1)"), ("tp2", r"(?:Take Profit 2|TP2)"))


def summary(text):
    """One compact line for a collapsed phone notification: 'XAUUSD SELL | Entry 4400 - 4410 | SL 4430 | TP1 4380 | TP2 4350'. Read from the alert text; only the
    fields that are really there are shown (nothing is invented). Returns '' when the text has no entry / stop / target lines (info alerts)."""
    t = str(text or "")
    got = {}
    for key, lab in _FIELDS:
        m = re.search(r"^[\s\-\u2022]*" + lab + r"\s*:?\s+([0-9][0-9.,]*(?:\s*-\s*[0-9][0-9.,]*)?)", t, re.M)
        if m:
            got[key] = m.group(1).strip()
    if "sl" not in got or not ({"tp1", "tp2"} & set(got)):
        return ""
    head = ""
    sym, side = re.search(r"^Symbol:\s*(\S+)", t, re.M), re.search(r"^Direction:\s*(BUY|SELL)", t, re.M)
    if sym and side:
        head = f"{sym.group(1)} {side.group(1)} | "
    parts = [f"Entry {got['entry']}"] if "entry" in got else []
    parts.append(f"SL {got['sl']}")
    if "tp1" in got:
        parts.append(f"TP1 {got['tp1']}")
    if "tp2" in got:
        parts.append(f"TP2 {got['tp2']}")
    extra = ""
    g = re.search(r"^PROTOCOL GRADE[^:]*:\s*(A\+|B|REJECT)", t, re.M)
    ag = re.search(r"^Systems agreeing:\s*(\d+/\d+)", t, re.M)
    if g:
        extra += " | Protocol: would reject (observing)" if g.group(1) == "REJECT" else f" | Grade {g.group(1)}"
    if ag:
        extra += f" | {ag.group(1)} agree"
    note = "ANALYSIS, not an entry: " if re.search(r"ANALYSIS ONLY|Not an entry|NOT an entry|watch only", t) else ""      # module / watch alerts are never presented as an entry
    return note + head + " | ".join(parts) + extra


def register(fn):
    """fn(payload: dict) -> None. Pass None to go back to Termux delivery."""
    global _cb
    _cb = fn


def active():
    return _cb is not None


def emit(kind, title, content, priority="high", vibrate="", sound=False, speak="", open_text="", buttons=None, tap_id="", target="", tab=""):
    """Hands one alert to the app. Returns True when the app took it (the caller then skips every termux-* command), False when no app is registered or it failed."""
    if _cb is None:
        return False
    try:
        _cb({"kind": kind, "title": title, "content": content, "priority": priority, "vibrate": vibrate, "sound": bool(sound),
             "speak": speak, "open_text": open_text, "summary": summary(content), "buttons": list(buttons or []), "id": tap_id or kind, "target": target, "tab": tab})
        return True
    except Exception:                                              # noqa: BLE001 - a broken app callback must never stop the alerts
        return False
