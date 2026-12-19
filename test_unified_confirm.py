"""Unified Signal Confirmation: the 12 required scenarios. Signals only; the live threshold stays 85."""
import unified_engine as ue
from test_unified_engine import NOW, SETUP, CHECKS, PULSE, ev, vote_all, main

SELL = dict(SETUP, side="sell", entry=2000.0, sl=2010.0, tp=1980.0, tp1=1990.0, early_exit=2005.0,
            trends={"h4": "down", "h1": "down", "m15": "down", "fib_leg": "down"})
BUY = dict(SETUP, trends={"h4": "up", "h1": "up", "m15": "up", "fib_leg": "up"})


def go(setup=BUY, checks=None, direction="long"):
    vote_all(h1="up" if direction == "long" else "down", direction=direction)
    main(setup=setup, checks=checks)
    return ue.decide("XAUUSD", NOW)


def test_1_h1_bullish_m15_bearish_no_buy():
    r = go(dict(BUY, trends={"h4": "up", "h1": "up", "m15": "down", "fib_leg": "up"}))
    assert r["decision"] == "WAIT" and "M15 structure" in " ".join(r["reasons"])


def test_2_sweep_without_choch():
    r = go(checks=dict(CHECKS, bos_mss=False))
    assert r["decision"] == "WAIT" and "CHoCH" in r["reasons"][0]


def test_3_choch_without_displacement():
    r = go(dict(BUY, score_parts={"displacement": 0}))
    assert r["decision"] == "WAIT" and "displacement" in r["reasons"][0]


def test_4_fvg_without_retest():
    r = go(checks=dict(CHECKS, retest=False))
    assert r["decision"] == "WAIT" and "retest" in r["reasons"][0]


def test_5_fibonacci_leg_conflict_is_waiting_even_with_waiver():
    r = go(dict(BUY, score100=99, trends={"h4": "up", "h1": "up", "m15": "up", "fib_leg": "down"}))
    assert r["decision"] == "WAIT" and "Fibonacci leg conflict" in " ".join(r["reasons"])
    assert ue.run_market("XAUUSD", NOW) is None
    # the mirror case: SELL while the latest leg is bullish
    r = go(dict(SELL, trends={"h4": "down", "h1": "down", "m15": "down", "fib_leg": "up"}), direction="short")
    assert r["decision"] == "WAIT" and "Fibonacci leg conflict" in " ".join(r["reasons"])


def test_6_strategy_disagreement_is_waiting():
    vote_all()
    ue.on_event("XAUUSD", ev(PULSE, "short"), "up", NOW - 30)
    main(setup=BUY)
    assert ue.decide("XAUUSD", NOW)["decision"] in ("WAIT", "NO TRADE")
    a = ue.run_market("XAUUSD", NOW)
    assert a is None or a["kind"] in ("SETUP", "CONFLICT")         # information only, never an entry


def test_7_quality_90_but_mandatory_missing_no_entry():
    r = go(dict(BUY, score100=95), checks=dict(CHECKS, confirm=False))
    assert r["decision"] == "WAIT" and "mandatory" in r["reasons"][0]


def test_8_all_conditions_confirmed_buy():
    r = go()
    assert r["decision"] == "CONFIRMED BUY"
    a = ue.run_market("XAUUSD", NOW)
    assert a and a["text"].startswith("KENAN TRADER AI - [UNIFIED CONFIRMED BUY]")
    assert "Zone invalidation" in a["text"] and "Hard Stop Loss" in a["text"]


def test_9_reverse_confirmed_sell():
    r = go(SELL, direction="short")
    assert r["decision"] == "CONFIRMED SELL"
    assert ue.run_market("XAUUSD", NOW)["text"].startswith("KENAN TRADER AI - [UNIFIED CONFIRMED SELL]")


def test_10_m15_close_beyond_invalidation_cancels_pending_setup():
    go()                                                            # setup is complete but not published yet
    out = ue.check_active("XAUUSD", {"close": 1994.0}, NOW)         # a full M15 close beyond early_exit 1995 (buy)
    assert ue.decide("XAUUSD", NOW)["decision"] == "WAIT"
    assert "invalidated" in " ".join(ue.decide("XAUUSD", NOW)["reasons"])
    assert ue.run_market("XAUUSD", NOW) is None
    assert ue._load()["invalid"]


def test_11_duplicate_confirmation_sends_one_alert():
    go()
    assert ue.run_market("XAUUSD", NOW)
    assert ue.run_market("XAUUSD", NOW + 60) is None


def test_12_old_invalidated_setup_cannot_re_enter():
    go()
    ue.check_active("XAUUSD", {"close": 1994.0}, NOW)
    main(setup=BUY)                                                 # the same main id arrives again on the next scan
    assert ue.decide("XAUUSD", NOW + 120)["decision"] == "WAIT"
    assert ue.run_market("XAUUSD", NOW + 120) is None


def test_h4_h1_conflict_waits_and_countertrend_is_rejected(monkeypatch):
    r = go(dict(BUY, trends={"h4": "down", "h1": "up", "m15": "up", "fib_leg": "up"}))
    assert r["decision"] == "WAIT" and "disagree" in r["reasons"][0]
    ct = dict(BUY, trends={"h4": "range", "h1": "down", "m15": "up", "fib_leg": "up"})
    r = go(ct)                                                     # counter-H1 path on, but no room / kill-zone proof: still WAIT
    assert r["decision"] == "WAIT" and "counter-H1 idea not ready" in " ".join(r["reasons"])
    monkeypatch.setenv("COUNTER_TREND_CONFIRM", "0")               # path switched off: the old rule
    r = go(ct)
    assert r["decision"] == "WAIT" and "countertrend" in r["reasons"][0]


def test_waiting_alert_wording():
    res = {"market": "XAUUSD", "side": "buy", "score": 75.0, "reasons": ["x missing"], "main": dict(BUY, id="a")}
    t = ue.format_setup(res)
    assert "[WAITING FOR CONFIRMATION]" in t and "Missing conditions: x missing" in t
