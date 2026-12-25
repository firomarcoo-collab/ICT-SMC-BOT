"""Deterministic synthetic candles for the add-on tests (NOT market data: they only exercise the engines)."""
import datetime as dt
import math

T0 = dt.datetime(2026, 12, 7, 0, 0, tzinfo=dt.timezone.utc)          # a Monday


def bar(i, o, h, l, c, v=100.0, step=900):
    return {"time": T0 + dt.timedelta(seconds=step * i), "open": o, "high": h, "low": l, "close": c, "volume": v}


def from_closes(closes, rng=0.3, vol=100.0, step=900, start=100.0):
    out, p = [], start
    for i, c in enumerate(closes):
        out.append(bar(i, p, max(p, c) + rng, min(p, c) - rng, c, vol, step))
        p = c
    return out


def trend(n=200, slope=0.25, up=True, rng=0.3, **kw):
    s = 1 if up else -1
    return from_closes([100 + s * slope * i + math.sin(i / 2) * 0.1 for i in range(n)], rng=rng, **kw)


def ranging(n=200, amp=1.0, period=24, rng=0.25, **kw):
    return from_closes([100 + amp * math.sin(2 * math.pi * i / period) for i in range(n)], rng=rng, **kw)


def now_after(bars, step=900):
    return int(bars[-1]["time"].timestamp()) + step + 5


def breakout_series(up=True, retest=False):
    base = ranging(120, amp=0.8, period=20, rng=0.2)
    s = 1 if up else -1
    i = len(base)
    top = max(b["high"] for b in base[-30:]) if up else min(b["low"] for b in base[-30:])
    last = base[-1]["close"]
    brk_close = top + s * 1.6
    base.append(bar(i, last, max(last, brk_close) + 0.05 * (1 if up else 0), min(last, brk_close) - (0 if up else 0.05), brk_close, 100.0))
    if retest:
        base.append(bar(i + 1, brk_close, brk_close + 0.1 * s, top + s * 0.05 if up else top - 0.05, top + s * 0.4, 100.0))
        if not up:
            base[-1] = bar(i + 1, brk_close, top - 0.05, brk_close - 0.1, top - 0.4, 100.0)
    return base


def mirror(bars, pivot=200.0):
    """The same series upside down (a sell scenario from a buy one)."""
    return [{"time": b["time"], "open": 2 * pivot - b["open"], "high": 2 * pivot - b["low"], "low": 2 * pivot - b["high"], "close": 2 * pivot - b["close"],
             "volume": b["volume"]} for b in bars]


def wyckoff_accumulation(stage="complete"):
    """150 bars: decline, a 99-101 range, a spring (idx 125), SOS (130), LPS (135). stage: 'spring' (only the trap), 'complete', 'failed' (back below the spring level)."""
    closes = [110 - 10 * i / 79 for i in range(80)]
    bars = from_closes(closes, rng=0.3)
    for k in range(80, 150):
        i = k
        o = bars[-1]["close"]
        c = 100 + 0.9 * math.sin(2 * math.pi * (k - 80) / 12)
        bars.append(bar(i, o, max(o, c) + 0.3, min(o, c) - 0.3, c))
    def put(i, o, h, l, c):
        bars[i] = bar(i, o, h, l, c)
    put(125, 99.6, 99.9, 98.4, 99.5)                                # spring: pierces the 98.x support and closes back inside
    if stage in ("complete", "failed"):
        put(130, 100.5, 102.6, 100.4, 102.4)                       # SOS: a big close above resistance
        put(135, 102.3, 102.4, 101.3, 102.1)                       # LPS: pullback to the old resistance, held
        for i in (131, 132, 133, 134, 136, 137):
            put(i, 102.0, 102.4, 101.8, 102.1)
        for i in range(138, 150):
            put(i, 102.0, 102.3, 101.8, 102.1)
    else:
        for i in range(126, 150):
            put(i, 100.0, 100.5, 99.6, 100.1)
    if stage == "failed":
        put(149, 102.0, 102.1, 97.0, 97.5)
    return bars


def aligned(bars, now_ts, step=900):
    """The same candles re-timed so the last one closed 60 s before now_ts (used to test the freshness rule)."""
    start = now_ts - 60 - step * len(bars)
    out = []
    for i, b in enumerate(bars):
        out.append(dict(b, time=dt.datetime.fromtimestamp(start + step * i, dt.timezone.utc)))
    return out
