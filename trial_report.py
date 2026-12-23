"""Daily report of the XAUUSD trial. Reads ONLY the saved files (xauusd_trial.jsonl, opportunity_audit.jsonl); it never touches the bot or the network.

    python trial_report.py                 today (local time)
    python trial_report.py --day 2026-12-23
    python trial_report.py --all
    python trial_report.py --json          the same numbers as JSON

These are VIRTUAL trades of a signals-only bot, measured on the data feed named in the report (never on MT5 prices). An open trade is never counted as a
loss. With fewer than TRIAL_MIN_TRADES finished trades (default 30) win rate, profit factor, expectancy and drawdown are NOT computed: the report says so."""
from __future__ import annotations

import json
import os
import sys
import time

import trial_journal as tj

MIN_N_DEFAULT = 30
STAGE_NAME = {"WATCH": "WATCH", "AWAITING_CONFIRMATION": "ARMED", "CONFIRMED_ENTRY": "CONFIRMED", "INVALIDATED": "INVALIDATED", "EXPIRED": "EXPIRED"}


def min_n():
    try:
        return max(1, int(os.environ.get("TRIAL_MIN_TRADES") or MIN_N_DEFAULT))
    except ValueError:
        return MIN_N_DEFAULT


def _day(ts):
    return time.strftime("%Y-%m-%d", time.localtime(float(ts)))


def stats(rs, n_min=None):
    """rs = R values of FINISHED trades in time order. The ratios are None below n_min (insufficient sample); the plain counts and the sum are always given."""
    n_min = n_min or min_n()
    n = len(rs)
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r <= 0]
    out = {"n": n, "wins": len(wins), "losses": len(losses), "sum_r": round(sum(rs), 2), "enough": n >= n_min, "min_n": n_min,
           "avg_r": None, "win_rate": None, "profit_factor": None, "max_drawdown_r": None}
    if n and n >= n_min:
        out["avg_r"] = round(sum(rs) / n, 2)
        out["win_rate"] = round(100.0 * len(wins) / n, 1)
        out["profit_factor"] = round(sum(wins) / abs(sum(losses)), 2) if losses and sum(losses) else None
        peak = cum = dd = 0.0
        for r in rs:
            cum += r
            peak = max(peak, cum)
            dd = max(dd, peak - cum)
        out["max_drawdown_r"] = round(dd, 2)
    return out


def _audit_duplicates(lo, hi, market):
    p = os.environ.get("OPP_AUDIT_FILE") or "opportunity_audit.jsonl"
    n = 0
    try:
        with open(p) as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("code") == "DUPLICATE_SUPPRESSED" and str(r.get("market", "")).upper() == market and lo <= float(r.get("ts") or 0) < hi:
                    n += 1
    except OSError:
        return None
    return n


def build(day=None, events=None, now_ts=None, market=None):
    """The report as a dict. `day` is 'YYYY-MM-DD' (local) or None for everything."""
    market = (market or tj.SYMBOL).upper()
    now_ts = now_ts or time.time()
    idx = _index_from(events) if events is not None else tj.index()
    lo, hi = (0.0, float("inf"))
    if day:
        t0 = time.mktime(time.strptime(day, "%Y-%m-%d"))
        lo, hi = t0, t0 + 86400
    inwin = lambda ts: ts is not None and lo <= float(ts) < hi          # noqa: E731
    seen = [r for r in idx.values() if inwin((r.get("open") or {}).get("ts") or r.get("first"))]
    reached = {"WATCH": 0, "ARMED": 0, "CONFIRMED": 0, "INVALIDATED": 0, "EXPIRED": 0}
    for r in seen:
        st = {STAGE_NAME.get(e, e) for e in r.get("stages", [])}
        for k in reached:
            if k in st:
                reached[k] += 1
    rejected, reasons, in_progress = [], {}, []
    for r in seen:
        if r.get("confirmed"):
            continue
        if r.get("closed"):
            rejected.append(r)
            why = r.get("note") or "ENDED_" + str(r["closed"].get("stage") or "")
            reasons[why] = reasons.get(why, 0) + 1
        else:
            in_progress.append(r)
    confirmed = [r for r in idx.values() if r.get("confirmed") and inwin(r["confirmed"].get("ts"))]
    finished = [r for r in idx.values() if r.get("result") and r["result"].get("outcome") in ("win", "loss") and inwin(r["result"].get("ts"))]
    finished.sort(key=lambda r: r["result"]["ts"])
    open_trades = [r for r in idx.values() if r.get("confirmed") and not r.get("result")]
    timeouts = [r for r in idx.values() if r.get("result") and r["result"].get("outcome") in ("timeout", "unresolved") and inwin(r["result"].get("ts"))]
    by_basis = {}
    for r in finished:
        by_basis.setdefault(r["result"].get("price_basis") or "UNKNOWN", []).append(r)
    bases_seen = sorted({(r["confirmed"] or {}).get("price_basis") or "UNKNOWN" for r in confirmed} | set(by_basis))

    def group(rows, keyf):
        g = {}
        for r in rows:
            g.setdefault(keyf(r) or "UNKNOWN", []).append(r)
        return {k: stats([x["result"]["R"] for x in v]) for k, v in sorted(g.items())}

    def conf_group(keyf):
        g = {}
        for r in confirmed:
            g.setdefault(keyf(r) or "UNKNOWN", []).append(r)
        return {k: len(v) for k, v in sorted(g.items())}

    rep = {"market": market, "day": day or "all", "generated": int(now_ts), "min_n": min_n(),
           "observed": len(seen), "stages_reached": reached, "rejected": len(rejected), "reject_reasons": dict(sorted(reasons.items(), key=lambda x: -x[1])),
           "in_progress": len(in_progress), "confirmed": len(confirmed), "finished": len(finished), "open_trades": [_open_row(r, now_ts) for r in open_trades],
           "timeouts": len(timeouts), "duplicates_blocked": _audit_duplicates(lo, hi, market),
           "price_bases": bases_seen, "by_basis": {b: stats([x["result"]["R"] for x in rows]) for b, rows in sorted(by_basis.items())},
           "stand_in_used": [b for b in bases_seen if b != "YAHOO_SPOT"],
           "by_session": {b: group([r for r in finished if (r["result"].get("price_basis") or "UNKNOWN") == b], lambda r: r["result"].get("session")) for b in sorted(by_basis)},
           "confirmed_by_session": conf_group(lambda r: (r.get("open") or {}).get("session")),
           "modules": {"scalper": {"confirmed": conf_group(lambda r: (r["confirmed"].get("scalper") or {}).get("state")),
                                   "results": group(finished, lambda r: (r["result"].get("scalper") or {}).get("state"))},
                       "pulse": {"confirmed": conf_group(lambda r: (r["confirmed"].get("pulse") or {}).get("state")),
                                 "results": group(finished, lambda r: (r["result"].get("pulse") or {}).get("state"))},
                       "smc_prime": {"confirmed": conf_group(lambda r: (r["confirmed"].get("smc_prime") or {}).get("state")),
                                     "results": group(finished, lambda r: (r["result"].get("smc_prime") or {}).get("state"))}}}
    return rep


def _open_row(r, now_ts):
    c = r["confirmed"]
    return {"oid": r["oid"], "direction": c.get("direction"), "entry": c.get("entry"), "sl": c.get("sl"), "tp": c.get("tp"), "since": c.get("ts"),
            "age_h": round((now_ts - float(c["ts"])) / 3600.0, 1), "price_basis": c.get("price_basis")}


def _index_from(events):
    """Same replay as trial_journal.index() but for an in-memory list (tests, other files)."""
    idx = {}
    for e in events:
        oid = e.get("oid")
        if not oid:
            continue
        r = idx.setdefault(oid, {"oid": oid, "stage": None, "first": e.get("ts"), "closed": None, "confirmed": None, "result": None, "note": None,
                                 "open": None, "stages": []})
        if e.get("stage") and e["stage"] not in r["stages"]:
            r["stages"].append(e["stage"])
        ev = e.get("ev")
        if ev == "OPEN":
            r["open"] = e
        elif ev == "NOTE":
            r["note"] = e.get("reason_kind")
        elif ev == "CONFIRMED" and not r["confirmed"]:
            r["confirmed"] = e
        elif ev == "CLOSE" and not r["closed"]:
            r["closed"] = e
        elif ev == "RESULT" and not r["result"]:
            r["result"] = e
    return idx


def _fmt_stats(s):
    if not s["n"]:
        return "لا صفقات منتهية بعد"
    base = f"n={s['n']} (ربح {s['wins']} / خسارة {s['losses']}) مجموع R {s['sum_r']:+.2f}"
    if not s["enough"]:
        return base + f"  | عينة غير كافية ({s['n']}/{s['min_n']}): لا يُحسب Win Rate ولا Profit Factor ولا Expectancy ولا Drawdown"
    pf = "∞/لا خسائر" if s["profit_factor"] is None else f"{s['profit_factor']:.2f}"
    return base + f"  | Expectancy {s['avg_r']:+.2f}R  Win Rate {s['win_rate']:.0f}%  PF {pf}  Max DD {s['max_drawdown_r']:.2f}R"


def render(rep):
    L = [f"تقرير تجربة {rep['market']} ({'كل الفترة' if rep['day'] == 'all' else rep['day']}) - صفقات افتراضية فقط، Alerts Only", ""]
    if rep["stand_in_used"]:
        L.append("⚠ تنبيه المصدر: استُخدم مصدر بديل عن سعر الذهب في MT5 (" + ", ".join(rep["stand_in_used"]) + "). أسعاره تختلف عن MT5 والنتائج منفصلة حسب المصدر ولا تُخلط.")
    L.append("مصدر الأسعار في هذه التجربة: " + (", ".join(rep["price_bases"]) or "لا بيانات") + "  | لا توجد أسعار MT5 في أي نتيجة")
    L += ["", f"الفرص المرصودة: {rep['observed']}",
          "  بلغت WATCH {WATCH} | ARMED {ARMED} | CONFIRMED {CONFIRMED} | INVALIDATED {INVALIDATED} | EXPIRED {EXPIRED}".format(**rep["stages_reached"]),
          f"  قيد المتابعة (لم تنتهِ): {rep['in_progress']}",
          f"  المرفوضة (انتهت دون تأكيد): {rep['rejected']}"]
    for k, v in rep["reject_reasons"].items():
        L.append(f"     - {k}: {v}")
    dup = rep["duplicates_blocked"]
    L.append("  تنبيهات مكررة تم منعها: " + ("غير متاح (لا سجل تدقيق)" if dup is None else str(dup)))
    L += ["", f"فرص مؤكدة (UNIFIED CONFIRMED): {rep['confirmed']}  | صفقات منتهية: {rep['finished']}  | مفتوحة بلا نتيجة: {len(rep['open_trades'])}  | انتهت المهلة بلا نتيجة: {rep['timeouts']}"]
    L.append("  (المفتوحة وانتهاء المهلة لا تُحسب ربحاً ولا خسارة)")
    if not rep["by_basis"]:
        L.append("  لا نتائج بعد")
    for b, s in rep["by_basis"].items():
        L.append(f"  [{b}] {_fmt_stats(s)}")
    L += ["", "حسب الجلسة:"]
    for b, ses in rep["by_session"].items():
        for name, s in ses.items():
            L.append(f"  [{b}] {name}: {_fmt_stats(s)}")
    if rep["confirmed_by_session"]:
        L.append("  مؤكدة حسب الجلسة: " + ", ".join(f"{k} {v}" for k, v in rep["confirmed_by_session"].items()))
    L += ["", "حسب الاستراتيجية (حالتها وقت التأكيد):"]
    for mod, label in (("smc_prime", "SMC Prime (فيتو)"), ("scalper", "ICT Session Scalper (ترجيح)"), ("pulse", "Order Flow Pulse (ترجيح)")):
        m = rep["modules"][mod]
        L.append(f"  {label}: مؤكدة " + (", ".join(f"{k} {v}" for k, v in m["confirmed"].items()) or "-"))
        for k, s in m["results"].items():
            L.append(f"     {k}: {_fmt_stats(s)}")
    if rep["open_trades"]:
        L += ["", "صفقات افتراضية مفتوحة:"]
        for o in rep["open_trades"]:
            L.append(f"  {o['oid']} {o['direction']} دخول {o['entry']} SL {o['sl']} TP {o['tp']} منذ {o['age_h']} س [{o['price_basis']}]")
    return "\n".join(L)


def main(argv):
    day, as_json, path = None, False, None
    a = list(argv)
    while a:
        x = a.pop(0)
        if x == "--day" and a:
            day = a.pop(0)
        elif x == "--all":
            day = None
        elif x == "--json":
            as_json = True
        elif x == "--file" and a:
            path = a.pop(0)
        else:
            print(__doc__)
            return 2
    if path:
        os.environ["XAUUSD_TRIAL_FILE"] = path
    if day is None and "--all" not in argv:
        day = _day(time.time())
    rep = build(day)
    print(json.dumps(rep, ensure_ascii=False, indent=1) if as_json else render(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
