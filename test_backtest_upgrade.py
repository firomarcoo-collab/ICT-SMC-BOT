"""Backtest honesty (waiting vs rejected, weekend policy, spreads) and the longer / MT5 export. Candles are SYNTHETIC; nothing here says anything about the strategy."""
import datetime as dt
import json

import pytest

import backtest_runner as br
import export_candles as ex
import selective as sl
from test_backtest_runner import RELAXED, START, walk

SAT = dt.datetime(2024, 1, 6, 6, 0, tzinfo=dt.timezone.utc)        # a Saturday


def shifted(n, start):
    d = br.build_data([dict(b, time=start + (b["time"] - START)) for b in walk(n)])
    return d


# ---- 1: waiting for the confirmation close is not a rejection ---------------------------------------------------------------------
def test_m15_market_counts_waiting_steps_apart_from_rejections():
    r = br.replay("BTCUSD", br.build_data(walk(900)), RELAXED, spread=20.0, weekend_crypto=True)
    assert r["steps"] == r["waiting_confirmation"] + r["evaluated"] + r["market_closed"]
    assert r["waiting_confirmation"] > r["evaluated"]                                         # two of every three M5 steps sit between M15 closes
    assert not any("too old" in k for k in r["blocked"])                                      # never shows up as a refusal
    m5 = br.replay("XAUUSD", br.build_data(walk(900)), RELAXED, spread=0.3, weekend="allow")
    assert m5["waiting_confirmation"] == 0                                                   # an M5 market is on a fresh M5 close at every step


def test_confirmation_wait_uses_the_real_close_stamp():
    cfg = sl.SelectiveConfig()
    t = 1_800_000_000 - 1_800_000_000 % 900                                                   # an exact M15 boundary
    assert br.confirmation_wait("BTCUSD", cfg, t + 20)[0] == 20
    assert br.confirmation_wait("BTCUSD", cfg, t + 320)[0] == 320 and br.confirmation_wait("GBPJPY", cfg, t + 620)[0] == 620
    assert br.confirmation_wait("XAUUSD", cfg, t + 320)[0] == 20


# ---- 2: weekend policy and spreads -----------------------------------------------------------------------------------------------
def test_weekend_policy_per_market():
    sat = int(SAT.timestamp())
    assert br.step_policy("BTCUSD", sat) == "open"                                            # crypto 24/7
    assert br.step_policy("BTCUSD", sat, weekend_crypto=False) == "closed"
    assert br.step_policy("XAUUSD", sat) == "closed" and br.step_policy("XAUUSD", sat, "mark") == "marked" and br.step_policy("XAUUSD", sat, "allow") == "open"
    assert br.step_policy("EURUSD", sat - 5 * 86400) == "open"                                # a Monday


def test_replay_skips_marks_or_allows_the_weekend():
    data = shifted(700, SAT)                                                                   # starts on a Saturday: the first ~40 h are the weekend
    sk = br.replay("XAUUSD", data, RELAXED, spread=0.3, weekend="skip")
    mk_ = br.replay("XAUUSD", data, RELAXED, spread=0.3, weekend="mark")
    al = br.replay("XAUUSD", data, RELAXED, spread=0.3, weekend="allow")
    assert sk["market_closed"] > 0 and mk_["market_closed"] == 0 and al["weekend_marked"] == 0 and mk_["weekend_marked"] == sk["market_closed"]
    assert all(t["weekend"] for t in mk_["trades"] if t["time"] < int((SAT + dt.timedelta(hours=40)).timestamp()))
    assert sk["evaluated"] + sk["market_closed"] + sk["waiting_confirmation"] == sk["steps"]


def test_spreads_resolve_with_a_visible_source():
    assert br.resolve_spread("XAUUSD") == (0.26, "default assumption (xau)")
    assert br.resolve_spread("BTCUSD", spread_btc=35.0)[0] == 35.0 and "--spread-btc" in br.resolve_spread("BTCUSD", spread_btc=35.0)[1]
    assert br.resolve_spread("EURUSD", spread_fx=0.0002)[0] == 0.0002
    v, src = br.resolve_spread("GBPJPY", spread_fx=0.0002)
    assert abs(v - 0.02) < 1e-9 and "x100" in src and br.resolve_spread("USDJPY")[0] == 0.012
    assert br.resolve_spread("XAUUSD", spread=1.0, spread_xau=0.5) == (1.0, "cli --spread")   # --spread wins
    assert br.resolve_spread("US100")[0] is None and "WAIT" in br.resolve_spread("US100")[1]


def test_report_declares_engine_spread_waiting_and_shares(tmp_path, capsys):
    rows = ["time,open,high,low,close"] + [f"{b['time']:%Y-%m-%d %H:%M:%S},{b['open']},{b['high']},{b['low']},{b['close']}" for b in walk(900)]
    f = tmp_path / "m5.csv"
    f.write_text("\n".join(rows))
    out = tmp_path / "rep.json"
    br.main(["--market", "BTCUSD", "--m5", str(f), "--spread-btc", "30", "--out", str(out)])
    text = capsys.readouterr().out
    rep = json.loads(out.read_text())
    assert "Unified engine: NOT replayed" in text and "waiting for the confirmation candle to close" in text and "(cli --spread-btc)" in text
    assert rep["engine"].startswith("selective") and rep["waiting_confirmation"] > 0 and rep["data"]["spread"] == 30.0
    if rep["why_blocked_share"]:
        assert abs(sum(x[2] for x in rep["why_blocked_share"]) - 100.0) < 60 and "%" in text


# ---- 3: longer exports and MT5 files ---------------------------------------------------------------------------------------------
def kl(ts_list):
    return [[t * 1000, "10", "12", "9", "11", "1"] for t in ts_list]


def test_binance_history_pages_and_caches(tmp_path):
    now = 1_800_000_000 - 1_800_000_000 % 300
    all_ts = [now + 600 - 300 * i for i in range(0, 2503)][::-1]                                    # 2500 closed M5 candles
    calls = []
    def getj(url):
        calls.append(url)
        end = int(url.split("endTime=")[1]) // 1000
        rows = [t for t in all_ts if t <= end][-1000:]
        return kl(rows)
    inst = {"source": "binance", "id": "BTCUSDT"}
    bars, notes = ex.history(inst, "5m", 5, now, str(tmp_path), getj)                          # 5 days = 1440 candles -> 2 pages
    assert len(bars) == 1440 and len(calls) == 2 and notes == []
    assert bars[-1]["time"].timestamp() == now - 300                                            # only CLOSED candles
    n = len(calls)
    bars2, _ = ex.history(inst, "5m", 5, now + 600, str(tmp_path), getj)                       # two candles later: only the new part is requested
    assert len(calls) == n + 1 and bars2[-1]["time"].timestamp() > bars[-1]["time"].timestamp()


def test_yahoo_history_is_clamped_and_windowed(tmp_path):
    now = 1_800_000_000
    seen = []
    def getj(url):
        seen.append(url)
        p1 = int(url.split("period1=")[1].split("&")[0])
        return {"chart": {"result": [{"timestamp": [p1 + 300, p1 + 600], "indicators": {"quote": [{"open": [1, 1], "high": [2, 2], "low": [0.5, 0.5], "close": [1.5, 1.5]}]}}]}}
    inst = {"source": "yahoo", "id": "GC=F"}
    bars, notes = ex.history(inst, "5m", 90, now, str(tmp_path), getj)
    assert any("at most 60 days" in n for n in notes) and len(seen) == 2 and len(bars) >= 2   # 60 days = two 30-day windows


def test_mt5_files_are_normalized(tmp_path):
    lines = ["<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\t<TICKVOL>\t<VOL>\t<SPREAD>"]
    for i in range(6):
        lines.append(f"2026.12.14\t{10 + i // 12:02d}:{(i * 5) % 60:02d}:00\t2000.{i}\t2001.{i}\t1999.{i}\t2000.5\t10\t0\t3")
    f = tmp_path / "XAUUSDm_M5.csv"
    f.write_text("\n".join(lines))
    done, problems = ex.import_mt5([str(f)], str(tmp_path / "out"), tz_offset=3)
    assert problems == [] and done[0][0].endswith("XAUUSD_5M.csv") and done[0][1] == 6
    import backtest_runner
    bars, bad = backtest_runner.load_csv(done[0][0])
    assert len(bars) == 6 and bars[0]["time"].hour == 7 and bad == []                          # broker 10:00 -> UTC 07:00
    assert ex.mt5_symbol_tf("GOLD_H1.csv")[0] == "XAUUSD" and ex.mt5_symbol_tf("USTEC,M15.csv") == ("US100", "15m")
    bad_f = tmp_path / "mystery.csv"
    bad_f.write_text("time,open,high,low,close\n2026-12-14 10:00:00,1,2,0.5,1.5\n")
    assert "timeframe unknown" in ex.import_mt5([str(bad_f)], str(tmp_path / "out"))[1][0]


def test_export_days_path_uses_history(tmp_path):
    from datetime import datetime, timezone
    def fake(inst, tf, days):
        return [{"time": datetime.fromtimestamp(1_800_000_000 + 300 * i, tz=timezone.utc), "open": 1, "high": 2, "low": 0.5, "close": 1.5} for i in range(4)], ["note"]
    done, problems = ex.export(["BTCUSD"], str(tmp_path), ("5m",), days=7, history_fn=fake)
    assert done[0][1] == 4 and problems == ["BTCUSD note"]


def test_warmup_is_skipped_so_missing_h4_candles_are_not_counted_as_rejections():
    cfg = RELAXED
    assert br.warmup_bars(cfg) >= 40 * 240 // 5
    r = br.replay("XAUUSD", br.build_data(walk(2600)), cfg, spread=0.3, weekend="allow")
    assert r["warmup_bars_skipped"] >= br.warmup_bars(cfg)
    assert not any("not enough closed" in k for k in r["blocked"])
    old = br.replay("XAUUSD", br.build_data(walk(2600)), cfg, spread=0.3, weekend="allow", auto_warmup=False)
    assert any("not enough closed" in k for k in old["blocked"])
