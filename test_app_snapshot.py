import datetime as dt
import json

import app_snapshot as snap

T0 = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)


def bars(n, start=100.0, step=0.1):
    return [{"time": T0 + dt.timedelta(minutes=15 * i), "open": start + step * i, "high": start + step * i + 1, "low": start + step * i - 1,
             "close": start + step * i} for i in range(n)]


def test_price_and_24h_change_from_closed_candles(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "s.json"))
    snap.record_price("XAUUSD", bars(100), 1000)
    d = json.load(open(tmp_path / "s.json"))
    p = d["prices"]["XAUUSD"]
    assert p["price"] == bars(100)[-1]["close"] and p["ts"] == 1000
    assert len(p["series"]) == 96 and p["series"][-1] == round(bars(100)[-1]["close"], 6)           # the chart page draws real closes only
    assert p["change_pct"] == round(100 * (bars(100)[-1]["close"] - bars(100)[-97]["close"]) / bars(100)[-97]["close"], 2)
    snap.record_price("US30", bars(20), 1001)                                    # not enough history: no invented change
    d = json.load(open(tmp_path / "s.json"))
    assert d["prices"]["US30"]["change_pct"] is None and "XAUUSD" in d["prices"]
    snap.record_price("BTCUSD", [], 1002)                                        # nothing to record, no crash
    assert "BTCUSD" not in json.load(open(tmp_path / "s.json"))["prices"]


def test_stats_are_real_journal_numbers_and_flag_a_small_sample(tmp_path, monkeypatch):
    import journal
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "s.json"))
    res = str(tmp_path / "results.csv")
    jp = journal.path_for(res)
    snap.record_stats(res, 5000)                                                  # no journal at all
    s = json.load(open(tmp_path / "s.json"))["stats"]
    assert s["trades"] == 0 and s["enough"] is False and s["win_rate"] == 0.0
    for i, r in enumerate((2.0, -1.0, 2.0)):
        journal.append(jp, {"R": r, "symbol": "XAUUSD"})
    snap.record_stats(res, 5000 + 400)
    s = json.load(open(tmp_path / "s.json"))["stats"]
    assert s["trades"] == 3 and s["wins"] == 2 and s["losses"] == 1 and s["total_r"] == 3.0 and s["enough"] is False and s["min_sample"] == 30
    snap.record_stats(res, 5000 + 401)                                            # throttled: no rewrite inside 5 minutes
    assert json.load(open(tmp_path / "s.json"))["stats"]["ts"] == 5400


def test_a_broken_snapshot_file_never_raises(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "no_such_dir" / "s.json"))
    snap.record_price("XAUUSD", bars(10), 1)
    snap.record_stats(str(tmp_path / "results.csv"), 1)


def test_weekly_numbers_use_only_the_last_seven_days(tmp_path, monkeypatch):
    import journal
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "s.json"))
    res = str(tmp_path / "results.csv")
    jp = journal.path_for(res)
    now = int(dt.datetime(2026, 12, 13, 12, 0, tzinfo=dt.timezone.utc).timestamp())
    for when, r in (("2026-12-12 09:00", 2.0), ("2026-12-10 09:00", -1.0), ("2026-11-20 09:00", 2.0), ("not a date", 1.0)):
        journal.append(jp, {"time_utc": when, "R": r, "symbol": "XAUUSD"})
    snap.record_stats(res, now)
    w = json.load(open(tmp_path / "s.json"))["stats"]["week"]
    assert w == {"trades": 2, "wins": 1, "losses": 1, "total_r": 1.0}


def test_open_and_closed_trades_come_from_the_unified_state(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "s.json"))
    monkeypatch.setenv("UNIFIED_FILE", str(tmp_path / "u.json"))
    base = {"market": "XAUUSD", "side": "buy", "entry": 2000.0, "sl": 1990.0, "tp1": 2020.0, "tp2": 2040.0, "ts": 1000, "expires": 5000, "grade": "A+", "agree": "5/9"}
    state = {"active": {"a": dict(base, status="ACTIVE"), "b": dict(base, status="ACTIVE", ts=900), "c": dict(base, status="ACTIVE", ts=800),
                        "d": dict(base, status="EXPIRED", ts=700), "e": dict(base, status="CANCELLED", ts=600)},
             "life": {"a": {"state": "CONFIRMED", "history": []}, "b": {"state": "ACTIVE_BE", "history": []},
                      "c": {"state": "TP_HIT", "history": [["TP_HIT", 3000, ""]]}, "d": {"state": "EXPIRED", "history": [["EXPIRED", 2500, ""]]},
                      "e": {"state": "INVALIDATED", "history": [["INVALIDATED", 2400, "x"]]}}}
    op, cl = snap.trade_rows(state, 2000)
    assert [r["id"] for r in op] == ["a", "b"] and op[0]["valid"] and op[1]["state"] == "ACTIVE_BE" and op[0]["grade"] == "A+" and op[0]["agree"] == "5/9"
    assert [r["id"] for r in cl] == ["c", "d", "e"] and [r["state"] for r in cl] == ["TP_HIT", "EXPIRED", "INVALIDATED"]
    op2, _ = snap.trade_rows(state, 9000)
    assert not op2[0]["valid"]                                                   # past its validity window: shown as no longer valid for a new entry
    assert snap.trade_rows({}, 1) == ([], [])
    snap.record_trades(str(tmp_path / "results.csv"), 5000)
    d = json.load(open(tmp_path / "s.json"))
    assert d["trades"]["open"] == [] and d["trades"]["closed"] == [] and d["trades"]["results"] == [] and d["trades"]["ts"] == 5000


def test_protocol_status_for_the_home_card(tmp_path, monkeypatch):
    import protocol_grading as pg
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "s.json"))
    monkeypatch.setenv("UNIFIED_FILE", str(tmp_path / "u.json"))
    monkeypatch.setenv("JOURNAL_FILE", str(tmp_path / "j.csv"))
    monkeypatch.setattr(pg, "CTX", {"XAUUSD": {"asian": {"high": 2010.0, "low": 2000.0, "complete": True, "day": "d"},
                                                "sweeps": [{"side": "buy", "level": "Asian low", "kind": "asian"}]}})
    from test_protocol_grading import ts
    st = snap.protocol_status({"stats": {"protocol_checked": 3, "protocol_aplus": 1, "protocol_reject": 2}}, ts(11, 0))
    assert st["kill_zone"] == "London" and st["markets"]["XAUUSD"]["sweeps"] == [{"side": "buy", "level": "Asian low"}]
    assert st["counts"]["checked"] == 3 and st["counts"]["aplus"] == 1 and st["enforce"] is False and st["breaker"]["halt"] is False
    snap.record_protocol(5000)
    assert json.load(open(tmp_path / "s.json"))["protocol"]["ts"] == 5000


def test_merged_verdict_enter_wait_ignore():
    act = {"s1": {"market": "XAUUSD", "side": "buy", "entry": 2000.0, "sl": 1990.0, "tp1": 2020.0, "tp2": 2040.0, "ts": 900, "expires": 5000, "grade": "A+", "agree": "5/9"}}
    st = {"active": act, "life": {"s1": {"state": "CONFIRMED"}},
          "decision": {"XAUUSD": {"decision": "CONFIRMED BUY", "score": 85, "side": "buy", "reasons": [], "modules": {"smc": "BUY", "scalper": "BUY"}, "ts": 1000},
                       "US30": {"decision": "WAIT", "score": 60, "side": "sell", "reasons": ["no retest yet"], "modules": {"smc": "SELL", "scalper": "WAIT"}, "ts": 1000},
                       "BTCUSD": {"decision": "NO TRADE", "score": 0, "side": None, "reasons": ["SMC buys, scalper sells"], "modules": {"smc": "BUY", "scalper": "SELL"}, "ts": 1000},
                       "EURUSD": {"decision": "WAIT", "score": 0, "side": None, "reasons": [], "modules": {"smc": "WAIT"}, "ts": 1}},
          "main_status": {"US30": {"checks": {"retest": False, "htf": True, "confirm": False}}}}
    v = snap.verdicts(st, 2500, 80)
    assert v["XAUUSD"]["result"] == "ENTER" and v["XAUUSD"]["plan"]["sl"] == 1990.0 and v["XAUUSD"]["plan"]["grade"] == "A+"
    assert v["US30"]["result"] == "WAIT" and v["US30"]["missing"] == ["retest", "confirm"] and v["US30"]["reasons"] == ["no retest yet"]
    assert v["BTCUSD"]["result"] == "IGNORE" and v["EURUSD"]["result"] == "IGNORE" and v["EURUSD"]["stale"] and not v["XAUUSD"]["stale"]
    late = snap.verdicts(st, 6000, 80)
    assert late["XAUUSD"]["result"] != "ENTER"                                    # the validity window ended: never ENTER on an old signal
    assert snap.verdicts({}, 1) == {}


def test_ladder_state_moves_trades_between_open_and_closed():
    base = {"market": "XAUUSD", "side": "buy", "entry": 100.0, "sl": 90.0, "tp1": 110.0, "tp2": 120.0, "ts": 1000, "expires": 5000, "status": "ACTIVE", "ladder": [120.0, 135.0, 150.0]}
    state = {"active": {"a": dict(base, lt={"state": "TP1_HIT", "r": 1.0, "hits": {"TP1": 1500}}),
                        "b": dict(base, ts=900, lt={"state": "CLOSED_WIN", "r": 3.05, "hits": {"TP1": 1000, "TP3": 2500}}),
                        "c": dict(base, ts=800, lt={"state": "CLOSED_SL", "r": -1.0, "hits": {"SL": 1200}}),
                        "d": dict(base, ts=700)},
             "life": {k: {"state": "CONFIRMED", "history": []} for k in "abcd"}}
    op, cl = snap.trade_rows(state, 2000)
    assert [(r["id"], r["state"]) for r in op] == [("a", "TP1_HIT"), ("d", "CONFIRMED")]
    assert sorted((r["id"], r["state"], r["ladder_r"]) for r in cl) == [("b", "CLOSED_WIN", 3.05), ("c", "CLOSED_SL", -1.0)]
    assert [r["id"] for r in cl][0] == "b"                                               # newest close first


def test_price_record_keeps_the_last_60_closed_candles_for_the_chart():
    snap.record_price("XAUUSD", bars(100), 1000)
    c = snap._load()["prices"]["XAUUSD"]["candles"]
    assert len(c) == 60 and all(len(x) == 4 and x[1] >= x[2] for x in c)


def test_stats_carry_the_offline_performance_review(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "s.json"))
    snap.record_stats(str(tmp_path / "results.csv"), 5000)
    d = json.load(open(tmp_path / "s.json"))
    assert "لا توجد صفقات" in d["stats"]["review"]
