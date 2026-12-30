"""MEASUREMENT ONLY (never changes a decision, never writes a log): how much do the two VWAP session anchors in the bot disagree on real candles?

  anchor A  indicators.session_start(market, t)        -> the main chain's VWAP line (selective.py) and the add-on VWAP view
  anchor B  indicators_quant.session_start(t, market)  -> the quant score matrix (VWAP position points) and its +-2 sigma veto

For every closed candle of a CSV (the files made by export_candles.py / fetch_*_history.py / an MT5 export) it computes the z-score of the close against the
session VWAP under both anchors, using only candles that were closed at that moment (no look-ahead), and reports:
  - how often the two z-scores sit on different sides of VWAP (this flips the 10 'VWAP position' points of the matrix for a BUY / SELL),
  - how often the +-2 sigma veto (no BUY above +2, no SELL below -2) fires under one anchor but not the other,
  - the mean / largest absolute difference of z.
Run (Termux):  python vwap_anchor_compare.py XAUUSD XAUUSD_M15.csv [--tz-hours 0] [--max-bars 5000]
Without volume in the CSV the VWAP is equal-weighted (said in the output). It measures; it proves nothing about profit."""
from __future__ import annotations

import argparse
import sys

import backtest_runner
import indicators
import indicators_quant as iq

BAR = 900
SIGMA = iq.SIGMA_BLOCK


def compare(bars, market, max_bars=None, trace=None):
    """Return the counters for a list of M15 bars (oldest first). Pure function: nothing is written."""
    out = {"market": market, "bars": 0, "both": 0, "side_diff": 0, "veto_buy_diff": 0, "veto_sell_diff": 0, "veto_buy_a": 0, "veto_buy_b": 0,
           "veto_sell_a": 0, "veto_sell_b": 0, "abs_dz_sum": 0.0, "abs_dz_max": 0.0, "weighted": None, "start_same": 0}
    n = len(bars)
    first = max(0, n - max_bars) if max_bars else 0
    for i in range(first, n):
        now_ts = int(bars[i]["time"].timestamp()) + BAR
        a_start, b_start = indicators.session_start(market, now_ts), iq.session_start(now_ts, market)
        lo = min(a_start, b_start)
        window = [b for b in bars[max(0, i - 400):i + 1] if int(b["time"].timestamp()) >= lo]
        va, vb = indicators.vwap_bands(window, a_start), indicators.vwap_bands(window, b_start)
        out["bars"] += 1
        out["start_same"] += a_start == b_start
        if not va or not vb:
            continue
        out["both"] += 1
        out["weighted"] = va["weighted"]
        za, zb = va["z"], vb["z"]
        if trace is not None:
            trace.append((i, za, zb))
        out["side_diff"] += (za > 0) != (zb > 0)
        ba, bb, sa, sb = za >= SIGMA, zb >= SIGMA, za <= -SIGMA, zb <= -SIGMA
        out["veto_buy_a"] += ba
        out["veto_buy_b"] += bb
        out["veto_sell_a"] += sa
        out["veto_sell_b"] += sb
        out["veto_buy_diff"] += ba != bb
        out["veto_sell_diff"] += sa != sb
        d = abs(za - zb)
        out["abs_dz_sum"] += d
        out["abs_dz_max"] = max(out["abs_dz_max"], d)
    return out


def render(r):
    n = r["both"] or 1
    pct = lambda x: f"{100.0 * x / n:.1f}%"                      # noqa: E731
    return "\n".join([
        f"VWAP ANCHOR COMPARISON {r['market']}  ({r['bars']} closed M15 candles, {r['both']} with both VWAPs available)",
        f"  weighting: {'volume weighted' if r['weighted'] else 'equal weights (no volume in the file)'}",
        f"  same session start: {pct(r['start_same'])} of the candles (the VWAP is identical there)",
        f"  price on different sides of VWAP (flips the matrix VWAP points): {r['side_diff']} = {pct(r['side_diff'])}",
        f"  +2 sigma BUY veto: anchor A {r['veto_buy_a']}, anchor B {r['veto_buy_b']}, disagree {r['veto_buy_diff']} = {pct(r['veto_buy_diff'])}",
        f"  -2 sigma SELL veto: anchor A {r['veto_sell_a']}, anchor B {r['veto_sell_b']}, disagree {r['veto_sell_diff']} = {pct(r['veto_sell_diff'])}",
        f"  |z_A - z_B|: mean {r['abs_dz_sum'] / n:.2f}, max {r['abs_dz_max']:.2f}",
        "  A = main chain VWAP line / add-on; B = quant matrix and its veto. Measurement only: no setting or decision was changed."])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("market")
    ap.add_argument("csv")
    ap.add_argument("--tz-hours", type=float, default=0.0)
    ap.add_argument("--max-bars", type=int, default=None)
    a = ap.parse_args(argv)
    bars, problems = backtest_runner.load_csv(a.csv, a.tz_hours)
    if problems:
        print(f"{len(problems)} CSV row problems (first: {problems[0]})")
    if len(bars) < 60:
        print("not enough candles (need at least 60 M15 candles)")
        return 1
    print(render(compare(bars, a.market.upper(), a.max_bars)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
