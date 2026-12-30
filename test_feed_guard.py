"""Phase B: feed guard (circuit breaker, backoff, rate, comparison, candle observation). Observe mode must not change fetching."""
import json
import urllib.error
import feed_guard as fg
import ict_alerts


def setup_function(_):
    fg.reset()


def test_breaker_opens_after_failures_and_recovers(monkeypatch):
    monkeypatch.setenv("FEED_GUARD_MODE", "enforce")
    t = 1000.0
    for i in range(3):
        fg.record("api.x", False, "HTTP 500", now=t + i)
    assert fg._st("api.x")["state"] == fg.OPEN
    assert not fg.allow("api.x", now=t + 3)
    assert fg.allow("api.x", now=t + 3 + 400)                     # cool-down over: one probe
    assert fg._st("api.x")["state"] == fg.HALF_OPEN
    fg.record("api.x", False, "HTTP 500", now=t + 410)            # the probe fails: straight back to OPEN
    assert fg._st("api.x")["state"] == fg.OPEN
    fg.allow("api.x", now=t + 410 + 400)
    assert fg.record("api.x", True, now=t + 811) == fg.CLOSED and fg._st("api.x")["fails"] == 0


def test_backoff_is_exponential_capped_and_honours_retry_after(monkeypatch):
    monkeypatch.setenv("FEED_GUARD_MODE", "enforce")
    fg.record("h", False, "x", now=0)
    assert fg._st("h")["backoff"] == 5
    fg.record("h", False, "x", now=10)
    assert fg._st("h")["backoff"] == 10
    fg.reset()
    fg.record("h", False, "HTTP 429", retry_after=120, now=0)
    assert fg._st("h")["backoff"] == 120 and not fg.allow("h", now=60) and fg.allow("h", now=121)
    fg.reset()
    fg.record("h", False, "HTTP 429", retry_after=99999, now=0)
    assert fg._st("h")["backoff"] == 300                           # capped


def test_observe_mode_never_blocks_but_counts(monkeypatch):
    monkeypatch.setenv("FEED_GUARD_MODE", "observe")
    for i in range(5):
        fg.record("h", False, "x", now=i)
    assert fg._st("h")["state"] == fg.OPEN
    assert fg.allow("h", now=6) is True
    assert fg._st("h")["would_block"] >= 1
    monkeypatch.setenv("FEED_GUARD_MODE", "off")
    fg.reset()
    fg.record("h", False, "x")
    assert "h" not in fg._S


def test_rate_counter():
    for i in range(7):
        fg.record("h", True, now=100 + i)
    assert fg.rate_per_min("h", now=110) == 7 and fg.rate_per_min("h", now=300) == 0


def test_price_comparison():
    assert fg.compare("BTCUSD")["status"] == "single_source"
    fg.observe_price("BTCUSD", "a", 100000)
    assert fg.compare("BTCUSD")["status"] == "single_source"      # one source: nothing to compare, never reported as "ok"
    fg.observe_price("BTCUSD", "b", 100100)
    assert fg.compare("BTCUSD")["status"] == "ok"
    fg.observe_price("BTCUSD", "b", 101000)
    r = fg.compare("BTCUSD")
    assert r["status"] == "DIVERGENT" and r["max_gap_pct"] == 1.0


def test_state_persists_across_restart(tmp_path):
    for i in range(3):
        fg.record("h", False, "x", now=1000 + i)
    fg.save(force=True)
    fg.reset()
    fg.load()
    assert fg._st("h")["state"] == fg.OPEN and fg._st("h")["fails"] == 3


def test_fetch_json_records_http_errors_without_changing_behaviour(monkeypatch):
    def boom(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many", {"Retry-After": "30"}, None)
    monkeypatch.setattr(ict_alerts.urllib.request, "urlopen", boom)
    monkeypatch.setenv("FEED_GUARD_MODE", "observe")
    try:
        ict_alerts.fetch_json("https://api.example.test/x")
        assert False
    except urllib.error.HTTPError as e:
        assert e.code == 429                                       # same exception as before
    assert fg._st("api.example.test")["err"] == 1 and fg._st("api.example.test")["backoff"] == 30


def test_fetch_json_enforce_skips_open_host(monkeypatch):
    monkeypatch.setenv("FEED_GUARD_MODE", "enforce")
    for i in range(3):
        fg.record("api.example.test", False, "x")
    called = []
    monkeypatch.setattr(ict_alerts.urllib.request, "urlopen", lambda *a, **k: called.append(1))
    try:
        ict_alerts.fetch_json("https://api.example.test/x")
        assert False
    except ConnectionError:
        pass
    assert not called


def test_candle_observation_is_log_only(tmp_path):
    from datetime import datetime, timezone, timedelta
    t0 = datetime(2026, 1, 5, tzinfo=timezone.utc)
    cs = [{"time": t0 + timedelta(minutes=5 * i), "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 1} for i in range(30)]
    cs.append(dict(cs[-1]))                                        # duplicate
    before = list(cs)
    r = fg.observe_candles("BTCUSDT", "5m", cs, int((t0 + timedelta(minutes=5 * 31)).timestamp()), True)
    assert cs == before and r is not None
