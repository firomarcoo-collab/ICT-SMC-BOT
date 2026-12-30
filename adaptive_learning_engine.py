"""Adaptive learning engine (signals only). It RECORDS every unified confirmed signal with its market context and its final result in R,
measures each strategy per market and market regime, and PROPOSES bounded strategy-weight factors. It never touches the mandatory
confirmation rules, the freshness limit, the risk filters or the central direction.

Safety design (what the user asked for):
  * default mode is OBSERVE: factors are computed and logged next to the live score, the live decision does not change (ADAPTIVE_MODE=apply
    switches the validated factors on, and only validated ones).
  * a factor needs ADAPTIVE_MIN_N closed signals for its (strategy, market, regime) key before it can differ from 1.0 (default 30), is
    smoothed toward 1.0 for small samples, and stays inside ADAPTIVE_W_MIN..ADAPTIVE_W_MAX (default 0.7..1.3).
  * only CLOSED signals are used. A candidate version is validated out of sample (chronological split, no look-ahead) before it can be active;
    an active version that performs worse than before is rolled back to the last validated one. Every change is written to an audit log.
Files (all git-ignored): adaptive_signals.jsonl, adaptive_weights.json, adaptive_audit.jsonl."""
from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone

STRATS = ("smc", "scalper", "pulse")
LABEL = {"smc": "SMC Prime", "scalper": "ICT Session Scalper", "pulse": "Order Flow Pulse"}
REGIMES = ("STRONG_BULL", "STRONG_BEAR", "RANGE", "HIGH_VOL", "LOW_VOL", "REVERSAL", "ABNORMAL", "UNKNOWN")


# ---- settings --------------------------------------------------------------------------------------------------------------------------
def _f(name, default):
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return float(default)


def signals_file():
    return os.environ.get("ADAPTIVE_SIGNALS_FILE", "adaptive_signals.jsonl")


def weights_file():
    return os.environ.get("ADAPTIVE_WEIGHTS_FILE", "adaptive_weights.json")


def audit_file():
    return os.environ.get("ADAPTIVE_AUDIT_FILE", "adaptive_audit.jsonl")


def enabled():
    return os.environ.get("ADAPTIVE", "1") != "0"


def mode():
    return "apply" if os.environ.get("ADAPTIVE_MODE", "observe") == "apply" else "observe"


def min_n():
    return int(_f("ADAPTIVE_MIN_N", 30))


def w_bounds():
    return _f("ADAPTIVE_W_MIN", 0.7), _f("ADAPTIVE_W_MAX", 1.3)


def window():
    return int(_f("ADAPTIVE_WINDOW", 200))


def shrink_k():
    return _f("ADAPTIVE_SHRINK_K", 30)


# ---- market regime ---------------------------------------------------------------------------------------------------------------------
def detect_regime(m15, h4_trend=None, h1_trend=None, adx=None):
    """One of REGIMES from closed M15 candles + the H4 / H1 trends (+ ADX when known). Pure and cheap. 'ABNORMAL' = news-like candle or extreme
    volatility (no news calendar is used: it is read from the price action only, and says so)."""
    try:
        import volatility_engine as ve
        vol = ve.regime(m15 or [])
        if vol["regime"] == "extreme" or (m15 and ve.abnormal_candle(m15)):
            return "ABNORMAL"
        if vol["regime"] == "high":
            return "HIGH_VOL"
        if {h4_trend, h1_trend} == {"up", "down"}:
            return "REVERSAL"
        strong = adx is None or adx >= 20
        if h4_trend == h1_trend == "up" and strong:
            return "STRONG_BULL"
        if h4_trend == h1_trend == "down" and strong:
            return "STRONG_BEAR"
        if vol["regime"] == "low":
            return "LOW_VOL"
        return "RANGE" if vol["regime"] != "unknown" or h1_trend in ("range", None) else "UNKNOWN"
    except Exception:                                              # noqa: BLE001
        return "UNKNOWN"


# ---- recording -------------------------------------------------------------------------------------------------------------------------
def _append(path, row):
    try:
        with open(path, "a") as f:
            f.write(json.dumps(row, default=str) + "\n")
        return True
    except OSError:
        return False


def _read(path):
    """Dict rows of a jsonl file. A damaged line / non-object row / unreadable file is skipped (never raises), see safe_io."""
    import safe_io
    return safe_io.read_jsonl(path)


def _ctx():
    try:
        import run_context
        return run_context.stamp()
    except Exception:                                              # noqa: BLE001
        return "unknown"


def record_signal(sig_id, market, side, main, modules, score, now_ts, adaptive=None):
    """One line per unified CONFIRMED signal, with the context it was taken in. Never raises; one line per id."""
    try:
        if not enabled() or any(r.get("id") == sig_id and r.get("type") == "signal" for r in _read(signals_file())):
            return False
        tr = (main or {}).get("trends") or {}
        try:
            import session_engine
            sess = session_engine.status(market, now_ts).get("session") or "OFF"
        except Exception:                                          # noqa: BLE001
            sess = "UNKNOWN"
        return _append(signals_file(), {
            "type": "signal", "id": sig_id, "ts": int(now_ts), "market": market, "side": side, "regime": tr.get("regime", "UNKNOWN"), "session": sess,
            "agree": sorted(k for k, v in (modules or {}).items() if v and str(v).lower() == ("buy" if side in ("buy", "long") else "sell")),
            "against": sorted(k for k, v in (modules or {}).items() if v and str(v).lower() in ("buy", "sell")
                              and str(v).lower() != ("buy" if side in ("buy", "long") else "sell")),
            "ctx": _ctx(), "score": score, "adaptive_score": (adaptive or {}).get("score"), "entry": (main or {}).get("entry"), "sl": (main or {}).get("sl"),
            "tp1": (main or {}).get("tp1"), "tp2": (main or {}).get("tp2"), "trends": {k: tr.get(k) for k in ("h4", "h1", "m15")}})
    except Exception:                                              # noqa: BLE001
        return False


def record_result(sig_ref, outcome, mfe=None, mae=None, now_ts=None):
    """A tracked signal closed ('win' / 'loss'). R is approximated from the signal's own levels (win = reward/risk to its target,
    loss = -1R); unfinished or unfilled signals are never recorded. Returns True when written once."""
    try:
        if outcome not in ("win", "loss"):
            return False
        rows = _read(signals_file())
        sig = next((r for r in rows if r.get("type") == "signal" and sig_ref and str(r["id"]).endswith(str(sig_ref))), None)
        if not sig or any(r.get("type") == "result" and r.get("id") == sig["id"] for r in rows):
            return False
        risk = abs((sig.get("entry") or 0) - (sig.get("sl") or 0))
        reward = abs((sig.get("tp2") or 0) - (sig.get("entry") or 0))
        r = (reward / risk if risk else 0.0) if outcome == "win" else -1.0
        return _append(signals_file(), {"type": "result", "id": sig["id"], "ts": int(now_ts or datetime.now(timezone.utc).timestamp()),
                                        "outcome": outcome, "R": round(r, 2), "mfe": mfe, "mae": mae})
    except Exception:                                              # noqa: BLE001
        return False


def closed(rows=None):
    """Closed signals joined with their results, oldest first (the only data the learning ever sees). Rows without an id / a numeric R are skipped."""
    rows = rows if rows is not None else _read(signals_file())
    res = {}
    for r in rows:
        if r.get("type") == "result" and r.get("id") is not None:
            try:
                float(r["R"])
            except (KeyError, TypeError, ValueError):
                continue
            res[r["id"]] = r
    out = [dict(r, R=res[r["id"]]["R"], outcome=res[r["id"]].get("outcome"), closed_ts=res[r["id"]].get("ts") or 0) for r in rows
           if r.get("type") == "signal" and r.get("id") in res]
    return sorted(out, key=lambda r: r["closed_ts"])


# ---- statistics ------------------------------------------------------------------------------------------------------------------------
def stats(rs):
    """n, wins, win_rate, profit_factor, expectancy (= average R), max_drawdown (in R), lower bound of the average R (95%)."""
    rs = [float(x) for x in rs]
    n = len(rs)
    if not n:
        return {"n": 0, "wins": 0, "win_rate": None, "pf": None, "expectancy": None, "max_dd": 0.0, "ci_low": None}
    wins = sum(1 for x in rs if x > 0)
    gp, gl = sum(x for x in rs if x > 0), -sum(x for x in rs if x < 0)
    mean = sum(rs) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in rs) / (n - 1)) if n > 1 else 0.0
    peak = cum = dd = 0.0
    for x in rs:
        cum += x
        peak = max(peak, cum)
        dd = max(dd, peak - cum)
    return {"n": n, "wins": wins, "win_rate": round(100.0 * wins / n, 1), "pf": (round(gp / gl, 2) if gl else None),
            "expectancy": round(mean, 3), "max_dd": round(dd, 2), "ci_low": round(mean - 1.96 * sd / math.sqrt(n), 3) if n > 1 else None}


def by_key(rows, market=None):
    """{(strategy, market, regime): [R, ...]} from closed signals (a strategy is credited only when it agreed with the confirmed side)."""
    out = {}
    for r in rows:
        if market and r["market"] != market:
            continue
        for s in r.get("agree", []):
            if s in STRATS:
                out.setdefault((s, r["market"], r.get("regime", "UNKNOWN")), []).append(r["R"])
    return out


# ---- factors ---------------------------------------------------------------------------------------------------------------------------
def factor(rs):
    """Weight factor for one key from its R series (oldest first): 1.0 below the minimum sample; otherwise 1 + shrunk average R, no boost
    unless the average R is statistically above 0 and the recent half is not negative, bounded to W_MIN..W_MAX."""
    lo, hi = w_bounds()
    rs = [float(x) for x in rs][-window():]
    n = len(rs)
    if n < min_n():
        return 1.0, f"sample {n}/{min_n()}: not enough closed signals"
    s = stats(rs)
    shrunk = s["expectancy"] * n / (n + shrink_k())
    f = 1.0 + shrunk
    note = f"avg R {s['expectancy']}, PF {s['pf']}, n {n}"
    if f > 1.0:
        recent = rs[n // 2:]
        if (s["ci_low"] is None or s["ci_low"] <= 0) or sum(recent) / len(recent) < 0:
            f, note = 1.0, note + " (no boost: not significant or recent half negative)"
    return round(min(hi, max(lo, f)), 3), note


def candidate(rows):
    """{'market|regime|strategy': factor} for every key with a real (non-1.0) factor, from the given closed rows only."""
    out = {}
    for (s, m, g), rs in by_key(rows).items():
        f, _ = factor(rs)
        if f != 1.0:
            out[f"{m}|{g}|{s}"] = f
    return out


def validate(rows):
    """Out-of-sample check: factors are built on the first 70% (by close time) and judged on the last 30%. A boost needs a positive
    average R out of sample, a cut a non-positive one; every changed key must pass and have enough out-of-sample data. Returns (ok, why, cand)."""
    rows = sorted(rows, key=lambda r: r["closed_ts"])
    cut = int(len(rows) * 0.7)
    train, test = rows[:cut], rows[cut:]
    cand = candidate(train)
    if not cand:
        return False, "no key has enough closed signals in the training part yet", {}
    tk = by_key(test)
    need = max(3, min_n() // 3)
    for key, f in cand.items():
        m, g, s = key.split("|")
        rs = tk.get((s, m, g), [])
        if len(rs) < need:
            return False, f"{key}: only {len(rs)} out-of-sample signals ({need} needed)", cand
        avg = sum(rs) / len(rs)
        if (f > 1.0 and avg <= 0) or (f < 1.0 and avg > 0):
            return False, f"{key}: out-of-sample average R {avg:.2f} disagrees with factor {f}", cand
    return True, "all changed keys confirmed out of sample", cand


# ---- versions, audit, rollback ---------------------------------------------------------------------------------------------------------
def _load_w():
    try:
        with open(weights_file(), encoding="utf-8", errors="replace") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            d = {}
    except (OSError, ValueError):
        d = {}
    if not isinstance(d.get("versions"), list):
        d["versions"] = []
    d["versions"] = [v for v in d["versions"] if isinstance(v, dict) and "version" in v]
    d.setdefault("versions", [])        # [{version, ts, factors, validated, why}]
    d.setdefault("active", 0)           # 0 = base weights (no factors)
    return d


def _save_w(d):
    try:
        with open(weights_file(), "w") as f:
            json.dump(d, f, indent=1)
    except OSError:
        pass


def audit(event, **kw):
    _append(audit_file(), dict({"ts": int(datetime.now(timezone.utc).timestamp()), "event": event}, **kw))


def update(now_ts=None):
    """Re-evaluate: build a candidate from the closed signals, validate it, store it as a NEW version (never edits an old one) and,
    only in apply mode and only when validated, make it active. Also runs the rollback check. Returns a short dict."""
    now_ts = int(now_ts or datetime.now(timezone.utc).timestamp())
    rows = closed()
    d = _load_w()
    rb = check_rollback(d, rows, now_ts)
    ok, why, cand = validate(rows)
    last = d["versions"][-1]["factors"] if d["versions"] else None
    out = {"closed": len(rows), "validated": ok, "why": why, "candidate": cand, "rolled_back": rb, "new_version": None}
    if cand and cand != last:
        v = {"version": len(d["versions"]) + 1, "ts": now_ts, "factors": cand, "validated": ok, "why": why, "closed_at_creation": len(rows)}
        d["versions"].append(v)
        out["new_version"] = v["version"]
        audit("version_created", version=v["version"], validated=ok, why=why, factors=cand)
        if ok and mode() == "apply" and os.environ.get("ADAPTIVE_AUTO_ACTIVATE") == "1":      # off by default: a version goes live only after your explicit approval
            d["active"] = v["version"]
            v["activated_ts"] = now_ts
            audit("version_activated", version=v["version"])
        elif ok:
            audit("version_awaiting_approval", version=v["version"], note="validated but NOT active: approve it explicitly (adaptive_proposals.py approve)")
    _save_w(d)
    return out


def check_rollback(d, rows, now_ts):
    """If the active version made things worse (average R of the signals closed since it went live is negative with enough samples and
    below the average before), go back to the last validated earlier version (or the base weights). Returns the version rolled back from."""
    act = d.get("active", 0)
    if not act:
        return None
    ver = next((v for v in d["versions"] if v["version"] == act), None)
    if not ver:
        return None
    since = [r["R"] for r in rows if r["closed_ts"] >= ver.get("activated_ts", ver["ts"])]
    before = [r["R"] for r in rows if r["closed_ts"] < ver.get("activated_ts", ver["ts"])]
    if len(since) >= max(5, min_n() // 2) and sum(since) / len(since) < 0 and (not before or sum(since) / len(since) < sum(before) / len(before)):
        prev = [v["version"] for v in d["versions"] if v["version"] < act and v.get("validated")]
        d["active"] = prev[-1] if prev else 0
        audit("rollback", from_version=act, to_version=d["active"], avg_r_since=round(sum(since) / len(since), 3), n=len(since))
        return act
    return None


def active_factors():
    d = _load_w()
    v = next((x for x in d["versions"] if x["version"] == d.get("active", 0)), None)
    return dict(v["factors"]) if v else {}


def factors_for(market, regime):
    """{'smc': f, 'scalper': f, 'pulse': f} for the live decision. 1.0 everywhere unless mode=apply AND a validated version is active."""
    base = {s: 1.0 for s in STRATS}
    if not enabled() or mode() != "apply":
        return base
    lo, hi = w_bounds()
    act = active_factors()
    for s in STRATS:
        f = act.get(f"{market}|{regime}|{s}")
        if f:
            base[s] = min(hi, max(lo, f))
    return base


def preview_factors(market, regime):
    """Factors that WOULD apply (latest candidate, validated or not): for the observe-mode comparison only."""
    d = _load_w()
    cand = d["versions"][-1]["factors"] if d["versions"] else {}
    return {s: cand.get(f"{market}|{regime}|{s}", 1.0) for s in STRATS}


# ---- quality bands and reports ---------------------------------------------------------------------------------------------------------
def quality(score):
    """Band of a 0-100 score. A calibration label, never a win probability."""
    if score is None:
        return "NOT COMPUTED"
    return "REJECT" if score < 70 else "WAIT" if score < 80 else "QUALIFIED SETUP" if score < 90 else "HIGH CONFLUENCE"


def report(rows=None):
    rows = rows if rows is not None else closed()
    allr = stats([r["R"] for r in rows])
    per = {}
    for (s, m, g), rs in by_key(rows).items():
        per.setdefault(m, {}).setdefault(s, []).extend(rs)
    best = worst = None
    for m, d in per.items():
        for s, rs in d.items():
            st = stats(rs)
            if st["n"] >= 3:
                cand = (st["expectancy"], f"{LABEL[s]} on {m}")
                best = max(best, cand) if best else cand
                worst = min(worst, cand) if worst else cand
    return {"overall": allr, "per_market": {m: {s: stats(rs) for s, rs in d.items()} for m, d in per.items()}, "best": best, "worst": worst,
            "per_session": per_session(rows)}


def per_session(rows):
    """{market: {session: {strategy: stats}}}: each strategy measured alone per market and session (statistics only: a small n changes no weight,
    factors keep their ADAPTIVE_MIN_N rule). Rows recorded before sessions were stored count as UNKNOWN."""
    out = {}
    for r in rows:
        for st in r.get("agree", []):
            if st in STRATS:
                out.setdefault(r["market"], {}).setdefault(r.get("session", "UNKNOWN"), {}).setdefault(st, []).append(r["R"])
    return {m: {g: {st: stats(rs) for st, rs in d.items()} for g, d in ses.items()} for m, ses in out.items()}


def rollback_to(version, why="manual"):
    """Manual return to an earlier stored version (0 = base weights). Versions are never edited or deleted; the change is audited. Returns True/False."""
    d = _load_w()
    if version != 0 and not any(v["version"] == version for v in d["versions"]):
        return False
    old = d.get("active", 0)
    d["active"] = version
    _save_w(d)
    audit("manual_rollback", from_version=old, to_version=version, why=why)
    return True


def summary_text(open_signals=0, regimes=None):
    """English text for Telegram / the board. Counts and averages of closed signals; never a promise."""
    sigs = [r for r in _read(signals_file()) if r.get("type") == "signal"]
    rows = closed()
    rep = report(rows)
    o = rep["overall"]
    d = _load_w()
    lines = ["KENAN TRADER AI - ADAPTIVE LEARNING REPORT (signals only)",
             f"Confirmed signals recorded: {len(sigs)} | closed: {o['n']} | still open: {open_signals}",
             (f"Wins {o['wins']} / losses {o['n'] - o['wins']} | win rate {o['win_rate']}% | profit factor {o['pf']} | avg R {o['expectancy']} | "
              f"max drawdown {o['max_dd']}R") if o["n"] else "No closed signals yet: nothing to learn from.",
             f"Mode: {mode().upper()} | weights version active: {d.get('active', 0)} (of {len(d['versions'])}) | minimum sample per key: {min_n()}"]
    if regimes:
        lines.append("Current regimes: " + ", ".join(f"{m} {g}" for m, g in regimes.items()))
    if rep["best"]:
        lines.append(f"Best so far: {rep['best'][1]} (avg R {rep['best'][0]}) | weakest: {rep['worst'][1]} (avg R {rep['worst'][0]})")
    for v in d["versions"][-1:]:
        lines.append(f"Latest weight proposal v{v['version']}: {'validated' if v['validated'] else 'NOT validated'} ({v['why']})")
    lines.append("Small samples prove nothing. Scores are calibration labels, not win probabilities. The learning never changes the mandatory rules.")
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "update":
        print(json.dumps(update(), indent=1, default=str))
    else:
        print(summary_text())
