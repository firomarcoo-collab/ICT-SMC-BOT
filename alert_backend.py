"""Pluggable phone-side delivery. On Termux nothing changes (termux-notification / termux-tts-speak / termux-media-player are used, exactly as before).
The Android app registers ONE Python callback with register(); from then on every notification, tone, vibration and spoken label is handed to that callback
instead of the termux-* commands. The callback gets a plain dict and must return quickly (it only posts a notification). Signals only: nothing here places an order."""
from __future__ import annotations

_cb = None


def register(fn):
    """fn(payload: dict) -> None. Pass None to go back to Termux delivery."""
    global _cb
    _cb = fn


def active():
    return _cb is not None


def emit(kind, title, content, priority="high", vibrate="", sound=False, speak="", open_text="", buttons=None, tap_id=""):
    """Hands one alert to the app. Returns True when the app took it (the caller then skips every termux-* command), False when no app is registered or it failed."""
    if _cb is None:
        return False
    try:
        _cb({"kind": kind, "title": title, "content": content, "priority": priority, "vibrate": vibrate, "sound": bool(sound),
             "speak": speak, "open_text": open_text, "buttons": list(buttons or []), "id": tap_id or kind})
        return True
    except Exception:                                              # noqa: BLE001 - a broken app callback must never stop the alerts
        return False
