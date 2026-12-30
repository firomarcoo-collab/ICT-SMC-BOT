"""Adaptive learning: PROPOSE only (Phase H), on top of adaptive_learning_engine (it already records signals, keeps versions and rolls back).

What this adds:
  * strategy x market x regime AND strategy x market x session analysis from clean data (duplicates, invalid and untrusted rows removed: same rules as
    the performance report);
  * walk-forward validation: expanding window, every fold trains on the PAST only and is judged on the next chunk; a proposal needs most folds to agree;
  * overfitting guards: minimum sample per key, minimum out-of-sample size per fold, multiple-testing correction (Bonferroni over the keys tested), a
    maximum step from the current factor, factors bounded by the engine's W_MIN..W_MAX, and no proposal at all from small samples;
  * a plain-English reason for every proposal AND every rejection, written to weight_proposals.jsonl (append-only);
  * a weight audit: the live strategy weights next to what each strategy measured;
  * explicit approval and rollback helpers. NOTHING here activates a weight by itself: `propose` never touches the weights file; `approve` needs a note
    from you and a version the engine validated AND walk-forward confirmed; the live decision changes only when ADAPTIVE_MODE=apply is also set.
The learning can never relax SMC Prime or the UNIFIED CONFIRMED conditions: it only produces factors for the score and only in apply mode.
"""
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone
from statistics import NormalDist

import adaptive_learning_engine as ale
import performance_report as pr


def _f(env, default):
    try:
        return float(os.environ.get(env) or default)
    except ValueError:
        return float(default)


def proposals_file():
    return os.environ.get("WEIGHT_PROPOSALS_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "weight_proposals.jsonl")


def series(rows, regime_key=True):
    """{(strategy, market, regime-or-session): [(closed_ts, R), ...]} oldest first. A strategy is credited only when it agreed with the confirmed side."""
    out = {}
    for r in rows:
        for s in r.get("agree", []):
            if s in ale.STRATS:
                third = r.get("regime", "UNKNOWN") if regime_key else r.get("session", "UNKNOWN")
                out.setdefault((s, r["market"], third), []).append((r["closed_ts"], float(r["R"])))
    return out


def walk_forward(pairs, folds=4):
    """Expanding-window walk-forward on one series [(ts, R)]. Returns {'folds': [...], 'used': k, 'agree': j, 'leak': bool}. Every fold trains on rows that
    closed BEFORE its test chunk (checked), so nothing from the future reaches the factor."""
    n = len(pairs)
    out = {"folds": [], "used": 0, "agree": 0, "leak": False}
    if n < max(ale.min_n(), (folds + 1) * 5):
        return out
    size = n // (folds + 1)
    for i in range(1, folds + 1):
        train, test = pairs[:size * i], pairs[size * i: size * (i + 1) if i < folds else n]
        if train and test and max(t for t, _ in train) > min(t for t, _ in test):
            out["leak"] = True
        f, _ = ale.factor([r for _, r in train])
        avg = sum(r for _, r in test) / len(test) if test else None
        entry = {"fold": i, "train_n": len(train), "test_n": len(test), "factor": f, "oos_avg_r": None if avg is None else round(avg, 3), "counted": False}
        if f != 1.0 and len(test) >= 5:
            entry["counted"] = True
            out["used"] += 1
            if (f > 1.0 and avg > 0) or (f < 1.0 and avg <= 0):
                out["agree"] += 1
        out["folds"].append(entry)
    return out


def _z_adj(m):
    return NormalDist().inv_cdf(1 - 0.025 / max(1, m))


def evaluate_key(key, pairs, z, active_factor=1.0, m_keys=1):
    s, m, g = key
    rs = [r for _, r in pairs]
    n = len(rs)
    st = ale.stats(rs)
    rec = {"key": f"{m}|{g}|{s}", "strategy": s, "market": m, "context": g, "n": n, "avg_r": st["expectancy"], "current_factor": active_factor,
           "proposed": None, "status": "NO_CHANGE", "why": ""}
    name = f"{ale.LABEL[s]} on {m} ({g})"
    if n < ale.min_n():
        rec.update(status="REJECTED_SMALL_SAMPLE", why=f"{name}: only {n} closed trades, {ale.min_n()} needed: no change considered")
        return rec
    f, note = ale.factor(rs)
    if f == 1.0:
        rec.update(status="NO_CHANGE", why=f"{name}: {note}; the factor stays 1.0")
        return rec
    sd = math.sqrt(sum((x - st["expectancy"]) ** 2 for x in rs) / (n - 1)) if n > 1 else 0.0
    half = z * sd / math.sqrt(n)
    lo, hi = st["expectancy"] - half, st["expectancy"] + half
    rec["ci_adj"] = [round(lo, 3), round(hi, 3)]
    if not (lo > 0 or hi < 0):
        rec.update(status="REJECTED_NOT_SIGNIFICANT", why=f"{name}: average R {st['expectancy']:+.2f} over n={n} is not significant after correcting for {m_keys} "
                                                          f"keys tested (adjusted interval {lo:+.2f}..{hi:+.2f} includes 0)")
        return rec
    wf = walk_forward(pairs)
    rec["walk_forward"] = wf
    need_folds = int(_f("ADAPTIVE_WF_MIN_FOLDS", 3))
    if wf["leak"]:
        rec.update(status="REJECTED_LEAK", why=f"{name}: walk-forward data overlapped in time: proposal refused")
        return rec
    if wf["used"] < need_folds or wf["agree"] < math.ceil(0.75 * wf["used"]):
        rec.update(status="REJECTED_UNSTABLE", why=f"{name}: out-of-sample folds disagree ({wf['agree']}/{wf['used']} agree, {need_folds}+ folds and 75% needed): likely noise / overfitting")
        return rec
    step = _f("ADAPTIVE_MAX_STEP", 0.15)
    prop = round(min(active_factor + step, max(active_factor - step, f)), 3)
    if prop == active_factor:
        rec.update(status="NO_CHANGE", why=f"{name}: the supported factor is already in place")
        return rec
    oos = [e["oos_avg_r"] for e in wf["folds"] if e["counted"]]
    rec.update(proposed=prop, status="PROPOSED",
               why=(f"{name}: average R {st['expectancy']:+.2f} over n={n} (adjusted 95% interval {lo:+.2f}..{hi:+.2f}); walk-forward {wf['agree']}/{wf['used']} folds "
                    f"agree out of sample (average R per fold {oos}). Proposed factor {prop} (from {active_factor}, shrunk for sample size, step limit {step}, bounds "
                    f"{ale.w_bounds()[0]}..{ale.w_bounds()[1]}). NOT applied."))
    return rec


def weight_audit(rows):
    """Live strategy weights next to the measured result when that strategy agreed / was against a CONFIRMED signal. Information only."""
    try:
        import unified_engine
        w = dict(unified_engine.WEIGHTS)
    except Exception:                                              # noqa: BLE001
        w = {}
    out = {}
    for s in ale.STRATS:
        ag = [r["R"] for r in rows if s in r.get("agree", [])]
        op = [r["R"] for r in rows if s in r.get("against", [])]
        a, b = pr.measure([{"R": x} for x in ag]), pr.measure([{"R": x} for x in op])
        out[s] = {"live_weight": w.get(s), "agree": a, "against": b,
                  "reading": ("evidence insufficient: the weight stays as it is" if a["n"] < ale.min_n() else
                              f"agreeing signals average {a['avg_r']:+.2f}R (n={a['n']}); this does not change the weight by itself")}
    return out


def analyse(as_of=None):
    """Everything the proposal step looks at, from clean closed data. `as_of` (unix time) hides everything that closed after it (used by the no-look-ahead test)."""
    rows, dropped = pr.virtual_rows()
    if as_of is not None:
        rows = [r for r in rows if r["closed_ts"] <= as_of]
    return rows, dropped


def propose(as_of=None, write=True):
    """Build the proposals. Does NOT change any weight. Returns {'rows','dropped','proposals','rejected','audit','sessions','id'}; appends one record
    to weight_proposals.jsonl when something changed since the last record."""
    rows, dropped = analyse(as_of)
    reg = series(rows)
    eligible = [k for k, p in reg.items() if len(p) >= ale.min_n()]
    z = _z_adj(len(eligible))
    act = ale.active_factors()
    evals = [evaluate_key(k, p, z, act.get(f"{k[1]}|{k[2]}|{k[0]}", 1.0), len(eligible)) for k, p in sorted(reg.items())]
    sess = {}
    for k, p in series(rows, regime_key=False).items():
        sess[f"{k[1]}|{k[2]}|{k[0]}"] = pr.measure([{"R": r, "closed_ts": t} for t, r in p])
    fp = hashlib.sha1(json.dumps(sorted(r["id"] for r in rows), default=str).encode()).hexdigest()[:12]
    out = {"rows": len(rows), "dropped": dropped, "data_fp": fp, "keys_tested": len(eligible), "z_adjusted": round(z, 3),
           "proposals": [e for e in evals if e["status"] == "PROPOSED"], "rejected": [e for e in evals if e["status"].startswith("REJECTED")],
           "no_change": [e for e in evals if e["status"] == "NO_CHANGE"], "audit": weight_audit(rows), "sessions": sess,
           "mode": "PROPOSE_ONLY", "applied": False}
    if write:
        _record(out, as_of)
    return out


def _record(out, as_of):
    digest = hashlib.sha1(json.dumps([out["data_fp"], [(p["key"], p["proposed"]) for p in out["proposals"]]], default=str).encode()).hexdigest()[:12]
    last = _latest_proposals()
    if last and last.get("digest") == digest:
        out["id"] = last.get("id")
        return
    try:
        import run_context
        ctx = run_context.stamp()
    except Exception:                                              # noqa: BLE001
        ctx = "unknown"
    rec = {"id": digest, "digest": digest, "ts": int(datetime.now(timezone.utc).timestamp()), "as_of": as_of, "ctx": ctx, "rows": out["rows"],
           "data_fp": out["data_fp"], "keys_tested": out["keys_tested"], "proposals": out["proposals"],
           "rejected": [{k: r[k] for k in ("key", "n", "status", "why")} for r in out["rejected"]]}
    try:
        with open(proposals_file(), "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str, ensure_ascii=False) + "\n")
        out["id"] = digest
    except OSError:
        pass


def _latest_proposals():
    import safe_io
    rows = safe_io.read_jsonl(proposals_file())
    return rows[-1] if rows else None


# ----- explicit approval / rollback -----

def approve(version, note):
    """Make an engine version active. Refused without a note, for an unknown or unvalidated version, or when the latest walk-forward proposals do not
    confirm every key of the version. This is the ONLY activation path (the engine no longer auto-activates). The live decision still changes only when
    ADAPTIVE_MODE=apply. Returns (ok, message)."""
    if not str(note or "").strip():
        return False, "an approval note is required"
    d = ale._load_w()
    v = next((x for x in d["versions"] if x["version"] == version), None)
    if not v:
        return False, f"version {version} does not exist"
    if not v.get("validated"):
        return False, f"version {version} was not validated out of sample by the engine"
    last = _latest_proposals()
    if not last:
        return False, "no walk-forward proposal record exists: run `python adaptive_proposals.py propose` first"
    prop = {p["key"]: p["proposed"] for p in last.get("proposals", [])}
    for key, f in v["factors"].items():
        if key not in prop or (prop[key] > 1.0) != (f > 1.0):
            return False, f"walk-forward does not confirm {key} (factor {f}): refused"
    d["active"] = version
    v["activated_ts"] = int(datetime.now(timezone.utc).timestamp())
    ale._save_w(d)
    ale.audit("approved_activation", version=version, note=str(note)[:300], live_effect=(ale.mode() == "apply"))
    return True, f"version {version} is active" + ("" if ale.mode() == "apply" else " (ADAPTIVE_MODE is observe: the live decision is unchanged)")


def stable_version():
    """The latest validated version that was never rolled back (0 = base weights)."""
    d = ale._load_w()
    bad = {r.get("from_version") for r in ale._read(ale.audit_file()) if r.get("event") in ("rollback", "manual_rollback")}
    ok = [v["version"] for v in d["versions"] if v.get("validated") and v["version"] not in bad]
    return ok[-1] if ok else 0


def rollback_to_stable(why="manual rollback to the last stable version"):
    target = stable_version()
    cur = ale._load_w().get("active", 0)
    if target == cur:
        return False, f"already on the last stable version ({target})"
    return ale.rollback_to(target, why), f"active version {cur} -> {target}"


def render(out):
    L = ["KENAN TRADER AI - WEIGHT PROPOSALS (PROPOSE ONLY: nothing is applied)",
         f"Clean closed trades: {out['rows']} | dropped: {out['dropped']} | keys tested: {out['keys_tested']} (multiple-testing z {out['z_adjusted']})"]
    L += ["", "PROPOSED"] + (["  " + p["why"] for p in out["proposals"]] or ["  none: the evidence does not support any change"])
    L += ["", "REJECTED (why)"] + (["  " + r["why"] for r in out["rejected"]] or ["  none"])
    L += ["", "LIVE WEIGHTS vs MEASURED"]
    for s, a in out["audit"].items():
        L.append(f"  {ale.LABEL[s]}: weight {a['live_weight']} | {a['reading']}")
    L += ["", "Approve only by your explicit command: python adaptive_proposals.py approve <version> \"<note>\". Small samples change nothing."]
    return "\n".join(L)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["approve"] and len(a) >= 3:
        print(approve(int(a[1]), " ".join(a[2:]))[1])
    elif a[:1] == ["rollback"]:
        print(rollback_to_stable()[1])
    elif "--json" in a:
        print(json.dumps(propose(), indent=1, default=str))
    else:
        print(render(propose()))
