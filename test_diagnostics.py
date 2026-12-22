"""US30 diagnostic report: what each strategy detected, what the unified engine accepted / rejected and why. No rule is weakened."""
from datetime import datetime, timezone

import unified_engine as ue
from test_unified_engine import NOW, SETUP, PULSE, ev, main


def votes(market, h1="up", direction="long", at=NOW - 120):
    from test_unified_engine import SMC, SCALP
    for n in (SMC, SCALP, PULSE):
        ue.on_event(market, ev(n, direction), h1, at)


def smc_event(direction="short", factors=None, bar_age=1000):
    bar = datetime.fromtimestamp(NOW - bar_age, timezone.utc).isoformat()
    return {"name": "SMC Prime", "event": "SIGNAL", "symbol": "US30", "direction": direction, "entry": 50555.0, "sl": 50759.2, "tp1": 50146.7,
            "tp2": 49942.5, "zone": [50555.0, 50600.0], "bar_time": bar, "reason": "x | H1 trend down", "fib_ok": None, "fib_leg": "down",
            "factors": factors or [{"name": "liquidity sweep", "ok": True, "tf": "M15", "bar": bar},
                                   {"name": "local structure break (not a confirmed CHoCH/MSS)", "ok": True, "tf": "M15", "bar": bar},
                                   {"name": "price in an untested OB/FVG", "ok": True, "tf": "M15", "bar": bar}]}


def test_smc_only_signal_explains_exactly_what_is_detected_and_what_is_missing():
    assert ue.on_event("US30", smc_event(), "down", NOW)
    ue.record_main_status("US30", {"action": "WAIT", "reasons": ["no valid CHoCH/MSS after the sweep"],
                                   "checks": {"liquidity": True, "bos_mss": False, "fvg_ob": True, "retest": False, "confirm": False, "htf": True}}, NOW - 60, "balanced")
    rep = ue.diagnostic_report("US30", NOW)
    assert rep["decision"] == "WAIT"
    assert {x["condition"] for x in rep["detected"] if x["present"]} >= {"liquidity sweep", "price in an untested OB/FVG"}
    assert any("not a confirmed CHoCH/MSS" in x["condition"] for x in rep["detected"])           # SMC's break is labelled honestly
    assert {x["condition"] for x in rep["rejected"]} == {"CHoCH/MSS", "zone retest", "closed M15 confirmation candle"}
    assert {x["condition"] for x in rep["accepted"]} >= {"liquidity sweep", "fresh FVG/OB", "H1/H4 alignment"}
    assert rep["strategies"]["smc"]["fib_leg"] == "down" and rep["strategies"]["smc"]["vote_age_s"] == 0
    assert rep["main_chain"]["state"] == "wait" and rep["main_chain"]["age_s"] == 60
    t = ue.diagnostic_text(rep)
    assert "Detected by strategies" in t and "Not confirmed" in t and "Why no entry" in t and "M15" in t
    assert ue.run_market("US30", NOW) is None or ue.run_market("US30", NOW)["kind"] != "CONFIRMED"


def test_without_any_main_evaluation_the_report_says_so():
    ue.on_event("US30", smc_event(), "down", NOW)
    rep = ue.diagnostic_report("US30", NOW)
    assert rep["main_chain"]["state"] == "no evaluation recorded yet" and "no live signal" in rep["reasons"][0]


def test_smc_condition_text_is_not_called_choch_in_the_alert():
    import session_alerts
    assert "CHoCH/BOS" not in open(session_alerts.__file__).read().split("def smc_prime")[1].split("def pulse")[0].replace("CHoCH/MSS", "")


def test_us30_sell_confirmed_when_everything_is_aligned():
    sell = dict(SETUP, side="sell", entry=2000.0, sl=2010.0, tp=1980.0, tp1=1990.0, early_exit=2005.0,
                trends={"h4": "down", "h1": "down", "m15": "down", "fib_leg": "down", "regime": "STRONG_BEAR"})
    votes("US30", "down", "short"); main(market="US30", setup=sell)
    r = ue.decide("US30", NOW)
    assert r["decision"] == "CONFIRMED SELL"
    rep = ue.diagnostic_report("US30", NOW)
    assert rep["main_chain"]["state"] == "signal" and not rep["rejected"] and rep["accepted"]


def test_us30_buy_confirmed_and_canonical_symbol_us100_nas100_still_one_market():
    buy = dict(SETUP, trends={"h4": "up", "h1": "up", "m15": "up", "fib_leg": "up", "regime": "STRONG_BULL"})
    votes("US30"); main(market="US30", setup=buy)
    assert ue.decide("US30", NOW)["decision"] == "CONFIRMED BUY"
    assert ue.diagnostic_report("US100", NOW)["market"] == "NAS100"


def test_conflicting_strategies_show_in_the_diagnostic_and_block_the_entry():
    ue.on_event("US30", smc_event("short"), "down", NOW)
    ue.on_event("US30", dict(smc_event("long"), name="ICT Session Scalper"), "down", NOW - 5)
    r = ue.decide("US30", NOW)
    assert not r["decision"].startswith("CONFIRMED")                        # the Scalper is a context weight: SMC Prime alone, no main chain yet -> WAIT
    assert "SELL" in ue.diagnostic_text(ue.diagnostic_report("US30", NOW)) and "BUY" in ue.diagnostic_text(ue.diagnostic_report("US30", NOW))


def test_stale_vote_is_reported_with_its_age_and_does_not_count():
    ue.on_event("US30", smc_event(), "down", NOW)
    later = NOW + ue.TTL["smc"] + 60
    rep = ue.diagnostic_report("US30", later)
    assert rep["decision"] == "WAIT" and not rep["strategies"]["smc"]["side"] == "BUY"
    assert rep["strategies"]["smc"]["vote_age_s"] >= ue.TTL["smc"]


def test_missing_data_never_crashes_the_report():
    rep = ue.diagnostic_report("DAX40", NOW)
    assert rep["strategies"] == {} and rep["decision"] == "WAIT"
    assert "DIAGNOSTIC DAX40" in ue.diagnostic_text(rep)


def test_m15_bullish_leg_against_h1_bearish_bias_is_waiting():
    sell = dict(SETUP, side="sell", entry=2000.0, sl=2010.0, tp=1980.0, tp1=1990.0, early_exit=2005.0,
                trends={"h4": "down", "h1": "down", "m15": "down", "fib_leg": "up"})        # the latest M15 impulse leg is bullish
    votes("US30", "down", "short"); main(market="US30", setup=sell)
    r = ue.decide("US30", NOW)
    assert r["decision"] == "WAIT" and "Fibonacci leg conflict" in " ".join(r["reasons"])


def test_duplicate_confirmation_is_one_alert():
    sell = dict(SETUP, side="sell", entry=2000.0, sl=2010.0, tp=1980.0, tp1=1990.0, early_exit=2005.0,
                trends={"h4": "down", "h1": "down", "m15": "down", "fib_leg": "down"})
    votes("US30", "down", "short"); main(market="US30", setup=sell)
    assert ue.run_market("US30", NOW)
    assert ue.run_market("US30", NOW + 60) is None


def test_the_trace_line_no_longer_prints_empty_conditions_when_there_is_no_main_signal(caplog):
    import logging
    ue.on_event("US30", smc_event(), "down", NOW)
    with caplog.at_level(logging.INFO, logger="ict_alerts"):
        ue.trace("US30", ue.decide("US30", NOW))
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "no main-chain signal" in text and "Detected by strategies" in text
