"""Export the bot's own free-feed candles to CSV files (time,open,high,low,close) so they can be shared and replayed.

    python export_candles.py                      # XAUUSD and BTCUSD, M5 / M15 / H1, into ./candles_export/
    python export_candles.py XAUUSD US100 --out my_folder

Uses the same free feeds as the bot (no key, no account, read only). Epoch times are UTC. Nothing is sent anywhere: you attach the files yourself.
Only candles are written: no settings, no tokens, no balances."""
from __future__ import annotations

import argparse
import csv
import os
import sys

import ict_alerts

TFS = ("5m", "15m", "1h")


def export(names, out_dir, tfs=TFS, get=None):
    """Write <out_dir>/<NAME>_<TF>.csv per market and timeframe. Returns [(file, rows)] and the list of problems; one failing feed never stops the others."""
    get = get or ict_alerts.get_candles
    os.makedirs(out_dir, exist_ok=True)
    done, problems = [], []
    for name in names:
        inst = ict_alerts.INSTRUMENTS.get(name)
        if not inst:
            problems.append(f"{name}: unknown market")
            continue
        for tf in tfs:
            try:
                bars = get(inst, tf)
            except Exception as e:                                 # noqa: BLE001
                problems.append(f"{name} {tf}: {str(e)[:80]}")
                continue
            if not bars:
                problems.append(f"{name} {tf}: no candles")
                continue
            path = os.path.join(out_dir, f"{name}_{tf.upper()}.csv")
            with open(path, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["time", "open", "high", "low", "close"])
                for b in bars:
                    w.writerow([int(b["time"].timestamp()), b["open"], b["high"], b["low"], b["close"]])
            done.append((path, len(bars)))
    return done, problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("markets", nargs="*", default=["XAUUSD", "BTCUSD"])
    ap.add_argument("--out", default="candles_export")
    a = ap.parse_args(argv)
    done, problems = export([m.upper() for m in a.markets], a.out)
    for path, n in done:
        print(f"{path}: {n} candles")
    for p in problems:
        print("problem:", p)
    print(f"done: {len(done)} files in {a.out}/" + ("" if done else " (nothing was exported: the feed is unreachable)"))
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
