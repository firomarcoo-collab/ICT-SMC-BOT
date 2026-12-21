"""Price sanity and data stamp for every market: where the price came from (live / cache / stale), how old it is, and whether it is plausible.

assess() is pure: it reads candles and numbers and returns a dict; nothing here fetches data or raises. A market whose data is not 'ok' is marked on its
cards and may not produce a valid signal (the unified gate and the alert text use it). Alerts only."""
from __future__ import annotations

import os
import time

import markets

TF_S = 300
PLAUSIBLE = {"XAU": (500.0, 20000.0), "BTC": (1000.0, 1_000_000.0), "FX": (0.3, 400.0), "IDX": (1000.0, 100000.0)}   # absolute sanity ranges, wide on purpose
MAX_JUMP_PCT = {"XAU": 1.5, "BTC": 3.0, "FX": 0.8, "IDX": 2.0}      # largest move between two scans less than JUMP_WINDOW_S apart
JUMP_WINDOW_S = 1800
CACHE_LABEL_S = 8                                                    # a download older than this when used is labelled 'cache'


def klass(market):
    m = markets.canonical(market)
    if m.startswith("XAU"):
        return "XAU"
    if markets.is_crypto(m):
        return "BTC"
    return "FX" if len(m) == 6 and m.isalpha() else "IDX"


def max_age_s(lag_s=0):
    """How old the newest candle's data may be before the feed counts as stale: two M5 candles plus the provider's known delay (DATA_MAX_AGE_S overrides)."""
    try:
        base = float(os.environ.get("DATA_MAX_AGE_S") or 2 * TF_S)
    except ValueError:
        base = 2 * TF_S
    return base + max(0, lag_s)


def assess(market, candles, now_ts, provider="", fetched_at=None, from_cache=False, lag_s=0, prev=None, fallback=False, open_now=True):
    """The stamp of one market's data.
    candles: M5 candles (oldest first; the last one may still be forming). prev: the previous scan's record {'price','ts'} (the last live source).
    Returns {'status': live|cache|stale|closed|missing, 'ok': bool, 'price', 'candle_ts', 'age_s', 'fetched_ts', 'source', 'problems': [...], 'warnings': [...]}."""
    out = {"status": "missing", "ok": False, "price": None, "candle_ts": None, "age_s": None, "fetched_ts": int(fetched_at) if fetched_at else None,
           "source": provider, "problems": [], "warnings": [], "ts": int(now_ts)}
    try:
        if not candles:
            out["problems"].append("no candles")
            return out
        last = candles[-1]
        open_ts = int(last["time"].timestamp())
        price = float(last["close"])
        out.update(price=price, candle_ts=open_ts)
        age = max(0, int(now_ts) - (open_ts + TF_S))                 # 0 while the newest candle is still forming
        out["age_s"] = age
        if fallback:
            out["warnings"].append("price comes from a stand-in symbol (not spot): compare with MT5")
        if not open_now:
            out.update(status="closed", ok=True)                     # a closed market is not 'stale'; the market-hours gate already blocks entries
            return out
        lo, hi = PLAUSIBLE[klass(market)]
        if not (lo <= price <= hi):
            out["problems"].append(f"PRICE_OUT_OF_RANGE: {price:g} is outside {lo:g}-{hi:g} for {markets.canonical(market)}")
        if prev and prev.get("price") and now_ts - int(prev.get("ts", 0)) <= JUMP_WINDOW_S:
            lim = float(os.environ.get("DATA_MAX_JUMP_PCT") or MAX_JUMP_PCT[klass(market)])
            move = abs(price - prev["price"]) / prev["price"] * 100
            if move > lim:
                out["problems"].append(f"PRICE_JUMP: {move:.2f}% since the last live price (limit {lim:g}%)")
        if age > max_age_s(lag_s):
            out["problems"].append(f"STALE_DATA: the newest candle data is {age // 60} min old (limit {int(max_age_s(lag_s)) // 60} min)")
            out["status"] = "stale"
        else:
            out["status"] = "cache" if from_cache and fetched_at and now_ts - fetched_at > CACHE_LABEL_S else "live"
        if out["problems"] and out["status"] != "stale":
            out["status"] = "stale"                                  # an implausible price is treated like old data: marked, never a valid signal
        out["ok"] = not out["problems"]
    except Exception as e:                                           # noqa: BLE001
        out["problems"].append(f"sanity check failed: {str(e)[:60]}")
        out["ok"] = False
        out["status"] = "stale"
    return out


def label(stamp):
    """One English line for alert texts: 'Data: LIVE | binance:BTCUSDT | 10:05 UTC (age 40 s)' (plus the warning when it is not ok)."""
    try:
        if not stamp:
            return ""
        hhmm = time.strftime("%H:%M", time.gmtime(stamp["candle_ts"])) if stamp.get("candle_ts") else "?"
        line = f"Data: {str(stamp['status']).upper()} | {stamp.get('source') or '?'} | candle {hhmm} UTC (age {stamp.get('age_s', 0)} s)"
        if not stamp.get("ok") and stamp.get("status") != "closed":
            line += "\nDATA WARNING (بيانات قديمة / غير محدثة): " + "; ".join(stamp.get("problems") or ["unknown"]) + " - NOT a valid signal."
        elif stamp.get("warnings"):
            line += "\nNote: " + "; ".join(stamp["warnings"])
        return line
    except Exception:                                                # noqa: BLE001
        return ""
