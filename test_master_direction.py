"""MASTER DIRECTION ENGINE: the 12 directive scenarios (one market, one direction, one confirmation). Signals only."""
import json

import unified_engine as ue
from test_unified_engine import NOW, SETUP, CHECKS, PULSE, SMC, ev, vote_all, main

def tr(h4, h1, m15, leg=None):
    return {"h4": h4, "h1": h1, "m15": m15, "fib_leg": leg or ("up" if m15 == "up" else "down")}

def buy(h4="up", h1="up", m15="up", leg=None, **kw):
    return dict(SETUP, trends=tr(h4, h1, m15, leg), **kw)

def sell(h4="down", h1="down", m15="down", leg=None):
    return dict(SETUP, side="sell", entry=2000.0, sl=2010.0, tp=1980.0, tp1=1990.0, early_exit=2005.0, trends=tr(h4, h1, m15, leg))

def run(setup, direction="long", checks=None, h1=None):
    vote_all(h1=h1 or ("up" if direction == "long" else "down"), direction=direction)
    main(setup=setup, checks=checks)
    return ue.decide("XAUUSD", NOW)

def test_1_smc_buy_pulse_sell_no_contradictory_actionable_signal():
    vote_all(); main(setup=buy())
    ue.on_event("XAUUSD", ev(PULSE, "short"), "up", NOW - 30)
    r = ue.decide("XAUUSD", NOW)
    assert not r["decision"].startswith("CONFIRMED") and r["pulse"] == "CONFLICTED"          # Pulse costs points, it cannot make a trade
    a = ue.run_market("XAUUSD", NOW)
    assert a is None or a["kind"] in ("SETUP", "CONFLICT")                                   # never an entry
    assert ue._load()["decision"]["XAUUSD"]["modules"]["pulse"] == "SELL"       # the disagreement is kept, not deleted

def test_2_h4_h1_bullish_m15_bearish_waits():
    r = run(buy(m15="down"))
    assert r["decision"] == "WAIT" and r["direction"] == "WAITING FOR CONFIRMATION" and r["bias"] == "BULLISH"

def test_3_h4_h1_bearish_m15_bullish_waits():
    r = run(sell(m15="up"), direction="short")
    assert r["decision"] == "WAIT" and r["bias"] == "BEARISH" and "M15" in " ".join(r["reasons"])

def test_4_h4_bullish_h1_bearish_is_conflicted():
    r = run(buy(h1="down"))
    assert r["decision"] == "WAIT" and r["direction"] == "CONFLICTED" and ue.run_market("XAUUSD", NOW) is None

def test_5_volume_cannot_override_the_market_bias():
    vote_all(direction="short", h1="down")                          # a strong estimated-volume SELL from all strategies...
    main(setup=buy())                                               # ...against the BUY chain with H4/H1 up
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "NO TRADE" and r["bias"] == "BULLISH"
    assert not r["decision"].startswith("CONFIRMED")

def test_6_score_95_without_m15_confirmation_no_entry():
    r = run(buy(score100=95), checks=dict(CHECKS, confirm=False))
    assert r["decision"] == "WAIT" and "confirmation candle" in r["reasons"][0]

def test_7_sweep_without_displacement_waits():
    r = run(buy(score_parts={"displacement": 0}))
    assert r["decision"] == "WAIT" and "displacement" in r["reasons"][0]

def test_8_all_conditions_aligned_is_eligible_and_alert_has_required_fields():
    r = run(buy())
    assert r["decision"] == "CONFIRMED BUY" and r["direction"] == "BULLISH"
    t = ue.run_market("XAUUSD", NOW)["text"]
    for need in ("[UNIFIED CONFIRMED BUY]", "Symbol: XAUUSD", "H4 bias: up", "H1 confirmation: up", "M15 entry confirmation: up", "Entry Zone",
                 "Hard Stop Loss", "Take Profit 1", "Take Profit 2", "Risk/Reward", "Confluence Score", "Signal time", "Market direction: BULLISH"):
        assert need in t, need

def test_9_repeated_identical_alerts_one_notification():
    run(buy())
    assert ue.run_market("XAUUSD", NOW) is not None
    for i in range(1, 4):
        assert ue.run_market("XAUUSD", NOW + i * 60) is None

def test_10_genuine_reversal_needs_full_confirmation_again():
    run(buy()); ue.run_market("XAUUSD", NOW)
    out = ue.check_active("XAUUSD", {"close": 1990.0}, NOW + 900)    # M15 closes beyond the invalidation: the BUY is cancelled
    assert out and out[0][0] == "CANCELLED"
    vote_all(h1="down", direction="short", at=NOW + 1000, bar=NOW)
    main(setup=sell(), sid="rev", at=NOW + 1000)
    r = ue.decide("XAUUSD", NOW + 1100)
    assert r["decision"] == "CONFIRMED SELL"                          # the setup itself is complete...
    a = ue.run_market("XAUUSD", NOW + 1100)
    assert a is None                                                  # ...but the cooldown after the invalidation still applies
    assert "cooldown" in ue._load()["decision"]["XAUUSD"]["reasons"][0]

def test_11_active_buy_blocks_an_opposite_sell():
    run(buy()); assert ue.run_market("XAUUSD", NOW)
    vote_all(h1="down", direction="short", at=NOW + 100, bar=NOW + 50)
    main(setup=sell(), sid="other", at=NOW + 100)
    a = ue.run_market("XAUUSD", NOW + 200)
    assert a is None or a["kind"] != "SETUP" and not str(a.get("id", "")).startswith("XAUUSD-UNI")
    assert [x for x in ue._load()["active"].values() if x["side"] == "sell"] == []

def test_12_no_clear_direction_is_neutral_no_trade():
    r = run(buy(h4="range", h1="range", m15="range"))
    assert r["bias"] == "NEUTRAL" and r["decision"] != "CONFIRMED BUY"
    assert ue.run_market("XAUUSD", NOW) is None
    r = ue.decide("EURUSD", NOW)
    assert r["direction"] == "NEUTRAL" and r["decision"] == "WAIT"

def test_central_decision_log_explains_the_decision(tmp_path):
    run(buy(m15="down")); ue.run_market("XAUUSD", NOW)
    rows = [json.loads(x) for x in open(ue.decision_log_file())]
    assert rows and rows[-1]["market"] == "XAUUSD" and rows[-1]["m15"] == "down" and rows[-1]["reasons"] and "direction" in rows[-1]


def test_module_alert_against_the_direction_is_downgraded_not_deleted():
    vote_all(); main(setup=buy())                                   # H4/H1 up, SMC / Scalper / Pulse all BUY
    pulse_sell = ev(PULSE, "short")
    why = ue.module_conflict("XAUUSD", pulse_sell, "up", NOW)
    assert "countertrend" in why and "opposite to" in why
    assert ue.module_conflict("XAUUSD", ev(PULSE, "long"), "up", NOW) == ""          # a consistent alert stays a normal alert
    assert ue.module_conflict("XAUUSD", dict(pulse_sell, event="INVALIDATED"), "up", NOW) == ""


def test_module_conflict_without_a_main_chain_uses_the_h1_trend():
    assert "countertrend" in ue.module_conflict("EURUSD", ev(PULSE, "short"), "up", NOW)
    assert ue.module_conflict("EURUSD", ev(PULSE, "short"), None, NOW) == ""         # unknown trend is not a conflict
