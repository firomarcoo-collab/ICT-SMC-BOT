"""XAUUSD trial journal, persistence after a restart, the daily report, and the isolation of pytest from the real runtime files. Alerts only."""
import json
import os
import time

import pytest

import ict_alerts
import opportunities as op
import trial_journal as tj
import trial_report as tr
import unified_engine as ue
from test_unified_engine import NOW, vote_all, main

M = "XAUUSD"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    monkeypatch.setenv("SCORE_MODEL", "legacy")
    tj._CACHE.clear(); tj._SOURCE.clear()
    ue.FEED_BAD.clear(); ue.NEWS_NOW.clear()
    tj.set_source(M, "XAUUSD=X", 0.0, NOW)


def events():
    return tj.load_events()


def drive(now=NOW):
    """WATCH -> ARMED -> unified CONFIRMED, the way the bot does it. Returns the unified alert."""
    op.observe(M, "buy", "STATE_FLIP", 1990.0, None, now - 1800, "up")
    tj.sync(M, now - 1800)
    op.observe(M, "buy", "RETEST", 1993.0, None, now - 600, "up")
    tj.sync(M, now - 600)
    vote_all(); main()
    uni = ue.run_market(M, now)
    assert uni
    ict_alerts._opportunity_confirmed(M, uni, 2, now)
    tj.sync(M, now)
    return uni


def candles(rows, t0):
    return [{"time": t0 + 300 * i, "open": o, "high": h, "low": l, "close": c} for i, (o, h, l, c) in enumerate(rows)]


# ---- isolation of pytest -----------------------------------------------------------------------------------------------------------
def test_pytest_uses_temporary_runtime_files(tmp_path):
    for name in ("OPP_AUDIT_FILE", "XAUUSD_TRIAL_FILE", "APP_SNAPSHOT_FILE", "STATE_FILE", "RESULTS_FILE", "UNIFIED_FILE", "UNIFIED_LOG_FILE", "ADAPTIVE_SIGNALS_FILE"):
        assert os.environ[name].startswith(str(tmp_path)), name
    assert tj.path().startswith(str(tmp_path))


# ---- the lifecycle -----------------------------------------------------------------------------------------------------------------
def test_one_opportunity_id_from_watch_to_confirmed():
    drive()
    ev = events()
    oids = {e["oid"] for e in ev}
    assert len(oids) == 1                                                # one id for the whole life, however many updates
    assert [(e["ev"], e["stage"]) for e in ev if e["ev"] in ("OPEN", "STAGE", "CONFIRMED")] == [
        ("OPEN", "WATCH"), ("STAGE", "AWAITING_CONFIRMATION"), ("STAGE", "CONFIRMED_ENTRY"), ("CONFIRMED", "CONFIRMED_ENTRY")]
    o = ev[0]
    assert o["stage"] == "WATCH" and o["direction"] == "buy" and o["symbol"] == M and o["h1"] == "up" and o["mt5_price"] is False
    assert o["price_basis"] == "YAHOO_SPOT" and o["source"] == "XAUUSD=X"
    c = [e for e in ev if e["ev"] == "CONFIRMED"][0]
    assert c["entry"] and c["sl"] and c["tp"] and c["stage"] == "CONFIRMED_ENTRY" and c["uid"].startswith("XAUUSD-UNI-buy")
    assert c["threshold"] == 75.0 and c["score"] and c["scalper"]["state"] == "SUPPORT" and c["smc_prime"]["state"] == "CONFIRMED" and c["pulse"]["state"] == "SUPPORTIVE"
    assert set(("data", "news", "spread", "session", "h4", "h1", "price", "confirm_tf")) <= set(c) and c["h1"] == "up" and c["news"] is None and c["session"]


def test_sync_is_idempotent_and_does_not_create_new_ids_on_updates():
    drive()
    n = len(events())
    for _ in range(5):
        tj.sync(M, NOW + 10)
        op.observe(M, "buy", "RETEST", 1993.0, None, NOW + 5, "up")      # the same idea seen again: a notification, not a new opportunity
        tj.sync(M, NOW + 10)
    assert len(events()) == n and len({e["oid"] for e in events()}) == 1


def test_rejection_reason_is_written_when_it_changes():
    op.observe(M, "buy", "RETEST", 1993.0, None, NOW - 600, "up")
    ue.on_event(M, {"name": "SMC Prime", "direction": "long", "event": "SIGNAL", "entry": 2001.0, "sl": 1990.0, "tp1": 2010.0, "tp2": 2020.0, "rr": 2.0,
                    "zone": (1999.0, 2002.0), "proxy": False, "reason": "x", "bar_time": str(NOW - 1500)}, "up", NOW - 120)
    ue.run_market(M, NOW)
    op.note_decision(M, NOW)
    tj.sync(M, NOW)
    tj.sync(M, NOW + 1)
    notes = [e for e in events() if e["ev"] == "NOTE"]
    assert len(notes) <= 1 and all(e["reason_kind"] and e["reason"] for e in notes)


def test_invalidated_idea_is_closed_once_with_its_reason():
    op.observe(M, "sell", "STATE_FLIP", 2050.0, None, NOW - 900, "down")
    tj.sync(M, NOW - 900)
    op.observe(M, "sell", "SETUP_INVALIDATED", 2050.0, None, NOW - 300, "down")
    tj.sync(M, NOW - 300); tj.sync(M, NOW)
    close = [e for e in events() if e["ev"] == "CLOSE"]
    assert len(close) == 1 and close[0]["stage"] == "INVALIDATED" and close[0]["close_reason"] and close[0]["had_trade"] is False
    assert not [e for e in events() if e["ev"] == "RESULT"]


def test_expired_idea_closes_without_a_result():
    op.observe(M, "buy", "STATE_FLIP", 1990.0, None, NOW - 900, "up")
    tj.sync(M, NOW - 900)
    mod, d = op._snap()
    for it in op._items(d).values():
        it.update(status="EXPIRED", why="ttl")
    op._store(mod, d)
    tj.sync(M, NOW)
    assert [e["stage"] for e in events() if e["ev"] == "CLOSE"] == ["EXPIRED"]


def test_other_markets_are_not_journaled():
    op.observe("BTCUSD", "buy", "STATE_FLIP", 90000.0, None, NOW - 900, "up")
    assert tj.sync("BTCUSD", NOW) == 0 and events() == []


# ---- the virtual trade and R ----------------------------------------------------------------------------------------------------------
PLAN = {"direction": "buy", "entry": 2000.0, "sl": 1990.0, "tp": 2020.0, "ts": 1000}


def test_r_is_computed_stop_first_for_buy_and_sell():
    t0 = 1000
    assert tj.resolve(PLAN, candles([(2000, 2021, 1999, 2019)], t0))[:2] == ("win", 2.0)
    assert tj.resolve(PLAN, candles([(2000, 2005, 1989, 1991)], t0))[:2] == ("loss", -1.0)
    assert tj.resolve(PLAN, candles([(2000, 2025, 1985, 2000)], t0))[:2] == ("loss", -1.0)       # both touched in one candle: the stop counts
    assert tj.resolve(PLAN, candles([(2000, 2008, 1995, 2005)], t0)) is None                      # still open
    sell = dict(PLAN, direction="sell", sl=2010.0, tp=1980.0)
    assert tj.resolve(sell, candles([(2000, 2003, 1979, 1981)], t0))[:2] == ("win", 2.0)
    assert tj.resolve(sell, candles([(2000, 2011, 1995, 2005)], t0))[:2] == ("loss", -1.0)
    assert tj.planned_r("buy", 2000, 1990, 2015) == 1.5


def test_candles_from_before_the_confirmation_are_ignored():
    old = candles([(2000, 2030, 1980, 2000)], 400)                       # opened before the confirmation (ts 1000): never part of the trade
    assert tj.resolve(PLAN, old) is None


def test_result_is_written_once_and_open_trades_wait():
    drive()
    c = [e for e in events() if e["ev"] == "CONFIRMED"][0]
    t0 = int(c["ts"])
    assert tj.follow(M, candles([(c["entry"], c["entry"] + 1, c["entry"] - 1, c["entry"])], t0), NOW + 300) == 0          # nothing hit: open, not a loss
    assert not [e for e in events() if e["ev"] == "RESULT"]
    win = candles([(c["entry"], c["tp"] + 1, c["entry"] - 0.5, c["tp"])], t0 + 300)
    assert tj.follow(M, win, NOW + 600) == 1
    assert tj.follow(M, win, NOW + 900) == 0 and tj.follow(M, win, NOW + 901) == 0                                         # never a second result
    r = [e for e in events() if e["ev"] == "RESULT"]
    assert len(r) == 1 and r[0]["outcome"] == "win" and r[0]["R"] > 0 and r[0]["price_basis"] == "YAHOO_SPOT" and r[0]["close_reason"] == "target hit"


def test_timeout_is_not_a_loss():
    drive()
    c = [e for e in events() if e["ev"] == "CONFIRMED"][0]
    assert tj.follow(M, [], int(c["ts"]) + 73 * 3600) == 1
    r = [e for e in events() if e["ev"] == "RESULT"][0]
    assert r["outcome"] == "timeout" and r["R"] is None


def test_incomplete_confirmation_is_unresolved_not_a_loss():
    tj._append({"v": 1, "ev": "OPEN", "oid": "x", "ts": 1, "symbol": M, "direction": "buy", "stage": "WATCH"})
    tj._append({"v": 1, "ev": "CONFIRMED", "oid": "x", "ts": 2, "symbol": M, "direction": "buy", "stage": "CONFIRMED_ENTRY", "entry": 2000.0, "sl": None, "tp": None})
    assert tj.follow(M, [], 3) == 1
    r = [e for e in events() if e["ev"] == "RESULT"][0]
    assert r["outcome"] == "unresolved" and r["R"] is None
    assert tr.build(None)["finished"] == 0


# ---- restart ---------------------------------------------------------------------------------------------------------------------------------
def test_open_opportunities_and_trades_survive_a_restart():
    drive()
    c = [e for e in events() if e["ev"] == "CONFIRMED"][0]
    # "the phone rebooted": every in-memory object is gone, only the files remain
    tj._CACHE.clear(); tj._SOURCE.clear()
    idx = tj.index()
    rec = idx[c["oid"]]
    assert rec["stage"] == "CONFIRMED_ENTRY" and rec["confirmed"] and not rec["result"] and not rec["closed"]
    before = len(events())
    tj.sync(M, NOW + 60)                                                 # the restarted bot syncs again: nothing is duplicated
    assert len(events()) == before
    win = candles([(c["entry"], c["tp"] + 1, c["entry"], c["tp"])], int(c["ts"]) + 300)
    assert tj.follow(M, win, NOW + 400) == 1                             # the trade is still followed and resolves
    tj._CACHE.clear()
    assert tj.follow(M, win, NOW + 500) == 0 and tj.index()[c["oid"]]["result"]["outcome"] == "win"     # and a second restart does not repeat it


def test_a_half_written_last_line_does_not_break_the_replay():
    drive()
    with open(tj.path(), "a") as f:
        f.write('{"v": 1, "ev": "STAGE", "oid": "broken')                 # power cut in the middle of a line
    tj._CACHE.clear()
    assert len(tj.index()) == 1 and tj.follow(M, [], NOW) == 0


def test_missing_file_and_missing_state_are_handled():
    assert tj.load_events() == [] and tj.index() == {} and tj.follow(M, None, NOW) == 0
    tr.build(None)                                                       # an empty journal gives an empty report, not an error
    assert tj.sync(M, NOW) == 0                                          # no cards at all


# ---- price basis ---------------------------------------------------------------------------------------------------------------------------
def test_price_basis_labels_and_the_stand_in_warning():
    assert tj.basis_of("XAUUSD=X")[0] == "YAHOO_SPOT" and tj.basis_of("binance:PAXGUSDT")[0] == "PAXG_STANDIN" and tj.basis_of("PAXGUSDT")[0] == "PAXG_STANDIN"
    assert tj.basis_of("GC=F")[0] == "FUTURES_GC" and "MT5" in tj.basis_of("GC=F")[1] and tj.basis_of(None)[0] == "UNKNOWN"
    tj.set_source(M, "binance:PAXGUSDT", -12.2, NOW)
    s = tj.source(M)
    assert s["stand_in"] and s["offset"] == -12.2 and "STAND-IN" in s["warning"]
    drive()
    assert [e for e in events() if e["ev"] == "OPEN"][0]["price_basis"] == "PAXG_STANDIN"


# ---- the report ----------------------------------------------------------------------------------------------------------------------------
def _ev(oid, ts, ev, **kw):
    return dict({"v": 1, "ev": ev, "oid": oid, "ts": ts, "symbol": M, "direction": "buy", "stage": kw.pop("stage", None)}, **kw)


def _trade(i, r, basis="YAHOO_SPOT", session="London", scalper="SUPPORT", t=1_800_000_000):
    oid = f"o{i}"
    ts = t + i * 3600
    out = [_ev(oid, ts, "OPEN", stage="WATCH", session=session), _ev(oid, ts + 10, "STAGE", stage="AWAITING_CONFIRMATION"),
           _ev(oid, ts + 20, "CONFIRMED", stage="CONFIRMED_ENTRY", entry=2000.0, sl=1990.0, tp=2020.0, price_basis=basis, scalper={"state": scalper},
               pulse={"state": "SUPPORTIVE"}, smc_prime={"state": "CONFIRMED"})]
    if r is not None:
        out.append(_ev(oid, ts + 600, "RESULT", outcome="win" if r > 0 else "loss", R=r, price_basis=basis, session=session, scalper={"state": scalper},
                       pulse={"state": "SUPPORTIVE"}, smc_prime={"state": "CONFIRMED"}))
    return out


def test_statistics_need_a_sufficient_sample():
    s = tr.stats([2.0, -1.0, 2.0], 30)
    assert s["n"] == 3 and s["sum_r"] == 3.0 and not s["enough"] and s["win_rate"] is None and s["profit_factor"] is None and s["max_drawdown_r"] is None
    full = tr.stats([2.0, -1.0, -1.0, 2.0] * 8, 30)
    assert full["enough"] and full["avg_r"] == 0.5 and full["win_rate"] == 50.0 and full["profit_factor"] == 2.0 and full["max_drawdown_r"] == 2.0


def test_report_counts_open_trades_and_never_calls_them_losses():
    evs = []
    for i, r in enumerate([2.0, -1.0, 2.0]):
        evs += _trade(i, r)
    evs += _trade(10, None)                                              # confirmed, no result yet
    evs += [_ev("w1", 1_800_000_000, "OPEN", stage="WATCH", session="Asia")]                          # still being watched
    evs += [_ev("r1", 1_800_000_100, "OPEN", stage="WATCH", session="Asia"), _ev("r1", 1_800_000_200, "NOTE", reason_kind="LOW_SCORE", reason="score 60"),
            _ev("r1", 1_800_000_300, "CLOSE", stage="INVALIDATED", close_reason="invalidated", had_trade=False)]
    rep = tr.build(None, evs, 1_800_100_000)
    assert rep["observed"] == 6 and rep["confirmed"] == 4 and rep["finished"] == 3 and len(rep["open_trades"]) == 1
    assert rep["rejected"] == 1 and rep["reject_reasons"] == {"LOW_SCORE": 1} and rep["in_progress"] == 1
    assert rep["stages_reached"]["CONFIRMED"] == 4 and rep["stages_reached"]["INVALIDATED"] == 1 and rep["stages_reached"]["ARMED"] == 4
    s = rep["by_basis"]["YAHOO_SPOT"]
    assert s["n"] == 3 and s["losses"] == 1 and not s["enough"]            # the open trade is not a loss
    text = tr.render(rep)
    assert "عينة غير كافية (3/30)" in text and "مفتوحة بلا نتيجة: 1" in text and "لا تُحسب ربحاً ولا خسارة" in text


def test_report_never_mixes_price_bases():
    evs = []
    for i in range(3):
        evs += _trade(i, 2.0, "YAHOO_SPOT")
    for i in range(3, 5):
        evs += _trade(i, -1.0, "PAXG_STANDIN")
    rep = tr.build(None, evs, 1_800_100_000)
    assert set(rep["by_basis"]) == {"YAHOO_SPOT", "PAXG_STANDIN"} and rep["by_basis"]["YAHOO_SPOT"]["sum_r"] == 6.0 and rep["by_basis"]["PAXG_STANDIN"]["sum_r"] == -2.0
    assert rep["stand_in_used"] == ["PAXG_STANDIN"]
    assert "تنبيه المصدر" in tr.render(rep) and "PAXG_STANDIN" in tr.render(rep)


def test_report_by_session_strategy_and_day():
    evs = _trade(0, 2.0, session="London", scalper="SUPPORT") + _trade(1, -1.0, session="New York", scalper="CONTRARY") + _trade(2, 2.0, session="London", scalper="ABSENT")
    rep = tr.build(None, evs, 1_800_100_000)
    ses = rep["by_session"]["YAHOO_SPOT"]
    assert ses["London"]["n"] == 2 and ses["New York"]["n"] == 1
    assert rep["modules"]["scalper"]["confirmed"] == {"ABSENT": 1, "CONTRARY": 1, "SUPPORT": 1}
    assert rep["modules"]["scalper"]["results"]["CONTRARY"]["sum_r"] == -1.0 and rep["modules"]["pulse"]["confirmed"] == {"SUPPORTIVE": 3}
    day = tr._day(1_800_000_000)
    assert tr.build(day, evs, 1_800_100_000)["observed"] >= 1 and tr.build("2001-01-01", evs, 1_800_100_000)["observed"] == 0


def test_report_counts_blocked_duplicates_from_the_audit(tmp_path, monkeypatch):
    p = tmp_path / "a.jsonl"
    monkeypatch.setenv("OPP_AUDIT_FILE", str(p))
    now = time.time()
    p.write_text("\n".join(json.dumps({"ts": now, "market": m, "code": c}) for m, c in (("XAUUSD", "DUPLICATE_SUPPRESSED"), ("XAUUSD", "DUPLICATE_SUPPRESSED"),
                                                                                       ("XAUUSD", "LOW_SCORE"), ("BTCUSD", "DUPLICATE_SUPPRESSED"))) + "\n")
    assert tr.build(None, [], now)["duplicates_blocked"] == 2
    assert "تنبيهات مكررة تم منعها: 2" in tr.render(tr.build(None, [], now))
    monkeypatch.setenv("OPP_AUDIT_FILE", str(tmp_path / "missing.jsonl"))
    assert tr.build(None, [], now)["duplicates_blocked"] is None


def test_report_cli_runs_on_the_saved_file(tmp_path, capsys):
    drive()
    assert tr.main(["--all"]) == 0
    out = capsys.readouterr().out
    assert "تقرير تجربة XAUUSD" in out and "الفرص المرصودة: 1" in out
    assert tr.main(["--all", "--json"]) == 0 and json.loads(capsys.readouterr().out)["confirmed"] == 1
    assert tr.main(["--bogus"]) == 2


def test_votes_of_the_other_direction_are_not_attributed_to_an_idea():
    drive()                                                              # the saved decision is a BUY
    op.observe(M, "sell", "STATE_FLIP", 2050.0, None, NOW + 100, "down")
    tj.sync(M, NOW + 100)
    o = [e for e in events() if e["ev"] == "OPEN" and e["direction"] == "sell"][0]
    assert o["score"] is None and o["smc_prime"]["state"] == "ABSENT" and o["pulse"]["state"] == "ABSENT" and o["h4"] is None
