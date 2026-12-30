"""vwap_anchor_compare: a pure measurement. Tests use INVENTED candles (plumbing only, not market evidence)."""
import csv
import os

import vwap_anchor_compare as vac
from test_indicator_consistency import make_bars


def test_btc_anchors_are_identical_so_nothing_disagrees():
    r = vac.compare(make_bars(n=400), "BTCUSD")
    assert r["both"] > 0 and r["side_diff"] == 0 and r["veto_buy_diff"] == 0 and r["veto_sell_diff"] == 0 and r["abs_dz_max"] < 1e-9
    assert r["start_same"] == r["bars"]


def test_forex_anchors_can_disagree_and_counters_are_consistent():
    r = vac.compare(make_bars(n=600, t0=1_800_000_000), "EURUSD")
    assert r["both"] > 0 and r["start_same"] < r["bars"]
    assert 0 <= r["side_diff"] <= r["both"] and r["abs_dz_max"] >= 0
    text = vac.render(r)
    assert "Measurement only" in text and "EURUSD" in text and "equal weights" not in text      # invented bars carry volume


def test_no_look_ahead_changing_future_candles_never_changes_an_earlier_z():
    b = make_bars(n=500)
    future = [dict(x, close=x["close"] + 50, high=x["high"] + 60) for x in b[300:]]
    t1, t2 = [], []
    vac.compare(b, "XAUUSD", trace=t1)
    vac.compare(b[:300] + future, "XAUUSD", trace=t2)
    early1 = [x for x in t1 if x[0] < 300]
    early2 = [x for x in t2 if x[0] < 300]
    assert early1 and early1 == early2


def test_the_tool_never_writes_a_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    b = make_bars(n=120)
    p = tmp_path / "c.csv"
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "open", "high", "low", "close", "volume"])
        for x in b:
            w.writerow([int(x["time"].timestamp()), x["open"], x["high"], x["low"], x["close"], x["volume"]])
    before = set(os.listdir(tmp_path))
    assert vac.main(["XAUUSD", str(p)]) == 0
    assert set(os.listdir(tmp_path)) == before


def test_too_few_candles_is_reported_not_crashed(tmp_path, capsys):
    p = tmp_path / "c.csv"
    p.write_text("time,open,high,low,close\n1800000000,1,2,0.5,1.5\n")
    assert vac.main(["XAUUSD", str(p)]) == 1 and "not enough" in capsys.readouterr().out
