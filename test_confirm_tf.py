"""Final confirmation timeframe: M5 everywhere, M15 for BTCUSD and GBPJPY, shown on the alert and the card; M1 never a condition."""
import pytest

import opportunities as op
import selective as sl
import unified_engine as ue
from test_unified_engine import NOW, SETUP, vote_all, main


def _setup(**kw):
    return dict(SETUP, **kw)


def test_record_main_waits_for_the_real_confirmation_candle(monkeypatch):
    t0 = NOW - 330                                    # an M5 candle that opened 330 s ago closed 30 s ago
    s = _setup(bar_time=t0, confirm_tf="M5", confirm_bar_time=t0)
    assert ue.record_main("XAUUSD", s, {}, NOW, "id1") is True                     # before: bar_time + 900 s made this wait ~10 more minutes
    s15 = _setup(bar_time=NOW - 330, confirm_tf="M15", confirm_bar_time=NOW - 330)  # an M15 candle that opened 330 s ago is still open
    assert ue.record_main("BTCUSD", s15, {}, NOW, "id2") is False
    s15 = _setup(bar_time=NOW - 330, confirm_tf="M15", confirm_bar_time=NOW - 930)  # opened 930 s ago: closed 30 s ago
    assert ue.record_main("BTCUSD", s15, {}, NOW, "id3") is True


def test_old_records_without_the_new_fields_keep_the_old_rule():
    assert ue.confirm_close_ts({"bar_time": NOW - 1000}) == NOW - 100
    assert ue.confirm_close_ts({"bar_time": NOW - 1000, "confirm_tf": "M5", "confirm_bar_time": NOW - 1000}) == NOW - 700


def test_alert_and_active_record_show_the_confirmation_tf(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "snap.json"))
    vote_all(h1="up")
    main(setup=_setup(trends={"h4": "up", "h1": "up", "m15": "up", "fib_leg": "up"}, confirm_tf="M5", confirm_bar_time=NOW - 400), at=NOW - 60)
    a = ue.run_market("XAUUSD", NOW)
    assert a and "Confirmation TF: M5" in a["text"]
    assert ue._load()["active"][a["id"]]["confirm_tf"] == "M5"


def test_confirmed_row_keeps_the_tf(monkeypatch, tmp_path):
    import json
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "snap.json"))
    op.confirm("BTCUSD", "buy", "u1", 44000.0, 43500.0, [45000.0], 43500.0, "up", 1_800_000_000, 2, "B", 80.0, False, "M15")
    assert json.load(open(tmp_path / "snap.json"))["opps_rows"][0]["confirm_tf"] == "M15"


def test_m1_is_observation_only(monkeypatch):
    import test_selective as t
    cfg = sl.make_config("scalp", ready_score=0, require_fib=False)
    assert cfg.m1_confirm is True
    monkeypatch.setenv("M1_CONFIRM_BLOCK", "1")
    monkeypatch.setattr(sl, "m1_m3_agree", lambda m1, side: (False, "M1 against"))
    blocked = sl.evaluate("XAUUSD", t.scenario(), t.NOW, cfg, spread=.2)
    assert any("M1 against" in r for r in blocked["reasons"])                     # the old gate, only when asked for
    monkeypatch.delenv("M1_CONFIRM_BLOCK")
    free = sl.evaluate("XAUUSD", t.scenario(), t.NOW, cfg, spread=.2)
    assert not any("M1 against" in r for r in free["reasons"])
    assert sl.confirm_tf_for("XAUUSD", cfg) == "m5"                               # and M1 is never a confirmation timeframe
