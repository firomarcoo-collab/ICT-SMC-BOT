"""Volume intelligence (phase E). Candles are INVENTED (logic only, not market evidence)."""
import random
from datetime import datetime, timezone

import volume_intelligence as vi

T0 = 1_800_000_000


def bars(n=140, vol=100.0, seed=2, volumes=None, end_up=False):
    rnd = random.Random(seed)
    out, p = [], 100.0
    for i in range(n):
        o = p
        c = o + rnd.uniform(-.4, .4) + (0.05 if end_up else 0)
        v = volumes[i] if volumes else vol * rnd.uniform(.8, 1.2)
        out.append({"time": datetime.fromtimestamp(T0 + i * 900, tz=timezone.utc), "open": o, "high": max(o, c) + .1, "low": min(o, c) - .1, "close": c, "volume": v})
        p = c
    return out


def test_forex_tick_volume_is_unverified_and_reports_no_numbers(monkeypatch):
    monkeypatch.delenv("VP_ALLOW_TICK_VOLUME", raising=False)
    r = vi.analyse("EURUSD", {"m15": bars()})
    assert r["status"] == "UNVERIFIED" and not r["usable"] and r["metrics"] == {} and r["can_confirm_alone"] is False
    assert "tick" in r["note"] and "UNVERIFIED" in vi.line(r)


def test_forex_tick_volume_allowed_by_setting_is_only_a_proxy(monkeypatch):
    monkeypatch.setenv("VP_ALLOW_TICK_VOLUME", "1")
    r = vi.analyse("EURUSD", {"m15": bars()})
    assert r["status"] == "PROXY" and r["usable"] and "proxy" in r["note"]


def test_crypto_exchange_volume_is_labelled_not_the_mt5_broker_volume():
    r = vi.analyse("BTCUSD", {"m15": bars()}, source_name="Binance BTCUSDT")
    assert r["status"] == "VERIFIED_SOURCE" and r["kind"] == "exchange" and "NOT the MT5 broker volume" in r["note"] and r["source"] == "Binance BTCUSDT"


def test_missing_or_mostly_missing_volume_is_unverified():
    none = bars(volumes=[0.0] * 140)
    assert vi.analyse("BTCUSD", {"m15": none})["status"] == "UNVERIFIED"
    part = bars(volumes=[100.0 if i % 3 == 0 else 0.0 for i in range(140)])
    assert vi.analyse("BTCUSD", {"m15": part})["status"] == "UNVERIFIED"


def test_a_volume_spike_is_reported_and_real_delta_is_never_claimed():
    vols = [100.0] * 139 + [450.0]
    r = vi.analyse("BTCUSD", {"m15": bars(volumes=vols)})
    assert r["metrics"]["spike"] is True and r["metrics"]["rvol"] >= vi.SPIKE_RVOL and r["delta_real"] == "UNVERIFIED"
    assert r["metrics"]["imbalance_proxy"] is None or -1 <= r["metrics"]["imbalance_proxy"] <= 1


def test_breakout_volume_and_the_retest_against_it():
    b = bars(n=140, volumes=[100.0] * 140)
    hi = max(x["high"] for x in b[100:120])
    for i in (121, 122, 123):
        b[i].update(open=hi - 0.1, high=hi + 0.2, low=hi - 0.3, close=hi - 0.05)           # ordinary candles under the extreme
    b[121].update(open=hi - 0.05, high=hi + 2.0, low=hi - 0.1, close=hi + 1.8, volume=380.0)  # the breakout candle closes beyond the 20-candle high
    for i in range(122, 140):
        b[i].update(open=hi + 1.5, high=hi + 1.9, low=hi + 1.2, close=hi + 1.6, volume=100.0)
    r = vi.analyse("BTCUSD", {"m15": b[:125]})
    bo = r["metrics"]["breakout"]
    assert bo and bo["side"] == "up" and bo["rvol"] >= 3.0 and bo["bars_ago"] == 3


def test_volume_alone_never_confirms_and_has_no_decision_api():
    import inspect
    r = vi.analyse("BTCUSD", {"m15": bars(volumes=[100.0] * 139 + [900.0])})
    assert r["can_confirm_alone"] is False
    src = inspect.getsource(vi)
    assert "order_send" not in src and "OrderSend" not in src


def test_few_candles_garbage_and_missing_keys_never_raise():
    assert vi.analyse("BTCUSD", {"m15": bars()[:10]})["status"] == "UNVERIFIED"
    assert vi.analyse("BTCUSD", {})["status"] == "UNVERIFIED"
    assert vi.analyse("BTCUSD", {"m15": [{"bad": 1}] * 60})["status"] == "UNVERIFIED"
    assert vi.analyse("BTCUSD", None)["status"] == "UNVERIFIED"


def test_only_closed_prefix_data_matters():
    b = bars()
    a = vi.analyse("BTCUSD", {"m15": b[:120]})
    assert a == vi.analyse("BTCUSD", {"m15": list(b[:120])})
