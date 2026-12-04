"""Order Flow Pulse = activity analysis only; the unified engine is the only authority. Tests A-E of the directive. Signals only."""
import session_alerts as sa
import unified_engine as ue
from test_unified_engine import NOW, SETUP, CHECKS, PULSE, ev, vote_all, main


def pulse_event(direction="long", rel=2.9, body=0.82):
    return {"name": "Order Flow Pulse (estimate)", "event": "SIGNAL", "symbol": "XAUUSD", "direction": direction, "entry": 2000.0, "sl": 1990.0,
            "tp1": 2010.0, "tp2": 2020.0, "rr": 1.0, "bar_time": "t", "reason": "x", "rel_volume": rel, "body_pct": body,
            "momentum": "BULLISH" if direction == "long" else "BEARISH", "proxy": False}


def tr(h4, h1, m15):
    return {"h4": h4, "h1": h1, "m15": m15, "fib_leg": "up" if m15 == "up" else "down"}


def text_for(setup, checks=None, direction="long", rel=2.9, body=0.82, h1=None):
    vote_all(h1=h1 or ("up" if setup["side"] == "buy" else "down"), direction="long" if setup["side"] == "buy" else "short")
    main(setup=setup, checks=checks)
    e = pulse_event(direction, rel, body)
    ctx = ue.pulse_context("XAUUSD", e, h1, NOW)
    return sa.render_pulse(e, ctx), ctx


def test_a_pulse_long_against_a_bearish_market_is_high_activity_no_buy():
    sell = dict(SETUP, side="sell", entry=2000.0, sl=2010.0, tp=1980.0, tp1=1990.0, early_exit=2005.0, trends=tr("down", "down", "down"))
    t, ctx = text_for(sell, direction="long", h1="down")
    assert "[ORDER FLOW PULSE - ACTIVITY ANALYSIS]" in t and "Activity: HIGH" in t and "Relative Volume: 2.9x" in t and "Candle Body: 82%" in t
    assert ctx["status"] == "CONFLICTED" and "HIGH ACTIVITY - NO BUY SIGNAL" in t and "Entry" not in t.replace("entry instruction", "")


def test_b_pulse_long_with_missing_sweep_waits_mandatory_condition_missing():
    t, ctx = text_for(dict(SETUP, trends=tr("up", "up", "up")), checks=dict(CHECKS, liquidity=False), rel=3.0, body=0.9, h1="up")
    assert ctx["sweep"] == "MISSING" and "WAIT - MANDATORY CONDITION MISSING" in t
    assert ue.decide("XAUUSD", NOW)["decision"] == "WAIT"                                    # and the engine does not confirm it


def test_c_everything_confirmed_is_eligible_for_unified_buy():
    t, ctx = text_for(dict(SETUP, trends=tr("up", "up", "up")), h1="up")
    assert ctx["status"] == "SUPPORTIVE" and "WAITING FOR UNIFIED CONFIRMATION" in t
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "CONFIRMED BUY" and r["score"] >= 80 and r["pulse"] == "SUPPORTIVE"


def test_d_pulse_short_against_a_bullish_market_is_a_conflict_no_independent_sell():
    t, ctx = text_for(dict(SETUP, trends=tr("up", "up", "up")), direction="short", h1="up")
    assert ctx["status"] == "CONFLICTED" and "CONFLICT - NO INDEPENDENT SELL" in t
    ue.on_event("XAUUSD", ev(PULSE, "short"), "up", NOW - 10)
    r = ue.decide("XAUUSD", NOW)
    assert r["pulse"] == "CONFLICTED" and r["decision"] != "CONFIRMED SELL" and not r["decision"].startswith("CONFIRMED") and r["side"] == "buy"


def test_e_everything_agrees_but_the_confirmation_is_older_than_420_seconds(monkeypatch):
    monkeypatch.setenv("CONFIRM_FRESH_S", "420")
    vote_all(); main(setup=dict(SETUP, bar_time=NOW - 900 - 627, trends=tr("up", "up", "up")))
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "WAIT" and r.get("expired") and "expired" in r["reasons"][0]
    assert ue.run_market("XAUUSD", NOW) is None


def test_pulse_alone_never_makes_a_direction_and_has_no_entry_plan():
    vote_all(); main()
    d = ue._load()
    assert "pulse" not in [k for k, _ in ue.LEVELS] and ue.PULSE_ROLE == "supporting evidence only"
    plain = sa.render(pulse_event(), 2)
    assert "Hard SL" not in plain and "Take Profit" not in plain and "TP1" not in plain and "cannot issue an entry instruction" in plain


def test_pulse_without_other_strategies_gives_wait_not_a_trade():
    ue.on_event("XAUUSD", ev(PULSE, "long"), "up", NOW - 10)
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "WAIT" and not r["decision"].startswith("CONFIRMED")
