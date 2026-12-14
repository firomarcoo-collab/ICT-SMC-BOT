from datetime import datetime, timezone

import ladder_tracker as lt


def c(t, lo, hi):
    return {"time": datetime.fromtimestamp(t, timezone.utc), "open": lo, "high": hi, "low": lo, "close": hi}


def buy():
    return {"market": "XAUUSD", "side": "buy", "entry": 100.0, "sl": 90.0, "ts": 1000, "ladder": [120.0, 135.0, 150.0]}


def sell():
    return {"market": "XAUUSD", "side": "sell", "entry": 100.0, "sl": 110.0, "ts": 1000, "ladder": [80.0, 65.0, 50.0]}


def test_full_ladder_buy_one_step_per_candle_and_realized_r():
    a = buy()
    ev = lt.follow(a, [c(1000, 99, 119), c(1300, 99, 121), c(1600, 101, 136), c(1900, 101, 151)], 2000)
    assert ev == ["TP1", "TP2", "TP3"] and a["lt"]["state"] == "CLOSED_WIN" and abs(a["lt"]["r"] - 3.05) < 1e-9


def test_same_candle_touching_stop_and_target_counts_the_stop_first():
    a = buy()
    assert lt.follow(a, [c(1000, 89, 125)], 2000) == ["SL"] and a["lt"]["state"] == "CLOSED_SL" and a["lt"]["r"] == -1.0


def test_back_to_entry_after_tp1_is_plus_one_r_and_after_tp2_plus_2_05():
    a = buy()
    assert lt.follow(a, [c(1000, 99, 121), c(1300, 99.5, 110)], 2000) == ["TP1", "BE"] and abs(a["lt"]["r"] - 1.0) < 1e-9
    b = buy()
    assert lt.follow(b, [c(1000, 99, 121), c(1300, 101, 136), c(1600, 99.9, 110)], 2000) == ["TP1", "TP2", "BE"] and abs(b["lt"]["r"] - 2.05) < 1e-9


def test_sell_mirrors_and_candles_before_the_signal_or_already_seen_are_ignored():
    a = sell()
    assert lt.follow(a, [c(700, 70, 112), c(1000, 79, 101)], 2000) == ["TP1"]          # the 700 candle opened before the signal: ignored
    assert lt.follow(a, [c(1000, 79, 101)], 2000) == []                                 # nothing is processed twice
    assert a["lt"]["state"] == "TP1_HIT"


def test_no_move_while_price_stays_between_stop_and_tp1_and_expiry_and_missing_ladder():
    a = buy()
    assert lt.follow(a, [c(1000, 95, 110), c(1300, 96, 112)], 2000) == [] and a["lt"]["state"] == "OPEN"
    assert lt.follow(buy(), [c(1000, 89, 99)], 1000 + lt.EXPIRE_SEC + 1) == []
    nol = buy()
    nol.pop("ladder")
    assert lt.follow(nol, [c(1000, 89, 99)], 2000) == []


def test_messages_and_run_updates_state_once(tmp_path, monkeypatch):
    import unified_engine as ue
    monkeypatch.setenv("UNIFIED_FILE", str(tmp_path / "u.json"))
    d = ue._load()
    d["active"]["a"] = buy()
    ue._save(d)
    r = [c(1900, 100, 100)] + [c(1300, 99, 121), c(1000, 99.5, 110)]                    # newest first; index 0 is the forming candle
    notes = lt.run("XAUUSD", r, 2000)
    assert len(notes) == 1 and notes[0].startswith("🎯 TP1 HIT (1:2)") and "move the stop to the entry 100.00" in notes[0]
    assert lt.run("XAUUSD", r, 2000) == []                                              # once
    d = ue._load()
    assert d["stats"]["ladder_tp1"] == 1 and d["active"]["a"]["lt"]["state"] == "TP1_HIT"
    assert lt.run("EURUSD", r, 2000) == []                                              # other market untouched
