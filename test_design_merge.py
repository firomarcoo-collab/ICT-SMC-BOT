import shadow_score as ss
import selective as sel
import lifecycle as lc
import unified_engine as ue
from test_unified_engine import NOW, vote_all, main
from test_shadow_score import MAIN, PULSE


def test_threshold_is_75_and_can_be_overridden(monkeypatch):
    assert ue.min_score() == 75
    monkeypatch.setenv("UNIFIED_MIN", "85")
    assert ue.min_score() == 85


def test_score_between_70_and_threshold_is_setup_and_never_confirmed(monkeypatch):
    monkeypatch.setenv("SCALPER_ROLE", "required")                       # these assertions are about the old module-weighted arithmetic; the context role has test_scalper_context.py
    from test_unified_engine import PULSE, ev
    vote_all(); main()
    ue.on_event("XAUUSD", ev(PULSE, "short"), "up", NOW - 30)                         # a conflicting activity estimate costs 30 points: 70/100
    r = ue.decide("XAUUSD", NOW)
    assert r["pulse"] == "CONFLICTED" and r["score"] == 70.0
    assert r["decision"] == "WAIT" and r["setup"] is True and "SETUP" in r["reasons"][-1]
    a = ue.run_market("XAUUSD", NOW)
    assert a["kind"] == "SETUP" and "CONFIRMED" not in a["text"].split("\n")[0]       # a watch alert, never a confirmation
    assert "State: SETUP" in ue.board(NOW)


def test_lifecycle_has_setup_and_break_even():
    life = {}
    assert lc.move(life, "a", "SETUP", NOW) and lc.move(life, "a", "CONFIRMED", NOW + 1)
    assert lc.move(life, "a", "ACTIVE_BE", NOW + 2) and not lc.move(life, "a", "ACTIVE_BE", NOW + 3)
    assert lc.move(life, "a", "TP_HIT", NOW + 4) and not lc.move(life, "a", "LOSS", NOW + 5)


def test_break_even_marker_once():
    vote_all(); main()
    a = ue.run_market("XAUUSD", NOW)
    assert ue.mark_break_even(a["main_id"], NOW + 30) is True
    assert ue.mark_break_even(a["main_id"], NOW + 40) is False
    assert lc.state(ue._load()["life"], a["id"]) == "ACTIVE_BE"


def test_cooldown_after_loss_then_free():
    vote_all(); main()
    a = ue.run_market("XAUUSD", NOW)
    assert ue.record_result(a["main_id"], "loss", NOW + 60) == "LOSS"
    d = ue._load()
    assert "cooldown" in ue.in_cooldown(d, "XAUUSD", NOW + 120)
    assert ue.in_cooldown(d, "XAUUSD", NOW + 60 + 3600) == ""


def test_cooldown_after_invalidation():
    vote_all(); main()
    ue.run_market("XAUUSD", NOW)
    ue.check_active("XAUUSD", {"close": 1000.0}, NOW + 60)
    assert ue.in_cooldown(ue._load(), "XAUUSD", NOW + 90)


def test_one_scoring_function_matches_the_directive_compute():
    ev = ss.build_evaluation(MAIN, {"pulse": PULSE}, True)
    a = ss.calculate_trade_score(ev, "directive")
    b = ss.compute(MAIN, {"pulse": PULSE}, NOW, True)
    assert a["score"] == b["score"] == 100


def test_design_scheme_leaves_out_unknown_and_penalises_missing():
    ev = ss.build_evaluation(dict(MAIN, trends={"h4": "up", "h1": "down", "m15": "up"}), {}, True)
    r = ss.calculate_trade_score(ev, "design")
    assert r["computed"] and r["score"] < 100 and "fib" not in r["parts"]      # no fib data: left out, not zero
    assert ss.calculate_trade_score(None)["computed"] is False


def test_ifvg_fib_is_flexible_and_smc_prime_stays_strict():
    from test_fib_gate import bars
    up = bars(True)
    pd = sel.st.premium_discount(up, 3)
    rng = pd["high"] - pd["low"]
    e = pd["high"] - 0.4 * rng                                          # 40% retracement
    zone = (e - 0.5, e + 0.5)
    assert sel.evaluate_fibonacci("IFVG", up, "buy", e, zone=zone)[0] is True          # flexible band 30-90%
    assert sel.evaluate_fibonacci("SMC_PRIME", up, "buy", e)[0] is False                # strict golden zone 50-79%
    assert sel.evaluate_fibonacci("IFVG", up, "buy", pd["high"] - 0.95 * rng, zone=(pd["low"], pd["high"]))[0] is False


def test_ifvg_entry_outside_its_gap_fails():
    ok, text = sel.evaluate_fibonacci("IFVG", [], "buy", 100.0, zone=(101.0, 102.0))
    assert ok is False and "outside the inverted gap" in text


def test_ifvg_without_zone_or_leg_is_unknown_not_failure():
    assert sel.evaluate_fibonacci("IFVG", [], "buy", 100.0)[0] is None
    assert sel.evaluate_fibonacci("IFVG", [], "buy", 100.0, zone=(99.0, 101.0))[0] is None


def test_us100_and_nas100_are_one_market():
    """The main chain recorded NAS100 while the modules voted as US100, so the two never met and the index could never be confirmed."""
    import unified_engine as ue2
    from test_unified_engine import vote_all, main
    d = ue2._load()
    d["votes"]["US100"] = {"smc": {"side": "buy", "ts": NOW, "h1": "up"}}
    ue2._save(d)
    d = ue2._load()
    assert "US100" not in d["votes"] and "smc" in d["votes"]["NAS100"]
    assert ue2._canon("USTEC") == ue2._canon("NDX") == ue2._canon("US100") == "NAS100"


def test_board_lists_the_index_once():
    txt = ue.board(NOW)
    assert txt.count("NAS100 (US100):") == 1 and "\nUS100:" not in txt


def test_correlation_knows_nas100_is_us100():
    import correlation_engine as ce
    assert ce.block_reason("US30", "buy", [("NAS100", "buy")]).startswith("correlated with an active US100")


def test_module_vote_as_us100_meets_main_chain_as_nas100():
    from test_unified_engine import SETUP
    ev = {"name": "SMC Prime", "event": "SIGNAL", "direction": "long", "entry": 100.0, "sl": 99.0, "tp1": 101.0, "tp2": 102.0, "rr": 2.0,
          "bar_time": NOW - 900 * 2, "zone": None}
    ue.on_event("US100", ev, "up", NOW)
    assert "smc" in ue._load()["votes"]["NAS100"]
    assert ue.decide("US100", NOW)["modules"]["smc"].startswith("BUY") or ue.decide("NAS100", NOW)["modules"]["smc"].startswith("BUY")
    assert ue.decide("US100", NOW)["market"] == ue.decide("NAS100", NOW)["market"] == "NAS100"


def test_setup_alert_is_sent_once_and_is_not_an_entry(monkeypatch):
    monkeypatch.setenv("SCALPER_ROLE", "required")                       # these assertions are about the old module-weighted arithmetic; the context role has test_scalper_context.py
    from test_unified_engine import PULSE, ev
    vote_all(); main()
    ue.on_event("XAUUSD", ev(PULSE, "short"), "up", NOW - 30)                         # conflicting activity: 70/100
    a = ue.run_market("XAUUSD", NOW)
    assert a and a["kind"] == "SETUP" and "NOT an entry" in a["text"] and "Do not place any order" in a["text"]
    assert ue.run_market("XAUUSD", NOW + 60) is None                   # once per main signal
    assert lc.state(ue._load()["life"], a["id"]) == "SETUP"


def test_setup_is_not_sent_on_a_stale_feed(monkeypatch):
    vote_all(); main()
    monkeypatch.setattr(ue, "WEIGHTS", {"smc": 35, "scalper": 35, "pulse": 15})
    monkeypatch.setenv("UNIFIED_MIN", "95")
    assert ue.run_market("XAUUSD", NOW, fresh=False) is None


def test_module_alert_is_analysis_not_an_entry_instruction():
    import session_alerts as sa
    ev = {"name": "SMC Prime", "event": "SIGNAL", "symbol": "XAUUSD", "direction": "long", "reason": "r", "entry": 2000.0, "sl": 1990.0,
          "tp1": 2010.0, "tp2": 2020.0, "rr": 1.0}
    txt = sa.render(ev)
    assert "not a pending order and not an entry instruction" in txt and "Reference level: 2000.00" in txt
    assert "- Entry:" not in txt and "Trade plan" not in txt
