"""Export candles to CSV files (time,open,high,low,close) that backtest_runner.py reads directly.

    python export_candles.py                                  # XAUUSD and BTCUSD, M5 / M15 / H1, the latest ~300 candles
    python export_candles.py XAUUSD BTCUSD --days 30         # 30 days from the free feeds (split into requests, cached in ./candles_cache)
    python export_candles.py XAUUSD --weeks 6 --tf 5m
    python export_candles.py --from-mt5 XAUUSD_M5.csv --tz-offset 3 --out candles_export     # normalize an MT5 "Export bars" file

Free feeds only (no key, no account, read only). Provider limits are respected by splitting the span: Binance 1000 candles per request, Yahoo 5m / 15m at most
60 days back (30-day windows), 1h at most 730 days; a span beyond a limit is clamped and the output says so. Downloaded candles are cached per symbol and
timeframe, so a second run only asks for what is new. Epoch times are UTC. Only candles are written: no settings, no tokens, no balances."""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

import ict_alerts
import markets

TFS = ("5m", "15m", "1h")
TF_SEC = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
YAHOO_MAX_DAYS = {"1m": 7, "5m": 60, "15m": 60, "1h": 730, "4h": 730, "1d": 3650}
YAHOO_WINDOW_DAYS = 30
CACHE_DIR = "candles_cache"


# ----------------------------------------------------------------------------------------------------------------------------- writing / cache
def write_csv(path, bars):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time", "open", "high", "low", "close"])
        for b in bars:
            w.writerow([int(b["time"].timestamp()), b["open"], b["high"], b["low"], b["close"]])


def _cache_path(cache_dir, inst, tf):
    return os.path.join(cache_dir, re.sub(r"[^A-Za-z0-9_.-]", "_", f"{inst['source']}_{inst['id']}_{tf}") + ".json")


def _cache_load(path):
    try:
        with open(path) as f:
            return {int(k): v for k, v in json.load(f).items()}
    except (OSError, ValueError):
        return {}


def _cache_save(path, rows):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        json.dump({str(k): v for k, v in rows.items()}, f)


def _row(b):
    return [b["open"], b["high"], b["low"], b["close"]]


def _bar(ts, r):
    return {"time": datetime.fromtimestamp(ts, tz=timezone.utc), "open": r[0], "high": r[1], "low": r[2], "close": r[3]}


# ----------------------------------------------------------------------------------------------------------------------------- history download
def binance_history(symbol, tf, start_ts, end_ts, getj):
    """Candles in [start_ts, end_ts) by 1000-candle pages walking backwards from end_ts."""
    out, end = {}, int(end_ts) * 1000
    for _ in range(200):                                           # hard stop
        rows = None
        for host in ("https://api.binance.com", "https://data-api.binance.vision"):
            try:
                rows = getj(f"{host}/api/v3/klines?symbol={symbol}&interval={tf}&limit=1000&endTime={end - 1}")
                break
            except Exception as e:                                 # noqa: BLE001
                err = e
        if rows is None:
            raise err
        if not rows:
            break
        for b in ict_alerts.parse_binance(rows):
            out[int(b["time"].timestamp())] = b
        first = rows[0][0]
        if first // 1000 <= start_ts or first >= end:
            break
        end = first
    return [out[k] for k in sorted(out) if start_ts <= k < end_ts]


def yahoo_history(symbols, tf, start_ts, end_ts, getj):
    """Candles from Yahoo in windows of YAHOO_WINDOW_DAYS (period1 / period2); the first symbol that answers wins."""
    interval = ict_alerts.YAHOO_TF[tf][0]
    last = None
    for sym in symbols:
        out, t, ok = {}, int(start_ts), False
        while t < end_ts:
            t2 = min(end_ts, t + YAHOO_WINDOW_DAYS * 86400)
            data = None
            for host in ict_alerts.YAHOO_HOSTS:
                try:
                    data = getj(f"https://{host}/v8/finance/chart/{sym}?interval={interval}&period1={t}&period2={int(t2)}")
                    break
                except Exception as e:                             # noqa: BLE001
                    last = e
            if data is not None:
                try:
                    for b in ict_alerts.parse_yahoo(data):
                        out[int(b["time"].timestamp())] = b
                    ok = True
                except ValueError as e:
                    last = e
            t = int(t2)
        if ok and out:
            return [out[k] for k in sorted(out)]
    raise last or RuntimeError("no data")


def history(inst, tf, days, now_ts=None, cache_dir=CACHE_DIR, getj=None):
    """(bars oldest first, notes). Clamps the span to the provider limit, serves from the cache and downloads only what the cache lacks."""
    getj = getj or ict_alerts.fetch_json
    now_ts = int(now_ts or time.time())
    notes = []
    if inst["source"] != "binance" and days > YAHOO_MAX_DAYS.get(tf, 60):
        notes.append(f"{tf}: Yahoo keeps at most {YAHOO_MAX_DAYS.get(tf, 60)} days, clamped from {days}")
        days = YAHOO_MAX_DAYS.get(tf, 60)
    start = now_ts - int(days * 86400)
    path = _cache_path(cache_dir, inst, tf)
    cache = _cache_load(path)
    have_from, have_to = (min(cache), max(cache)) if cache else (None, None)
    need = []
    if not cache or have_from > start + TF_SEC[tf] * 3:
        need.append((start, have_from if cache else now_ts))
    if cache and now_ts - have_to > TF_SEC[tf] * 2:
        need.append((have_to, now_ts))
    for a, b in need:
        if inst["source"] == "binance":
            got = binance_history(inst["id"], tf, a, b, getj)
        else:
            got = yahoo_history([inst["id"]] + list(inst.get("fallbacks", [])), tf, a, b, getj)
        for bar in got:
            cache[int(bar["time"].timestamp())] = _row(bar)
    if need:
        _cache_save(path, cache)
    # the last candle may still be forming: only closed candles are exported
    rows = [_bar(k, cache[k]) for k in sorted(cache) if start <= k and k + TF_SEC[tf] <= now_ts]
    return rows, notes


# ----------------------------------------------------------------------------------------------------------------------------- MT5 files
_TF_NAMES = {"M1": "1m", "M5": "5m", "M15": "15m", "M30": "30m", "H1": "1h", "H4": "4h", "D1": "1d", "1M": "1m", "5M": "5m", "15M": "15m", "1H": "1h", "4H": "4h", "1D": "1d"}


def mt5_symbol_tf(path, bars=None):
    """(canonical symbol, tf label) from a file name like XAUUSDm_M5.csv, XAUUSD.m,M15,2026.csv or USTEC_H1.csv; the tf falls back to the candle spacing."""
    stem = os.path.splitext(os.path.basename(path))[0].upper()
    tf = next((_TF_NAMES[t] for t in re.split(r"[^A-Z0-9]+", stem) if t in _TF_NAMES), None)
    sym = re.split(r"[^A-Z0-9.#]+", stem)[0]
    if tf is None and bars and len(bars) > 2:
        gaps = sorted(int((bars[i + 1]["time"] - bars[i]["time"]).total_seconds()) for i in range(min(len(bars) - 1, 200)))
        med = gaps[len(gaps) // 2]
        tf = next((k for k, v in TF_SEC.items() if v == med), None)
    alias = {"GOLD": "XAUUSD", "XAUUSD": "XAUUSD", "USTEC": "US100", "NAS100": "US100", "NDX": "US100", "US30": "US30", "DJ30": "US30", "WS30": "US30", "BTCUSDT": "BTCUSD"}
    canon = alias.get(sym) or markets.canonical(sym)
    return canon, tf


def import_mt5(paths, out_dir, tz_offset=0.0):
    """Normalize MT5 exports (CSV / TSV / semicolon, <DATE>,<TIME> or one time column, broker clock) into <SYMBOL>_<TF>.csv with UTC epoch times.
    Returns ([(file, rows)], problems)."""
    import backtest_runner
    done, problems = [], []
    for p in paths:
        try:
            bars, bad = backtest_runner.load_csv(p, tz_offset)
        except (OSError, ValueError) as e:
            problems.append(f"{os.path.basename(p)}: {e}")
            continue
        if not bars:
            problems.append(f"{os.path.basename(p)}: no usable candles")
            continue
        sym, tf = mt5_symbol_tf(p, bars)
        if not tf:
            problems.append(f"{os.path.basename(p)}: timeframe unknown (put M5 / M15 / H1 in the file name)")
            continue
        path = os.path.join(out_dir, f"{sym}_{tf.upper()}.csv")
        write_csv(path, bars)
        done.append((path, len(bars)))
        if bad:
            problems.append(f"{os.path.basename(p)}: {len(bad)} bad rows skipped (first: {bad[0]})")
    return done, problems


# ----------------------------------------------------------------------------------------------------------------------------- latest candles (old behaviour)
def export(names, out_dir, tfs=TFS, get=None, days=None, history_fn=None):
    """Write <out_dir>/<NAME>_<TF>.csv per market and timeframe. Returns [(file, rows)] and the problems; one failing feed never stops the others.
    days=None: the latest candles of the bot's own feed (about 300). days=N: the history() path."""
    get = get or ict_alerts.get_candles
    history_fn = history_fn or history
    done, problems = [], []
    for name in names:
        inst = ict_alerts.INSTRUMENTS.get(name)
        if not inst:
            problems.append(f"{name}: unknown market")
            continue
        for tf in tfs:
            try:
                if days:
                    bars, notes = history_fn(inst, tf, days)
                    problems += [f"{name} {n}" for n in notes]
                else:
                    bars = get(inst, tf)
            except Exception as e:                                 # noqa: BLE001
                problems.append(f"{name} {tf}: {str(e)[:80]}")
                continue
            if not bars:
                problems.append(f"{name} {tf}: no candles")
                continue
            path = os.path.join(out_dir, f"{name}_{tf.upper()}.csv")
            write_csv(path, bars)
            done.append((path, len(bars)))
    return done, problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("markets", nargs="*", default=["XAUUSD", "BTCUSD"])
    ap.add_argument("--out", default="candles_export")
    ap.add_argument("--days", type=float, help="history span in days (provider limits apply)")
    ap.add_argument("--weeks", type=float, help="history span in weeks")
    ap.add_argument("--tf", default=",".join(TFS), help="timeframes, comma separated (5m,15m,1h)")
    ap.add_argument("--from-mt5", nargs="+", metavar="FILE", help="normalize MT5 export files instead of downloading")
    ap.add_argument("--tz-offset", type=float, default=0.0, help="MT5 files: hours the broker clock is ahead of UTC")
    a = ap.parse_args(argv)
    if a.from_mt5:
        done, problems = import_mt5(a.from_mt5, a.out, a.tz_offset)
    else:
        days = a.days or (a.weeks * 7 if a.weeks else None)
        done, problems = export([m.upper() for m in a.markets], a.out, tuple(t.strip() for t in a.tf.split(",") if t.strip()), days=days)
    for path, n in done:
        print(f"{path}: {n} candles")
    for p in problems:
        print("problem:", p)
    print(f"done: {len(done)} files in {a.out}/" + ("" if done else " (nothing was exported)"))
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
