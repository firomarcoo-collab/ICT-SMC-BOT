"""Evaluation of the add-on layer against the baseline: per engine / market / session / regime, Walk-Forward with an out-of-sample part, costs, and a
promotion verdict that needs expectancy, profit factor, drawdown AND a minimum sample. It changes no weight and no threshold (weights stay under
adaptive_learning_engine, which keeps its own versions and rollback_to): this module only measures and reports.

A trade row is a dict: {'r': result in R (before costs), 'cost_r': spread+commission+slippage in R (optional), 'ts', 'market', 'session', 'regime', 'engines': [...]}."""
import os


def min_trades():
    return int(float(os.environ.get("ADDON_MIN_TRADES") or os.environ.get("TRIAL_MIN_TRADES") or 30))


def net_r(t):
    return float(t["r"]) - float(t.get("cost_r") or 0.0)


def metrics(trades):
    """{n, win_rate, expectancy_r, profit_factor, max_drawdown_r, sample}. Win rate is reported but never used to judge."""
    rs = [net_r(t) for t in trades]
    n = len(rs)
    out = {"n": n, "win_rate": None, "expectancy_r": None, "profit_factor": None, "max_drawdown_r": None, "sample": "INSUFFICIENT_SAMPLE" if n < min_trades() else "OK"}
    if not n:
        return out
    wins, losses = [x for x in rs if x > 0], [-x for x in rs if x < 0]
    eq = peak = dd = 0.0
    for x in rs:
        eq += x
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    out.update(win_rate=round(len(wins) / n, 3), expectancy_r=round(sum(rs) / n, 3), max_drawdown_r=round(dd, 2),
               profit_factor=(round(sum(wins) / sum(losses), 2) if losses else None))
    return out


def group_by(trades, key):
    g = {}
    for t in trades:
        ks = t.get(key) if isinstance(t.get(key), (list, tuple)) else [t.get(key)]
        for k in ks:
            g.setdefault(k, []).append(t)
    return {k: metrics(v) for k, v in sorted(g.items(), key=lambda kv: str(kv[0]))}


def walk_forward(trades, folds=4, train_frac=0.6):
    """Chronological folds: each fold = a train window then an out-of-sample test window; ONLY the test windows are scored. Returns {'folds', 'oos': metrics}.
    Parameters tuned on a train window must never be judged on it: this function never returns train metrics as results."""
    ts = sorted(trades, key=lambda t: t["ts"])
    if len(ts) < folds * 4:
        return {"folds": [], "oos": metrics([]), "note": "too few trades for a walk-forward"}
    size = len(ts) // folds
    oos, rows = [], []
    for f in range(folds):
        seg = ts[f * size:(f + 1) * size if f < folds - 1 else len(ts)]
        cut = int(len(seg) * train_frac)
        test = seg[cut:]
        oos += test
        rows.append({"fold": f + 1, "train_n": cut, "test_n": len(test), "test": metrics(test)})
    return {"folds": rows, "oos": metrics(oos)}


def compare(baseline, candidate):
    """Verdict on out-of-sample trades of the SAME period: PROMOTE only when the candidate has an adequate sample AND a higher expectancy AND a profit factor not lower
    AND a drawdown not larger. Anything else is KEEP_BASELINE / INSUFFICIENT_SAMPLE. Win rate alone never promotes."""
    b, c = metrics(baseline), metrics(candidate)
    if c["sample"] != "OK" or b["sample"] != "OK":
        return {"verdict": "INSUFFICIENT_SAMPLE", "baseline": b, "candidate": c}
    better = (c["expectancy_r"] > b["expectancy_r"] and (c["profit_factor"] or 0) >= (b["profit_factor"] or 0) and c["max_drawdown_r"] <= b["max_drawdown_r"])
    return {"verdict": "PROMOTE_CANDIDATE" if better else "KEEP_BASELINE", "baseline": b, "candidate": c}


def tuned_leak(train_ts_max, trades):
    """Trades that happened at or before the end of the window used to tune the weights: they must not be used as test evidence."""
    return [t for t in trades if t["ts"] <= train_ts_max]
