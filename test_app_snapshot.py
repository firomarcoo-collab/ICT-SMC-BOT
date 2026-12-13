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
