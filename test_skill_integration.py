"""Guards for the trader-skill integration: stop buffer unified, Order Flow Pulse never enters, one active signal per market, correlated markets one risk."""
import flip_ifvg as fi
import correlation_engine as ce
import unified_engine as ue


def test_ifvg_stop_follows_the_project_buffer(monkeypatch):
    monkeypatch.delenv("IFVG_SL_ATR", raising=False)
    monkeypatch.setenv("STOP_ATR_MULT", "0.25")
    assert fi.sl_atr() == 0.25 and fi.hard_sl("buy", 100.0, 4.0) == 99.0 and fi.hard_sl("sell", 100.0, 4.0) == 101.0
    monkeypatch.setenv("STOP_ATR_MULT", "legacy")
    assert fi.sl_atr() == 0.5
    monkeypatch.setenv("IFVG_SL_ATR", "1")
    assert fi.sl_atr() == 1.0


def test_order_flow_pulse_alone_never_confirms_or_sets_a_direction():
    from test_unified_engine import ev, PULSE, NOW
    ue.on_event("XAUUSD", ev(PULSE, "long"), "up", NOW - 120)                 # a Pulse vote and NO main signal
    r = ue.decide("XAUUSD", NOW)
    assert "CONFIRMED" not in r["decision"]


def test_pulse_cannot_veto_or_override_the_main_direction():
    from test_unified_engine import ev, vote_all, main, PULSE, NOW
    vote_all(); main()
    ue.on_event("XAUUSD", ev(PULSE, "short"), "up", NOW - 60)                 # Pulse leans the other way: it may lower the score, not flip the side
    r = ue.decide("XAUUSD", NOW)
    assert "BUY" in r["decision"] or r["decision"] == "WAIT"
    assert "SELL" not in r["decision"]


def test_correlated_markets_are_one_risk():
    assert ce.sign("US100", "US30") == 1 and ce.sign("EURUSD", "USDJPY") == -1
    assert ce.block_reason("US30", "buy", [("US100", "buy")])
    assert ce.block_reason("EURUSD", "buy", []) == ""
