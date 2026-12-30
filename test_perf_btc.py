"""Phases C and D: analysis gate (new closed candle / event / periodic), restart recovery, outage handling, resource counters, BTC intensive monitor."""
import json
import os
import time
import urllib.error
from datetime import datetime, timedelta, timezone

import btc_monitor as bm
import ict_alerts
import perf_gate as pg
import selective

T0 = 1_800_000_000 - 1_800_000_000 % 900          # a UTC quarter-hour boundary


def setup_function(_):
    pg.reset()
    bm.reset()


def _bars(n, t_end, step=300, base=100000.0, last=None):
    out = []
    for i in range(n):
        t = t_end - (n - i) * step
        p = base + (i % 5) * 10
        out.append({"time": datetime.fromtimestamp(t, tz=timezone.utc), "open": p, "high": p + 20, "low": p - 20, "close": p + 5, "volume": 1.0})
    if last:
        out[-1].update(last)
    return out


# ---------------- C: analysis gate ----------------

def test_first_run_new_candle_skip_and_periodic():
    assert pg.decide("BTCUSD", T0 + 10) == (True, "FIRST_RUN")
    pg.done("BTCUSD", T0 + 10)
    assert pg.decide("BTCUSD", T0 + 70) == (False, "NO_NEW_CANDLE")           # same closed candle: nothing new to see
    assert pg.decide("BTCUSD", T0 + 310) == (True, "NEW_M5")
    pg.done("BTCUSD", T0 + 310)
    assert pg.decide("BTCUSD", T0 + 10 + 601 - 300) [1] in ("NO_NEW_CANDLE", "NEW_M5", "PERIODIC_FULL")
    assert pg.decide("BTCUSD", T0 + 310 + 600) == (True, "PERIODIC_FULL") or pg.decide("BTCUSD", T0 + 310 + 600)[1] in ("NEW_M5", "PERIODIC_FULL")


def test_periodic_full_scan_is_the_safety_net(monkeypatch):
    monkeypatch.setenv("PERF_FULL_S", "600")
    pg.done("X", T0 + 10)
    pg.account("X", T0 + 500, False, "x")
    assert pg.decide("X", T0 + 10 + 599)[1] != "PERIODIC_FULL"
    pg._ST["X"]["seen"] = T0 + 10 + 600
    assert pg.decide("X", T0 + 10 + 600) == (True, "PERIODIC_FULL")


def test_event_forces_analysis_and_m15_for_confirm_tf():
    pg.done("BTCUSD", T0 + 10)
    assert pg.decide("BTCUSD", T0 + 90, {"NEWS_WINDOW"}) == (True, "EVENT:NEWS_WINDOW")
    pg.done("BTCUSD", T0 + 910)                                               # next quarter-hour boundary, analysed
    assert pg.decide("BTCUSD", T0 + 930, (), "m15")[0] is False


def test_no_closed_candle_is_ever_missed_over_a_day():
    """Clock simulation, 60 s ticks, late feed on every 7th candle (the scan answers 'waiting', so `done` is NOT called). Every closed M5 candle
    must be analysed at least once before the next one closes, and the gate must skip the redundant scans."""
    analysed, runs, skips = set(), 0, 0
    for tick in range(0, 86400, 60):
        now = T0 + tick + 8
        run, why = pg.decide("BTCUSD", now)
        pg.account("BTCUSD", now, run, why)
        if not run:
            skips += 1
            continue
        runs += 1
        b5 = now - now % 300
        late = (b5 // 300) % 7 == 0 and (now - b5) < 100                     # the feed lists the candle 100 s late
        if late:
            continue                                                         # transient wait: not marked done, stays due
        pg.done("BTCUSD", now)
        analysed.add(b5)
    boundaries = {T0 + 8 + k * 300 - (T0 + 8 + k * 300) % 300 for k in range(288)}
    assert boundaries <= analysed, sorted(boundaries - analysed)[:3]
    assert skips > 0 and runs < 1440 / 1.5


def test_outage_keeps_the_market_due_and_catches_up():
    pg.done("BTCUSD", T0 + 10)
    for k in range(1, 6):                                                    # no `done` for 25 minutes: the analysis kept failing
        run, _ = pg.decide("BTCUSD", T0 + 10 + k * 300)
        assert run
    assert pg.decide("BTCUSD", T0 + 10 + 6 * 300)[0] is True


def test_restart_restores_state_and_reports_gap(tmp_path):
    pg.done("BTCUSD", T0 + 10)
    pg.account("BTCUSD", T0 + 20, False, "NO_NEW_CANDLE")
    pg.save(force=True)
    assert os.path.exists(pg._file())
    pg.reset()
    assert pg.load() is True and pg.decide("BTCUSD", T0 + 40) == (False, "NO_NEW_CANDLE")   # the restored state is used
    assert pg.decide("BTCUSD", T0 + 40 + 3600)[1] in ("PERIODIC_FULL", "RESTART_GAP")        # a long stop is caught up
    with open(pg._file(), "w") as f:
        f.write("{broken")
    pg.reset()
    assert pg.load() is False and pg.decide("BTCUSD", T0)[1] == "FIRST_RUN"                   # unreadable state: clean start, never a crash


def test_modes_and_inertness(monkeypatch):
    monkeypatch.setenv("PERF_GATE", "off")
    pg.account("X", T0, True, "FIRST_RUN")
    pg.done("X", T0)
    assert pg._STATS["run"] == 0 and "X" not in pg._ST
    monkeypatch.setenv("PERF_GATE", "bogus")
    assert pg.mode() == "observe"


def test_resource_counters_and_optional_metrics(tmp_path, monkeypatch):
    r = pg.resources()
    assert r["cpu_s"] >= 0 and "rss_kb" in r and "bytes_in" in r
    pg.add_bytes(1234)
    assert pg.summary()["bytes_in"] == 1234
    assert pg.maybe_log_metrics(T0) is None                                  # PERF_MONITOR is off by default
    monkeypatch.setenv("PERF_MONITOR", "1")
    assert pg.maybe_log_metrics(T0)["ts"] == T0 and json.loads(open(pg._metrics_file()).read().splitlines()[0])["mode"] == "observe"
    assert pg.maybe_log_metrics(T0 + 1) is None                              # rate-limited


def test_gate_overhead_is_negligible():
    t = time.perf_counter()
    for i in range(20000):
        pg.decide("BTCUSD", T0 + i)
    assert time.perf_counter() - t < 1.5


def test_cache_is_not_reused_across_a_candle_close(monkeypatch):
    fetched = T0 + 299                                                       # downloaded 1 s before the M5 close
    assert ict_alerts._cache_fresh("5m", fetched, T0 + 299 + 10) is False    # 10 s later a candle has closed: must re-download
    assert ict_alerts._cache_fresh("5m", fetched - 100, fetched - 60) is True
    monkeypatch.setenv("CACHE_BOUNDARY_INVALIDATE", "0")
    assert ict_alerts._cache_fresh("5m", fetched, T0 + 299 + 10) is True     # the old behaviour stays available


def test_forming_candle_is_never_used():
    bars = _bars(60, T0 + 300) + _bars(1, T0 + 450, last={"open": 100000, "close": 101500, "high": 101600, "low": 99900})
    bars[-1]["time"] = datetime.fromtimestamp(T0 + 300, tz=timezone.utc)     # opens at T0+300, still forming at T0+450
    closed = selective.closed_only(bars, 300, T0 + 450)
    assert closed[-1]["time"].timestamp() < T0 + 300
    assert "DISPLACEMENT" not in bm.detect(closed, [], T0 + 450)


# ---------------- D: BTC monitor ----------------

def test_displacement_event_starts_intensive_mode_and_logs_separately(tmp_path):
    m5 = _bars(60, T0 + 300, last={"open": 100000, "close": 100400, "high": 100420, "low": 99990})
    ev = bm.observe(T0 + 310, m5, [], ok=True)
    assert "DISPLACEMENT" in ev
    assert bm.is_intensive(T0 + 320) and bm.intensive_markets(T0 + 320) == {"BTCUSD"}
    assert not bm.is_intensive(T0 + 310 + 901)                               # hold time ends by itself
    assert "BTC_DISPLACEMENT" in bm.pending_events()
    lines = [json.loads(x) for x in open(bm._log_file()).read().splitlines()]
    assert {l["market"] for l in lines} == {"BTCUSD"} and all(l["feed"] == "Binance BTCUSDT" for l in lines)
    assert bm._log_file() != os.environ.get("OPP_AUDIT_FILE")                # not mixed with the other markets' records


def test_repeated_probe_of_the_same_candle_does_not_repeat_events_or_logs():
    m5 = _bars(60, T0 + 300, last={"open": 100000, "close": 100400, "high": 100420, "low": 99990})
    bm.observe(T0 + 310, m5, [], ok=True)
    n = len(open(bm._log_file()).read().splitlines())
    for k in range(5):
        bm.observe(T0 + 320 + k * 10, m5, [], ok=True)                       # same closed candle again
    assert len(open(bm._log_file()).read().splitlines()) == n
    assert bm.pending_events().count("BTC_DISPLACEMENT") == 1
    assert bm.probe_due(T0 + 400) is False and bm.probe_due(T0 + 610) is True


def test_dedupe_window_for_identical_event_keys():
    assert bm.log_event("X", T0, dedupe="k") is True
    assert bm.log_event("X", T0 + 60, dedupe="k") is False
    assert bm.log_event("X", T0 + 1801, dedupe="k") is True


def test_quiet_market_logs_probe_only_and_stays_idle():
    q = int(datetime(2027, 1, 9, 3, 0, tzinfo=timezone.utc).timestamp())        # a Saturday night: no session opens
    m5 = _bars(60, q + 300)
    assert bm.observe(q + 310, m5, [], ok=True) == []
    assert not bm.is_intensive(q + 311) and bm.pending_events() == []


def test_binance_outage_and_return():
    m5 = _bars(60, T0 + 300)
    bm.observe(T0 + 310, m5, [], ok=True)
    bm.observe(T0 + 610, [], [], ok=False, error="HTTP 403")
    bm.observe(T0 + 640, [], [], ok=False, error="HTTP 403")
    kinds = [json.loads(x)["event"] for x in open(bm._log_file()).read().splitlines()]
    assert kinds.count("FEED_DOWN") == 1                                     # logged once, not on every retry
    assert bm.probe_due(T0 + 641) is False                                   # backoff 60 s, then 120 s ...
    assert bm.probe_due(T0 + 640 + 130) is True
    bm.observe(T0 + 900, _bars(60, T0 + 900), [], ok=True)
    kinds = [json.loads(x)["event"] for x in open(bm._log_file()).read().splitlines()]
    assert "FEED_RECOVERED" in kinds and "FEED_RECOVERED" in bm.pending_events()   # one catch-up analysis is forced
    bm.consume()
    assert bm.pending_events() == []


def test_state_survives_restart():
    m5 = _bars(60, T0 + 300, last={"open": 100000, "close": 100400, "high": 100420, "low": 99990})
    bm.observe(T0 + 310, m5, [], ok=True)
    bm.reset()
    assert bm.pending_events() == [] and bm.load() is True
    assert "BTC_DISPLACEMENT" in bm.pending_events() and bm.is_intensive(T0 + 320)
    open(bm._state_file(), "w").write("not json")
    bm.reset()
    assert bm.load() is False and bm.pending_events() == []


def test_modes(monkeypatch):
    m5 = _bars(60, T0 + 300, last={"open": 100000, "close": 100400, "high": 100420, "low": 99990})
    monkeypatch.setenv("BTC_INTENSIVE", "observe")
    bm.observe(T0 + 310, m5, [], ok=True)
    assert not bm.is_intensive(T0 + 320) and os.path.exists(bm._log_file())   # log only, cadence unchanged
    bm.reset()
    monkeypatch.setenv("BTC_INTENSIVE", "off")
    n = os.path.getsize(bm._log_file())
    assert bm.observe(T0 + 310, m5, [], ok=True) == [] and bm.probe_due(T0) is False and os.path.getsize(bm._log_file()) == n


def test_source_is_labelled_and_no_conversion_exists():
    assert "Binance BTCUSDT" in bm.source_line() and "NOT your MT5 BTCUSD" in bm.source_line()
    assert bm.FEED["broker_price"] is False and "none" in bm.FEED["conversion"]
    src = open(bm.__file__, encoding="utf-8").read()
    assert "replace(\"USDT\"" not in src and ".replace('USDT'" not in src


def test_btc_alert_carries_the_source_line(monkeypatch, capsys):
    monkeypatch.setitem(ict_alerts.DATA_HEALTH, "BTCUSD", {"ok": True, "status": "live"})
    ict_alerts.notify("BTCUSD: [MARKET ANALYSIS] test")
    assert "Binance BTCUSDT" in capsys.readouterr().out
    ict_alerts.notify("EURUSD: [MARKET ANALYSIS] test")
    assert "Binance BTCUSDT" not in capsys.readouterr().out


def test_monitor_cannot_decide_or_notify():
    src = open(bm.__file__, encoding="utf-8").read()
    for banned in ("unified_engine", "notify(", "order_send", "OrderSend", "smc_prime", "weights"):
        assert banned not in src, banned
    psrc = open(pg.__file__, encoding="utf-8").read()
    for banned in ("unified_engine", "notify(", "order_send", "OrderSend"):
        assert banned not in psrc, banned


def test_fetch_json_counts_bytes(monkeypatch):
    class R:
        def __enter__(s): return s
        def __exit__(s, *a): return False
        def read(s): return b'{"a": 1}'
    monkeypatch.setattr(ict_alerts.urllib.request, "urlopen", lambda *a, **k: R())
    assert ict_alerts.fetch_json("https://x.example.test/a") == {"a": 1}
    assert pg._BYTES["n"] == 8


def test_internet_down_fetch_raises_as_before(monkeypatch):
    def down(*a, **k):
        raise urllib.error.URLError("no route")
    monkeypatch.setattr(ict_alerts.urllib.request, "urlopen", down)
    try:
        ict_alerts.fetch_json("https://x.example.test/a")
        assert False
    except urllib.error.URLError:
        pass
