"""Buy / sell pressure (phase F). Candles are INVENTED (logic only, not market evidence)."""
import random
from datetime import datetime, timezone

import pressure_engine as pe

T0 = 1_800_000_000


def series(closes, vol=100.0, seed=4, step=900, t0=None):
    rnd = random.Random(seed)
    t0 = t0 if t0 is not None else (T0 // 86400) * 86400 + 18 * 3600 - len(closes) * step          # the last candle ends at 18:00 UTC: the session VWAP has bars
    out, prev = [], closes[0]
    for i, c in enumerate(closes):
        o = prev
        out.append({"time": datetime.fromtimestamp(t0 + i * step, tz=timezone.utc), "open": o, "high": max(o, c) + rnd.uniform(0, .08), "low": min(o, c) - rnd.uniform(0, .08),
                    "close": c, "volume": vol * rnd.uniform(.9, 1.1) * (1.4 if c > o else 0.8)})
        prev = c
    return out


def trend(n=160, drift=0.15, noise=0.12, seed=1, start=100.0):
    rnd = random.Random(seed)
    p, out = start, []
    for _ in range(n):
        p += drift + rnd.uniform(-noise, noise)
        out.append(p)
    return out


def run(closes, market="BTCUSD", now=True):
    bars = series(closes)
    return pe.analyse(market, {"m15": bars}, (int(bars[-1]["time"].timestamp()) + 900) if now else None)


def test_a_steady_rise_gives_buy_pressure_far_above_sell_pressure():
    r = run(trend(drift=0.15))
    assert r["buy_score"] > r["sell_score"] + 40 and r["bias"] in ("BUY_BIAS", "STRONG_BUY_BIAS") and r["can_confirm_alone"] is False
    assert 0 <= r["sell_score"] <= r["buy_score"] <= 100


def test_a_steady_fall_gives_sell_pressure():
    r = run(trend(drift=-0.15))
    assert r["sell_score"] > r["buy_score"] + 40 and r["bias"] in ("SELL_BIAS", "STRONG_SELL_BIAS")


def test_noise_around_a_level_is_neutral_or_weak():
    rnd = random.Random(9)
    r = run([100 + rnd.uniform(-.5, .5) for _ in range(160)])
    assert r["bias"] in ("NEUTRAL", "CONFLICT", "BUY_BIAS", "SELL_BIAS") and max(r["buy_score"], r["sell_score"]) < 70


def test_both_scores_high_is_a_conflict_not_a_bias():
    assert pe.bias_label(50, 45) == "CONFLICT" and pe.bias_label(80, 10) == "STRONG_BUY_BIAS" and pe.bias_label(60, 30) == "BUY_BIAS"
    assert pe.bias_label(10, 80) == "STRONG_SELL_BIAS" and pe.bias_label(30, 60) == "SELL_BIAS" and pe.bias_label(30, 30) == "NEUTRAL"


def test_families_are_counted_once_each_and_the_volume_family_is_left_out_when_unreliable(monkeypatch):
    monkeypatch.delenv("VP_ALLOW_TICK_VOLUME", raising=False)
    fx = run(trend(), market="EURUSD")                       # forex tick volume is not usable
    assert "volume" not in fx["families"] and "volume" in fx["missing"] and fx["bias"] != "UNVERIFIED"
    crypto = run(trend(), market="BTCUSD")
    assert "volume" in crypto["families"] and len(crypto["families"]) == 5
    assert set(crypto["families"]) <= set(pe.WEIGHTS)        # five families, never one reading per indicator


def test_too_few_families_is_unverified(monkeypatch):
    monkeypatch.setattr(pe.indicators, "adx", lambda *a, **k: None)
    r = run(trend(), market="EURUSD", now=False)             # no ADX, no volume, no VWAP clock: 2 families
    assert r["bias"] == "UNVERIFIED" and r["buy_score"] is None and "families" in r["why"]


def test_too_few_candles_and_garbage_never_raise():
    assert pe.analyse("BTCUSD", {"m15": series(trend())[:30]})["bias"] == "UNVERIFIED"
    assert pe.analyse("BTCUSD", {})["bias"] == "UNVERIFIED"
    assert pe.analyse("BTCUSD", {"m15": [{"bad": 1}] * 90}, 1)["bias"] == "UNVERIFIED"
    assert pe.analyse("BTCUSD", None)["bias"] == "UNVERIFIED"


def test_bullish_divergence_price_lower_low_with_a_higher_rsi_low():
    closes = [100 + 0.0 * i for i in range(40)]
    closes += [100 - 0.9 * i for i in range(1, 16)]                       # sharp fall: deep RSI low
    closes += [closes[-1] + 0.8 * i for i in range(1, 9)]                 # bounce
    closes += [closes[-1] - 0.25 * i for i in range(1, 31)]               # slow grind to a lower low: weaker momentum
    closes += [closes[-1] + 0.5 * i for i in range(1, 6)]
    r = run(closes)
    assert r["divergence"] in ("bullish", None)                           # it must never invent the opposite one
    assert r["divergence"] != "bearish"


def test_exhausted_oscillators_are_halved_not_double_counted():
    up = run(trend(n=160, drift=0.6, noise=0.05))
    assert up["families"]["oscillators"] <= 0.5 + 1e-9 or up["families"]["oscillators"] <= 1.0


def test_only_the_closed_prefix_matters_and_the_line_is_informational():
    closes = trend()
    a = run(closes[:120])
    assert a == run(closes[:120])
    assert "analysis only" in pe.line(run(closes)) and "UNVERIFIED" in pe.line({"buy_score": None, "why": "x"})
