import alert_backend as ab
import alert_classes as ac
import ict_alerts as ia


def _spy(monkeypatch):
    calls, got = [], []
    monkeypatch.setattr(ac.shutil, "which", lambda c: "/bin/" + c)
    monkeypatch.setattr(ac.subprocess, "Popen", lambda cmd, **k: calls.append(cmd))
    monkeypatch.setattr(ia.shutil, "which", lambda c: "/bin/" + c)
    monkeypatch.setattr(ia.subprocess, "run", lambda cmd, **k: calls.append(cmd))
    ab.register(got.append)
    return calls, got


def teardown_function(_):
    ab.register(None)


def test_without_an_app_nothing_changes_termux_is_used(monkeypatch):
    calls = []
    monkeypatch.setattr(ac.shutil, "which", lambda c: "/bin/" + c)
    monkeypatch.setattr(ac.subprocess, "Popen", lambda cmd, **k: calls.append(cmd))
    assert not ab.active() and ab.emit("X", "t", "c") is False
    assert ac.deliver("SMC_SIGNAL", "x") == ["termux-notification", "termux-tts-speak"]


def test_with_an_app_class_alerts_go_to_the_callback_with_tone_vibration_voice_and_no_termux_command(monkeypatch):
    calls, got = _spy(monkeypatch)
    started = ac.deliver("SMC_SIGNAL", "body", "sid-1")
    assert started == ["app"] and not calls
    p = got[-1]
    assert p["kind"] == "SMC_SIGNAL" and p["sound"] and p["vibrate"] and p["speak"] and p["priority"] == "high" and p["open_text"] == "body"
    ac.deliver("CRT_ANALYSIS", "x", "sid-2")
    assert got[-1]["sound"] and got[-1]["speak"] == ""                          # CRT keeps its tone, voice stays SMC Prime only
    ac.deliver("TREND_ANALYSIS", "x", "sid-3")
    assert not got[-1]["sound"]
    ac.deliver("STATE_FLIP", "x", "sid-4", quiet=True)
    assert got[-1]["priority"] == "low" and not got[-1]["sound"] and "NOT an entry" in got[-1]["content"]
    assert not calls


def test_notify_goes_to_the_app_and_keeps_the_cancelled_manage_rule(monkeypatch):
    calls, got = _spy(monkeypatch)
    monkeypatch.delenv("MANAGE_NOTIFY", raising=False)
    ia.notify("[UNIFIED CONFIRMED BUY] x", entry=True, side="buy", decision_id="d1")
    assert got[-1]["kind"] == "ENTRY" and got[-1]["sound"] and got[-1]["buttons"] == ["ENTER", "WAIT", "IGNORE"] and not calls
    n = len(got)
    ia.notify("[MARKET ANALYSIS] XAUUSD WATCH", alert=True)                       # the plain (manage) notification stays cancelled
    assert len(got) == n
    ia.notify("REVERSAL WARNING: move the stop", alert=True)
    assert got[-1]["kind"] == "MANAGE" and not calls


def test_a_broken_app_callback_never_stops_the_alerts(monkeypatch):
    calls = []
    monkeypatch.setattr(ac.shutil, "which", lambda c: "/bin/" + c)
    monkeypatch.setattr(ac.subprocess, "Popen", lambda cmd, **k: calls.append(cmd))
    ab.register(lambda p: (_ for _ in ()).throw(RuntimeError("app crashed")))
    assert ab.emit("X", "t", "c") is False
    assert "termux-notification" in ac.deliver("SMC_SIGNAL", "x")                # falls back to Termux
