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
    assert got[-1]["kind"] == "CONFIRMED" and got[-1]["vibrate"] == "700,150,700,150,1000" and got[-1]["sound"] and got[-1]["buttons"] == ["ENTER", "WAIT", "IGNORE"] and not calls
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


def test_summary_shows_entry_stop_and_targets_from_the_real_unified_text():
    txt = ("KENAN TRADER AI - [UNIFIED CONFIRMED SELL]\n\nSymbol: XAUUSD\nDirection: SELL\nEntry Zone: 4400.50 - 4410.20\nReference (analysis level): 4405.00\n"
           "Hard Stop Loss: 4432.10 (behind the liquidity extreme)\nZone invalidation: a full M15 candle closes beyond 4420\n"
           "Take Profit 1: 4378.00 (1R: then move the stop)\nTake Profit 2: 4350.00 (next H1 liquidity)\n")
    s = ab.summary(txt)
    assert s == "XAUUSD SELL | Entry 4400.50 - 4410.20 | SL 4432.10 | TP1 4378.00 | TP2 4350.00"
    assert "invalidation" not in s


def test_summary_for_smc_style_lines_and_info_alerts_and_the_payload(monkeypatch):
    assert ab.summary("- Hard SL: 100.5\n- TP1 98.0\n- TP2 96.0").startswith("SL 100.5 | TP1 98.0 | TP2 96.0")
    assert ab.summary("[MARKET ANALYSIS] XAUUSD WATCH, nothing to enter") == ""                  # nothing invented for info alerts
    assert ab.summary("Hard Stop Loss: 5\n") == ""                                                # a stop without any target is not a trade plan
    got = []
    ab.register(got.append)
    ab.emit("X", "t", "Symbol: US30\nDirection: BUY\nEntry Zone: 1 - 2\nHard Stop Loss: 0.5\nTake Profit 1: 3\n")
    assert got[0]["summary"] == "US30 BUY | Entry 1 - 2 | SL 0.5 | TP1 3"


def test_summary_marks_module_analysis_levels_as_not_an_entry():
    s = ab.summary("[MARKET ANALYSIS] [ANALYSIS ONLY] Not an entry instruction.\n- Reference level: 5\n- Hard SL: 6\n- TP1 4\n- TP2 3")
    assert s.startswith("ANALYSIS, not an entry: ") and "SL 6" in s


def test_summary_adds_grade_and_agreement_and_confirmed_kind(monkeypatch):
    txt = ("Symbol: XAUUSD\nDirection: BUY\nEntry Zone: 2000 - 2001\nHard Stop Loss: 1990\nTake Profit 1: 2020\nTake Profit 2: 2040\n"
           "Systems agreeing: 5/9 (CRT, smc)\nPROTOCOL GRADE (observing only, nothing is blocked): A+ -> ACCEPT")
    assert ab.summary(txt).endswith("| Grade A+ | 5/9 agree")


def test_only_the_unified_confirmed_entry_gets_the_confirmed_kind(monkeypatch):
    calls, got = _spy(monkeypatch)
    ia.notify("[SMC PRIME BUY] something else", entry=True, side="buy")
    assert got[-1]["kind"] == "ENTRY"


def test_a_protocol_reject_is_labelled_as_observing_not_as_a_grade():
    txt = "Symbol: XAUUSD\nDirection: BUY\nEntry Zone: 2000 - 2001\nHard Stop Loss: 1990\nTake Profit 1: 2010\nTake Profit 2: 2020\nPROTOCOL GRADE (observing only, nothing is blocked): REJECT -> REJECT"
    assert ab.summary(txt).endswith("| Protocol: would reject (observing)") and "Grade REJECT" not in ab.summary(txt)
