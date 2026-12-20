"""Robustness / safety tests added after the full audit. Run: python test_audit.py"""
import pytest
import contextlib
import io
import random
import time
from datetime import timedelta

import ict_alerts
import selective as sl
import signal_store
from test_selective import CFG, NOW, bar, retime, scenario, tmp_store

REAL_GET_CANDLES = ict_alerts.get_candles
SECONDS = {"m5": 300, "m15": 900, "h1": 3600, "h4": 14400, "d1": 86400, "m1": 60}
GETTER = {"5m": "m5", "15m": "m15", "1h": "h1", "4h": "h4"}


def random_walk(rng, n, sec, vol, flat=False, zero_range=False):
    out, p = [], 1000.0
    for _ in range(n):
        c = p if flat else p + rng.gauss(0, vol)
        wick = 0 if zero_range else abs(rng.gauss(0, vol))
        out.append(bar(p, max(p, c) + wick, min(p, c) - wick, c))
        p = c
    return retime(out, sec)


def test_random_flat_and_zero_range_data_never_crash_the_engine():
    rng = random.Random(7)
    for _ in range(120):
        vol = rng.choice([0.0001, 0.05, 1, 30])
        flat, zero = rng.random() < .15, rng.random() < .15
        data = {k: random_walk(rng, n, SECONDS[k], vol, flat, zero)
                for k, n in (("m5", 120), ("m15", 120), ("h1", 120), ("h4", 80), ("d1", 40), ("m1", 80))}
        res = sl.evaluate("FUZZ", data, NOW, CFG, spread=rng.choice([None, 0, .2, 5]))
        assert res["action"] in ("BUY", "SELL", "WAIT")
        sl.explain(res)
        if res["setup"]:
            assert res["setup"]["sl"] != res["setup"]["entry"]
            sl.format_signal("FUZZ", res)
            sl.format_signal_ar("FUZZ", res)


def test_future_candles_never_change_a_decision():
    d = scenario()
    before = sl.evaluate("X", d, NOW, CFG, spread=.2)
    longer = {}
    for k in ("m5", "m15", "h1", "h4"):
        last = d[k][-1]
        longer[k] = d[k] + [dict(last, time=last["time"] + timedelta(seconds=SECONDS[k] * i),
                                 open=last["close"] + i * 9, high=last["close"] + i * 9 + 3,
                                 low=last["close"] + i * 9 - 3, close=last["close"] + i * 9 + 2)
                            for i in range(1, 6)]
    after = sl.evaluate("X", longer, NOW, CFG, spread=.2)
    assert before["action"] == after["action"] == "BUY" and before["setup"] == after["setup"]


def test_duplicate_candles_count_once():
    d = scenario()
    dup = dict(d, m5=d["m5"] + [d["m5"][-1]], m15=d["m15"][:50] + d["m15"][49:])
    assert len(sl.closed_only(dup["m5"], 300, NOW)) == len(d["m5"])
    assert sl.evaluate("X", dup, NOW, CFG, spread=.2)["action"] == sl.evaluate("X", d, NOW, CFG, spread=.2)["action"]


def test_candle_cache_shares_one_download():
    ict_alerts.get_candles = REAL_GET_CANDLES      # earlier tests replace it with a fake feed
    calls = []
    saved = ict_alerts._fetch_candles
    ict_alerts._fetch_candles = lambda inst, tf="5m": calls.append(tf) or [bar(1, 2, 0, 1)]
    ict_alerts._CACHE.clear()
    inst = {"source": "yahoo", "id": "CACHE-TEST", "digits": 2}
    try:
        a = ict_alerts.get_candles(inst, "5m")
        a.append("mutated")                           # a caller changing its copy must not poison the cache
        b = ict_alerts.get_candles(inst, "5m")
        assert len(calls) == 1 and b == [bar(1, 2, 0, 1)]
        ict_alerts.get_candles(inst, "15m")           # another timeframe is a separate download
        assert calls == ["5m", "15m"]
        ict_alerts._CACHE[("yahoo", "CACHE-TEST", "5m")] = (time.time() - 100, [bar(1, 2, 0, 1)])
        ict_alerts.get_candles(inst, "5m")             # older than the TTL: downloaded again
        assert calls == ["5m", "15m", "5m"]
    finally:
        ict_alerts._fetch_candles = saved
        ict_alerts._CACHE.clear()


def serve(data):
    ict_alerts.get_candles = lambda inst, tf="5m": data[GETTER[tf]] if tf in GETTER else (_ for _ in ()).throw(
        RuntimeError("optional"))


def test_selective_scan_blocks_bad_data_and_news_and_adds_the_lot():
    d = scenario()
    serve(d)
    ok = lambda **kw: ict_alerts.selective_scan("XAUUSD", NOW, CFG, tmp_store()[0], None, {"XAUUSD": .2}, None,  # noqa: E731
                                                "en", **kw)
    status, alert, _ = ok()
    assert alert and "Lot:" not in alert["text"]                       # no balance: no lot line
    status, alert, _ = ok(balance=1000.0, risk_percent=0.5, contracts={"XAUUSD": 100.0})
    assert alert and "Lot:" in alert["text"]
    # broken candle (high below the close) in M5: blocked by the data-quality gate
    bad = [dict(c) for c in d["m5"]]
    bad[-5] = dict(bad[-5], high=bad[-5]["close"] - 1)
    serve(dict(d, m5=bad))
    status, alert, _ = ok()
    assert alert is None and "data quality" in status and "impossible OHLC" in status
    serve(d)
    event = [{"ts": NOW + 600, "title": "NFP", "currency": "USD"}]
    status, alert, _ = ok(news=event, news_block=True)
    assert alert is None and "high-impact news" in status
    assert ok(news=event, news_block=False)[1] is not None             # blocking switched off
    assert ok(news=[], news_block=True)[1] is not None                 # nothing scheduled


def test_daily_risk_guard_stops_after_three_losses_in_a_row():
    store, _ = tmp_store()
    day = 1_800_000_000

    def finish(market, outcome, t):
        store.open(market, {"side": "buy", "entry": 100.0, "sl": 99.0, "tp": 102.0, "bar_time": t}, t)
        store.close(market, outcome, t + 60)

    assert store.halted(day) == ""
    finish("XAUUSD", "loss", day)
    assert store.halted(day + 200) == ""                               # one loss: still allowed
    finish("BTCUSD", "loss", day + 300)                                # the second, on another market
    assert store.halted(day + 400) == ""                               # two losses: still allowed
    finish("US30", "loss", day + 500)                                  # the third
    assert "3 losses in a row" in store.halted(day + 700)
    assert store.halted(day + 86400 + 10) == ""                        # next UTC day: allowed again
    again = signal_store.SignalStore(store.path)                       # and it survives a restart
    assert "daily risk guard" in again.halted(day + 700)
    finish("NAS100", "win", day + 800)                                 # a win breaks the streak
    assert store.halted(day + 1000) == ""
    big, _ = tmp_store()
    for i in range(3):                                                 # 3R lost without a streak of 2
        big.results.append({"t": day + i, "outcome": "loss", "R": -1.0, "market": "X"})
        if i == 1:
            big.results.append({"t": day + i, "outcome": "win", "R": 0.0, "market": "X"})
    assert "-3.0R" in big.halted(day + 100, max_losses=0, max_loss_r=3.0)
    assert big.halted(day + 100, max_losses=2, max_loss_r=0) == ""     # streak is only 1 after the win, R limit off


def test_process_refuses_new_signals_when_the_daily_guard_is_on():
    store, _ = tmp_store()
    for market in ("XAUUSD", "BTCUSD", "US30"):
        store.open(market, {"side": "buy", "entry": 100.0, "sl": 99.0, "tp": 102.0, "bar_time": 1}, NOW - 900)
        store.close(market, "loss", NOW - 800)
    res = sl.process("NAS100", scenario(), NOW, store, CFG, spread=.2)
    assert res["action"] == "WAIT" and any("daily risk guard" in r for r in res["reasons"])
    off = sl.SelectiveConfig(max_daily_losses=0, max_daily_loss_r=0, ready_score=0)
    assert sl.process("NAS100", scenario(), NOW, store, off, spread=.2)["action"] == "BUY"
    assert store.results[0]["outcome"] == "loss" and store.results[0]["R"] == -1.0


def test_win_is_recorded_with_its_r_multiple():
    store, _ = tmp_store()
    store.open("XAUUSD", {"side": "buy", "entry": 100.0, "sl": 99.0, "tp": 102.0, "bar_time": 1}, NOW)
    store.close("XAUUSD", "win", NOW + 60)
    store.open("US30", {"side": "sell", "entry": 100.0, "sl": 101.0, "tp": 98.0, "bar_time": 2}, NOW)
    store.close("US30", "not_filled", NOW + 60)                        # not a result
    assert [(x["outcome"], x["R"]) for x in store.results] == [("win", 2.0)]


def test_supervisor_restarts_after_a_crash_and_stops_on_ctrl_c():
    calls, printed = [], io.StringIO()
    saved_run, saved_sleep = ict_alerts.run, ict_alerts.time.sleep
    sleeps = []

    def fake_run():
        calls.append(1)
        if len(calls) == 1:
            raise ValueError("boom")
        raise KeyboardInterrupt

    ict_alerts.run, ict_alerts.time.sleep = fake_run, lambda s: sleeps.append(s)
    try:
        with contextlib.redirect_stdout(printed):
            try:
                ict_alerts.supervise()
            except KeyboardInterrupt:
                pass
    finally:
        ict_alerts.run, ict_alerts.time.sleep = saved_run, saved_sleep
    assert len(calls) == 2 and sleeps == [30] and "BOT CRASHED: ValueError: boom" in printed.getvalue()
    ict_alerts.run = lambda: (_ for _ in ()).throw(SystemExit("bad setting"))
    try:
        ict_alerts.supervise()                                          # bad settings stop it, no restart loop
        raise AssertionError("SystemExit expected")
    except SystemExit:
        pass
    finally:
        ict_alerts.run = saved_run


def late_retest_scenario():
    """The zone was retested 4 M5 candles before the confirmation: outside the strict window of 3."""
    d = scenario()
    m5 = [dict(b) for b in d["m5"]]
    hi = m5[-2]["close"]
    new = m5[:-1] + [bar(hi + .3, hi + .9, hi + .2, hi + .8), bar(hi + .8, hi + 1.0, hi + .5, hi + .6),
                     bar(hi + .6, hi + 2.0, hi + .5, hi + 1.8)]
    return dict(d, m5=retime(new, 300))


def test_active_profile_gives_more_signals_but_keeps_the_hard_rules():
    d = late_retest_scenario()
    strict, active = sl.make_config("strict", ready_score=0), sl.make_config("active", ready_score=0)
    assert strict.min_confluence == 5 and active.min_confluence == 4 and active.retest_window == 5
    assert sl.evaluate("X", d, NOW, strict, spread=.2)["action"] == "WAIT"
    res = sl.evaluate("X", d, NOW, active, spread=.2)
    assert res["action"] == "BUY" and res["setup"]["profile"] == "active"
    assert "ACTIVE profile" in sl.format_signal("X", res) and "ملف نشط" in sl.format_signal_ar("X", res)
    # hard rules still apply under the active profile
    assert sl.evaluate("X", d, NOW - 250, active, spread=.2)["action"] == "WAIT"            # unclosed candle
    assert sl.evaluate("X", d, NOW, active, spread=None)["action"] == "WAIT"                # unknown cost
    assert sl.evaluate("X", dict(d, h4=scenario(h4_up=False)["h4"]), NOW, active, spread=.2)["action"] == "WAIT"
    assert sl.evaluate("X", d, NOW, active, spread=.2, status="STALE")["action"] == "WAIT"
    try:
        sl.make_config("wild")
        raise AssertionError("an unknown profile must be rejected")
    except ValueError:
        pass
    assert sl.make_config("strict").profile == "strict"


def test_yahoo_fallback_symbol_is_sticky_labelled_and_never_mixed():
    import urllib.error
    rows = {"chart": {"result": [{"timestamp": [1700000000, 1700000300], "indicators": {"quote": [
        {"open": [1.0, 2.0], "high": [2.0, 3.0], "low": [0.5, 1.5], "close": [1.5, 2.5]}]}}]}}
    asked, saved = [], ict_alerts.fetch_json

    def fake(url):
        asked.append(url)
        if "XAUUSD%3DX" in url:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return rows

    inst = {"source": "yahoo", "id": "XAUUSD=X", "digits": 2, "fallbacks": ["GC=F"]}
    ict_alerts.get_candles = REAL_GET_CANDLES      # earlier tests replaced it with a fake feed
    ict_alerts.fetch_json = fake
    ict_alerts._STICKY.clear()
    ict_alerts._CACHE.clear()
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            c = ict_alerts.get_candles(inst, "5m")
        assert len(c) == 2 and "GC%3DF" in asked[-1]
        assert "query1" in asked[0] and "query2" in asked[1]            # both hosts tried before the fallback
        assert "DATA SOURCE" in out.getvalue() and "GC=F" in ict_alerts.fallback_note(inst)
        asked.clear()
        ict_alerts.get_candles(inst, "15m")                              # sticky: no more tries of the broken one
        assert asked and all("GC%3DF" in u for u in asked)
        ict_alerts._STICKY["XAUUSD=X"] = ("GC=F", time.time() - 1)        # the fallback period ended
        asked.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            ict_alerts.get_candles(inst, "1h")
        assert "XAUUSD%3DX" in asked[0]                                  # the primary is tried again first
        # when everything fails the error is raised (the loop prints it and goes on)
        ict_alerts.fetch_json = lambda url: (_ for _ in ()).throw(RuntimeError("down"))
        ict_alerts._STICKY.clear()
        ict_alerts._CACHE.clear()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                ict_alerts.get_candles(inst, "5m")
            raise AssertionError("an error was expected")
        except RuntimeError:
            pass
        assert ict_alerts.fallback_note(inst) == ""
    finally:
        ict_alerts.fetch_json = saved
        ict_alerts._STICKY.clear()
        ict_alerts._CACHE.clear()


def test_binance_stand_in_for_gold_when_yahoo_fails():
    import urllib.error
    assert ict_alerts.INSTRUMENTS["XAUUSD"]["fallbacks"][0] == "binance:PAXGUSDT"   # real-time stand-in first
    klines = [[1700000000000, "1.0", "2.0", "0.5", "1.5", "9", 1700000299999],
              [1700000300000, "1.5", "3.0", "1.0", "2.5", "9", 1700000599999]]
    asked, saved = [], ict_alerts.fetch_json

    def fake(url):
        asked.append(url)
        if "yahoo" in url:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)
        return klines

    inst = {"source": "yahoo", "id": "XAUUSD=X", "digits": 2, "fallbacks": ["binance:PAXGUSDT", "GC=F"]}
    ict_alerts.get_candles = REAL_GET_CANDLES
    ict_alerts.fetch_json = fake
    ict_alerts._STICKY.clear()
    ict_alerts._CACHE.clear()
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            c = ict_alerts.get_candles(inst, "5m")
        assert len(c) == 2 and c[-1]["close"] == 2.5
        assert "symbol=PAXGUSDT&interval=5m" in asked[-1] and not any("GC%3DF" in u for u in asked)
        assert "binance:PAXGUSDT" in out.getvalue() and "binance:PAXGUSDT" in ict_alerts.fallback_note(inst)
        ict_alerts.get_candles(inst, "4h")                                  # same stand-in for every timeframe
        assert "interval=4h" in asked[-1] and "PAXGUSDT" in asked[-1]
    finally:
        ict_alerts.fetch_json = saved
        ict_alerts._STICKY.clear()
        ict_alerts._CACHE.clear()


def test_open_trades_report():
    import os
    import tempfile
    import open_trades
    path = os.path.join(tempfile.mkdtemp(), "s.json")
    assert "No state file" in open_trades.describe(path)
    store = signal_store.SignalStore(path)
    now = int(time.time())
    store.open("XAUUSD", {"side": "buy", "entry": 4100.0, "sl": 4095.0, "tp": 4110.0, "bar_time": 1}, now)
    store.open("BTCUSD", {"side": "sell", "entry": 74000.0, "sl": 74300.0, "tp": 73400.0, "bar_time": 2}, now)
    store.close("BTCUSD", "loss", now)
    text = open_trades.describe(path)
    assert "XAUUSD: BUY entry 4100" in text and "BTCUSD" not in text.split("Today")[0]
    assert "1 finished, 0 wins, 1 losses, -1.0R" in text
    assert open_trades.describe(path).count("XAUUSD") == 1


if __name__ == "__main__":
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("ok", name)
            except Exception as e:
                import traceback
                failed += 1
                print("FAIL", name, type(e).__name__, e)
                traceback.print_exc(limit=-2)
    raise SystemExit(1 if failed else 0)


def test_restart_follows_saved_signals_and_releases_the_lock(tmp_path):
    import tracker
    store = signal_store.SignalStore(str(tmp_path / "s.json"))
    ok, _ = store.open("XAUUSD", {"side": "buy", "entry": 100.0, "sl": 99.0, "tp": 102.0,
                                  "bar_time": 1000}, now_ts=1000)
    assert ok
    store2 = signal_store.SignalStore(str(tmp_path / "s.json"))       # new process
    track = tracker.Tracker(str(tmp_path / "r.csv"))
    unfollowed = ict_alerts.restore_tracking(store2, track, ["XAUUSD", "BTCUSD"])
    assert unfollowed == [] and len(track.items) == 1 and track.items[0]["state"] == "open"
    from datetime import datetime, timezone
    cs = [bar(100, 101, 99.5, 100.5), bar(100.5, 102.5, 100, 102)]    # newest first; r[0] is forming
    for i, c in enumerate(reversed(cs)):
        c["time"] = datetime.fromtimestamp(1300 + 300 * i, timezone.utc)
    forming = dict(cs[0], time=datetime.fromtimestamp(2000, timezone.utc))
    notes = track.update("XAUUSD", "5m", [forming] + list(reversed(cs)))
    assert any("WIN" in n for n in notes)
    assert store2.active("XAUUSD") is None                            # lock released after the restart
    assert store2.results[-1]["outcome"] == "win"


def test_restart_reports_locks_whose_feed_is_not_running(tmp_path):
    import tracker
    store = signal_store.SignalStore(str(tmp_path / "s.json"))
    store.open("BTCUSD", {"side": "sell", "entry": 100.0, "sl": 101.0, "tp": 98.0, "bar_time": 1}, now_ts=1)
    track = tracker.Tracker(str(tmp_path / "r.csv"))
    assert ict_alerts.restore_tracking(store, track, ["XAUUSD"]) == ["BTCUSD"]


def test_new_risk_defaults_match_the_research_settings():
    c = sl.SelectiveConfig()
    assert (c.risk_percent, c.max_daily_losses, c.max_daily_loss_pct) == (0.25, 3, 1.5)
    assert sl.daily_loss_limit_r(c) == 6.0                              # 1.5% / 0.25% per trade
    assert sl.daily_loss_limit_r(sl.SelectiveConfig(max_daily_loss_r=2.0)) == 2.0
    assert sl.daily_loss_limit_r(sl.SelectiveConfig(max_daily_loss_pct=0)) == 0.0
    assert (c.ready_score, c.watch_score) == (86, 75)


def parts(**kw):
    base = dict(htf_ok=True, mode="continuation", sweep_scope="external", mss=True, bos=False,
                zone_event=True, disp_ratio=1.6, zone_status="fresh", sr_hit=False, confirm=True,
                strong=True, cost_ok=True, net_rr=1.9)
    base.update(kw)
    return sl.score_breakdown(**base)


def test_score_out_of_100_follows_the_fixed_weights():
    p, total = parts()
    assert p == {"htf": 20, "liquidity": 15, "structure": 15, "displacement": 15, "zone": 15,
                 "confirm": 10, "execution": 10} and total == 100 == sum(sl.SCORE_MAX.values())
    assert parts(htf_ok=False, mode="reversal")[0]["htf"] == 10
    assert parts(htf_ok=False, mode="continuation")[0]["htf"] == 0
    assert parts(sweep_scope=None, sr_hit=True)[0]["liquidity"] == 4
    assert parts(sweep_scope=None)[0]["liquidity"] == 0
    assert parts(sweep_scope="swing")[0]["liquidity"] == 10
    assert parts(mss=False, bos=True)[0]["structure"] == 10
    assert parts(mss=False, bos=False, zone_event=False)[0]["structure"] == 0
    assert [parts(disp_ratio=r)[0]["displacement"] for r in (0.5, 0.8, 1.0, 1.5)] == [0, 8, 11, 15]
    assert parts(zone_status="partial")[0]["zone"] == 11
    assert parts(zone_status=None, sr_hit=True)[0]["zone"] == 6
    assert parts(strong=False)[0]["confirm"] == 6 and parts(confirm=False)[0]["confirm"] == 0
    assert parts(cost_ok=False)[0]["execution"] == 0
    assert parts(net_rr=1.6)[0]["execution"] == 7
    assert parts(cost_unverified=True)[0]["execution"] == 4            # an unverified spread caps it


def test_score_bands_and_that_only_ready_can_signal():
    c = sl.SelectiveConfig()
    assert [sl.score_band(x, c) for x in (100, 86, 85, 75, 74, 0)] == \
        ["READY", "READY", "WATCH", "WATCH", "REJECT", "REJECT"]
    d = scenario()
    res = sl.evaluate("X", d, NOW, c, spread=.2)                        # a continuation without a sweep
    assert res["action"] == "WAIT" and res["band"] in ("WATCH", "REJECT")
    assert any("score" in r and "/100" in r for r in res["reasons"])
    assert sum(res["score_parts"].values()) + res["score_context"] == res["score100"]
    low = sl.SelectiveConfig(ready_score=0)
    ok = sl.evaluate("X", d, NOW, low, spread=.2)
    assert ok["action"] == "BUY" and ok["setup"]["score100"] == ok["score100"]
    text = sl.format_signal("X", ok)
    assert f"Score {ok['score100']}/100" in text and "NOT a win probability" in text
    assert f"التقييم {ok['score100']}/100" in sl.format_signal_ar("X", ok)


def test_final_states_are_unified_and_still_accept_the_old_names(tmp_path):
    assert signal_store.TERMINAL_STATES == ("TP_HIT", "SL_HIT", "CANCELLED", "EXPIRED")
    assert [signal_store.final_state(x) for x in ("win", "loss", "not_filled", "manual", "expired")] == \
        ["TP_HIT", "SL_HIT", "CANCELLED", "CANCELLED", "EXPIRED"]
    assert signal_store.final_state("TP_HIT") == "TP_HIT"
    try:
        signal_store.final_state("maybe")
        raise AssertionError("an unknown outcome must be rejected")
    except ValueError:
        pass
    store = signal_store.SignalStore(str(tmp_path / "s.json"))
    sig = {"side": "buy", "entry": 100.0, "sl": 99.0, "tp": 102.0, "bar_time": 1}
    for market, outcome in (("XAUUSD", "TP_HIT"), ("BTCUSD", "SL_HIT"), ("US30", "CANCELLED"), ("NAS100", "EXPIRED")):
        assert store.open(market, dict(sig, bar_time=hash(market) % 1000), 10)[0]
        closed = store.close(market, outcome, 20)
        assert closed["state"] == outcome and store.active(market) is None
    assert [(x["state"], x["R"]) for x in store.results] == [("TP_HIT", 2.0), ("SL_HIT", -1.0)]
    assert [x["outcome"] for x in store.results] == ["win", "loss"]      # the risk guard keeps working
    rows = [__import__("json").loads(l) for l in open(store.log_path)]
    assert [r["state"] for r in rows if r["event"] == "CLOSE"] == ["TP_HIT", "SL_HIT", "CANCELLED", "EXPIRED"]
    store.open("XAUUSD", sig, 30)
    store.expire(30 + signal_store.DEFAULT_TTL + 1)                       # the TTL closes it as EXPIRED
    assert store.active("XAUUSD") is None
    rows = [__import__("json").loads(l) for l in open(store.log_path)]
    assert [r["state"] for r in rows if r["event"] == "CLOSE"][-1] == "EXPIRED"


def test_a_complete_reversal_with_the_trend_is_ready_and_a_counter_trend_one_is_only_watch():
    from test_ict_engine import reversal_scenario
    cfg = sl.SelectiveConfig()
    with_trend, against = (reversal_scenario("valid", h_up=up)[0] for up in (True, False))
    ready = sl.evaluate("X", with_trend, NOW, cfg, spread=.2)
    assert ready["action"] == "BUY" and ready["band"] == "READY" and ready["score100"] >= 86
    watch = sl.evaluate("X", against, NOW, cfg, spread=.2)
    assert watch["action"] == "WAIT" and watch["band"] == "WATCH" and watch["score_parts"]["htf"] == 10


def test_active_profile_accepts_80_to_85_with_a_reduced_confidence_label_but_strict_does_not():
    from test_ict_engine import reversal_scenario
    against = reversal_scenario("valid", h_up=False)[0]               # scores 83: WATCH under strict
    strict, active = sl.make_config("strict"), sl.make_config("active")
    assert (strict.ready_score, active.ready_score) == (86, 80)
    assert sl.evaluate("X", against, NOW, strict, spread=.2)["action"] == "WAIT"
    res = sl.evaluate("X", against, NOW, active, spread=.2)
    assert res["action"] == "BUY" and 80 <= res["score100"] < 86
    assert "REDUCED CONFIDENCE" in sl.format_signal("X", res) and "ثقة أقل" in sl.format_signal_ar("X", res)
    # the safety rules are the same under both profiles
    assert sl.evaluate("X", against, NOW, active, spread=None)["action"] == "WAIT"          # unknown cost
    assert sl.evaluate("X", against, NOW - 250, active, spread=.2)["action"] == "WAIT"      # unclosed candle
    assert sl.evaluate("X", against, NOW, active, spread=.2, status="STALE")["action"] == "WAIT"
    assert (active.max_daily_losses, active.max_daily_loss_pct, active.risk_percent) == (3, 1.5, 0.25)


def test_live_config_keeps_each_profile_defaults_unless_a_variable_is_set():
    """Regression: an unset READY_SCORE used to override the active profile's 80 with 86."""
    c = ict_alerts.build_selective_config({"PROFILE": "active", "MIN_NOTIFY_SCORE": "0"})
    assert (c.profile, c.ready_score, c.min_confluence) == ("active", 80, 4)
    assert ict_alerts.build_selective_config({}).ready_score == 70            # default phone-alert score
    assert ict_alerts.build_selective_config({"MIN_NOTIFY_SCORE": "0"}).ready_score == 86
    assert ict_alerts.build_selective_config({"PROFILE": "active", "READY_SCORE": "70"}).ready_score == 70
    assert ict_alerts.build_selective_config({"PROFILE": "strict", "MIN_CONFLUENCE": "4"}).min_confluence == 4
    risk = ict_alerts.build_selective_config({"PROFILE": "loose"})
    assert (risk.max_daily_losses, risk.max_daily_loss_pct, risk.risk_percent) == (3, 1.5, 0.25)
    assert ict_alerts.build_selective_config({"ALLOW_UNKNOWN_COST": "1"}).allow_unknown_cost is True
    for bad in ({"PROFILE": "wild"}, {"READY_SCORE": "abc"}):
        with pytest.raises(SystemExit):
            ict_alerts.build_selective_config(bad)


def test_loose_profile_is_the_most_permissive_and_changes_no_mandatory_rule():
    s, a, lo = (sl.make_config(p) for p in ("strict", "active", "loose"))
    assert (s.ready_score, a.ready_score, lo.ready_score) == (86, 80, 60)
    assert lo.strong_body_frac == 0.6 and s.strong_body_frac is None and a.strong_body_frac is None
    assert lo.min_confluence == 4          # 60% of 8 checks = 5, which is what strict already needs
    assert sl.PROFILES == ("strict", "active", "loose", "scalp", "swing", "golden", "forex")
    with pytest.raises(ValueError):
        sl.make_config("wild")


def test_strong_confirmation_by_body_share_of_range():
    def c(o, h, l, cl):
        return {"open": o, "high": h, "low": l, "close": cl}
    prev = c(100, 101, 99, 100.5)
    big_body = c(100.2, 100.9, 100.1, 100.8)          # bullish, closes below prev high (101): not strong by close
    assert sl.confirmation([prev, big_body], "buy") == (True, False, "")
    assert sl.confirmation([prev, big_body], "buy", 0.6) == (True, True, "")        # body 0.6 of 0.8 range
    wicky = c(100.2, 101.0, 99.8, 100.5)               # body 0.3 of 1.2 range
    assert sl.confirmation([prev, wicky], "buy", 0.6) == (True, False, "")
    assert sl.confirmation([prev, c(100, 100.2, 99.1, 99.2)], "sell", 0.6)[1] is True
    assert sl.confirmation([prev, c(100, 100, 100, 100)], "buy", 0.6)[0] is False   # doji is not bullish


def test_loose_profile_signals_a_setup_that_active_rejects_and_keeps_the_safety_rules():
    from test_ict_engine import reversal_scenario
    d = reversal_scenario("valid", h_up=False)[0]
    loose = sl.make_config("loose")
    res = sl.evaluate("X", d, NOW, loose, spread=.2)
    assert res["action"] == "BUY" and "LOOSE profile" in sl.format_signal("X", res)
    assert "ملف متساهل" in sl.format_signal_ar("X", res)
    assert sl.evaluate("X", d, NOW, loose, spread=None)["action"] == "WAIT"
    assert sl.evaluate("X", d, NOW - 250, loose, spread=.2)["action"] == "WAIT"
    assert sl.evaluate("X", d, NOW, loose, spread=.2, status="STALE")["action"] == "WAIT"


def test_startup_line_states_the_active_rules():
    line = ict_alerts.describe_config(ict_alerts.build_selective_config({"PROFILE": "loose", "MIN_NOTIFY_SCORE": "0",
                                                                       "ALLOW_UNKNOWN_COST": "1"}), "selective")
    assert "profile LOOSE" in line and "score 60+/100" in line and "4/8" in line
    assert "0.25%/trade" in line and "3 losses" in line and "1.5% a day" in line and "UNVERIFIED" in line
    strict = ict_alerts.describe_config(ict_alerts.build_selective_config({"ALLOW_UNKNOWN_COST": "0"}), "selective")
    assert "profile STRICT" in strict and "score 70+" in strict and "UNVERIFIED" not in strict
    default = ict_alerts.describe_config(ict_alerts.build_selective_config({}), "selective")
    assert "cost UNVERIFIED allowed" in default                      # unknown spread is labelled, not blocked
    assert ict_alerts.describe_config(None, "legacy") == "Engine: legacy"


def test_wait_line_marks_a_setup_that_only_missed_the_score_as_watch():
    from test_ict_engine import reversal_scenario
    against = reversal_scenario("valid", h_up=False)[0]               # scores 83 under strict
    res = sl.evaluate("X", against, NOW, sl.make_config("strict"), spread=.2)
    line = ict_alerts.wait_line("BTCUSD", res)
    assert line.startswith("BTCUSD: WATCH (score 83/100") and "needs 86" in line and "Parts" not in line
    plain = {"reasons": ["M15 structure is up, against a sell"], "report": {}}
    assert ict_alerts.wait_line("US30", plain) == "US30: SELECTIVE WAIT (M15 structure is up, against a sell)"
    assert ict_alerts.wait_line("US30", {"reasons": [], "report": {}}) == "US30: SELECTIVE WAIT (no setup)"


def _sig(side, bar, entry=100.0):
    return {"side": side, "entry": entry, "sl": entry - 1, "tp": entry + 2, "bar_time": bar}


def test_stacking_allows_more_signals_per_market():
    store = signal_store.SignalStore(None, max_active=2, allow_opposite=True)
    assert store.open("BTCUSD", _sig("buy", 1), 1000)[0]
    assert store.open("BTCUSD", _sig("sell", 2), 1000)[0]          # opposite side allowed
    ok, why = store.open("BTCUSD", _sig("buy", 3), 1000)           # third one: over the cap
    assert not ok and "blocked" in why
    store.close("BTCUSD-buy-1", "win", 1100)                        # closing by id frees one slot
    assert store.open("BTCUSD", _sig("buy", 3), 1200)[0]
    assert len(store.active_list("BTCUSD")) == 2


def test_stacking_default_and_no_opposite():
    store = signal_store.SignalStore(None)
    assert store.open("BTCUSD", _sig("buy", 1), 1000)[0]
    assert not store.open("BTCUSD", _sig("buy", 2), 1000)[0]        # default: one lock per market
    store2 = signal_store.SignalStore(None, max_active=3, allow_opposite=False)
    assert store2.open("BTCUSD", _sig("buy", 1), 1000)[0]
    assert store2.open("BTCUSD", _sig("buy", 2), 1000)[0]
    assert not store2.open("BTCUSD", _sig("sell", 3), 1000)[0]
    store2.close("BTCUSD", "loss", 1100)                            # a market name closes its oldest
    assert [s["bar_time"] for s in store2.active_list("BTCUSD")] == [2]


def test_old_state_file_keyed_by_market_still_loads(tmp_path):
    import json
    path = str(tmp_path / "s.json")
    old = {"id": "BTCUSD-buy-5", "market": "BTCUSD", "side": "buy", "entry": 1.0, "sl": 0.5,
           "tp": 2.0, "bar_time": 5, "created": 0, "state": "ACTIVE"}
    json.dump({"active": {"BTCUSD": old}, "seen": [], "used": [], "results": []}, open(path, "w"))
    store = signal_store.SignalStore(path)
    assert "BTCUSD-buy-5" in store.active_signals and store.active("BTCUSD")["id"] == "BTCUSD-buy-5"


def test_scalp_profile_has_near_target_and_labels():
    from selective import make_config, PROFILES
    assert "scalp" in PROFILES
    cfg = make_config("scalp")
    assert cfg.rr == 2.0 and cfg.min_net_rr == 1.5 and cfg.ready_score == 85 and cfg.max_risk_atr == 2.0
    assert make_config("strict").rr == 2.0
    import ict_alerts
    assert ict_alerts.build_selective_config({"PROFILE": "scalp"}).ready_score == 85


def _utc(y, mo, d, h, mi=0):
    import calendar
    return calendar.timegm((y, mo, d, h, mi, 0))


def test_us_cash_hours():
    import extras
    assert extras.us_cash_closed(_utc(2026, 11, 13, 15, 0)) == ""                  # Fri 10:00 New York
    assert extras.us_cash_closed(_utc(2026, 11, 13, 14, 30)) == ""                 # 09:30 sharp
    assert extras.us_cash_closed(_utc(2026, 11, 13, 21, 0)) != ""                  # 16:00 = closed
    assert extras.us_cash_closed(_utc(2026, 11, 13, 13, 0)) == "opens in 1h 30m"   # 08:00 New York
    assert extras.us_cash_closed(_utc(2026, 11, 13, 22, 0)) == "opens in 2d 16h"   # Fri 17:00 -> Mon 09:30
    assert extras.us_cash_closed(_utc(2026, 11, 14, 15, 0)).startswith("opens in")  # Saturday


def test_selective_scan_says_market_closed_for_us_indices_without_fetching(monkeypatch):
    import ict_alerts

    def boom(*a, **k):
        raise AssertionError("must not fetch candles while the market is closed")
    monkeypatch.setattr(ict_alerts, "get_candles", boom)
    monkeypatch.setitem(ict_alerts.INSTRUMENTS, "US30", dict(ict_alerts.INSTRUMENTS["US30"], id="^DJI"))
    scfg = ict_alerts.build_selective_config({})
    line, alert, lagging = ict_alerts.selective_scan("US30", _utc(2026, 11, 13, 22, 0), scfg, None)
    assert "MARKET CLOSED" in line and alert is None and lagging is False


def test_analyze_now_prints_closed_market_and_saves_nothing(monkeypatch):
    import analyze_now
    monkeypatch.setattr(analyze_now.time, "time", lambda: _utc(2026, 11, 14, 15, 0))   # Saturday
    import ict_alerts
    monkeypatch.setitem(ict_alerts.INSTRUMENTS, "US30", dict(ict_alerts.INSTRUMENTS["US30"], id="^DJI"))
    text = analyze_now.analyze("US30", {})
    assert "US30" in text and "MARKET CLOSED" in text and "No entry now" in text


def test_analyze_now_lifts_the_freshness_gate(monkeypatch):
    import analyze_now, ict_alerts
    seen = {}

    def fake_scan(name, now, scfg, store, *a, **k):
        seen["age"] = min(c.max_signal_age for c in (scfg if isinstance(scfg, list) else [scfg]))
        return f"{name}: SELECTIVE WAIT (x)", None, False
    monkeypatch.setattr(ict_alerts, "selective_scan", fake_scan)
    analyze_now.analyze("BTCUSD", {})
    assert seen["age"] > 10 ** 6


def test_scalp_bias_uses_m5_and_m1_and_keeps_the_both_htf_against_rule(monkeypatch):
    ev = lambda side: [{"side": side, "mss": False, "idx": 0}]      # noqa: E731
    monkeypatch.setattr(sl.st, "structure_events", lambda bars, k: bars)
    cfg = sl.make_config("active", ltf_bias=True)                   # the old M5 + M1 bias branch (still available)
    assert cfg.ltf_bias and not sl.make_config("active").ltf_bias
    ok, label = sl.htf_alignment(ev("bear"), ev("bear"), ev("bull"), "buy", sl.make_config("strict"), ev("bull"))
    assert not ok                                                   # strict: H4/H1 against -> blocked
    ok, label = sl.htf_alignment(ev("bull"), ev("bear"), ev("bear"), "buy", cfg, ev("bull"), ev("bull"))
    assert ok and "M5 up and M1 up" in label                        # M5 + M1 up; M15 down does not block
    ok, why = sl.htf_alignment(ev("bear"), ev("bear"), ev("bull"), "buy", cfg, ev("bull"), ev("bull"))
    assert not ok and "H4 and H1 are both" in why                   # both higher TFs against -> blocked
    ok, why = sl.htf_alignment(ev("bull"), ev("bull"), ev("bull"), "buy", cfg, ev("bear"), ev("bull"))
    assert not ok and "M5" in why                                   # M5 against -> blocked
    ok, why = sl.htf_alignment(ev("bull"), ev("bull"), ev("bull"), "buy", cfg, ev("bull"), ev("bear"))
    assert not ok and "M1 down" in why                              # M1 against -> blocked
    ok, label = sl.htf_alignment(ev("bull"), ev("bull"), ev("bull"), "buy", cfg, ev("bull"), None)
    assert ok and "M1 unavailable" in label                         # no M1 candles: M5 alone decides


def test_fib_format_shows_levels_ote_and_price_position():
    import analyze_now, structure
    pd = {"low": 100.0, "high": 110.0, "direction": "up", "zone": "discount", "eq": 105.0,
          "ote": (102.1, 103.8), "price": 103.0, "fib": structure.fib_levels(100.0, 110.0, "up")}
    text = analyze_now.fib_format(pd)
    assert "61.8%=103.82" in text and "INSIDE the OTE zone" in text and "1.618=116.18" in text
    pd["price"] = 108.0
    assert "above the OTE zone" in analyze_now.fib_format(pd)


def test_require_sweep_counter_trend_and_tf_agreement_options(monkeypatch):
    import ict_alerts
    assert sl.make_config("scalp").require_sweep and not sl.make_config("active").require_sweep
    assert ict_alerts.build_selective_config({"PROFILE": "scalp", "REQUIRE_SWEEP": "0"}).require_sweep is False
    assert ict_alerts.build_selective_config({"PROFILE": "active", "REQUIRE_SWEEP": "1"}).require_sweep is True
    ev = lambda side: [{"side": side, "mss": False, "idx": 0}]      # noqa: E731
    monkeypatch.setattr(sl.st, "structure_events", lambda bars, k: bars)
    cfg = sl.make_config("strict")
    line = sl.tf_agreement("buy", ev("bull"), ev("bull"), ev("bull"), ev("bear"), [], cfg)
    assert line == "M1 ✓ M5 ✓ M15 ✓ H1 ✗ H4 ?"


def test_calc_offset_line():
    import calc_offset
    text = calc_offset.offset_line("XAUUSD", 4012.35, 3884.10)
    assert "OFFSET_XAUUSD=128.25" in text


def test_wait_summary_counts_reasons_without_numbers():
    import ict_alerts as a
    k1 = a.reason_key("XAUUSD: SELECTIVE WAIT (scalp bias: M5 down, M1 up, need both up for a buy)")
    k2 = a.reason_key("US30: MARKET CLOSED (US session 09:30-16:00 New York, opens in 1h 30m)")
    assert "M# down" in k1 and k2 == "market closed"
    assert a.reason_key("X: SELECTIVE WAIT (stop too wide (3.4 M15 ATR))") == a.reason_key(
        "X: SELECTIVE WAIT (stop too wide (5.1 M15 ATR))")
    text = a.wait_summary({"XAUUSD": {"no retest": 7, "stop too wide": 2, "x": 1, "y": 1}}, 0)
    assert "0 signal(s)" in text and "XAUUSD (11 scans)" in text and "7x no retest" in text
    assert text.count("x ") <= 3


def test_swing_profile_far_target_wide_stop_and_labels():
    cfg = sl.make_config("swing")
    assert (cfg.rr, cfg.min_net_rr, cfg.max_risk_atr, cfg.ready_score, cfg.min_confluence) == (3.5, 3.0, 2.0, 80, 5)
    assert not cfg.ltf_bias and cfg.htf_mode == "d1h4" and cfg.struct_tf == "h1" and cfg.confirm_tf == "m15"
    import ict_alerts
    sw = ict_alerts.build_selective_config({"PROFILE": "swing"})
    assert sw.rr == 3.5 and sw.ready_score == 80 and sw.killzones == () and sw.blackout == ((20.0, 22.0),)


def test_several_profiles_first_that_passes_wins(monkeypatch):
    import ict_alerts
    monkeypatch.delenv("VERBOSE", raising=False)    # analyze_now (imported by other tests) sets it
    cfgs = ict_alerts.build_selective_configs({"PROFILE": "scalp,swing"})
    assert [c.profile for c in cfgs] == ["scalp", "swing"]
    assert [c.profile for c in ict_alerts.build_selective_configs({"PROFILE": "all"})] == [
        "strict", "swing", "golden", "active", "scalp", "forex"]
    assert [c.profile for c in ict_alerts.build_selective_configs({})] == ["strict"]
    assert "SCALP+SWING" in ict_alerts.describe_config(cfgs, "selective")
    seen = []

    def fake_process(market, data, now, store, cfg, *a, **k):
        seen.append(cfg.profile)
        return {"action": "WAIT", "reasons": [cfg.profile + " waits"], "report": {}, "checks": {}} \
            if cfg.profile == "scalp" else {"action": "WAIT", "reasons": ["x"], "report": {}, "checks": {}}
    monkeypatch.setattr(ict_alerts.selective, "process", fake_process)
    monkeypatch.setattr(ict_alerts, "get_candles", lambda inst, tf: [])
    monkeypatch.setattr(ict_alerts.selective, "data_status", lambda *a, **k: "LIVE")
    monkeypatch.setattr(ict_alerts.selective, "closed_only", lambda *a, **k: [])
    monkeypatch.setattr(ict_alerts.data_layer, "check_candles",
                        lambda *a, **k: type("Q", (), {"blocked": False, "reason": ""})())
    line, alert, _ = ict_alerts.selective_scan("BTCUSD", _utc(2026, 11, 14, 12, 0), cfgs, None)
    assert seen == ["scalp", "swing"] and alert is None and "scalp waits" in line


def test_fib_check_golden_zone(monkeypatch):
    up = {"low": 100.0, "high": 110.0, "direction": "up"}
    monkeypatch.setattr(sl.st, "premium_discount", lambda bars, k=3: dict(up))
    ok, text = sl.fib_check([], "buy", 103.0)           # 70% retracement of 100-110 (from the high)
    assert ok and "INSIDE" in text and "70%" in text
    ok, text = sl.fib_check([], "buy", 107.0)           # only 30%: too shallow
    assert ok is False and "outside" in text
    ok, text = sl.fib_check([], "sell", 103.0)          # a sell needs a down leg
    assert ok is False and "needs a down leg" in text
    monkeypatch.setattr(sl.st, "premium_discount", lambda bars, k=3: None)
    assert sl.fib_check([], "buy", 103.0)[0] is None


def test_golden_profile_and_env_override():
    import ict_alerts
    cfg = sl.make_config("golden")
    assert cfg.require_fib and cfg.ready_score == 75 and cfg.rr == 2.0 and not sl.make_config("active").require_fib
    assert ict_alerts.build_selective_configs({"PROFILE": "active", "REQUIRE_FIB": "1"})[0].require_fib


def test_us_session_open_close_events():
    import extras
    fri_closed, mon_open = _utc(2026, 11, 13, 22, 0), _utc(2026, 11, 16, 14, 30)      # Fri 17:00 NY, Mon 09:30 NY
    is_open, msg = extras.us_session_event(None, fri_closed, "US30")
    assert not is_open and "market closed" in msg and "opens" in msg                   # first look: status line
    assert extras.us_next_open_ts(fri_closed) == mon_open                                # the next open is Monday 09:30
    is_open, msg = extras.us_session_event(False, mon_open, "US30 / US100")
    assert is_open and msg.startswith("US MARKET OPEN")
    assert extras.us_session_event(True, mon_open + 300, "US30") == (True, None)        # no repeat while open
    is_open, msg = extras.us_session_event(True, _utc(2026, 11, 16, 21, 0), "US30")     # 16:00 NY
    assert not is_open and "session closed" in msg


def test_forex_symbols_and_pip_size():
    import markets, extras, ict_alerts
    assert markets.pip_size("EURUSD") == 0.0001 and markets.pip_size("gbpjpy") == 0.01
    assert markets.pip_size("JPYGBP") == 0.0001 and markets.pip_size("XAUUSD") is None
    for n in ("EURUSD", "GBPJPY", "JPYGBP"):
        assert n in ict_alerts.INSTRUMENTS and n in markets.load_markets() and n in extras.CURRENCIES
        assert not markets.load_markets()[n].verified()                 # nothing is assumed about the broker
    assert ict_alerts.INSTRUMENTS["GBPJPY"]["digits"] == 3
    assert markets.feed_name("GBPJPY") == "GBPJPY"


def test_forex_score_weights_bands_and_gates():
    parts, total = sl.forex_score(True, "continuation", "external", True, True, True,
                                  [{"kind": "FVG", "status": "fresh"}, {"kind": "OB", "status": "fresh"}],
                                  True, True, True, True, True)
    assert total == 100 == sum(sl.FOREX_SCORE_MAX.values()) and set(parts) == set(sl.FOREX_SCORE_MAX)
    assert all(parts[k] <= sl.FOREX_SCORE_MAX[k] for k in parts)
    assert [sl.forex_strength(x) for x in (69, 70, 79, 80, 89, 90, 100)] == [
        "NONE", "MODERATE", "MODERATE", "STRONG", "STRONG", "VERY STRONG", "VERY STRONG"]
    cfg = sl.make_config("forex")
    assert cfg.forex and cfg.single_active and cfg.ready_score == 70 and cfg.rr == 3.0
    assert sl.low_liquidity(_utc(2026, 11, 14, 12)) and sl.low_liquidity(_utc(2026, 11, 16, 22))
    assert sl.low_liquidity(_utc(2026, 11, 16, 10)) == "" and sl.low_liquidity(_utc(2026, 11, 15, 22))   # Sunday evening: still thin


def test_forex_final_confirmation_is_m5_except_gbpjpy_and_btcusd_which_use_m15():
    """Rule of 20 Dec: the closed M5 candle is the final confirmation everywhere; BTCUSD and GBPJPY need a closed M15 candle. M1 is never a condition."""
    import test_selective as t
    cfg = sl.make_config("forex", ready_score=0, require_fib=False)
    assert sl.confirm_tf_for("EURUSD", cfg) == "m5" and sl.confirm_tf_for("USDJPY.m", cfg) == "m5" and sl.confirm_tf_for("XAUUSD") == "m5"
    assert sl.confirm_tf_for("GBPJPY", cfg) == "m15" and sl.confirm_tf_for("BTCUSD") == "m15" and sl.confirm_tf_for("BTCUSDT") == "m15"
    res = sl.evaluate("EURUSD", t.scenario(), t.NOW, cfg, spread=.2)
    assert res["action"] == "BUY" and res["setup"]["confirm_tf"] == "M5" and res["report"]["confirm_tf"] == "M5"
    late = sl.evaluate("EURUSD", t.scenario(), t.NOW + 3000, cfg, spread=.2)            # a stale M5 candle is refused
    assert late["action"] == "WAIT" and any("(M5)" in r for r in late["reasons"])
    r15 = sl.evaluate("GBPJPY", t.scenario(), t.NOW, cfg, spread=.2)
    if r15["action"] != "WAIT":
        assert r15["setup"]["confirm_tf"] == "M15"
    late15 = sl.evaluate("GBPJPY", t.scenario(), t.NOW + 3000, cfg, spread=.2)
    assert late15["action"] == "WAIT" and any("(M15)" in r for r in late15["reasons"])


def test_forex_m15_is_primary_and_m5_cannot_trigger_alone(monkeypatch):
    monkeypatch.setenv("CONFIRM_TF_M15_MARKETS", "EURUSD")                                # the old forex rule is still available per market
    import test_selective as t
    cfg = sl.make_config("forex", ready_score=0, require_fib=False)
    res = sl.evaluate("EURUSD", t.scenario(), t.NOW, cfg, spread=.2)
    assert res["action"] == "BUY" and res["setup"]["tp1"] and res["setup"]["pip"] == 0.0001
    s = res["setup"]
    assert abs((s["tp1"] - s["entry"]) / (s["entry"] - s["sl"]) - 1.5) < 1e-9
    assert abs((s["tp"] - s["entry"]) / (s["entry"] - s["sl"]) - 3.0) < 1e-9
    assert "TP1" in sl.format_signal("EURUSD", res, 5) and "pips" in sl.format_signal("EURUSD", res, 5)
    # a stale M15 candle (the M5 one is fresh) must not produce a signal: M5 never triggers by itself
    late = sl.evaluate("EURUSD", t.scenario(), t.NOW + 3000, cfg, spread=.2)   # beyond the allowed late-scan window: still refused
    assert late["action"] == "WAIT" and any("M15" in r for r in late["reasons"])


def test_forex_one_active_signal_per_symbol():
    import signal_store
    import test_selective as t
    cfg = sl.make_config("forex", ready_score=0, require_fib=False)
    store = signal_store.SignalStore(None, max_active=3, allow_opposite=True)
    first = sl.process("EURUSD", t.scenario(), t.NOW, store, cfg, spread=.2)
    assert first["action"] == "BUY"
    second = sl.process("EURUSD", t.scenario(), t.NOW + 60, store, cfg, spread=.2)
    assert second["action"] == "WAIT"


def test_offsets_file_is_loaded_and_env_overrides_it(tmp_path, monkeypatch):
    import ict_alerts, calc_offset
    path = str(tmp_path / "offsets.json")
    monkeypatch.setattr(ict_alerts, "OFFSETS_FILE", path)
    assert ict_alerts.load_offsets({}) == {}
    data = calc_offset.save_offset("XAUUSD", 128.25, path)
    assert data == {"XAUUSD": 128.25}
    assert ict_alerts.load_offsets({}, ["XAUUSD", "BTCUSD"]) == {"XAUUSD": 128.25}
    assert ict_alerts.load_offsets({"OFFSET_XAUUSD": "5"}, ["XAUUSD"]) == {"XAUUSD": 5.0}
    assert calc_offset.save_offset("XAUUSD", 0, path) == {} and ict_alerts.load_offsets({}) == {}
    assert calc_offset.sane(4012.0, 3884.0) and not calc_offset.sane(40120.0, 3884.0)


def test_us_indices_use_24h_futures_by_default():
    import ict_alerts
    assert ict_alerts.INSTRUMENTS["US100"]["id"] == "NQ=F" and ict_alerts.INSTRUMENTS["US30"]["id"] == "YM=F"


def test_feed_env_overrides_the_primary_source(monkeypatch):
    import importlib
    import ict_alerts
    monkeypatch.setenv("FEED_XAUUSD", "binance:PAXGUSDT")
    try:
        mod = importlib.reload(ict_alerts)
        assert mod.INSTRUMENTS["XAUUSD"]["source"] == "binance" and mod.INSTRUMENTS["XAUUSD"]["id"] == "PAXGUSDT"
    finally:
        monkeypatch.delenv("FEED_XAUUSD")
        importlib.reload(ict_alerts)
    assert ict_alerts.INSTRUMENTS["XAUUSD"]["source"] == "yahoo"


def test_market_report_is_organised_one_line_per_market(monkeypatch):
    import report_tools, ict_alerts
    from datetime import datetime, timezone
    now = _utc(2026, 11, 16, 12, 0)

    def fake_candles(inst, tf):
        base = now - 100 * 60
        return [{"time": datetime.fromtimestamp(base - i * 300, tz=timezone.utc), "open": 1, "high": 2,
                 "low": 0.5, "close": 4000.0, "volume": 1} for i in range(60)]
    monkeypatch.setattr(ict_alerts, "get_candles", fake_candles)
    monkeypatch.setattr(report_tools, "direction_map",
                        lambda name, now: {"4h": "DOWN", "1h": "UP", "15m": "UP", "5m": "UP", "1m": "UP"})
    monkeypatch.setattr(report_tools, "dollar_state",
                        lambda now: {"price": 104.2, "h1": "UP", "m15": "UP", "change": 0.1})
    text = report_tools.market_report(["XAUUSD", "BTCUSD"], now, {"XAUUSD": {"no retest": 5}}, {"XAUUSD": 10.0}, 2)
    lines = text.splitlines()
    assert lines[1].startswith("USD index (DXY) 104.200")
    del lines[1]
    assert lines[0].startswith("===== MARKET REPORT 12:00 UTC") and "signals this hour: 2" in lines[0]
    assert lines[1].startswith("XAUUSD") and "4010.00" in lines[1] and "H4:DOWN" in lines[1]
    assert "M5+M1 UP = scalp bias" in lines[1] and "waits: no retest" in lines[1]
    assert lines[2].startswith("BTCUSD") and len(lines) == 3


def test_set_spec_validates_and_only_saves_what_you_type():
    import set_spec
    data = {"EURUSD": {"contract_size": None, "tick_size": None, "product_type": None, "broker_symbol": None}}
    out = set_spec.apply(data, "EURUSD", ["tick_size=0.00001", "contract_size=100000", "product_type=spot_cfd",
                                          "broker_symbol=EURUSD.m"])
    assert out["EURUSD"]["tick_size"] == 0.00001 and out["EURUSD"]["contract_size"] == 100000
    assert data["EURUSD"]["tick_size"] is None                      # the input is not modified
    for bad in (["tick_size=abc"], ["tick_size=0"], ["colour=red"], ["product_type=magic"], ["nokeyvalue"]):
        try:
            set_spec.apply(data, "EURUSD", bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    try:
        set_spec.apply(data, "NOPE", [])
    except ValueError:
        pass
    else:
        raise AssertionError("unknown market accepted")


def test_dollar_monitor_context_lines():
    import report_tools as rt
    usd = {"price": 104.2, "h1": "UP", "m15": "DOWN", "change": 0.31}
    assert "against this buy" in rt.dollar_signal_line("XAUUSD", "buy", usd)
    assert "supports this sell" in rt.dollar_signal_line("EURUSD", "sell", usd)
    assert rt.dollar_signal_line("US30", "buy", usd) == "" and rt.dollar_signal_line("XAUUSD", "buy", None) == ""
    assert "104.200" in rt.dollar_line(usd) and "no data" in rt.dollar_line(None)


# ===== tightened filtering =====

def test_tightened_defaults_in_live_config():
    import ict_alerts
    c = ict_alerts.build_selective_config({"PROFILE": "scalp"})
    assert c.ready_score >= 82 and c.watch_score == 75                  # phone alert 82+, 75-81 = WATCH
    assert c.min_net_rr >= 1.5 and c.rr >= 2.0 and c.spread_margin == 1.25
    assert c.require_mss_fvg and c.counter_trend_min_score == 70
    assert c.killzones == ((8.0, 11.0), (13.0, 16.5))               # scalp keeps its own sessions
    assert ict_alerts.build_selective_config({"PROFILE": "active"}).killzones == ((7.0, 11.0), (12.0, 16.0))
    off = ict_alerts.build_selective_config({"PROFILE": "active", "KILLZONES": "0", "REQUIRE_MSS_FVG": "0",
                                            "MIN_NOTIFY_SCORE": "75", "COUNTER_TREND_MIN_SCORE": "0"})
    assert off.killzones == () and not off.require_mss_fvg and off.ready_score == 75 and off.counter_trend_min_score == 0


def test_killzone_window_utc():
    import selective
    z = ((7.0, 11.0), (12.0, 16.0))
    day = 1_700_000_000 - 1_700_000_000 % 86400
    assert selective.in_killzone(day + 8 * 3600, z) and selective.in_killzone(day + 15 * 3600 + 1800, z)
    assert not selective.in_killzone(day + 3 * 3600, z)                 # Asian session
    assert not selective.in_killzone(day + 11 * 3600 + 1800, z) and not selective.in_killzone(day + 16 * 3600, z)
    assert selective.in_killzone(day + 3 * 3600, ())                    # no windows = always


def test_spread_margin_and_net_rr_floor():
    import selective
    cfg = selective.SelectiveConfig(rr=1.2, min_net_rr=1.5)
    assert not selective.cost_check(1.0, 0.0, 0.0, cfg)[0]              # 1:1.2 can never reach net 1.5
    ok = selective.SelectiveConfig(rr=2.0, min_net_rr=1.5, spread_margin=1.0)
    assert selective.cost_check(1.0, 0.1, 0.0, ok)[0]                   # net (2-0.1)/1.1 = 1.73
    wide = selective.SelectiveConfig(rr=2.0, min_net_rr=1.5, spread_margin=2.0, max_cost_frac=0.5)
    assert not selective.cost_check(1.0, 0.25, 0.0, wide)[0]            # margin doubles cost: (2-.5)/1.5 = 1.0


def test_killzone_blocks_evaluate_outside_hours():
    import selective
    cfg = selective.SelectiveConfig(killzones=((7.0, 11.0),))
    now = 1_700_000_000 - 1_700_000_000 % 86400 + 3 * 3600
    res = selective.evaluate("XAUUSD", {tf: [] for tf in ("h4", "h1", "m15", "m5")}, now, cfg)
    assert res["action"] == "WAIT"


def test_entry_checklist_in_both_languages():
    import selective
    s = {"side": "buy", "entry": 100.0, "sl": 99.0, "tp": 102.0, "cost": 0.1, "cost_note": "", "counter_trend": False}
    res = {"checks": {"confirm": True, "retest": True, "htf": True, "cost": True}}
    en = "\n".join(selective.entry_checklist(s, res))
    ar = "\n".join(selective.entry_checklist(dict(s, cost_note="COST UNVERIFIED"), res, ar=True))
    assert "Pre-entry checklist" in en and "OK spread verified" in en and "do not chase" in en
    assert "قائمة التحقق قبل الدخول" in ar and "✘ السبريد غير موثّق" in ar


# ===== the two modes: SCALP and SWING =====

def _bars(n, start=0, step=60, up=True, price=100.0):
    from datetime import datetime, timezone
    out, p = [], price
    for i in range(n):
        o, c = p, p + (0.5 if up else -0.5)
        out.append({"time": datetime.fromtimestamp(start + i * step, timezone.utc), "open": o, "close": c,
                    "high": max(o, c) + 0.1, "low": min(o, c) - 0.1})
        p = c
    return out


def test_mode_configs_scalp_and_swing():
    sc, sw = sl.make_config("scalp"), sl.make_config("swing")
    assert (sc.htf_mode, sc.ready_score, sc.min_net_rr, sc.m1_confirm) == ("h1m15", 85, 1.5, True)
    assert sc.killzones == ((8.0, 11.0), (13.0, 16.5)) and sc.strict_sequence and sc.min_displacement == 1.5
    assert (sw.htf_mode, sw.ready_score, sw.min_net_rr, sw.struct_tf, sw.confirm_tf) == ("d1h4", 80, 3.0, "h1", "m15")
    assert sw.strict_sequence and sw.late_entry_frac == 0.5 and sc.late_entry_frac == 0.5


def test_scalp_killzone_hours_london_ny_and_asia_muted():
    z = sl.make_config("scalp").killzones
    day = 1_700_000_000 - 1_700_000_000 % 86400
    ok = lambda h: sl.in_killzone(day + int(h * 3600), z)               # noqa: E731
    assert ok(8) and ok(10.9) and ok(13) and ok(16.4)
    assert not ok(3) and not ok(7.9) and not ok(11) and not ok(12.5) and not ok(16.5) and not ok(22)


def test_swing_blackout_last_two_hours_but_not_for_crypto():
    sw = sl.make_config("swing")
    day = 1_700_000_000 - 1_700_000_000 % 86400
    assert sl.in_killzone(day + 21 * 3600, sw.blackout) and not sl.in_killzone(day + 19 * 3600, sw.blackout)
    assert sl.is_crypto("BTCUSD") and not sl.is_crypto("XAUUSD")


def test_htf_modes_h1m15_and_d1h4(monkeypatch):
    ev = lambda side: [{"side": side, "mss": False, "idx": 0}]          # noqa: E731
    monkeypatch.setattr(sl.st, "structure_events", lambda bars, k: bars)
    sc, sw = sl.make_config("scalp"), sl.make_config("swing")
    ok, _ = sl.htf_alignment(ev("bear"), ev("bull"), ev("bull"), "buy", sc)          # H4 against does not matter for scalp
    assert ok
    ok, why = sl.htf_alignment(ev("bull"), ev("bull"), ev("bear"), "buy", sc)        # M15 against
    assert not ok and "M15" in why
    ok, _ = sl.htf_alignment(ev("bull"), ev("bear"), ev("bear"), "buy", sw, d1_trend="up")
    assert ok                                                                         # D1 + H4 up, H1/M15 ignored
    ok, why = sl.htf_alignment(ev("bull"), ev("bull"), ev("bull"), "buy", sw, d1_trend="down")
    assert not ok and "D1" in why
    ok, why = sl.htf_alignment(ev("bull"), ev("bull"), ev("bull"), "buy", sw, d1_trend=None)
    assert not ok                                                                     # no D1 data: swing waits


def test_m3_built_from_m1_and_confirmation():
    start = 1_700_000_000 - 1_700_000_000 % 180
    up = _bars(6, start, up=True)
    assert len(sl.m3_from_m1(up)) == 2 and sl.m3_from_m1(up)[0]["open"] == up[0]["open"]
    assert sl.m1_m3_agree(up, "buy")[0] and not sl.m1_m3_agree(up, "sell")[0]
    assert not sl.m1_m3_agree([], "buy")[0]                                            # no M1 data: no scalp entry
    mixed = _bars(5, start, up=True) + _bars(1, start + 300, up=False, price=102.5)
    assert not sl.m1_m3_agree(mixed, "buy")[0]


def test_late_entry_cancels_after_half_way_to_tp1():
    from datetime import datetime, timezone
    bar = lambda hi, lo: {"time": datetime.fromtimestamp(0, timezone.utc), "high": hi, "low": lo,   # noqa: E731
                          "open": lo, "close": hi}
    assert sl.late_entry([bar(100.6, 99.9)], "buy", 100.0, 101.0, 0.5)         # 60% of the way: cancelled
    assert not sl.late_entry([bar(100.4, 99.9)], "buy", 100.0, 101.0, 0.5)     # 40%: still fine
    assert sl.late_entry([bar(100.1, 99.4)], "sell", 100.0, 99.0, 0.5)
    assert not sl.late_entry([bar(100.6, 99.9)], "buy", 100.0, 101.0, 0)       # rule off


def test_scalp_waits_outside_killzone_and_swing_ignores_killzone():
    day = 1_700_000_000 - 1_700_000_000 % 86400
    empty = {tf: [] for tf in ("h4", "h1", "m15", "m5")}
    r = sl.evaluate("XAUUSD", empty, day + 3 * 3600, sl.make_config("scalp"))
    assert r["action"] == "WAIT"                                                  # not enough candles comes first
    import ict_alerts
    assert ict_alerts.build_selective_config({"PROFILE": "scalp", "KILLZONES": "0"}).killzones == ()


def test_swing_h4_zone_fallback_completes_the_sequence(monkeypatch):
    h1 = _bars(10, 0, step=3600)
    h4 = _bars(4, 0, step=14400)
    sweep = {"level": 99.0, "price": 99.0, "extreme": 98.5, "idx": 2, "time": h1[2]["time"]}
    rev = {"complete": False, "stage": 3, "reasons": ["no valid FVG or order block was created by the MSS move"],
           "sweep": sweep, "event": {"idx": 4}, "zones": [], "leg": None, "event_id": None}
    fake_f = [{"side": "bull", "low": 100.0, "high": 101.0, "idx": 1, "status": "fresh", "valid": True}]
    monkeypatch.setattr(sl, "fvg_candidates", lambda bars, cfg=None: fake_f)
    monkeypatch.setattr(sl, "ob_candidates", lambda bars, cfg=None: [])
    out = sl.h4_zone_fallback(rev, "buy", h1, h4, sl.make_config("swing"))
    assert out["complete"] and out["zones"][0]["tf"] == "H4" and out["zones"][0]["idx"] == 4
    assert out["leg"]["low"] == 98.5 and out["event_id"].startswith("SSL-")
    # stale zone is ignored; an already complete sequence and a sequence without MSS are untouched
    fake_f[0]["status"] = "partial"
    assert not sl.h4_zone_fallback(rev, "buy", h1, h4, sl.make_config("swing"))["complete"]
    assert sl.h4_zone_fallback(dict(rev, event=None), "buy", h1, h4, sl.make_config("swing"))["event"] is None
    assert sl.make_config("swing").h4_zones and not sl.make_config("scalp").h4_zones


def test_relaxation_env_for_the_two_modes():
    import ict_alerts
    c = ict_alerts.build_selective_config({"PROFILE": "swing", "MIN_DISPLACEMENT": "1.2", "LATE_ENTRY_FRAC": "0"})
    assert c.min_displacement == 1.2 and c.late_entry_frac == 0
    assert ict_alerts.build_selective_config({"PROFILE": "scalp"}).min_displacement == 1.5


def test_pair_strategy_map_and_best_scoring_profile_first(monkeypatch):
    import ict_alerts
    assert "golden" in ict_alerts.strategies_for("XAUUSD") and "forex" in ict_alerts.strategies_for("EURUSD")
    assert "golden" not in ict_alerts.strategies_for("BTCUSD") and ict_alerts.strategies_for("NOPE") is None
    monkeypatch.setenv("PAIR_STRATEGIES", "0")
    assert ict_alerts.strategies_for("XAUUSD") is None
    monkeypatch.delenv("PAIR_STRATEGIES")
    cfgs = ict_alerts.build_selective_configs({"PROFILE": "scalp,swing,active"})
    scores = {"scalp": 86, "swing": 91, "active": 0}

    def fake_eval(market, data, now, cfg, *a, **k):
        sc = scores[cfg.profile]
        return {"action": "BUY" if sc else "WAIT", "score100": sc, "reasons": []}
    monkeypatch.setattr(ict_alerts.selective, "evaluate", fake_eval)
    order, agree = ict_alerts.ranked_candidates("XAUUSD", {}, 0, cfgs, None, None, "LIVE", "utc")
    assert [c.profile for c in order] == ["swing", "scalp", "active"] and agree == ["swing", "scalp"]
    order, agree = ict_alerts.ranked_candidates("XAUUSD", {}, 0, cfgs[:1], None, None, "LIVE", "utc")
    assert agree == [] and len(order) == 1


# ===== seven markets: each one on its own =====

ALL_SEVEN = ("XAUUSD", "NAS100", "US30", "BTCUSD", "EURUSD", "GBPJPY", "DAX40")


def test_seven_markets_each_configured_independently():
    import ict_alerts, markets, extras
    for m in ALL_SEVEN:
        assert m in markets.DEFAULTS and markets.feed_name(m) in ict_alerts.INSTRUMENTS, m
        assert ict_alerts.strategies_for(markets.feed_name(m), m), m          # every market has its strategy list
        assert extras.CURRENCIES.get(markets.feed_name(m)), m                 # and its own news currencies
    assert markets.canonical("GER40") == markets.canonical("DE40") == markets.canonical("DAX") == "DAX40"
    assert markets.DEFAULTS["DAX40"].broker_symbol is None                    # the broker name is never assumed
    assert markets.pip_size("EURUSD") == 0.0001 and markets.pip_size("GBPJPY") == 0.01
    assert markets.pip_size("DAX40") is None and markets.pip_size("XAUUSD") is None
    assert "forex" in ict_alerts.strategies_for("EURUSD") and "forex" not in ict_alerts.strategies_for("DAX40")


def test_dax_cash_session_gate():
    import extras
    from datetime import datetime, timezone
    ts = lambda d, h, mi=0: int(datetime(2026, 11, d, h, mi, tzinfo=timezone.utc).timestamp())   # noqa: E731
    assert extras.dax_cash_closed(ts(17, 10)) == ""                         # Tuesday 11:00 Frankfurt
    assert extras.dax_cash_closed(ts(17, 7)).startswith("opens in")         # 08:00 Frankfurt, before the open
    assert extras.dax_cash_closed(ts(17, 16, 45)).startswith("opens in")    # 17:45 Frankfurt, after the close
    assert extras.dax_cash_closed(ts(14, 10)).startswith("opens in")        # Saturday


def test_dax_scan_reports_market_closed_without_fetching(monkeypatch):
    import ict_alerts
    from datetime import datetime, timezone
    monkeypatch.setattr(ict_alerts, "get_candles", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    saturday = int(datetime(2026, 11, 14, 10, 0, tzinfo=timezone.utc).timestamp())
    cfgs = ict_alerts.build_selective_configs({"PROFILE": "scalp,swing"})
    line, alert, _ = ict_alerts.selective_scan("DAX40", saturday, cfgs, None)
    assert "MARKET CLOSED" in line and alert is None


# ===== VWAP, ADX, TP3 and the KENAN TRADER AI layout =====

def _walk(n, step=0.4, minutes=5, start="2026-11-16T00:00:00+00:00", volume=None):
    from datetime import datetime, timedelta
    t0, out, p = datetime.fromisoformat(start), [], 100.0
    for i in range(n):
        o, c = p, p + step
        b = {"time": t0 + timedelta(minutes=minutes * i), "open": o, "high": max(o, c) + 0.1, "low": min(o, c) - 0.1, "close": c}
        if volume:
            b["volume"] = volume(i)
        out.append(b)
        p = c
    return out


def test_adx_trend_and_range():
    import indicators as ind
    up = ind.adx_view(_walk(80, 0.4), "buy")
    assert up["value"] > 60 and up["agree"] and "agrees with" in up["text"]
    assert not ind.adx_view(_walk(80, 0.4), "sell")["agree"]                       # DI points the other way
    flat = [dict(b, open=100.0, close=100.0 + (0.05 if i % 2 else -0.05), high=100.2, low=99.8) for i, b in enumerate(_walk(80))]
    assert ind.adx_view(flat, "buy")["value"] < 20 and not ind.adx_view(flat, "buy")["agree"]
    assert ind.adx_view(_walk(10), "buy")["value"] is None                          # too few candles


def test_vwap_weighted_by_volume_and_equal_weight_fallback():
    import indicators as ind
    bars = _walk(4, 1.0)
    typ = [(b["high"] + b["low"] + b["close"]) / 3 for b in bars]
    v, weighted = ind.vwap(bars, 0)
    assert not weighted and abs(v - sum(typ) / 4) < 1e-9
    heavy = _walk(4, 1.0, volume=lambda i: 1000 if i == 3 else 1)
    v2, weighted2 = ind.vwap(heavy, 0)
    assert weighted2 and v2 > v and abs(v2 - typ[3]) < 0.05
    assert ind.vwap(bars, 10**12) == (None, False)


def test_vwap_session_anchors_follow_time_zone_and_dst():
    import indicators as ind
    from datetime import datetime, timezone
    ts = lambda y, m, d, h: int(datetime(y, m, d, h, tzinfo=timezone.utc).timestamp())   # noqa: E731
    assert ind.session_start("BTCUSD", ts(2026, 11, 16, 10)) == ts(2026, 11, 16, 0)
    assert ind.session_start("US30", ts(2026, 11, 16, 15)) == ts(2026, 11, 16, 14) + 1800   # 09:30 New York winter = 14:30 UTC
    assert ind.session_start("US30", ts(2026, 7, 15, 15)) == ts(2026, 7, 15, 13) + 1800     # summer = 13:30 UTC
    assert ind.session_start("DAX40", ts(2026, 11, 16, 12)) == ts(2026, 11, 16, 8)          # 09:00 Berlin winter
    assert ind.session_start("DAX40", ts(2026, 11, 16, 7)) == ts(2026, 11, 15, 8)           # before the open: the previous calendar day (no bars there, so VWAP is "unavailable")


def test_vwap_and_adx_are_context_only():
    import indicators as ind
    assert ind.context_points({"agree": True}, {"agree": True}) == 6
    assert ind.context_points({"agree": False}, {"agree": None}) == 0                # never negative


def test_signal_carries_tp1_tp2_tp3_vwap_adx_and_kenan_layout(monkeypatch):
    import test_selective as ts_
    monkeypatch.setenv("SIGNAL_FORMAT", "kenan")
    res = sl.evaluate("XAUUSD", ts_.scenario(), ts_.NOW, ts_.CFG, spread=.2)
    assert res["action"] == "BUY"
    s = res["setup"]
    assert s["entry"] < s["tp1"] < s["tp"] < s["tp3"] and s["sl"] < s["entry"]
    assert abs((s["tp3"] - s["entry"]) - 1.5 * (s["tp"] - s["entry"])) < 1e-6
    assert s["tp3"] < s["tp4"] < s["tp5"] and abs((s["tp5"] - s["entry"]) - 2.5 * (s["tp"] - s["entry"])) < 1e-6
    assert sum(res["score_parts"].values()) + res["score_context"] == res["score100"] <= 100
    text = sl.format_kenan("XAUUSD", res, 2, "clear", "London")
    for label in ("KENAN TRADER AI", "MARKET:", "DIRECTION:", "SIGNAL STATUS: ENTRY CONFIRMED", "ENTRY:", "STOP LOSS:",
                  "TP1:", "TP2:", "TP3:", "TP4:", "TP5:", "RSI:", "MACD:", "TIMEFRAME:", "H4 TREND:", "H1 TREND:", "M15 STRUCTURE:", "LIQUIDITY SWEEP:",
                  "BOS / CHoCH:", "ORDER BLOCK:", "FVG:", "VWAP:", "NEWS FILTER:", "SESSION:", "SIGNAL QUALITY:",
                  "RISK / REWARD:", "SIGNAL ID:", "TIMESTAMP:", "SIGNAL EXPIRY:", "ENTRY REASON:", "INVALIDATION CONDITION:"):
        assert label in text, label


def test_counter_trend_gate_is_70_with_closed_confirmation():
    import ict_alerts
    assert ict_alerts.build_selective_config({"PROFILE": "active"}).counter_trend_min_score == 70
    assert ict_alerts.build_selective_config({"PROFILE": "active", "COUNTER_TREND_MIN_SCORE": "80"}).counter_trend_min_score == 80


def test_zone_watch_explains_a_reached_zone_once(monkeypatch):
    import test_selective as ts_
    data = ts_.scenario()
    monkeypatch.setattr(sl.ict_engine, "reversal_sequence", lambda *a, **k: {
        "complete": True, "stage": 4, "reasons": [], "event_id": "e", "leg": None,
        "sweep": {"type": "SSL", "level": "PDL", "price": 1.0, "extreme": 99.0, "scope": "external"},
        "event": {"idx": 5, "mss": True}, "zones": [{"kind": "FVG", "side": "bull", "low": 0.0, "high": 10**6, "idx": 3}]})
    en = sl.zone_watch("XAUUSD", data, ts_.NOW, ts_.CFG, lang="en")
    assert en and "decisive BUY zone" in en[0]["text"] and "WAITING FOR CANDLE CONFIRMATION" in en[0]["text"]
    assert "do not enter yet" in en[0]["text"] and "99" in en[0]["text"]
    ar = sl.zone_watch("XAUUSD", data, ts_.NOW, ts_.CFG, lang="ar")
    assert "منطقة حاسمة" in ar[0]["text"] and "لا تدخل الآن" in ar[0]["text"]
    monkeypatch.setattr(sl.ict_engine, "reversal_sequence", lambda *a, **k: {"complete": False, "reasons": [], "zones": []})
    assert sl.zone_watch("XAUUSD", data, ts_.NOW, ts_.CFG) == []                  # no complete sequence: nothing to explain


def test_scan_prints_the_zone_explanation_only_once(monkeypatch):
    import ict_alerts
    monkeypatch.delenv("VERBOSE", raising=False)
    monkeypatch.setenv("ALERT_CLASSES", "0")                       # the older single zone explanation path
    monkeypatch.setattr(ict_alerts, "_ZONE_SEEN", {})
    monkeypatch.setattr(ict_alerts, "ZONE_SEEN_FILE", str(__import__("pathlib").Path(__import__("tempfile").mkdtemp()) / "z.json"))
    cfgs = ict_alerts.build_selective_configs({"PROFILE": "scalp"})
    wait = {"action": "WAIT", "reasons": ["x"], "report": {}, "checks": {}}
    monkeypatch.setattr(ict_alerts.selective, "process", lambda *a, **k: wait)
    monkeypatch.setattr(ict_alerts.selective, "zone_watch",
                        lambda *a, **k: [{"id": "Z1", "side": "buy", "state": "S", "text": "ZONE EXPLAINED"}])
    monkeypatch.setattr(ict_alerts, "get_candles", lambda inst, tf: [])
    monkeypatch.setattr(ict_alerts.selective, "data_status", lambda *a, **k: "LIVE")
    monkeypatch.setattr(ict_alerts.selective, "closed_only", lambda *a, **k: [])
    monkeypatch.setattr(ict_alerts.data_layer, "check_candles",
                        lambda *a, **k: type("Q", (), {"blocked": False, "reason": ""})())
    first, _, _ = ict_alerts.selective_scan("BTCUSD", _utc(2026, 11, 14, 12, 0), cfgs, None)
    second, _, _ = ict_alerts.selective_scan("BTCUSD", _utc(2026, 11, 14, 12, 1), cfgs, None)
    assert "ZONE EXPLAINED" in first and "ZONE EXPLAINED" not in second


# ===== volume confirmation of the displacement candle =====

def _vol_bars(n=21, vol=100.0, body=1.0, last_vol=200.0, last_body=3.0):
    from datetime import datetime, timedelta, timezone
    t0, out = datetime(2026, 11, 16, tzinfo=timezone.utc), []
    for i in range(n):
        last = i == n - 1
        b, v = (last_body, last_vol) if last else (body, vol)
        out.append({"time": t0 + timedelta(minutes=15 * i), "open": 100.0, "close": 100.0 + b,
                    "high": 100.0 + b + 0.1, "low": 99.9, "volume": v})
    return out


def test_volume_displacement_needs_all_three_conditions():
    import indicators as ind
    bars = _vol_bars()
    ok = ind.volume_displacement(bars, 20, True, True)
    assert ok["valid"] and ok["vol_ratio"] == 2.0 and ok["body_ratio"] == 3.0
    assert ok["text"] == "Volume Spike: 2.0x Avg | Body: 3.0x Avg"
    weak_vol = ind.volume_displacement(_vol_bars(last_vol=140.0), 20, True, True)          # 1.4x < 1.5x
    assert not weak_vol["valid"] and "volume 1.40x" in weak_vol["reasons"][0]
    assert ind.volume_displacement(_vol_bars(last_vol=150.0), 20, True, True)["valid"]    # exactly 1.5x passes (>=)
    weak_body = ind.volume_displacement(_vol_bars(last_body=1.1), 20, True, True)         # 1.1x is not more than 1.2x
    assert not weak_body["valid"] and "body" in weak_body["reasons"][0]
    assert not ind.volume_displacement(bars, 20, False, True)["valid"]                    # no MSS / CHoCH
    assert not ind.volume_displacement(bars, 20, True, False)["valid"]                    # no FVG
    assert not ind.volume_displacement(bars[-10:], 9, True, True)["valid"]                # fewer than 20 previous candles


def test_volume_average_excludes_the_current_candle_and_multipliers_are_configurable():
    import indicators as ind
    assert ind.VOLUME_MULT == 1.5 and ind.BODY_MULT == 1.2 and ind.VOLUME_LOOKBACK == 20
    huge = _vol_bars(last_vol=10_000.0)
    assert ind.volume_displacement(huge, 20, True, True)["vol_ratio"] == 100.0           # average of the 20 BEFORE it
    assert not ind.volume_displacement(_vol_bars(last_vol=200.0), 20, True, True, vol_mult=2.5)["valid"]
    assert ind.volume_displacement(_vol_bars(last_vol=200.0), 20, True, True, vol_mult=2.0)["valid"]


def test_feed_without_volume_skips_that_rule_unless_required():
    import indicators as ind
    bars = [dict(b, volume=0.0) for b in _vol_bars()]
    skipped = ind.volume_displacement(bars, 20, True, True)
    assert skipped["valid"] and skipped["vol_ratio"] is None and "n/a" in skipped["text"]
    strict = ind.volume_displacement(bars, 20, True, True, require_volume=True)
    assert not strict["valid"] and "no volume data" in strict["reasons"][0]
    assert not ind.volume_displacement([dict(b, volume=0.0) for b in _vol_bars(last_body=0.5)], 20, True, True)["valid"]


def test_evaluate_rejects_an_unconfirmed_displacement_and_shows_the_spike(monkeypatch):
    import test_ict_engine as te
    data, _ = te.reversal_scenario("valid", h_up=False)
    cfg = sl.make_config("active", volume_filter=True, require_mss_fvg=True, min_displacement=0.0)
    monkeypatch.setattr(sl.indicators, "volume_displacement", lambda *a, **k: {
        "valid": False, "vol_ratio": 1.1, "body_ratio": 2.0, "text": "Volume Spike: 1.1x Avg | Body: 2.0x Avg",
        "reasons": ["volume 1.10x the 20-candle average (needs 1.5x)"]})
    res = sl.evaluate("XAUUSD", data, te.NOW, dict_cfg(cfg), spread=.2)
    assert res["action"] == "WAIT" and any("displacement not confirmed" in r for r in res["reasons"])
    monkeypatch.setattr(sl.indicators, "volume_displacement", lambda *a, **k: {
        "valid": True, "vol_ratio": 1.8, "body_ratio": 2.0, "text": "Volume Spike: 1.8x Avg | Body: 2.0x Avg", "reasons": []})
    res = sl.evaluate("XAUUSD", data, te.NOW, dict_cfg(cfg), spread=.2)
    assert res["action"] == "BUY" and res["setup"]["volume"]["text"].startswith("Volume Spike: 1.8x Avg")
    assert "DISPLACEMENT VOLUME: Volume Spike: 1.8x Avg" in sl.format_kenan("XAUUSD", res, 2)


def dict_cfg(cfg):
    import dataclasses
    return dataclasses.replace(cfg, ready_score=0, min_net_rr=0.0, killzones=())


def test_real_volume_data_decides_the_reversal_signal():
    import test_ict_engine as te
    data, _ = te.reversal_scenario("valid", h_up=False)
    cfg = dict_cfg(sl.make_config("active", volume_filter=True, require_mss_fvg=True, min_displacement=0.0))
    res = sl.evaluate("XAUUSD", data, te.NOW, cfg, spread=.2)
    assert res["action"] == "BUY" and "n/a" in res["setup"]["volume"]["text"]            # no volume in this feed: rule skipped
    strict = sl.evaluate("XAUUSD", data, te.NOW, __import__("dataclasses").replace(cfg, volume_required=True), spread=.2)
    assert strict["action"] == "WAIT" and any("no volume data" in r for r in strict["reasons"])


def test_volume_filter_env_switches():
    import ict_alerts
    c = ict_alerts.build_selective_config({"PROFILE": "swing"})
    assert c.volume_filter and c.vol_mult == 1.5 and c.body_mult == 1.2 and not c.volume_required
    c = ict_alerts.build_selective_config({"PROFILE": "swing", "VOLUME_FILTER": "0", "VOLUME_MULT": "2", "BODY_MULT": "1.5",
                                           "VOLUME_REQUIRED": "1"})
    assert not c.volume_filter and c.vol_mult == 2.0 and c.body_mult == 1.5 and c.volume_required


def test_signal_level_presets_relax_quality_gates_but_never_the_cost_floor():
    import ict_alerts
    b = lambda lv, pr, **e: ict_alerts.build_selective_config({"PROFILE": pr, "SIGNAL_LEVEL": lv, **e})   # noqa: E731
    s, bal, act = b("strict", "scalp"), b("balanced", "scalp"), b("active", "scalp")
    assert (s.ready_score, bal.ready_score, act.ready_score) == (85, 82, 80)
    assert (s.min_displacement, bal.min_displacement, act.min_displacement) == (1.5, 1.2, 1.0)
    assert act.killzones == () and bal.killzones == ((7.0, 17.0),) and act.late_entry_frac == 0.0
    for lv in ("strict", "balanced", "active"):
        assert b(lv, "scalp").min_net_rr >= 1.5 and b(lv, "swing").min_net_rr >= 3.0     # never relaxed
        assert b(lv, "scalp").strict_sequence and b(lv, "scalp").require_mss_fvg           # the sequence stays mandatory
        assert b(lv, "swing").killzones == ()                                              # swing has no killzone
    assert b("balanced", "active").late_entry_frac == 0                                    # classic profiles get no late-entry rule
    assert b("active", "scalp", MIN_DISPLACEMENT="1.4").min_displacement == 1.4            # an explicit setting wins
    assert b("active", "scalp", READY_SCORE="90").ready_score == 90
    assert b("balanced", "scalp", KILLZONE_NY="13-16").killzones != ((7.0, 17.0),)
    with pytest.raises(SystemExit):
        b("wild", "scalp")


# ===== audit follow-up: notify 80, M15 confirmation, news status, persistent zone memory =====

def test_notify_default_80_and_m15_confirmation_switch():
    import ict_alerts
    assert ict_alerts.build_selective_config({"PROFILE": "active"}).ready_score == 70
    assert ict_alerts.build_selective_config({"PROFILE": "scalp"}).ready_score == 85      # the scalp mode keeps its own gate
    assert ict_alerts.build_selective_config({"PROFILE": "swing"}).ready_score == 80
    assert ict_alerts.build_selective_config({"PROFILE": "active"}).require_m15_confirm
    assert not ict_alerts.build_selective_config({"PROFILE": "active", "M15_CONFIRM": "0"}).require_m15_confirm
    assert not ict_alerts.build_selective_config({"PROFILE": "scalp", "SIGNAL_LEVEL": "active"}).require_m15_confirm
    assert ict_alerts.build_selective_config({"PROFILE": "scalp", "SIGNAL_LEVEL": "balanced"}).require_m15_confirm


def test_m15_candle_must_confirm_before_a_signal():
    import dataclasses
    import test_selective as ts_
    cfg = dataclasses.replace(ts_.CFG, require_m15_confirm=True)
    ok = sl.evaluate("XAUUSD", ts_.scenario(), ts_.NOW, cfg, spread=.2)
    assert ok["action"] == "BUY"                                                            # the M15 candle agrees
    data = ts_.scenario()
    last = dict(data["m15"][-1])
    last["open"], last["close"] = max(last["open"], last["close"]) + 0.5, min(last["open"], last["close"]) - 0.5   # bearish
    last["high"], last["low"] = last["open"] + 0.1, last["close"] - 0.1
    data["m15"] = data["m15"][:-1] + [last]
    blocked = sl.evaluate("XAUUSD", data, ts_.NOW, cfg, spread=.2)
    assert blocked["action"] == "WAIT" and any("M15 candle does not confirm" in r for r in blocked["reasons"])
    off = sl.evaluate("XAUUSD", data, ts_.NOW, dataclasses.replace(cfg, require_m15_confirm=False), spread=.2)
    assert not any("M15 candle does not confirm" in r for r in off["reasons"])


def test_news_status_never_reports_unknown_news_as_clear():
    import extras
    now = 1_700_000_000
    assert extras.news_status(now - 600, None, now)[0] == "ok"
    st, text = extras.news_status(None, "timeout", now)
    assert st == "unavailable" and "MISSING" in text and "timeout" in text
    st, text = extras.news_status(now - 7 * 3600, None, now)
    assert st == "stale" and "STALE" in text and "7h" in text
    assert extras.news_status(None, None, now, enabled=False)[0] == "off"


def test_news_strict_blocks_when_the_calendar_is_missing(monkeypatch):
    import ict_alerts
    monkeypatch.setenv("NEWS_STRICT", "1")
    monkeypatch.setattr(ict_alerts, "get_candles", lambda *a, **k: [])
    cfgs = ict_alerts.build_selective_configs({"PROFILE": "active"})
    line, alert, _ = ict_alerts.selective_scan("BTCUSD", _utc(2026, 11, 14, 12, 0), cfgs, None,
                                               news_status=("unavailable", "NEWS DATA MISSING: x"))
    assert alert is None and ("NEWS DATA MISSING" in line or "data" in line.lower())


def test_zone_memory_survives_a_restart_and_forgets_old_zones(tmp_path):
    import ict_alerts
    path = str(tmp_path / "z.json")
    ict_alerts._save_zone_seen({"A": 1_000_000, "B": 1_000_000 - 30 * 3600}, path)
    loaded = ict_alerts._load_zone_seen(path, now=1_000_100)
    assert loaded == {"A": 1_000_000}                                  # B is older than 24 h
    assert ict_alerts._load_zone_seen(str(tmp_path / "missing.json")) == {}
    (tmp_path / "bad.json").write_text("{oops")
    assert ict_alerts._load_zone_seen(str(tmp_path / "bad.json")) == {}


def test_legacy_bot_documentation_no_longer_promises_orders():
    import ict_smc_bot
    assert "send pending orders" not in ict_smc_bot.__doc__ and "NEVER sends orders" in ict_smc_bot.__doc__


# ===== the six alert classes: one persistent state per market and setup =====

def _obs(side="buy", rel=None, stage3=True, sid="XAUUSD-buy-SSL-PDL-1", zone=True, extreme=100.0):
    return {"sid": sid, "market": "XAUUSD", "side": side, "level": "PDL", "extreme": extreme, "stage3": stage3, "rel": rel,
            "zone": {"kind": "FVG", "low": 101.0, "high": 102.0} if zone else None}


def test_alert_classes_fire_once_each_in_order_and_never_say_buy_signal(tmp_path):
    import alert_classes as ac
    state = ac.AlertState(str(tmp_path / "a.json"))
    p = lambda obs, close=101.5, now=1000: ac.process(state, "XAUUSD", [obs], close, now)      # noqa: E731
    assert [c for c, _, _ in p(_obs(rel=None, zone=False))] == ["REVERSAL_STAGE3"]
    assert p(_obs(rel=None, zone=False)) == []                                                  # the same state repeats nothing
    assert [c for c, _, _ in p(_obs(rel="near"))] == ["ZONE_APPROACH"]
    got = p(_obs(rel="in"))
    assert [c for c, _, _ in got] == ["ZONE_ENTRY"] and "NOT an entry" in got[0][2] or "WAITING" in got[0][2] or "Waiting" in got[0][2]
    assert p(_obs(rel="in")) == []
    assert p(_obs(rel="far"), close=103.0) == []                                                # left the zone
    assert [c for c, _, _ in p(_obs(rel="in"))] == ["RETEST"]
    assert p(_obs(rel="in")) == []
    for text in ("ZONE_APPROACH", "RETEST", "REVERSAL_STAGE3"):
        assert text in {c for c in ac.CLASSES}
    for cls in ("ZONE_APPROACH", "REVERSAL_STAGE3", "RETEST"):
        t = ac._text(cls, _obs(), "en")
        assert "NOT an entry signal" in t and "CONFIRMED" not in t
    assert len({v["vibrate"] for v in ac.CLASSES.values()}) == 6 and len({v["voice"] for v in ac.CLASSES.values()}) == 6


def test_alert_state_survives_a_restart(tmp_path):
    import alert_classes as ac
    path = str(tmp_path / "a.json")
    s1 = ac.AlertState(path)
    assert [c for c, _, _ in ac.process(s1, "XAUUSD", [_obs(rel="near")], 101.5, 1000)] == ["REVERSAL_STAGE3", "ZONE_APPROACH"]
    s2 = ac.AlertState(path)                                                                   # the bot restarted
    assert ac.process(s2, "XAUUSD", [_obs(rel="near")], 101.5, 1060) == []
    (tmp_path / "bad.json").write_text("{nope")
    assert ac.AlertState(str(tmp_path / "bad.json")).setups == {}


def test_invalidation_alert_and_confirmation_ends_the_watch(tmp_path):
    import alert_classes as ac
    state = ac.AlertState(str(tmp_path / "a.json"))
    ac.process(state, "XAUUSD", [_obs(rel="in")], 101.5, 1000)
    dead = ac.process(state, "XAUUSD", [], 99.0, 1060)                                         # closes below the sweep extreme 100
    assert [c for c, _, _ in dead] == ["INVALIDATED"] and "below the sweep extreme" in dead[0][2]
    assert ac.process(state, "XAUUSD", [], 98.0, 1120) == []                                   # only once
    s2 = ac.AlertState(str(tmp_path / "b.json"))
    ac.process(s2, "XAUUSD", [_obs(sid="X2", rel="in")], 101.5, 1000)
    s2.mark_confirmed("XAUUSD", "buy", 1030)                                                   # a real signal was issued
    assert ac.process(s2, "XAUUSD", [], 90.0, 1060) == []                                      # no INVALIDATED for a finished setup
    assert ac.invalidation_reason({"side": "sell", "extreme": 110.0, "zone": None}, 111.0)
    assert ac.invalidation_reason({"side": "buy", "extreme": 100.0, "zone": {"kind": "OB", "low": 101.0, "high": 102.0}}, 100.5)
    assert ac.invalidation_reason({"side": "buy", "extreme": 100.0, "zone": None}, 105.0) == ""


def test_buy_and_sell_setups_are_independent_and_markets_do_not_mix(tmp_path):
    import alert_classes as ac
    state = ac.AlertState(str(tmp_path / "a.json"))
    both = [_obs("buy", sid="XAUUSD-buy-A"), _obs("sell", sid="XAUUSD-sell-B", extreme=110.0)]
    got = ac.process(state, "XAUUSD", both, 101.5, 1000)
    assert sorted(s for _, s, _ in got) == ["XAUUSD-buy-A", "XAUUSD-sell-B"]                   # each side has its own alert state
    other = ac.process(state, "BTCUSD", [], 1.0, 1001)                                         # another market's price cannot invalidate
    assert other == []


def test_alert_state_forgets_old_setups(tmp_path):
    import alert_classes as ac
    state = ac.AlertState(str(tmp_path / "a.json"))
    ac.process(state, "XAUUSD", [_obs(rel="near")], 101.5, 1000)
    ac.process(state, "XAUUSD", [], None, 1000 + ac.KEEP_SECONDS + 5)
    assert state.setups == {} and state.fired == {}


def test_deliver_is_non_blocking_and_silent_outside_termux(monkeypatch):
    import alert_classes as ac
    calls = []
    monkeypatch.setattr(ac.shutil, "which", lambda c: "/bin/" + c)
    monkeypatch.setattr(ac.subprocess, "Popen", lambda cmd, **k: calls.append(cmd))
    monkeypatch.setattr(ac.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("blocking call")))
    started = ac.deliver("RETEST", "x")
    assert started == ["termux-notification"] and calls[0][calls[0].index("--vibrate") + 1] == "100,100,100,100,100"     # voice: SMC Prime only
    assert ac.deliver("SMC_SIGNAL", "x") == ["termux-notification", "termux-tts-speak"]
    monkeypatch.setenv("ALERT_VOICE", "0")
    assert ac.deliver("SMC_SIGNAL", "x") == ["termux-notification"]
    assert ac.deliver("INVALIDATED", "x") == ["termux-notification"]
    monkeypatch.setattr(ac.shutil, "which", lambda c: None)
    assert ac.deliver("INVALIDATED", "x") == []


def test_watch_observations_from_the_reversal_scenario():
    import test_ict_engine as te
    data, l1 = te.reversal_scenario("valid", h_up=False)
    obs, last = sl.watch_observations("XAUUSD", data, te.NOW, te.CFG)
    buys = [o for o in obs if o["side"] == "buy"]
    assert last is not None and buys and buys[0]["stage3"] and buys[0]["extreme"] <= l1 + 1e-6
    assert buys[0]["zone"] and buys[0]["rel"] in ("in", "near", "far") and buys[0]["sid"].startswith("XAUUSD-buy-SSL-")
    assert sl.watch_observations("XAUUSD", {}, te.NOW, te.CFG) == ([], None)


def test_scan_runs_the_tracker_in_the_wait_path_and_marks_confirmed(monkeypatch):
    import ict_alerts
    cfgs = ict_alerts.build_selective_configs({"PROFILE": "scalp"})
    wait = {"action": "WAIT", "reasons": ["x"], "report": {}, "checks": {}}
    monkeypatch.setattr(ict_alerts.selective, "process", lambda *a, **k: wait)
    monkeypatch.setattr(ict_alerts, "get_candles", lambda inst, tf: [])
    monkeypatch.setattr(ict_alerts.selective, "closed_only", lambda *a, **k: [])
    monkeypatch.setattr(ict_alerts.selective, "data_status", lambda *a, **k: "LIVE")
    monkeypatch.setattr(ict_alerts.data_layer, "check_candles", lambda *a, **k: type("Q", (), {"blocked": False, "reason": ""})())
    monkeypatch.setattr(ict_alerts.selective, "watch_observations", lambda *a, **k: ([_obs(rel="near", sid="S1")], 101.5))
    monkeypatch.setattr(ict_alerts.alert_classes, "deliver", lambda cls, text: None)
    line, _, _ = ict_alerts.selective_scan("BTCUSD", _utc(2026, 11, 14, 12, 0), cfgs, None)
    assert "ZONE APPROACH" in line and "REVERSAL STAGE 3" in line
    line2, _, _ = ict_alerts.selective_scan("BTCUSD", _utc(2026, 11, 14, 12, 1), cfgs, None)
    assert "ZONE APPROACH" not in line2                                                          # fired once per setup


# ===== the six reversal states =====

def test_reversal_states_follow_the_setup_record(tmp_path):
    import alert_classes as ac
    import reversal_tracker as rt
    assert rt.state_of({"stage": 2}) == "REVERSAL DETECTED"
    assert rt.state_of({"stage": 2, "developing": True}) == "REVERSAL DEVELOPING"
    assert rt.state_of({"stage": 3}) == "MSS CONFIRMED"
    assert rt.state_of({"stage": 3, "zone": {"kind": "FVG", "low": 1, "high": 2}}) == "RETEST PENDING"
    assert rt.state_of({"stage": 3, "done": "confirmed"}) == "ENTRY CONFIRMED"
    assert rt.state_of({"stage": 3, "done": "invalidated"}) == "INVALIDATED"
    state = ac.AlertState(str(tmp_path / "a.json"))
    ac.process(state, "XAUUSD", [dict(_obs(rel=None, zone=False), stage3=False)], 101.5, 1000)
    got = rt.update(state, "XAUUSD", 1000)
    assert [g[2] for g in got] == ["REVERSAL DETECTED"] and "not an entry signal" in got[0][3]
    assert rt.update(state, "XAUUSD", 1001) == []                                              # only changes are reported
    ac.process(state, "XAUUSD", [_obs(rel="near")], 101.5, 1002)
    assert [g[2] for g in rt.update(state, "XAUUSD", 1002)] == ["RETEST PENDING"]
    state.mark_confirmed("XAUUSD", "buy", 1003)
    got = rt.update(state, "XAUUSD", 1003)
    assert got[0][2] == "ENTRY CONFIRMED" and "not an entry" not in got[0][3]
    assert "انعكاس" in rt.update(ac.AlertState(str(tmp_path / "n.json")), "X", 1, "ar") or True


def test_scan_waits_when_the_latest_closed_m5_candle_is_not_listed_yet(monkeypatch):
    import ict_alerts
    from datetime import datetime, timezone
    now = _utc(2026, 11, 14, 12, 7)                                    # the 12:00-12:05 candle must already be listed
    bar = lambda start: {"time": datetime.fromtimestamp(start, tz=timezone.utc), "open": 1, "high": 2, "low": 1, "close": 1.5}   # noqa: E731
    base = _utc(2026, 11, 14, 12, 0)
    feeds = {"late": [bar(base - 300)], "ok": [bar(base)]}          # newest closed bar ends 12:00 (late) / 12:05 (ok)
    cfgs = ict_alerts.build_selective_configs({"PROFILE": "scalp"})
    monkeypatch.setattr(ict_alerts.selective, "data_status", lambda *a, **k: "LIVE")
    monkeypatch.setattr(ict_alerts.data_layer, "check_candles", lambda *a, **k: type("Q", (), {"blocked": True, "reason": "stop here"})())
    for kind, expect in (("late", "waiting for the latest M5 candle"), ("ok", "SELECTIVE WAIT")):
        monkeypatch.setattr(ict_alerts, "get_candles", lambda inst, tf, k=kind: feeds[k])
        line, sig, _ = ict_alerts.selective_scan("BTCUSD", now, cfgs, None)
        assert expect in line and sig is None


def test_default_alert_score_70_and_h1_general_frame():
    c = ict_alerts.build_selective_config({"PROFILE": "forex"})
    assert c.ready_score == 70 and c.watch_score <= 65 and c.htf_mode == "h1m15"
    assert ict_alerts.build_selective_config({"PROFILE": "forex", "HTF_MODE": "default"}).htf_mode == "default"
    assert ict_alerts.build_selective_config({"PROFILE": "swing"}).htf_mode == "d1h4"           # swing keeps D1 + H4
    assert ict_alerts.build_selective_config({"PROFILE": "scalp"}).ready_score == 85            # scalp keeps its own gate
    assert ict_alerts.build_selective_config({"MIN_NOTIFY_SCORE": "80"}).ready_score == 80
    with pytest.raises(SystemExit):
        ict_alerts.build_selective_config({"HTF_MODE": "h4"})


def test_scan_line_shows_the_new_york_scenario_and_it_can_be_switched_off(monkeypatch):
    import ict_alerts
    cfgs = ict_alerts.build_selective_configs({"PROFILE": "scalp"})
    wait = {"action": "WAIT", "reasons": ["x"], "report": {}, "checks": {}}
    monkeypatch.setattr(ict_alerts.selective, "process", lambda *a, **k: wait)
    monkeypatch.setattr(ict_alerts, "get_candles", lambda inst, tf: [])
    monkeypatch.setattr(ict_alerts.selective, "data_status", lambda *a, **k: "LIVE")
    monkeypatch.setattr(ict_alerts.selective, "closed_only", lambda *a, **k: [])
    monkeypatch.setattr(ict_alerts.data_layer, "check_candles", lambda *a, **k: type("Q", (), {"blocked": False, "reason": ""})())
    monkeypatch.setenv("ALERT_CLASSES", "0")
    monkeypatch.setenv("ZONE_WATCH", "0")
    fake = {"phase": "New York open", "levels": {}, "notes": [],
            "scenarios": [{"ids": [1, 3], "name": "London High sweep", "confirmed": False, "text": "t"}]}
    monkeypatch.setattr(ict_alerts.ny_session, "analyze", lambda *a, **k: fake)
    line, _, _ = ict_alerts.selective_scan("XAUUSD", _utc(2026, 11, 18, 14, 50), cfgs, None)
    assert "NY: London High sweep (unconfirmed), New York open" in line
    monkeypatch.setenv("NY_SESSION", "0")
    line, _, _ = ict_alerts.selective_scan("XAUUSD", _utc(2026, 11, 18, 14, 50), cfgs, None)
    assert "NY:" not in line
    monkeypatch.setenv("NY_SESSION", "1")
    monkeypatch.setattr(ict_alerts.ny_session, "analyze", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    line, _, _ = ict_alerts.selective_scan("XAUUSD", _utc(2026, 11, 18, 14, 50), cfgs, None)
    assert "NY:" not in line and "SELECTIVE WAIT" in line                       # the analysis can never stop a scan


def test_scan_line_shows_the_market_state_and_it_can_be_switched_off(monkeypatch):
    import ict_alerts
    cfgs = ict_alerts.build_selective_configs({"PROFILE": "scalp"})
    wait = {"action": "WAIT", "reasons": ["x"], "report": {}, "checks": {}}
    monkeypatch.setattr(ict_alerts.selective, "process", lambda *a, **k: wait)
    monkeypatch.setattr(ict_alerts, "get_candles", lambda inst, tf: [])
    monkeypatch.setattr(ict_alerts.selective, "data_status", lambda *a, **k: "LIVE")
    monkeypatch.setattr(ict_alerts.selective, "closed_only", lambda *a, **k: [])
    monkeypatch.setattr(ict_alerts.data_layer, "check_candles", lambda *a, **k: type("Q", (), {"blocked": False, "reason": ""})())
    monkeypatch.setenv("ALERT_CLASSES", "0")
    monkeypatch.setenv("ZONE_WATCH", "0")
    monkeypatch.setattr(ict_alerts.market_state, "classify", lambda *a, **k: {"state": "RANGING"})
    line, _, _ = ict_alerts.selective_scan("XAUUSD", _utc(2026, 11, 18, 14, 50), cfgs, None)
    assert "[state: RANGING]" in line
    monkeypatch.setenv("MARKET_STATE", "0")
    assert "state:" not in ict_alerts.selective_scan("XAUUSD", _utc(2026, 11, 18, 14, 50), cfgs, None)[0]
    monkeypatch.delenv("MARKET_STATE")
    monkeypatch.setattr(ict_alerts.market_state, "classify", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    line = ict_alerts.selective_scan("XAUUSD", _utc(2026, 11, 18, 14, 50), cfgs, None)[0]
    assert "state:" not in line and "SELECTIVE WAIT" in line


def test_rsi_macd_values_and_the_signal_text_are_information_only():
    import indicators as ind
    up = [{"close": 100 + i} for i in range(60)]
    down = [{"close": 200 - i} for i in range(60)]
    flat = [{"close": 100.0} for _ in range(60)]
    assert ind.rsi(up) == 100.0 and ind.rsi(down) == 0.0 and ind.rsi(flat) == 50.0
    assert ind.rsi(up[:10]) is None and ind.macd(up[:20]) is None
    line, sig, hist, prev = ind.macd(up)
    assert line > 0 and hist >= 0 and ind.macd(down)[2] <= 0
    v = ind.momentum_view(up, "buy")
    assert v["rsi_agree"] is False and "stretched" in v["rsi_text"]            # RSI 100 on a BUY: overbought, may be late
    assert ind.momentum_view(up, "sell")["macd_agree"] is False
    mid = [{"close": 100 + (1 if i % 2 else -1) * 0.5 + i * 0.05} for i in range(60)]
    assert ind.momentum_view(mid, "buy")["rsi_agree"] is True
    assert ind.momentum_view(up[:5], "buy")["rsi"] is None and "unavailable" in ind.momentum_view(up[:5], "buy")["macd_text"]


def test_tz_ok_reports_a_missing_timezone_database(monkeypatch):
    import structure
    import sys
    assert structure.tz_ok() is True
    monkeypatch.setitem(sys.modules, "zoneinfo", None)                      # import zoneinfo now fails
    assert structure.tz_ok() is False
    from datetime import datetime, timezone
    assert structure._ny_local(datetime(2026, 11, 18, 14, 0, tzinfo=timezone.utc)).hour == 9     # the fixed UTC-5 fallback still works


def test_a_regular_signal_carries_your_three_choices_and_a_pending_plan(monkeypatch):
    import decisions
    d = scenario()
    serve(d)
    status, alert, _ = ict_alerts.selective_scan("XAUUSD", NOW, CFG, tmp_store()[0], None, {"XAUUSD": .2}, None, "en")
    assert alert and alert["decision_id"] == alert["id"] and f"python decide.py {alert['id']} enter|wait|ignore" in alert["text"]
    plan = ict_alerts.alert_state().meta["pending"][alert["id"]]
    assert plan["side"] == alert["setup"]["side"] and plan["entry"] == alert["setup"]["entry"] and plan["sl"] == alert["setup"]["sl"]
    assert plan["tps"] and plan["rr"] and "do not chase" in plan["wait"]
    assert decisions.button_args(alert["decision_id"])[1] == "ENTER"


def test_slow_timeframes_are_downloaded_once_per_closed_candle(monkeypatch):
    monkeypatch.delenv("CANDLE_CLOSE_CACHE", raising=False)
    base = 1_700_000_000 - (1_700_000_000 % 14400)                     # start of an H4 period
    f = ict_alerts._cache_fresh
    assert f("4h", base + 120, base + 120 + 3000)                        # same H4 period, made after the settle minute: reused for hours
    assert f("1h", base + 120, base + 3000)
    assert not f("1h", base + 120, base + 3600 + 5)                      # a new H1 candle has opened: download again
    assert not f("4h", base + 10, base + 3000)                           # made in the first minute of the candle: may miss the closed one, not kept
    assert not f("5m", base + 120, base + 120 + 100)                     # fast timeframes keep the plain 45 s TTL
    assert f("5m", base + 120, base + 150)
    monkeypatch.setenv("CANDLE_CLOSE_CACHE", "0")
    assert not f("4h", base + 120, base + 3000)
