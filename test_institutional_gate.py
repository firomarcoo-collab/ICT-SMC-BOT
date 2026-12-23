"""Institutional decision engine: SMC veto, IFVG HOLD (no sweep / hard conflict), stale data, counter-trend, weak candle / wide spread, the vote tally.
Alerts only: nothing here can place an order."""
import json

import data_integrity as di
import flip_ifvg as fi
import opportunities as op
import selective as sel
import strategy_skills as sk
import unified_engine as ue
from test_unified_engine import NOW, PULSE, SCALP, SMC, ev, main, vote_all


# (أ) SMC Prime is an absolute veto: Scalper + Pulse agree (2/3) but SMC says SELL -> no CONFIRMED
def test_smc_veto_blocks_even_when_the_other_two_agree():
    ue.on_event("XAUUSD", ev(SMC, "short"), "up", NOW - 120)
    ue.on_event("XAUUSD", ev(SCALP, "long"), "up", NOW - 120)
    ue.on_event("XAUUSD", ev(PULSE, "long"), "up", NOW - 120)
    main()
    r = ue.decide("XAUUSD", NOW)
    assert not r["decision"].startswith("CONFIRMED")
    a = ue.run_market("XAUUSD", NOW)
    assert a is None or a["kind"] in ("SETUP", "CONFLICT")


# the tally is display only: it never blocks and it names who agrees
def test_tally_is_a_summary_not_a_gate():
    vote_all(); main()
    r = ue.decide("XAUUSD", NOW)
    c = ue._votes_compact(r)
    assert r["decision"] == "CONFIRMED BUY" and c["tally"].startswith("3/3") and "SMC" in c["tally"]
    assert "tally 3/3" in op._votes_text(c) if hasattr(op, "_votes_text") else True


# (ب) IFVG without a prior liquidity sweep -> HOLD with the NO_SWEEP code, never CONFIRMED
def test_ifvg_without_sweep_is_held():
    code = fi.ifvg_hold({"h1": True, "sweep": False, "session": True, "body_break": True}, "buy", "up", [])
    assert code and code[0] == "NO_SWEEP"
    assert fi.ifvg_hold({"sweep": True}, "buy", "up", []) is None


def test_ifvg_hard_structural_conflict_is_held(monkeypatch):
    monkeypatch.setattr(sk, "structure_view", lambda m15: {"trend": "down"})
    code = fi.ifvg_hold({"sweep": True}, "buy", "down", [])
    assert code and code[0] == "HARD_CONFLICT"
    assert fi.ifvg_hold({"sweep": True}, "buy", "up", []) is None          # H1 agrees -> not a hard conflict
    monkeypatch.setattr(sk, "structure_view", lambda m15: {"trend": "up"})
    assert fi.ifvg_hold({"sweep": True}, "buy", "down", []) is None        # only H1 against: counter-trend rules apply, not a hold


def test_hold_is_a_watch_stage_and_has_a_class_with_audit_category():
    assert op.STAGE["IFVG_HOLD"] == "WATCH"
    import alert_classes
    assert "IFVG_HOLD" in alert_classes.EXTRA_CLASSES
    assert op.category("NO_SWEEP") and op.category("HARD_CONFLICT")


def test_hold_reason_codes_are_written_to_the_audit_log(tmp_path, monkeypatch):
    f = tmp_path / "audit.jsonl"
    monkeypatch.setenv("OPP_AUDIT_FILE", str(f))
    op.audit("NO_SWEEP", "US100", "buy", "IFVG held back", NOW)
    op.audit("HARD_CONFLICT", "US100", "buy", "H1 and M15 against", NOW)
    rows = [json.loads(x) for x in f.read_text().splitlines()]
    assert [r["code"] for r in rows] == ["NO_SWEEP", "HARD_CONFLICT"]


# (ج) stale data is not a valid signal
def test_stale_data_stamp_is_not_ok():
    import datetime as dt
    old = NOW - 3 * 3600
    candles = [{"time": dt.datetime.fromtimestamp(old - 300 * i, dt.timezone.utc), "open": 1, "high": 1, "low": 1, "close": 1} for i in range(5)][::-1]
    st = di.assess("BTCUSD", candles, NOW, provider="x")
    assert st["ok"] is False and st["status"] != "live"
    assert "NOT a valid signal" in di.label(st) or st["status"] == "closed"


# (د) counter-trend is stricter than a trade with the trend
def test_counter_trend_needs_a_higher_score_and_shows_the_tag(monkeypatch):
    monkeypatch.delenv("COUNTER_TREND_CONFIRM_SCORE", raising=False)
    assert sk.counter_trend_need() == 85 and sk.counter_trend_need(True) == 90
    tag = fi.counter_tag("buy", "down", {"h1": False, "sweep": True, "session": True, "body_break": False}, False, ar=True)
    assert "عكس H1 - مخاطرة مخفّفة" in tag and "غير مؤكد (2/4)" in tag
    assert fi.counter_tag("buy", "up", {"sweep": True}, False) == ""


# (هـ) weak confirmation candle / wide spread
def test_doji_and_counter_wick_confirmation_are_rejected():
    doji = {"open": 100.0, "high": 102.0, "low": 98.0, "close": 100.1}
    assert "doji" in sel.confirm_candle_quality(doji, "buy")
    wick = {"open": 100.0, "high": 110.0, "low": 99.5, "close": 104.5}
    assert "tail against" in sel.confirm_candle_quality(wick, "buy")
    good = {"open": 100.0, "high": 103.2, "low": 99.8, "close": 103.0}
    assert sel.confirm_candle_quality(good, "buy") == ""


def test_wide_spread_is_rejected_with_the_log_code():
    assert "SPREAD_TOO_WIDE" in sel.spread_vs_invalidation(2.0, 5.0)
    assert sel.spread_vs_invalidation(0.3, 5.0) == ""


def test_a_closed_candle_inside_an_ifvg_without_a_sweep_becomes_hold_not_confirmed(tmp_path, monkeypatch):
    import test_flip_ifvg as tf
    monkeypatch.setattr(fi, "_targets", lambda *a, **k: tf.TARGETS)
    st = tf.fresh(tmp_path)
    b = tf.m15()
    tf.run(st, b)
    tf.run(st, b, [tf.m5_bar(b, 99.4, 100.7, 99.3, 100.2)])
    conf = tf.m5_bar(b, 101.5, 101.7, 100.6, 100.9)
    out = fi.process(st, "XAUUSD", b, [conf], "down", tf.now_after(b), "en", 2, gate=lambda p: (True, ""))
    kinds = [c for c, _, _ in out]
    assert "IFVG_HOLD" in kinds and "IFVG_SIGNAL" not in kinds and "IFVG_CONFIRMED" not in kinds
    assert any("[HOLD:NO_SWEEP]" in t for c, _, t in out if c == "IFVG_HOLD")
