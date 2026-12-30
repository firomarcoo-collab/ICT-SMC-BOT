"""UNIFIED TRADE CONFIRMATION ENGINE (signals only: it never places an order).
The ONLY place that issues CONFIRMED BUY / CONFIRMED SELL. Three modules form a hierarchy, not a vote count:
  Level 1  SMC Prime (35)             Market Structure & Direction
  Level 2  ICT Session Scalper (35)   Liquidity & Entry Timing
  Level 3  Order Flow Pulse (30)      Momentum Confirmation (built from candle volume/range, NOT real order flow)
Decision order: any disagreement in direction = NO TRADE (whatever the score); the mandatory conditions (liquidity sweep, CHoCH/MSS,
displacement, FVG/OB, retest, closed M15 confirmation) can never be bought back with points; then Level 1, 2, 3 must each confirm;
only then the score (min 75, MIN_SCORE; UNIFIED_MIN overrides) is computed. Only closed candles and fresh votes count; a confirmed signal is valid for a limited time and is
cancelled when its invalidation level closes against it or a module turns against it. Each module may answer WAIT.
The main SELECTIVE signal is mandatory: it carries the full chain (H4/H1 context, sweep, CHoCH/MSS, displacement, FVG/OB retest, closed M15
confirmation, R:R >= 1:2, spread/news/session filters) and the levels (structural stop). Without it the answer is WAIT.
A module that points the other way is a veto (NO TRADE) whatever the score. The score (min 75) = each module's weight x (checks passed / 3);
it counts conditions, it is not a win probability. One confirmation per main signal id, kept across restarts (UNIFIED_FILE)."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

import lifecycle

WEIGHTS = {"smc": 35, "pulse": 30, "scalper": 35}
LABEL = {"smc": "SMC Prime", "pulse": "Order Flow Pulse", "scalper": "ICT Session Scalper"}
KEY = {"SMC Prime": "smc", "ICT Session Scalper": "scalper", "Order Flow Pulse (estimate)": "pulse"}
TTL = {"smc": 3 * 3600, "scalper": 2 * 3600, "pulse": 3600}      # how long a module's vote stays alive
MAIN_TTL = 6 * 3600
VALID_MIN_DEFAULT = 90                                            # minutes a confirmed signal stays valid for NEW entries
TF_SEC = {"smc": 900, "scalper": 300, "pulse": 300, "main": 900}   # candle length behind each vote (all must be CLOSED)
PULSE_FRESH = 1800                                               # a Pulse older than 30 min earns no 'fresh' check
MIN_SCORE = 75                                                     # SIGNAL threshold: 75 on the user's decision of 19 Dec (80 before, 85 earlier); UNIFIED_MIN overrides
SETUP_MIN = 70                                                     # 70 .. below the threshold = SETUP: watch only, nothing is sent
COOLDOWN_MIN = 60                                                  # minutes a market rests after INVALIDATED / LOSS / TP_HIT


def score_model():
    """'quant' (default since 15 Dec, second directive): protocol_grading.matrix_quant (25/25/25/15/10 with VWAP sigma, RVOL, displacement, ADX/divergence/squeeze, H1 room).
    'matrix': the first 0-100 matrix (htf/zone/sweep/structure/momentum/path). 'legacy': the old vote-weighted score. Switch with SCORE_MODEL."""
    v = os.environ.get("SCORE_MODEL", "quant").lower()
    return v if v in ("legacy", "matrix") else "quant"


def setup_min():
    """Below this = ignored, from here to the confirmation threshold = SETUP (watch only): 65 with the matrix, 70 with the legacy score."""
    return SETUP_MIN if score_model() == "legacy" else 65


def min_score():
    try:
        return float(os.environ.get("UNIFIED_MIN") or MIN_SCORE)
    except ValueError:
        return float(MIN_SCORE)


FEED_BAD = {}                       # market -> why its data is stale / implausible ('' = fine); set by ict_alerts from data_integrity
NEWS_NOW = {}                       # market -> text of a high-impact event inside the news window (set by ict_alerts before run_market; '' / missing = none)
CONFIRM_BARS = {}                   # market -> closed confirmation-timeframe candles (set by ict_alerts before run_market; feeds the AI package, optional)
FEED_LAG = {}                      # market -> seconds its feed is allowed to lag (set by ict_alerts.feed_lag_sec; a Yahoo futures feed runs ~10 min behind)


def fresh_limit(market=None):
    """Seconds after the closing of the M15 confirmation candle during which a NEW confirmation may still be issued (0 = check off).
    A market whose feed is known to lag gets that lag added, otherwise a delayed feed could never confirm anything."""
    try:
        base = int(float(os.environ.get("CONFIRM_FRESH_S") or 420))
    except ValueError:
        base = 420
    return base + int(FEED_LAG.get(_canon(market), 0)) if base and market else base


def min_net_rr():
    try:
        return float(os.environ.get("MIN_NET_RR") or 2.0)
    except ValueError:
        return 2.0


def net_rr_problem(main):
    """'' when the reward to TP2 is at least MIN_NET_RR times the risk AFTER the spread (spread is paid at entry and again at the stop);
    else the reason. Unknown spread counts as 0 and is said so by the caller's report, not invented."""
    try:
        risk = abs(main["entry"] - main["sl"])
        reward = abs(main["tp2"] - main["entry"])
        spread = float((main.get("setup") or {}).get("spread") or 0.0)
        if risk <= 0:
            return "invalid stop distance"
        net = (reward - spread) / (risk + spread)
        return "" if net >= min_net_rr() else f"net reward/risk to TP2 is 1:{net:.1f} after the spread (needs 1:{min_net_rr():g})"
    except (KeyError, TypeError, ValueError):
        return "stop / target levels are missing"


def cooldown_sec():
    try:
        return int(float(os.environ.get("UNIFIED_COOLDOWN_MIN") or COOLDOWN_MIN) * 60)
    except ValueError:
        return COOLDOWN_MIN * 60
SIDE = {"long": "buy", "short": "sell", "buy": "buy", "sell": "sell"}


def fib_required():
    """The Fibonacci golden-zone condition (FIB_GATE=0 switches it off for the modules)."""
    return os.environ.get("FIB_GATE", "1") != "0"


def strong_waiver(votes, main, score):
    """The Fibonacci condition may be waived ONLY on a strong confirmation: every module check passed (score 100), H4 and H1 both agree
    with the direction, the main chain scored 90+ and R:R to TP2 is at least 1:2. Returns the reason text, or '' when not allowed.
    FIB_WAIVER=0 turns the waiver off."""
    if os.environ.get("FIB_WAIVER", "1") == "0":
        return ""
    side = main["side"]
    want = "up" if side == "buy" else "down"
    tr = main.get("trends") or {}
    risk = abs(main["entry"] - main["sl"])
    rr = abs(main["tp2"] - main["entry"]) / risk if risk else 0.0
    if score >= 100 and tr.get("h4") == want and tr.get("h1") == want and (main.get("score100") or 0) >= 90 and rr >= 2.0:
        return f"strong confirmation (score {score:.0f}/100, H4 and H1 agree, main chain {main.get('score100')}/100, R:R 1:{rr:.1f})"
    return ""


def enabled():
    """UNIFIED=0 restores the old behaviour (the main chain alerts by itself)."""
    return os.environ.get("UNIFIED", "1") != "0"


def valid_minutes():
    try:
        return float(os.environ.get("UNIFIED_VALID_MIN") or VALID_MIN_DEFAULT)
    except ValueError:
        return float(VALID_MIN_DEFAULT)


def quiet_modules():
    """The separate module alerts (SMC Prime, Order Flow Pulse, ICT Session Scalper) keep their notification, tone and vibration. Set
    UNIFIED_QUIET_MODULES=1 to make them silent information while the unified engine decides."""
    return os.environ.get("UNIFIED_QUIET_MODULES", "0") == "1"


def _file():
    return os.environ.get("UNIFIED_FILE", "unified_state.json")


def _load():
    try:
        with open(_file()) as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    d.setdefault("votes", {})
    d.setdefault("main", {})
    d.setdefault("sent", {})
    d.setdefault("active", {})
    d.setdefault("life", {})
    d.setdefault("cooldown", {})
    d.setdefault("invalid", {})
    return _merge_aliases(d)


def _save(d):
    try:
        with open(_file(), "w") as f:
            json.dump(d, f, default=str)
    except OSError:
        pass


def _bar_ts(bar_time):
    """Open time (UTC seconds) of a candle given as ISO text or epoch seconds; None when unreadable."""
    try:
        if isinstance(bar_time, (int, float)) or str(bar_time).isdigit():
            return int(bar_time)
        d = datetime.fromisoformat(str(bar_time))
        return int((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp())
    except (ValueError, TypeError):
        return None


CONF_SEC = {"M5": 300, "M15": 900}


def confirm_close_ts(m):
    """When the candle that gave the final confirmation closed. A main signal carries `confirm_tf` (M5 / M15) and `confirm_bar_time` (that candle's open);
    an older record without them is read as before (its bar_time + the M15 length)."""
    sec = CONF_SEC.get(str(m.get("confirm_tf") or "").upper())
    cb = m.get("confirm_bar_time")
    if sec and cb is not None and _bar_ts(cb) is not None:
        return _bar_ts(cb) + sec
    t = _bar_ts(m.get("bar_time"))
    return None if t is None else t + TF_SEC["main"]


def candle_closed(bar_time, tf_sec, now_ts):
    """True only when the candle that opened at bar_time has already finished (an unfinished candle never counts)."""
    t = _bar_ts(bar_time)
    return t is not None and now_ts >= t + tf_sec


def _canon(market):
    """One key per market: US100 / NAS100 / USTEC / NDX are the same market. The main chain and the modules used different spellings, so their
    votes never met; every public function now maps the name first."""
    try:
        import markets
        return markets.canonical(str(market))
    except Exception:                                              # noqa: BLE001
        return str(market).strip().upper()


def _merge_aliases(d):
    """Old state files may hold the same market under two names: merge them under the canonical one."""
    for sec in ("votes", "main", "decision", "cooldown"):
        cur = d.get(sec)
        if not isinstance(cur, dict):
            continue
        for k in list(cur):
            c = _canon(k)
            if c != k:
                v = cur.pop(k)
                if isinstance(v, dict) and isinstance(cur.get(c), dict) and sec == "votes":
                    cur[c] = {**v, **cur[c]}
                else:
                    cur.setdefault(c, v)
    for a in d.get("active", {}).values():
        a["market"] = _canon(a.get("market", ""))
    return d


def on_event(market, ev, h1_trend, now_ts):
    """A module event from session_alerts. SIGNAL = a live vote; INVALIDATED / MISSED / REJECTED = the module answers WAIT.
    A vote built on a candle that is not closed yet is refused. Returns True when the event changed the state."""
    market = _canon(market)
    key = KEY.get(ev.get("name"))
    if not key:
        return False
    d = _load()
    mv = d["votes"].setdefault(market, {})
    side = SIDE.get(ev.get("direction"))
    kind = ev.get("event")
    if kind == "SIGNAL":
        if not candle_closed(ev.get("bar_time"), TF_SEC[key], now_ts):
            return False
        mv[key] = {"side": side, "ts": int(now_ts), "entry": ev["entry"], "sl": ev["sl"], "tp1": ev["tp1"], "tp2": ev["tp2"],
                   "rr": ev.get("rr"), "zone": ev.get("zone"), "proxy": bool(ev.get("proxy")), "h1": h1_trend,
                   "reason": ev.get("reason", ""), "bar_time": ev.get("bar_time"),
                   "fib_ok": ev.get("fib_ok"), "fib": ev.get("fib"), "fib_leg": ev.get("fib_leg"), "factors": ev.get("factors")}
    elif kind in ("INVALIDATED", "MISSED", "REJECTED"):
        cur = mv.get(key)
        if cur and cur.get("side") not in (None, side):
            return False                                           # an event about the other direction does not erase this vote
        mv[key] = {"side": None, "ts": int(now_ts), "reason": f"{kind.lower()}: {ev.get('reason', '')}", "bar_time": ev.get("bar_time")}
    else:
        return False
    _save(d)
    return True


def record_main_status(market, r, now_ts, profile=""):
    """The latest SELECTIVE evaluation for a market, kept even when it says WAIT (action, why, which checks passed): the diagnostic report
    needs it to say what the main chain is missing. Several profiles are evaluated in one scan: the top-level record keeps the one that is closest to
    passing (most checks met) for DIAG_KEEP_S seconds instead of the last one written, and `profiles` lists each. Never raises."""
    try:
        d = _load()
        ms = d.setdefault("main_status", {})
        key = _canon(market)
        checks = dict(r.get("checks") or {})
        passed = sum(1 for v in checks.values() if v)
        rec = {"ts": int(now_ts), "action": r.get("action"), "reasons": list(r.get("reasons") or [])[:3], "checks": checks,
               "profile": profile, "bar_time": ((r.get("setup") or {}).get("bar_time"))}
        prev = ms.get(key) or {}
        profiles = dict(prev.get("profiles") or {}) if int(now_ts) - int(prev.get("ts") or 0) <= DIAG_KEEP_S else {}
        profiles[profile or "?"] = {"action": rec["action"], "passed": passed, "ts": rec["ts"]}
        prev_passed = sum(1 for v in (prev.get("checks") or {}).values() if v)
        if (prev and prev.get("action") == "WAIT" and rec["action"] == "WAIT" and prev.get("profile") != profile
                and int(now_ts) - int(prev.get("ts") or 0) <= DIAG_KEEP_S and prev_passed > passed):
            prev["profiles"] = profiles                              # an earlier profile of this scan was closer to passing: it stays the headline
            ms[key] = prev
        else:
            rec["profiles"] = profiles
            ms[key] = rec
        _save(d)
    except Exception:                                              # noqa: BLE001
        pass


DIAG_KEEP_S = 120                                                  # profiles evaluated within one scan cycle compete for the headline diagnostic


CHECK_NAMES = {"liquidity": "liquidity sweep", "bos_mss": "CHoCH/MSS", "fvg_ob": "fresh FVG/OB", "retest": "zone retest",
               "confirm": "closed M15 confirmation candle", "htf": "H1/H4 alignment", "sr": "room to the next liquidity", "cost": "spread / cost"}


def diagnostic_report(market, now_ts=None, d=None):
    """Structured answer to 'why is there no confirmed signal': what each strategy DETECTED, what the unified engine ACCEPTED, what it REJECTED
    and the exact reason, each with its timeframe, candle time and data age. Pure: it only reads the stored state."""
    market = _canon(market)
    now_ts = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    d = d or _load()
    res = _decide(market, now_ts, d)
    votes = (d.get("votes") or {}).get(market, {})
    rep = {"market": market, "decision": res["decision"], "detected": [], "accepted": [], "rejected": [], "reasons": res.get("reasons", []),
           "strategies": {}, "main_chain": None}

    def age(ts):
        return None if ts is None else max(0, now_ts - int(ts))

    for k, v in votes.items():
        info = {"name": LABEL[k], "side": (v.get("side") or "WAIT").upper(), "vote_age_s": age(v.get("ts")), "candle": v.get("bar_time"),
                "h1": v.get("h1"), "fib_leg": v.get("fib_leg"), "zone": v.get("zone"), "note": v.get("reason", "")}
        rep["strategies"][k] = info
        for f in (v.get("factors") or []):
            rep["detected"].append({"by": LABEL[k], "condition": f["name"], "tf": f.get("tf", "M15"), "candle": f.get("bar"), "present": f["ok"]})
    ms = (d.get("main_status") or {}).get(market)
    main = res.get("main")
    if main:
        ck = main.get("checks") or {}
        rep["main_chain"] = {"state": "signal", "candle": main.get("bar_time"), "trends": main.get("trends")}
        for key, name in CHECK_NAMES.items():
            if key in ck:
                (rep["accepted"] if ck[key] else rep["rejected"]).append({"condition": name, "tf": "H1/H4" if key == "htf" else "M15",
                                                                         "reason": "confirmed by the main chain" if ck[key] else "not confirmed by the main chain"})
    elif ms:
        rep["main_chain"] = {"state": (ms.get("action") or "WAIT").lower(), "age_s": age(ms.get("ts")), "profile": ms.get("profile"),
                             "why": ms.get("reasons")}
        for key, name in CHECK_NAMES.items():
            if key in ms["checks"]:
                (rep["accepted"] if ms["checks"][key] else rep["rejected"]).append(
                    {"condition": name, "tf": "H1/H4" if key == "htf" else "M15",
                     "reason": "seen by the main chain" if ms["checks"][key] else "; ".join(ms.get("reasons") or ["not confirmed"])[:140]})
    else:
        rep["main_chain"] = {"state": "no evaluation recorded yet", "why": ["the main SELECTIVE chain has not reported this market"]}
    return rep


def diagnostic_text(rep):
    lines = [f"DIAGNOSTIC {rep['market']} -> {rep['decision']}"]
    for k, s in rep["strategies"].items():
        age = s["vote_age_s"]
        lines.append(f"  {s['name']}: {s['side']}" + (f" (vote {age}s old, candle {s['candle']})" if s["side"] != "WAIT" else "") +
                     (f" | H1 {s['h1']}" if s.get("h1") else "") + (f" | Fibonacci leg {s['fib_leg']}" if s.get("fib_leg") else ""))
    det = [f"{x['by']}: {x['condition']} [{x['tf']}, candle {x['candle']}]" for x in rep["detected"] if x["present"]]
    lines.append("  Detected by strategies: " + ("; ".join(det) if det else "nothing recorded"))
    lines.append("  Accepted by the main chain: " + (", ".join(f"{x['condition']} [{x['tf']}]" for x in rep["accepted"]) or "none"))
    lines.append("  Not confirmed: " + ("; ".join(f"{x['condition']} [{x['tf']}]" for x in rep["rejected"]) or "none recorded"))
    mc = rep["main_chain"] or {}
    lines.append(f"  Main chain: {mc.get('state')}" + (f" ({mc['age_s']}s ago)" if mc.get("age_s") is not None else "") +
                 (": " + "; ".join(mc["why"]) if mc.get("why") else ""))
    lines.append("  Why no entry: " + ("; ".join(rep["reasons"]) or "CONFIRMED"))
    return "\n".join(lines)


def record_main(market, setup, report, now_ts, sid, checks=None, decision_id=None):
    """The main SELECTIVE chain produced a signal. Refused when its M15 candle is not closed. The mandatory conditions come from the
    chain's own checks and are re-verified in decide()."""
    market = _canon(market)
    cts = confirm_close_ts(setup)
    if cts is None or now_ts < cts:                                # the confirmation candle (M5; M15 for BTCUSD / GBPJPY) must have closed
        return False
    d = _load()
    d["main"][market] = {"side": setup["side"], "ts": int(now_ts), "id": str(sid or f"{market}-{setup.get('bar_time')}"),
                         "entry": setup["entry"], "sl": setup["sl"], "tp1": setup.get("tp1"), "tp2": setup["tp"],
                         "early_exit": setup.get("early_exit"), "score100": setup.get("score100"),
                         "trends": setup.get("trends") or {}, "report": report or {}, "checks": dict(checks or {}),
                         "parts": dict(setup.get("score_parts") or {}), "bar_time": setup.get("bar_time"),
                         "confirm_tf": setup.get("confirm_tf"), "confirm_bar_time": setup.get("confirm_bar_time"),
                         "decision_id": decision_id, "setup": setup,
                         "invalidation": {"reference": setup.get("entry"), "hard_sl": setup["sl"], "level": setup.get("early_exit"),
                                          "timeframe": "M15 close", "zone": setup.get("zone")}}
    _save(d)
    return True


def mandatory(main):
    """The six conditions that points can never replace. Returns the list of missing ones (empty = all present)."""
    c, parts = main.get("checks") or {}, main.get("parts") or {}
    need = [("liquidity sweep", c.get("liquidity")), ("CHoCH/MSS", c.get("bos_mss")),
            ("displacement", (parts.get("displacement") or 0) > 0), ("FVG/OB zone", c.get("fvg_ob")),
            ("retest of the zone", c.get("retest")), ("closed M15 confirmation candle", c.get("confirm"))]
    return [n for n, ok in need if not ok]


def _live(d, market, now_ts):
    votes = {}
    for k, v in (d["votes"].get(market) or {}).items():
        if now_ts - v["ts"] <= TTL[k]:
            votes[k] = v
    main = d["main"].get(market)
    if main and now_ts - main["ts"] > MAIN_TTL:
        main = None
    return votes, main


def _checks(key, v, side, now_ts, skip_zone=False):
    """Three objective checks per module. The first (same direction) is also a veto when it fails. skip_zone: the module's zone is the same wave as another
    module's zone, already counted (vote_evaluator), so it earns no second point for it."""
    zone = bool(v.get("zone")) and not skip_zone
    if key == "smc":
        return [v["side"] == side, v.get("h1") == ("up" if side == "buy" else "down"), zone]
    if key == "scalper":
        return [v["side"] == side, True, zone]                    # it only signals inside its New York windows
    return [v["side"] == side, not v.get("proxy"), now_ts - v["ts"] <= PULSE_FRESH]


LEVELS = (("smc", "Level 1 - Market Structure & Direction (SMC Prime)"),
          ("scalper", "Level 2 - Liquidity & Entry Timing (ICT Session Scalper)"))
# ICT Session Scalper is a CONTEXT weight (SCALPER_ROLE=context, default): its absence never blocks an entry that passes the gate. SCALPER_ROLE=required
# restores the old Level 2 veto. SMC Prime stays the only level with a veto.
SCALPER_SESSION_WEIGHT = {"ny": 1.0, "london": 1.0, "asia": 0.6, None: 0.5}     # factor of its 35 points by session; the London / NY overlap gets +20%
SCALPER_CRYPTO = ("BTCUSD",)                                                    # 24/7 market: no session scaling


def scalper_context():
    return os.environ.get("SCALPER_ROLE", "context") != "required"


def scalper_factor(market, now_ts):
    """Weight factor of the Scalper's vote for this market and moment. BTCUSD is exempt (always 1.0). Unknown session data gives the off-session factor."""
    try:
        if _canon(market) in SCALPER_CRYPTO:
            return 1.0
        import session_engine
        st = session_engine.status(market, now_ts)
        f = SCALPER_SESSION_WEIGHT.get(st.get("session"), SCALPER_SESSION_WEIGHT[None])
        return round(f * (1.2 if st.get("priority") else 1.0), 3)
    except Exception:                                              # noqa: BLE001
        return SCALPER_SESSION_WEIGHT[None]


def _w(key, market=None, now_ts=None):
    return WEIGHTS[key] * (scalper_factor(market, now_ts) if key == "scalper" and scalper_context() and market else 1.0)


def _envf(name, default):
    try:
        return float(os.environ.get(name) or default)
    except ValueError:
        return default


def scalper_adjust(market, now_ts, state, vote):
    """Score points of the Scalper's context vote, the SAME for every score model (quant, matrix, legacy): ESTIMATES, not statistically tuned.
      SUPPORT  +SCALPER_BONUS (8) x session factor x (its own checks passed / 3)
      CONTRARY -SCALPER_PENALTY (15) x session factor x severity, severity = 0.5 + 0.5 x (its own checks passed / 3): a well-formed opposing signal costs more
      ABSENT / IGNORED 0 (neutral). It only moves the score; the mandatory conditions, SMC Prime, news, stale data, spread and the thresholds are separate.
    Returns {state, points, factor, quality}."""
    f = scalper_factor(market, now_ts)
    out = {"state": state, "points": 0.0, "factor": f, "quality": None}
    if vote and state in ("SUPPORT", "CONTRARY"):
        q = sum(_checks("scalper", vote, vote["side"], now_ts)) / 3.0
        out["quality"] = round(q, 2)
        if state == "SUPPORT":
            out["points"] = round(_envf("SCALPER_BONUS", 8.0) * f * q, 1)
        else:
            out["points"] = -round(_envf("SCALPER_PENALTY", 15.0) * f * (0.5 + 0.5 * q), 1)
    return out


# Order Flow Pulse is NOT a level: it is a candle-activity estimate that supports (or conflicts with) a direction decided elsewhere.
# It never confirms, never vetoes and never sets the direction (PULSE_ROLE below).
PULSE_ROLE = "supporting evidence only"


def htf_strict():
    """H4/H1/M15 must agree with the side; a conflict is WAITING (HTF_STRICT=0 switches it off)."""
    return os.environ.get("HTF_STRICT", "1") != "0"


def fib_leg_strict():
    """The latest M15 impulse leg must point the same way as the trade, with no waiver (FIB_LEG_STRICT=0 switches it off)."""
    return os.environ.get("FIB_LEG_STRICT", "1") != "0"


def structural_conflicts(main):
    """Hard direction conflicts in the main signal's own context. Returns a list of texts (empty = none)."""
    side = main["side"]
    want = "up" if side in ("buy", "long") else "down"
    opp = "down" if want == "up" else "up"
    tr = main.get("trends") or {}
    out = []
    if htf_strict():
        h4, h1, m15 = tr.get("h4"), tr.get("h1"), tr.get("m15")
        if {h4, h1} == {"up", "down"}:
            out.append(f"H4 ({h4}) and H1 ({h1}) disagree: no direction")
        else:
            if h1 == opp:
                out.append(f"countertrend: H1 is {h1}, the setup is {side.upper()}")
            if h4 == opp:
                out.append(f"countertrend: H4 is {h4}, the setup is {side.upper()}")
        if m15 == opp:
            out.append(f"M15 structure is {m15}, against the {side.upper()} confirmation")
    if fib_leg_strict() and tr.get("fib_leg") == opp:
        leg = "bearish" if opp == "down" else "bullish"
        out.append(f"Fibonacci leg conflict: the latest M15 impulse leg is {leg}; a {side.upper()} stays unconfirmed until a "
                   f"{'bullish' if want == 'up' else 'bearish'} leg forms")
    return out


def counter_h1(main, conflicts):
    """A trade against the H1 trend may be CONFIRMED (stricter: score 85+, kill zone, room, AMD side, retest half; COUNTER_TREND_CONFIRM=0 switches it off).
    Only the H1 / H4 direction lines can be waived. An M15 structure against the trade or a Fibonacci-leg conflict still stops it: the reversal must
    already show on M15. Returns {'h1', 'h4', 'h4_opposes'} or None when the conflicts are not only about H1."""
    try:
        import strategy_skills
        if not strategy_skills.enabled():
            return None
        side = main["side"]
        want = "up" if side in ("buy", "long") else "down"
        opp = "down" if want == "up" else "up"
        tr = main.get("trends") or {}
        if tr.get("h1") != opp:
            return None
        if any(not (c.startswith("countertrend:") or c.startswith("H4 (")) for c in conflicts):
            return None
        return {"h1": tr.get("h1"), "h4": tr.get("h4"), "h4_opposes": tr.get("h4") == opp}
    except Exception:                                              # noqa: BLE001
        return None


def h1_gate():
    """A module vote against the H1 trend is not a confirmation (HTF_MODULE_GATE=0 switches the gate off)."""
    return os.environ.get("HTF_MODULE_GATE", "1") != "0"


def h1_against(live, side):
    """Keys of the live module votes whose own recorded H1 trend is the opposite of the trade side. An unknown trend is not a conflict."""
    if not h1_gate():
        return set()
    bad = "down" if side == "buy" else "up"
    return {k for k, v in live.items() if v.get("h1") == bad}


def _adaptive_view(market, main, live, pulse_v, side, now_ts, out):
    """Score with the adaptive factors next to the base score. In OBSERVE mode (default) only the comparison is kept; in APPLY mode with a
    validated active version the factors change the SCORE only (bounded), never a mandatory condition or a conflict. Never raises."""
    try:
        import adaptive_learning_engine as ale
        if not ale.enabled():
            return None
        regime = ((main or {}).get("trends") or {}).get("regime", "UNKNOWN")
        live_f = ale.factors_for(market, regime)
        fx = live_f if ale.mode() == "apply" else ale.preview_factors(market, regime)
        votes = dict(live)
        if pulse_v is not None:
            votes["pulse"] = pulse_v
        earned = sum(WEIGHTS[k] * fx[k] * sum(_checks(k, v, side, now_ts)) / 3 for k, v in votes.items() if k in fx and (k != "pulse" or v["side"] == side))
        top = sum(WEIGHTS[k] * fx[k] for k in votes if k in fx)
        alt = round(100.0 * earned / top, 1) if top else None
        applied = ale.mode() == "apply" and any(v != 1.0 for v in live_f.values())
        if applied and alt is not None:
            out["score"] = alt
        return {"mode": ale.mode(), "regime": regime, "factors": fx, "score": alt, "applied": applied}
    except Exception:                                              # noqa: BLE001
        return None


def _decide(market, now_ts=None, d=None):
    """Pure decision from the stored state. Returns decision, score, modules, levels, reasons, main, id."""
    market = _canon(market)
    now_ts = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    d = d or _load()
    votes, main = _live(d, market, now_ts)
    live = {k: v for k, v in votes.items() if v.get("side")}
    mods = {k: (live[k]["side"].upper() if k in live else "WAIT") for k in WEIGHTS}
    out = {"market": market, "modules": mods, "main": main, "score": 0.0, "decision": "WAIT", "side": None, "reasons": [],
           "id": None, "levels": {}}
    pulse_v = live.pop("pulse", None)                              # activity evidence: kept apart, it can neither confirm nor veto
    sides = {v["side"] for k, v in live.items() if not (k == "scalper" and scalper_context())} | ({main["side"]} if main else set())   # a context vote is not a direction
    try:                                                           # ONE evaluator for the votes (votes_for / votes_against / conflicts + independent families)
        import vote_evaluator
        _side0 = main["side"] if main else (next(iter(sides)) if len(sides) == 1 else None)
        out["vote_summary"] = vote_evaluator.evaluate(live, pulse_v, main, _side0, now_ts, None, None, LABEL)
    except Exception:                                              # noqa: BLE001
        out["vote_summary"] = None
    if len(sides) > 1:                                             # direction conflict: NO TRADE whatever the score
        out["decision"] = "NO TRADE"
        who = ", ".join(f"{LABEL[k]} {v['side'].upper()}" for k, v in live.items())
        out["reasons"].append("conflict: " + who + (f", main chain {main['side'].upper()}" if main else ""))
        return out
    if not main:
        out["reasons"].append("no live signal from the main SELECTIVE chain (sweep, CHoCH/MSS, displacement, FVG/OB retest, M15 confirmation)")
        out["side"] = next(iter(sides)) if sides else None
        return out
    side = main["side"]
    out["side"] = side
    lost = mandatory(main)
    if lost:                                                       # never compensated by points
        out["reasons"].append("mandatory condition missing: " + ", ".join(lost))
        return out
    if main["id"] in (d.get("invalid") or {}):                     # an invalidated setup is cancelled: its old confirmation can never come back
        out["reasons"].append("setup invalidated: " + str(d["invalid"][main["id"]]))
        out["invalidated"] = True
        return out
    lim = fresh_limit(market)
    if lim and main["id"] not in d["sent"] and main.get("bar_time") is not None:
        age = now_ts - confirm_close_ts(main)
        if age > lim:                                              # an expired confirmation is never issued as a new entry
            out["reasons"].append(f"confirmation expired: the {main.get('confirm_tf') or 'M15'} confirmation candle closed {age}s ago (limit {lim}s); "
                                  "a new valid setup and confirmation are required")
            out["expired"] = True
            return out
    bad_rr = net_rr_problem(main)
    if bad_rr:
        out["reasons"].append(bad_rr)
        return out
    conflicts = structural_conflicts(main)
    ct = counter_h1(main, conflicts) if conflicts else None
    if conflicts and not ct:                                       # never compensated by points or a waiver
        out["reasons"] += conflicts
        out["conflict"] = True
        return out
    if ct:                                                         # counter-H1: allowed only with the stricter checks below
        out["counter_trend"] = ct
        import strategy_skills
        late = strategy_skills.counter_trend_problems(main, now_ts, ct["h4_opposes"])
        if late:
            out["reasons"].append("counter-H1 idea not ready: " + "; ".join(late))
            return out                                             # silent WAIT, exactly like before this path existed
    evidence_block = None
    try:
        import vote_evaluator
        vs = vote_evaluator.evaluate(live, pulse_v, main, side, now_ts, conflicts, ct, LABEL)
        out["vote_summary"] = vs
        if not vs["ok"] and vs.get("shortfall") and not vs["conflicts"]:
            evidence_block = "independent evidence: " + vs["shortfall"] + " (one wave's FVG / CE / OB / displacement counts once)"
    except Exception:                                              # noqa: BLE001
        vs = {"skip_zone": []}
    stop = False
    against = set() if ct else h1_against(live, side)
    for key, title in LEVELS:
        if key == "scalper" and scalper_context():                 # weighting only: never a veto; its effect is points (scalper_adjust)
            sv = live.pop("scalper", None)                         # it leaves the module score; its points are added separately below
            st = "ABSENT" if sv is None else "CONTRARY" if sv["side"] != side else "IGNORED" if key in against else "SUPPORT"
            out["levels"][key] = {"SUPPORT": "CONFIRMED"}.get(st, st)
            out["scalper"] = scalper_adjust(market, now_ts, st, sv)
            continue
        ok = key in live and key not in against
        out["levels"][key] = "CONFIRMED" if ok else "WAIT"
        if not ok and not stop:
            why = (votes.get(key) or {}).get("reason")
            if key in against:
                out["reasons"].append(f"{title}: not confirmed (its {live[key]['side'].upper()} is against the H1 trend {live[key].get('h1')})")
            else:
                out["reasons"].append(f"{title}: not confirmed" + (f" ({why})" if why else ""))
            stop = True
    if stop:
        return out
    earned = sum(_w(k, market, now_ts) * sum(_checks(k, v, side, now_ts, skip_zone=(k in vs.get("skip_zone", ()) and os.environ.get("VOTE_DEDUPE_SCORE", "1") != "0"))) / 3 for k, v in live.items())
    top = sum(_w(k, market, now_ts) for k in live)
    if pulse_v is not None:                                        # supporting evidence: it adds points when it agrees, costs points when it conflicts
        top += WEIGHTS["pulse"]
        if pulse_v["side"] == side:
            earned += WEIGHTS["pulse"] * sum(_checks("pulse", pulse_v, side, now_ts)) / 3
            out["pulse"] = "SUPPORTIVE"
        else:
            out["pulse"] = "CONFLICTED"
            out["reasons"].append(f"Order Flow Pulse (activity estimate) points {pulse_v['side'].upper()} against the {side.upper()} setup: "
                                  "recorded as a conflict, it costs points but cannot cancel or create a trade")
    else:
        out["pulse"] = "ABSENT"                                    # no data is left out of the score, never counted as a negative
    score = 100.0 * earned / top if top else 0.0
    out["legacy_score"] = round(score, 1)                          # the vote-weighted score of the old model, always recorded for comparison
    if score_model() in ("matrix", "quant"):
        import protocol_grading
        mx = (protocol_grading.matrix_quant if score_model() == "quant" else protocol_grading.matrix_score)(main, now_ts)
        out["matrix"] = mx["parts"]
        if mx.get("notes"):
            out["reasons"].append("quant matrix veto: " + "; ".join(mx["notes"]))
        score = float(mx["total"])
    sa = out.get("scalper")
    if sa and sa["points"]:                                        # the same points on top of ANY score model (the quant matrix itself ignores votes)
        base_score = score
        score = max(0.0, min(100.0, score + sa["points"]))
        if sa["points"] > 0:                                       # a bonus never lifts an idea over a bar it did not reach alone, nor over a quant veto cap
            import strategy_skills
            bar = strategy_skills.counter_trend_need(ct["h4_opposes"]) if ct else min_score()
            lim = bar if base_score >= setup_min() else setup_min()          # never into a higher band (IGNORE -> SETUP -> CONFIRMED)
            if base_score < lim:
                score = min(score, max(base_score, lim - 0.1))
            if score_model() in ("matrix", "quant") and mx.get("notes"):
                score = min(score, max(base_score, float(mx["total"])))
            sa["points_applied"] = round(score - base_score, 1)
        if sa["points"] < 0:
            out["reasons"].append(f"ICT Session Scalper points {'SELL' if side == 'buy' else 'BUY'} against the {side.upper()} setup: {sa['points']:+.1f} points "
                                  "(context weight, not a veto)")
    out["score"] = round(score, 1)
    if ct:
        import strategy_skills
        need = strategy_skills.counter_trend_need(ct["h4_opposes"])
        if score < need:
            out["reasons"].append(f"counter-H1 needs a score of {need:.0f}/100 (this one is {score:.0f}): WAIT, watch only")
            return out
    out["adaptive"] = _adaptive_view(market, main, live, pulse_v, side, now_ts, out)
    out["fib"] = "not required"
    if fib_required():
        bad = [LABEL[k] for k, v in live.items() if v.get("fib_ok") is not True]
        if not bad:
            out["fib"] = "INSIDE the 50-79% golden zone on every voting module"
        else:
            why = strong_waiver(live, main, score)
            if not why:
                out["reasons"].append("Fibonacci not confirmed (" + ", ".join(bad) + ": entry outside the 50-79% zone or no clear leg) "
                                      "and there is no strong-confirmation waiver")
                return out
            out["fib"] = "WAIVED: " + why + f"; not inside the zone: {', '.join(bad)}"
    if score < min_score():
        if out.get("matrix"):
            out["reasons"].append("matrix parts: " + ", ".join(f"{k} {v}" for k, v in out["matrix"].items()))
        out["reasons"].append(f"score {score:.0f}/100 is below the minimum {min_score():.0f}"
                              + (" (SETUP: watch only, no entry signal)" if score >= setup_min() else ""))
        out["setup"] = score >= setup_min()
        return out
    if evidence_block:                                             # checked last so the more specific refusals above keep their place
        out["reasons"].append(evidence_block)
        return out
    out["decision"] = "CONFIRMED " + side.upper()
    out["id"] = f"{market}-UNI-{side}-{main['id']}"
    out["votes"] = live
    out["pulse_vote"] = pulse_v                                    # supporting evidence: shown in the alert, not part of the entry zone
    return out


def _n(v, digits):
    return "-" if v is None else f"{v:.{digits}f}"


def _utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%H:%M UTC")


def pulse_note(votes):
    p = (votes or {}).get("pulse") or {}
    if not p.get("side"):
        return "no live activity estimate (not required)"
    src = "candle range: this feed has no volume" if p.get("proxy") else "candle volume/range"
    return f"{p['side'].upper()} activity, supporting evidence only (estimate from {src}, not real order flow)"


def format_setup(res, digits=2):
    """SETUP alert: the idea is close but not complete. Analysis only: no entry order, no pending order."""
    m = res["main"]
    side = (res["side"] or m["side"]).upper()
    missing = "; ".join(res["reasons"][:3]) or "waiting for the last conditions"
    return (f"KENAN TRADER AI - [WAITING FOR CONFIRMATION] (watch only, NOT an entry)\n{res['market']} | {side} idea | Confluence Score {res['score']:.0f}/100 "
            f"(needs {min_score():.0f})\nMissing conditions: {missing}\n"
            f"Reference levels: main-chain zone {_n(m.get('entry'), digits)}, invalidation {_n(m.get('sl'), digits)}.\n"
            "Do not place any order from this message. Wait for CONFIRMED BUY/SELL. Signal only, no result is guaranteed.")


def _concept_line(market, side, now_ts):
    try:
        import concept_features
        return concept_features.line(concept_features.latest(market, now_ts), side)
    except Exception:                                              # noqa: BLE001
        return "Concepts: unavailable"


def _ideas_line(market, side, now_ts):
    try:
        import trend_strategies
        return trend_strategies.ideas_line(market, side, now_ts)
    except Exception:                                              # noqa: BLE001
        return "Extra strategies: unavailable"


def _agreement_line(res, now_ts):
    try:
        import trend_strategies
        return trend_strategies.agreement(res["market"], res["side"], res.get("votes"), now_ts)[2]
    except Exception:                                              # noqa: BLE001
        return "Systems agreeing: unavailable"


def _plan_lines(m, zs, side, digits):
    try:
        import entry_plan
        return entry_plan.plan_lines(m, zs, side, digits, min_net_rr())
    except Exception:                                              # noqa: BLE001
        return ["ENTRY PLAN: unavailable"]


def _quant_line(res):
    try:
        import entry_plan
        import indicators_quant
        m = res.get("main") or {}
        qx = m.get("qx") or (m.get("setup") or {}).get("qx")
        return (("Indicators: " + indicators_quant.view_line(qx) + "\n") if qx else "") + entry_plan.quant_line(res)
    except Exception:                                              # noqa: BLE001
        return "Quant (observing): unavailable"


def _flags_line(res):
    try:
        import entry_plan
        return entry_plan.flags_line(entry_plan.shadow_flags(res))
    except Exception:                                              # noqa: BLE001
        return "Extra quality checks: unavailable"


def _confirm_tf_line(res):
    tf = (res.get("main") or {}).get("confirm_tf")
    return f"Confirmation TF: {tf}" if tf else ""


def _counter_line(res):
    """Clear warning on a counter-H1 CONFIRMED signal (empty line otherwise: the alert layout does not change for aligned signals)."""
    ct = res.get("counter_trend")
    if not ct:
        return ""
    return (f"⚠️ COUNTER-H1 TRADE: H1 is {ct.get('h1')}, this {str(res['side']).upper()} goes against it"
            f"{' and against H4 as well' if ct.get('h4_opposes') else ''} | reduced risk: use HALF the usual risk | "
            f"عكس H1 - مخاطرة مخفّفة (نصف المخاطرة المعتادة)")


def _target_mtf_lines(m):
    """Phase E / F information lines (liquidity targets, multi-timeframe verdict). '' when there is nothing to show. Information only."""
    try:
        import mtf_conflict
        import target_engine
        s = m.get("setup") or {}
        return "\n".join(x for x in (target_engine.info_line(s.get("target_plan")), mtf_conflict.info_line(s.get("mtf"))) if x)
    except Exception:                                              # noqa: BLE001
        return ""


def format_alert(res, digits=2, now_ts=None):
    m, votes = res["main"], res["votes"]
    zs = [m["entry"]] + [v["entry"] for v in votes.values()]
    rep = m.get("report") or {}
    tr = m.get("trends") or {}
    side = res["side"]
    bias = "BULLISH" if side == "buy" else "BEARISH"
    risk = abs(m["entry"] - m["sl"])
    rr = abs(m["tp2"] - m["entry"]) / risk if risk else 0.0
    now_ts = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    until = _utc(now_ts + valid_minutes() * 60)
    ee = m.get("early_exit")
    return "\n".join([
        f"KENAN TRADER AI - [UNIFIED {res['decision']}]", "",
        f"Symbol: {res['market']}", f"Direction: {side.upper()}",
        f"Entry Zone: {_n(min(zs), digits)} - {_n(max(zs), digits)}",
        f"Reference (analysis level): {_n(m['entry'], digits)}",
        f"Hard Stop Loss: {_n(m['sl'], digits)} (behind the liquidity extreme)",
        f"Zone invalidation: a full M15 candle closes beyond {_n(ee, digits)} (cancels the setup; this is not the hard stop)",
        f"Take Profit 1: {_n(m.get('tp1'), digits)} (1R: then move the stop to break-even by hand)",
        f"Take Profit 2: {_n(m['tp2'], digits)} (next H1 liquidity)", "",
        *_plan_lines(m, zs, side, digits), "",
        "SMC Prime (structure & direction): CONFIRMED",
        "ICT Session Scalper (liquidity & timing): CONFIRMED",
        f"Order Flow Pulse (activity, supporting): {pulse_note({'pulse': res.get('pulse_vote')})}", "",
        f"Confluence Score: {res['score']:.0f}/100 (counts conditions, not a win probability)",
        f"Quality band: {res.get('quality', '-')} | market regime: {((res.get('adaptive') or {}).get('regime')) or '-'}",
        "Timeframe: M15 entry (H4/H1 context)",
        f"H4 bias: {tr.get('h4', '-')} | H1 confirmation: {tr.get('h1', '-')} | M15 entry confirmation: {tr.get('m15', '-')} (closed candle)",
        f"Market direction: {res.get('direction', bias)}",
        f"Liquidity: {rep.get('liquidity') or '-'}", f"Structure: {rep.get('structure') or '-'}",
        f"Displacement: {rep.get('reversal') or '-'}", f"FVG/OB Retest: {rep.get('retest') or '-'}",
        f"Confirmation: {rep.get('confirm') or '-'}", "",
        f"Fibonacci: {res.get('fib', '-')}",
        _concept_line(res["market"], side, now_ts),
        _ideas_line(res["market"], side, now_ts),
        _agreement_line(res, now_ts),
        _target_mtf_lines(m),
        f"Risk/Reward to TP2: 1:{rr:.1f} | Risk per trade: {os.environ.get('RISK_PERCENT') or '0.5'}% of the account",
        f"Signal time: {_utc(now_ts)}",
        _confirm_tf_line(res),
        _counter_line(res),
        (f"⚠️ Feed delayed up to {FEED_LAG[_canon(res['market'])] // 60} min (free futures quotes): check the LIVE price and the zone in MT5 before entering."
         if FEED_LAG.get(_canon(res["market"])) else ""),
        f"Valid until: {until} ({valid_minutes():.0f} min). After that do not enter.",
        f"Cancelled if: a full M15 candle closes beyond {_n(ee, digits)}, or a module turns against it.",
        _flags_line(res), _quant_line(res),
        "Status: VALID TRADE SIGNAL", "Signal only: place the trade yourself in MT5. No win rate is guaranteed."])


def bias_state(main, live):
    """Central market direction from H4 + H1 (the main chain's own trends; module votes only supply H1 when there is no main chain).
    BULLISH / BEARISH only when H4 and H1 agree; opposite = CONFLICTED; anything else = NEUTRAL. Strategies never set it by themselves."""
    tr = (main or {}).get("trends") or {}
    h4, h1 = tr.get("h4"), tr.get("h1")
    if h1 is None:
        h1s = {v.get("h1") for v in live.values() if v.get("h1") in ("up", "down")}
        h1 = next(iter(h1s)) if len(h1s) == 1 else None
    if {h4, h1} == {"up", "down"}:
        return "CONFLICTED", h4, h1
    if h4 == h1 == "up":
        return "BULLISH", h4, h1
    if h4 == h1 == "down":
        return "BEARISH", h4, h1
    return "NEUTRAL", h4, h1


def decide(market, now_ts=None, d=None):
    """_decide() plus the central direction: direction (BULLISH / BEARISH / NEUTRAL / CONFLICTED / WAITING FOR CONFIRMATION), bias and the
    strategy opinions that disagree with it (kept for diagnostics, never deleted)."""
    market = _canon(market)
    now_ts = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    d = d or _load()
    out = _decide(market, now_ts, d)
    votes, main = _live(d, market, now_ts)
    live = {k: v for k, v in votes.items() if v.get("side")}
    bias, h4, h1 = bias_state(main, live)
    out["bias"], out["h4"], out["h1"] = bias, h4, h1
    try:
        import adaptive_learning_engine as ale
        out["quality"] = ale.quality(out.get("score")) if out.get("main") else "NOT COMPUTED"
    except Exception:                                              # noqa: BLE001
        out["quality"] = "NOT COMPUTED"
    want = {"BULLISH": "buy", "BEARISH": "sell"}.get(bias)
    out["disagree"] = sorted(LABEL[k] + " " + v["side"].upper() for k, v in live.items() if want and v["side"] != want)
    if out["decision"].startswith("CONFIRMED"):
        out["direction"] = bias
    elif out["decision"] == "NO TRADE" or bias == "CONFLICTED":
        out["direction"] = "CONFLICTED"
    elif bias in ("BULLISH", "BEARISH") and out.get("side") and main:
        out["direction"] = "WAITING FOR CONFIRMATION"
    else:
        out["direction"] = "NEUTRAL" if bias == "NEUTRAL" else "WAITING FOR CONFIRMATION"
    return out


def pulse_context(market, ev, h1_trend, now_ts):
    """Structure / HTF / sweep lines, status and final decision text for an Order Flow Pulse activity analysis. Analysis only."""
    try:
        market = _canon(market)
        d = _load()
        votes, main = _live(d, market, int(now_ts))
        live = {k: v for k, v in votes.items() if v.get("side")}
        bias, h4, h1 = bias_state(main, live)
        if h1_trend in ("up", "down") and bias in ("NEUTRAL",):
            bias = "BULLISH" if h1_trend == "up" else "BEARISH"
        mom = "BULLISH" if ev.get("direction") == "long" else "BEARISH"
        tr = (main or {}).get("trends") or {}
        m15 = tr.get("m15")
        struct = {"up": "BULLISH", "down": "BEARISH"}.get(m15) or {"BULLISH": "BULLISH", "BEARISH": "BEARISH"}.get(bias, "NEUTRAL")
        if bias == "CONFLICTED":
            htf = "CONFLICTED"
        elif bias == "NEUTRAL":
            htf = "UNKNOWN"
        else:
            htf = "ALIGNED" if bias == mom else "CONFLICTED"
        sweep = "CONFIRMED" if ((main or {}).get("checks") or {}).get("liquidity") else "MISSING"
        conflicted = htf == "CONFLICTED" or struct not in ("NEUTRAL", mom)
        side = "BUY" if mom == "BULLISH" else "SELL"
        if conflicted:
            status = "CONFLICTED"
            decision = f"HIGH ACTIVITY - NO {side} SIGNAL | CONFLICT - NO INDEPENDENT {side}"
        elif sweep == "MISSING":
            status = "NEUTRAL"
            decision = "WAIT - MANDATORY CONDITION MISSING (liquidity sweep)"
        elif htf == "ALIGNED" and struct == mom:
            status = "SUPPORTIVE"
            decision = "WAITING FOR UNIFIED CONFIRMATION"
        else:
            status = "NEUTRAL"
            decision = "HIGH ACTIVITY - NO ENTRY (no structural confirmation)"
        return {"structure": struct, "htf": htf, "sweep": sweep, "status": status, "decision": decision}
    except Exception:                                              # noqa: BLE001
        return None


def module_conflict(market, ev, h1_trend, now_ts):
    """Reason text when a module SIGNAL goes against the central direction (H4/H1 bias, or the H1 trend when there is no main chain) or against
    another live module vote on the same market; '' when it is consistent. Used to downgrade that alert to light information (never deleted)."""
    try:
        market = _canon(market)
        if ev.get("event") != "SIGNAL":
            return ""
        side = SIDE.get(ev.get("direction"))
        if not side:
            return ""
        d = _load()
        votes, main = _live(d, market, int(now_ts))
        live = {k: v for k, v in votes.items() if v.get("side")}
        bias, h4, h1 = bias_state(main, live)
        if h1_trend in ("up", "down") and bias == "NEUTRAL":
            bias = "BULLISH" if h1_trend == "up" else "BEARISH"
        key = KEY.get(ev.get("name"))
        why = []
        if bias == "BULLISH" and side == "sell" or bias == "BEARISH" and side == "buy":
            why.append(f"countertrend: the market direction is {bias} (H4 {h4 or '-'} / H1 {h1 or h1_trend or '-'})")
        if bias == "CONFLICTED":
            why.append("H4 and H1 disagree: no authorised direction")
        other = sorted(LABEL[k] + " " + v["side"].upper() for k, v in live.items() if k != key and v["side"] != side)
        if other:
            why.append("opposite to " + ", ".join(other))
        return "; ".join(why)
    except Exception:                                              # noqa: BLE001
        return ""


INTENSE_DEFAULT = "2026-12-04"                                      # the one day the user asked for; it ends by itself at midnight (Amman, UTC+3)


def intense_today(now_ts):
    """True on the intense-watch day (GOLD_INTENSE_DATE=YYYY-MM-DD overrides the default; empty = off). The date is the Amman date (UTC+3)."""
    day = os.environ.get("GOLD_INTENSE_DATE", INTENSE_DEFAULT)
    return bool(day) and datetime.fromtimestamp(now_ts + 3 * 3600, timezone.utc).strftime("%Y-%m-%d") == day


def gold_watch(market, now_ts, d=None):
    """Closer watch on chosen markets (default XAUUSD): a [MARKET ANALYSIS] status text when the picture changed (at most every 5 min) or every
    GOLD_WATCH_MIN minutes (default 15) inside GOLD_WATCH_HOURS (UTC, default 7-20). None when nothing is due. Analysis only, never an entry."""
    try:
        market = _canon(market)
        if os.environ.get("GOLD_WATCH", "1") == "0" or market not in {_canon(x) for x in (os.environ.get("GOLD_WATCH_MARKETS") or "XAUUSD,NAS100,US30,BTCUSD").split(",")}:
            return None
        intense = intense_today(now_ts)
        lo, hi = (os.environ.get("GOLD_WATCH_HOURS") or "7-20").split("-")
        hour = datetime.fromtimestamp(now_ts, timezone.utc).hour
        if not intense and not (int(lo) <= hour < int(hi)):
            return None
        every = 300 if intense else int(float(os.environ.get("GOLD_WATCH_MIN") or 15) * 60)
        d = d or _load()
        res = decide(market, now_ts, d)
        key = f"{res['direction']}|{res['decision']}|{'|'.join(res.get('reasons') or [])[:200]}"
        w = d.setdefault("gold_watch", {}).get(market) or {}
        changed = w.get("key") != key and now_ts - w.get("ts", 0) >= (60 if intense else 300)
        if not (changed or now_ts - w.get("ts", 0) >= every):
            return None
        d["gold_watch"][market] = {"ts": int(now_ts), "key": key}
        _save(d)
        _p = lambda v: "-" if v is None else f"{v:.2f}"
        mods = res.get("modules") or {}
        lines = [f"KENAN TRADER AI - [MARKET ANALYSIS] {market} WATCH (not an entry instruction)",
                 f"Market direction: {res['direction']} | H4 {res.get('h4') or '-'} | H1 {res.get('h1') or '-'}",
                 ("INTENSE WATCH today (every 5 min, any change within 1 min)" if intense else "Watch"),
                 "Strategies: " + ", ".join(f"{LABEL[k]} {mods.get(k) or 'no live signal'}" for k in ("smc", "scalper", "pulse")),
                 f"Decision: {res['decision']} | score {res.get('score')}/100 (minimum {min_score():g})"]
        if res.get("disagree"):
            lines.append("Disagree with the direction: " + ", ".join(res["disagree"]))
        m = res.get("main")
        if m and m["id"] not in (d.get("invalid") or {}):                  # where to look: levels of the live setup, analysis only
            z = (m.get("setup") or {}).get("zone")
            lines.append(f"Setup watched: {m['side'].upper()} | zone to watch: " + (f"{_p(z[0])} - {_p(z[1])}" if isinstance(z, (list, tuple)) and len(z) == 2
                                                                                else f"around {_p(m['entry'])}"))
            lines.append(f"Levels (analysis, not an entry): hard SL {_p(m['sl'])} | invalidation (M15 close beyond) {_p(m.get('early_exit'))} | "
                         f"TP1 {_p(m.get('tp1'))} | TP2 {_p(m['tp2'])}")
        if m:
            ck, trd = m.get("checks") or {}, m.get("trends") or {}
            want = "up" if m["side"] in ("buy", "long") else "down"
            four = [("HTF bias", trd.get("h1") == want and trd.get("h4") in (want, "range", None)), ("liquidity sweep", bool(ck.get("liquidity"))),
                    ("body break / FVG-OB retest", bool(ck.get("bos_mss") and ck.get("fvg_ob") and ck.get("retest"))),
                    ("closed confirmation candle", bool(ck.get("confirm")))]
            lines.append(f"Confluence {sum(1 for _, ok in four if ok)}/4: " + ", ".join(("OK " if ok else "MISSING ") + n for n, ok in four))
            lines.append(_ideas_line(market, m["side"], now_ts))
        if not res["decision"].startswith("CONFIRMED"):
            lines.append("Missing / blocking: " + ("; ".join((res.get("reasons") or ["nothing recorded"])[:3])))
        lines.append("Only [UNIFIED CONFIRMED BUY/SELL] is an entry.")
        return "\n".join(lines)
    except Exception:                                              # noqa: BLE001
        return None


def bump(name, n=1):
    """Dry-run counter kept in the state file (validation_report.py reads it). Never raises."""
    try:
        d = _load()
        s = d.setdefault("stats", {})
        s[name] = s.get(name, 0) + n
        _save(d)
    except Exception:                                              # noqa: BLE001
        pass


def decision_log_file():
    return os.environ.get("UNIFIED_LOG_FILE", "unified_decisions.jsonl")


def log_decision(market, now_ts, res):
    """Central decision log: one JSON line per market when the picture changes (why BUY / SELL / WAITING / NO TRADE). Never raises."""
    try:
        m = res.get("main") or {}
        tr, c, p = m.get("trends") or {}, m.get("checks") or {}, m.get("parts") or {}
        row = {"ts": int(now_ts), "market": market, "direction": res.get("direction"), "h4": tr.get("h4"), "h1": tr.get("h1"),
               "m15": tr.get("m15"), "strategies": res.get("modules"), "disagree": res.get("disagree"),
               "sweep": bool(c.get("liquidity")), "choch_bos": bool(c.get("bos_mss")), "displacement": (p.get("displacement") or 0) > 0,
               "zone": bool(c.get("fvg_ob")), "retest": bool(c.get("retest")), "confirm": bool(c.get("confirm")),
               "main_id": m.get("id"), "fib_leg": tr.get("fib_leg"), "volume_estimate": (res.get("modules") or {}).get("pulse"),
               "score": res.get("score"), "decision": res.get("decision"), "reasons": res.get("reasons")}
        key = json.dumps({k: v for k, v in row.items() if k != "ts"}, sort_keys=True, default=str)
        if _TRACE.get("log:" + market) != key:
            _TRACE["log:" + market] = key
            with open(decision_log_file(), "a") as f:
                f.write(json.dumps(row, default=str) + "\n")
    except Exception:                                              # noqa: BLE001
        pass


_TRACE = {}


def trace(market, res):
    """One debug line per market when its decision picture changes: timeframes, mandatory conditions, Fibonacci leg, modules, score, missing."""
    try:
        import logging
        m = res.get("main") or {}
        tr, c, p = m.get("trends") or {}, m.get("checks") or {}, m.get("parts") or {}
        row = (f"UNIFIED {market}: H4={tr.get('h4', '-')} H1={tr.get('h1', '-')} M15={tr.get('m15', '-')} sweep={bool(c.get('liquidity'))} "
               f"choch_bos={bool(c.get('bos_mss'))} displacement={(p.get('displacement') or 0) > 0} zone={bool(c.get('fvg_ob'))} "
               f"retest={bool(c.get('retest'))} confirm={bool(c.get('confirm'))} fib_leg={tr.get('fib_leg', '-')} modules={res.get('modules')} "
               f"score={res.get('score')} decision={res.get('decision')} missing={'; '.join(res.get('reasons') or [])[:300]}")
        if not m:                                                  # no main-chain signal: say so instead of printing empty conditions
            row += " | no main-chain signal: " + diagnostic_text(diagnostic_report(market)).replace("\n", " ")
        key = row.split(" score=")[0] + res.get("decision", "")
        if _TRACE.get(market) != key:
            _TRACE[market] = key
            logging.getLogger("ict_alerts").info(row)
    except Exception:                                              # noqa: BLE001
        pass


def format_conflict(res):
    """[STRATEGY CONFLICT]: the strategies disagree, so there is no trade. Information only; the disagreement is kept, not hidden."""
    who = "; ".join(res["reasons"][:2]) or "strategies disagree"
    return (f"KENAN TRADER AI - [STRATEGY CONFLICT] [NO TRADE]\n{res['market']} | Market direction: CONFLICTED\n{who}\n"
            "No entry is authorised while the strategies or timeframes disagree. Waiting for a new confirmed structure. Not an entry instruction.")


def run_market(market, now_ts, digits=2, fresh=True, gate=None):
    """Called after every scan of a market. Returns an alert dict ONCE per main signal when the decision is CONFIRMED, else None.
    fresh=False (the data feed is lagging) never confirms. The decision is stored for the board. Never raises."""
    market = _canon(market)
    try:
        d = _load()
        res = decide(market, now_ts, d)
        trace(market, res)
        log_decision(market, now_ts, res)
        d.setdefault("decision", {})[market] = {k: res[k] for k in ("decision", "score", "modules", "reasons", "side")} | {"ts": int(now_ts)} | \
            {"votes": _votes_compact(res)}
        alert = None
        try:                                                       # shadow score (directive weights): logged only, never decides
            import shadow_score, session_engine
            if shadow_score.enabled():
                votes, main = _live(d, market, int(now_ts))
                sh = shadow_score.compute(main, votes, int(now_ts), session_engine.status(market, now_ts).get("allowed"))
                d["decision"][market]["shadow"] = {"score": sh["score"], "verdict": shadow_score.verdict(sh)}
                shadow_score.log(market, now_ts, sh, res["decision"], res["score"])
        except Exception:                                          # noqa: BLE001
            pass
        if res["decision"].startswith("CONFIRMED") and res["id"] in d["sent"]:
            st_ = d.setdefault("stats", {})
            st_["duplicates_blocked"] = st_.get("duplicates_blocked", 0) + 1       # the same confirmation is not sent twice
            try:
                import opportunities
                opportunities.audit("DUPLICATE_SUPPRESSED", market, res.get("side"), f"CONFIRMED {res['id']} already sent in this cycle", now_ts)
            except Exception:                                      # noqa: BLE001
                pass
        if res["decision"].startswith("CONFIRMED") and res["id"] not in d["sent"]:
            if not fresh:
                d["decision"][market]["decision"] = "WAIT"
                d["decision"][market]["reasons"] = ["the data feed is not fresh: no confirmation on old candles"]
            elif _guard(d, market, now_ts):
                d["decision"][market]["decision"] = "WAIT"
                d["decision"][market]["reasons"] = [_guard(d, market, now_ts)]
            elif _active_block(d, market, res["side"], res["id"], now_ts):
                d["decision"][market]["decision"] = "WAIT"
                d["decision"][market]["reasons"] = [_active_block(d, market, res["side"], res["id"], now_ts)]
            elif in_cooldown(d, market, now_ts):
                d["decision"][market]["decision"] = "WAIT"
                d["decision"][market]["reasons"] = [in_cooldown(d, market, now_ts)]
            elif _corr_block(d, market, res["side"], now_ts):
                why = _corr_block(d, market, res["side"], now_ts)
                d["decision"][market]["decision"] = "WAIT"
                d["decision"][market]["reasons"] = [why]
            elif not _market_open(res, now_ts):                    # the original weekend gate stays (markets.weekend_closed)
                d["decision"][market]["decision"] = "WAIT"
                d["decision"][market]["reasons"] = ["market closed (weekend): no new CONFIRMED entry until it reopens (crypto is not affected)"]
            elif (mb := _market_block(res, now_ts)):
                d["decision"][market]["decision"] = "WAIT"
                d["decision"][market]["reasons"] = [f"market closed: {mb}: no new CONFIRMED entry until it is OPEN with fresh data (crypto follows its own data health)"]
                try:
                    import opportunities
                    opportunities.audit("MARKET_UNKNOWN" if mb.startswith("UNKNOWN") else "MARKET_CLOSED", market, res.get("side"), mb, now_ts)
                except Exception:                                  # noqa: BLE001
                    pass
            elif (dead := _dead_cycle(res, now_ts)):
                d["decision"][market]["decision"] = "WAIT"
                d["decision"][market]["reasons"] = [dead]
            elif (fg := _final_gate(res, market, now_ts, fresh)):
                d["decision"][market]["decision"] = "WAIT"
                d["decision"][market]["reasons"] = [f"not listed as open: {fg[1]}"]
                try:
                    import opportunities
                    opportunities.audit(fg[0], market, res.get("side"), f"CONFIRMED {res.get('id')} kept out of the open list: {fg[1]}", now_ts)
                except Exception:                                  # noqa: BLE001
                    pass
            elif gate is not None and not _gate_ok(gate, res, d, market):
                pass                                                 # the analysis engine said no: WAIT, and it is re-checked next scan
            elif (why := _protocol_block(d, market, res, now_ts)):
                d["decision"][market]["decision"] = "WAIT"
                d["decision"][market]["reasons"] = [why]
            elif (ad := _addons_block(res, market, now_ts)):
                d["decision"][market]["decision"] = "WAIT"
                d["decision"][market]["reasons"] = [ad]
            else:
                m = res["main"]
                proto_text, proto_grade, proto_extra = _protocol_text(d, market, res, digits, now_ts)
                d["sent"][res["id"]] = int(now_ts)
                try:
                    import adaptive_learning_engine as ale
                    ale.record_signal(res["id"], market, res["side"], res.get("main"), res.get("modules"), res.get("score"), now_ts, res.get("adaptive"))
                except Exception:                                  # noqa: BLE001
                    pass
                lifecycle.move(d["life"], res["id"], "CONFIRMED", now_ts)
                try:                                               # observe the extra quality checks (nothing is blocked)
                    import entry_plan
                    st_ = d.setdefault("stats", {})
                    st_["shadow_checked"] = st_.get("shadow_checked", 0) + 1
                    for fl in entry_plan.shadow_flags(res):
                        st_["shadow_" + fl] = st_.get("shadow_" + fl, 0) + 1
                except Exception:                                  # noqa: BLE001
                    pass
                d["active"][res["id"]] = {"market": market, "side": res["side"], "ts": int(now_ts),
                                          "expires": int(now_ts + valid_minutes() * 60), "early_exit": m.get("early_exit"),
                                          "sl": m["sl"], "status": "ACTIVE", "main_id": m["id"],
                                          "invalidation": m.get("invalidation"), "entry": m["entry"], "tp1": m.get("tp1"), "tp2": m["tp2"],
                                          "grade": proto_grade, "agree": _agree_short(res, now_ts), "score": res["score"],
                                          "counter_trend": bool(res.get("counter_trend")), "confirm_tf": (res["main"].get("confirm_tf") or None), "votes": _votes_compact(res),
                                          **_ai(res, now_ts), **proto_extra}
                alert = {"text": format_alert(res, digits, now_ts) + ("\n\n" + res["analysis_text"] if res.get("analysis_text") else "") + proto_text, "side": res["side"], "id": res["id"], "market": market,
                         "setup": m.get("setup"), "bar_time": m.get("bar_time"), "main_id": m["id"], "decision_id": m.get("decision_id")}
                d["active"][res["id"]]["text"] = alert["text"][:6000]         # the app shows the full analysis of each trade
        if alert is None and res.get("setup") and res["main"] and res["decision"] == "WAIT" and fresh:
            sid = res["main"]["id"]                                  # SETUP: a watch alert, once per main signal; never an entry instruction
            if sid not in d.setdefault("setup_sent", {}) and not in_cooldown(d, market, now_ts) and not _guard(d, market, now_ts):
                d["setup_sent"][sid] = int(now_ts)
                lifecycle.move(d["life"], sid, "SETUP", now_ts)
                alert = {"kind": "SETUP", "text": format_setup(res, digits), "side": res["side"] or res["main"]["side"], "id": sid,
                         "market": market, "setup": None, "bar_time": res["main"].get("bar_time"), "main_id": sid, "decision_id": None}
        if alert is None and res["decision"] == "NO TRADE" and fresh:         # one quiet conflict notice per market and disagreement, then 3 h silence
            ck = f"{market}|{'|'.join(res['reasons'])}"
            sent = d.setdefault("conflict_sent", {})
            if now_ts - sent.get(ck, 0) > 3 * 3600:
                sent[ck] = int(now_ts)
                alert = {"kind": "CONFLICT", "text": format_conflict(res), "side": None, "id": ck, "market": market, "setup": None,
                         "bar_time": None, "main_id": None, "decision_id": None}
        d["conflict_sent"] = {k: t for k, t in d.get("conflict_sent", {}).items() if now_ts - t < 86400}
        d["setup_sent"] = {k: t for k, t in d.get("setup_sent", {}).items() if now_ts - t < 3 * 86400}
        d["sent"] = {k: t for k, t in d["sent"].items() if now_ts - t < 3 * 86400}
        d["active"] = {k: a for k, a in d["active"].items() if now_ts - a["ts"] < 3 * 86400}
        _save(d)
        return alert
    except Exception:                                              # noqa: BLE001  (never stops the bot)
        return None


def _votes_compact(res):
    try:
        import vote_evaluator
        c = vote_evaluator.compact(res.get("vote_summary")) or {}
        if res.get("scalper"):
            c["scalper"] = {k: res["scalper"][k] for k in ("state", "points", "factor")}
        mods, side = res.get("modules") or {}, {"long": "BUY", "short": "SELL"}.get(str(res.get("side") or "").lower(), str(res.get("side") or "").upper())
        if side and mods:                                          # the short vote line of a card: how many of the three agree, and who
            agree = [n for k, n in (("smc", "SMC"), ("scalper", "ICT"), ("pulse", "Pulse")) if str(mods.get(k) or "").upper() == side]
            c["tally"] = f"{len(agree)}/3 - " + ("+".join(agree) or "-")
        return c or None
    except Exception:                                              # noqa: BLE001
        return None


def _final_gate(res, market, now_ts, fresh):
    """The last check before a CONFIRMED is listed in Trades > open (and notified). Returns (audit_code, why) or None. One source of truth with the cards:
    confluence rule (aligned >= 75 / counter-H1 >= 85-90), practical R:R floor (MIN_NET_RR), no high-impact news now, fresh data, and a stop / early exit /
    target that sit on the right sides of the entry (otherwise the invalidation does not match the trade)."""
    try:
        import strategy_skills
        m = res["main"]
        entry, sl, tp2 = m.get("entry"), m.get("sl"), m.get("tp2")
        buy = str(res.get("side")).lower() in ("buy", "long")
        if FEED_BAD.get(_canon(market)):
            return "FEED_LATE", "data stale / implausible: " + FEED_BAD[_canon(market)]
        if not fresh:
            return "FEED_LATE", "the data feed is late"
        try:
            import news_policy
            _nu = news_policy.UNRELIABLE.get(_canon(market))
        except Exception:                                          # noqa: BLE001
            _nu = None
        if _nu:                                                    # no calendar = no proof of "no news": monitoring continues, CONFIRMED is not listed
            return "NEWS_DATA_UNRELIABLE", _nu
        try:                                                       # Phase F: a real multi-timeframe conflict cannot be outvoted by points (MTF_CONFLICT=enforce)
            import mtf_conflict
            _mb = mtf_conflict.block_reason((m.get("setup") or {}).get("mtf"))
        except Exception:                                          # noqa: BLE001
            _mb = None
        if _mb:
            return _mb
        if entry is None or sl is None or tp2 is None:
            return "INVALIDATION_MISMATCH", "entry / stop / target missing"
        ee = m.get("early_exit")
        inv = m.get("invalidation")
        inv = inv.get("level") if isinstance(inv, dict) else inv
        bad = (sl >= entry or tp2 <= entry or (ee is not None and ee >= entry) or (inv is not None and inv >= entry)) if buy else \
              (sl <= entry or tp2 >= entry or (ee is not None and ee <= entry) or (inv is not None and inv <= entry))
        if bad:
            return "INVALIDATION_MISMATCH", "stop / early exit / target are not on the right side of the entry"
        lv = res.get("levels") or {}
        bad_lv = {k: v for k, v in lv.items() if v != "CONFIRMED" and not (k == "scalper" and scalper_context() and v in ("ABSENT", "IGNORED", "CONTRARY"))}
        if bad_lv:                                                     # SMC Prime must stand; the Scalper only when it is a required level (SCALPER_ROLE=required)
            return "MODULES", "strategy votes: " + ", ".join(f"{k} {v}" for k, v in bad_lv.items()) + " is not CONFIRMED"
        if res.get("pulse") == "CONFLICTED" and res.get("counter_trend"):
            return "MODULES", "Order Flow Pulse conflicts with a counter-H1 entry"
        tr = m.get("trends") or {}
        h4_opp = tr.get("h4") in ("up", "down") and (tr.get("h4") == "down") == buy
        rr = strategy_skills.practical_rr(entry, sl, tp2)
        news = NEWS_NOW.get(_canon(market))
        ok, codes = strategy_skills.confluence_verdict(res.get("score"), bool(res.get("counter_trend")), rr, bool(news), h4_opp)
        if not ok:
            why = {"LOW_SCORE": "confluence score under the threshold", "COUNTER_H1_GATED": "counter-H1 score under its higher threshold",
                   "LOW_RR": f"R:R {rr:.2f} under {strategy_skills.min_rr():g}" if rr is not None else "R:R unknown",
                   "NEWS_BLOCK": f"high-impact news: {news}"}
            return codes[0], "; ".join(why.get(c, c) for c in codes)
    except Exception:                                              # noqa: BLE001  (a broken check never blocks a valid entry silently: it is the same rules the decision already used)
        return None
    return None


def _addons_block(res, market, now_ts):
    """Selective Strategy Expansion (addons.py): ADDONS_MODE off (default) = nothing; observe = ledger + audit only; enforce = a regime / evidence veto after every
    existing gate (it can only hold a CONFIRMED back, never create one). Returns the reason or ''. Never raises."""
    try:
        import addons
        r = addons.review(res, market, now_ts)
        return ("add-on evidence: " + r[1]) if r else ""
    except Exception:                                              # noqa: BLE001
        return ""


def _ai(res, now_ts):
    """ai_* fields of the app card (automatic rule-based assessment, ai_review.py). N/A on any problem; never blocks anything."""
    try:
        import ai_review
        return ai_review.for_signal(res, now_ts, FEED_LAG.get(_canon(res["market"]), 0), CONFIRM_BARS.get(_canon(res["market"])))
    except Exception:                                              # noqa: BLE001
        return {"ai_verdict": "N/A", "ai_score": None, "ai_summary": "AI: N/A", "ai_risk_note": "", "ai_status": "no_data", "ai_pack": None}


def _market_open(res, now_ts):
    """False only for a non-crypto market during the weekend window (markets.weekend_closed). MARKET_HOURS_GATE=0 switches the gate off. Never raises."""
    try:
        if os.environ.get("MARKET_HOURS_GATE", "1") == "0":
            return True
        import markets
        return markets.market_open(res["market"], now_ts)
    except Exception:                                              # noqa: BLE001
        return True


def _market_block(res, now_ts):
    """The Market Availability Guard in front of the final decision: '' when the calendar says OPEN, else 'STATE: reason' (CLOSED, HOLIDAY, PRE_MARKET,
    POST_MARKET, EARLY_CLOSE last hour, UNKNOWN). Votes, scores and a moving price (a PAXG stand-in trades on a gold holiday) cannot override it.
    MARKET_HOURS_GATE=0 switches it off (tests). Never raises; an internal error falls back to the old weekend check."""
    try:
        if os.environ.get("MARKET_HOURS_GATE", "1") == "0":
            return ""
        import market_availability
        return market_availability.block_reason(res["market"], now_ts)
    except Exception:                                              # noqa: BLE001
        return "" if _market_open(res, now_ts) else "CLOSED: weekend"


def suspend_entry(market, kind, reason, now_ts=None):
    """The market stopped while a CONFIRMED entry was still waiting: its entry validity ends (expires = now) and the reason is stored on the signal. A trade the
    user already took is not touched. Returns True when something changed."""
    try:
        now_ts = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
        d = _load()
        ch = False
        for sid, a in d["active"].items():
            if a.get("market") == market and a.get("status") == "ACTIVE" and a.get("expires") and a["expires"] > now_ts:
                a["expires"] = now_ts
                a["market_hold"] = f"{kind}: {reason}"[:160]
                ch = True
        if ch:
            _save(d)
        return ch
    except Exception:                                              # noqa: BLE001
        return False


def _dead_cycle(res, now_ts):
    """An idea that was closed as INVALIDATED (SETUP INVALIDATED or a cancelled signal) can never be promoted to CONFIRMED in the same cycle
    (opportunities.py keeps the closed rows). Returns the reason text or ''. Never raises."""
    try:
        import opportunities
        m = res["main"]
        inv = m.get("invalidation")
        inv = inv.get("level") if isinstance(inv, dict) else inv
        anchor = inv if inv is not None else m.get("sl")
        return "this idea was invalidated earlier in the same cycle: a new setup is needed" if opportunities.is_dead(res["market"], res["side"], anchor, now_ts) else ""
    except Exception:                                              # noqa: BLE001
        return ""


def _protocol_report(market, res, now_ts):
    try:
        import protocol_grading
        return protocol_grading.check(market, res, now_ts)
    except Exception:                                              # noqa: BLE001
        return None


def _protocol_block(d, market, res, now_ts):
    """PROTOCOL_ENFORCE=1 only: a protocol REJECT holds the signal back as WAIT. Default (observing): never blocks."""
    try:
        import protocol_grading
        if not protocol_grading.enforce():
            return ""
        rep = _protocol_report(market, res, now_ts)
        if rep and rep["verdict"] == "REJECT":
            st_ = d.setdefault("stats", {})
            st_["protocol_blocked"] = st_.get("protocol_blocked", 0) + 1
            return "protocol reject: " + "; ".join(protocol_grading.CHECK_TEXT.get(k, k) for k in rep["failed"])
    except Exception:                                              # noqa: BLE001
        pass
    return ""


def _protocol_text(d, market, res, digits, now_ts):
    """Protocol block for the alert, and the observing counters (grade A+/B/REJECT)."""
    try:
        import protocol_grading
        rep = _protocol_report(market, res, now_ts)
        if not rep:
            return "", None, {}
        st_ = d.setdefault("stats", {})
        st_["protocol_checked"] = st_.get("protocol_checked", 0) + 1
        key = "protocol_" + {"A+": "aplus", "B": "b"}.get(rep["grade"], "reject")
        st_[key] = st_.get(key, 0) + 1
        extra = {"ladder": [s["price"] for s in rep["ladder"]], "why_ar": protocol_grading.reasons_ar(rep), "risk_pct": (rep.get("risk") or {}).get("risk_pct"),
                 "lot": (rep.get("risk") or {}).get("lot"), "score": (rep.get("score") or {}).get("total"),
                 "skill": {k: (rep.get("skill") or {}).get(k) for k in ("count", "decision", "missing")}}
        return "\n\n" + protocol_grading.format_block(rep, market, digits), rep["grade"], extra
    except Exception:                                              # noqa: BLE001
        return "", None, {}


def _agree_short(res, now_ts):
    try:
        import trend_strategies
        a, total, _ = trend_strategies.agreement(res["market"], res["side"], res.get("votes"), now_ts)
        return f"{a}/{total}"
    except Exception:                                              # noqa: BLE001
        return None


def _guard(d, market, now_ts):
    """Daily loss circuit breaker text (signals only, nothing is closed), '' when trading is allowed."""
    try:
        import daily_guard
        if not daily_guard.enabled():
            return ""
        st = daily_guard.status(daily_guard.load_rows(), now_ts)
        return (f"daily loss limit reached ({st['loss_pct']:.1f}% of {st['limit_pct']:.1f}%): no new signals today") if st["tripped"] else ""
    except Exception:                                              # noqa: BLE001
        return ""


def guard_notice(now_ts):
    """The one-per-day message when the limit is reached, else None."""
    try:
        import daily_guard
        if not daily_guard.enabled():
            return None
        st = daily_guard.status(daily_guard.load_rows(), now_ts)
        d = _load()
        if st["tripped"] and d.get("guard_day") != st["day"]:
            d["guard_day"] = st["day"]
            _save(d)
            return daily_guard.notice(st)
    except Exception:                                              # noqa: BLE001
        pass
    return None


def in_cooldown(d, market, now_ts):
    """Text while the market rests after an invalidated / lost / finished signal, else ''. The new setup must come AFTER the rest ends."""
    market = _canon(market)
    t = d.get("cooldown", {}).get(market)
    if t is None or now_ts - t >= cooldown_sec():
        return ""
    return f"cooldown after the last signal ended: {int((cooldown_sec() - (now_ts - t)) // 60) + 1} min left"


def _active_block(d, market, side, sid, now_ts):
    """One active confirmed signal per market. A different setup (the opposite side above all) is not authorised while it lives: a genuine
    reversal first cancels the old signal (M15 close beyond its invalidation) and then passes the whole confirmation again after the cooldown."""
    market = _canon(market)
    for k, a in d["active"].items():
        if a["market"] == market and a["status"] == "ACTIVE" and now_ts < a["expires"] and k != sid:
            kind = "opposite signal blocked" if a["side"] != side else "another setup blocked"
            return f"{kind}: {market} already has an active {a['side'].upper()} signal (one active signal per market)"
    return ""


def _corr_block(d, market, side, now_ts):
    """Phase 3: a correlated market already holds an active confirmed signal with the same risk -> no second confirmation ('' = free)."""
    market = _canon(market)
    try:
        import correlation_engine
        act = [(a["market"], a["side"]) for a in d["active"].values() if a["status"] == "ACTIVE" and now_ts < a["expires"]]
        return correlation_engine.block_reason(market, side, act)
    except Exception:                                              # noqa: BLE001
        return ""


def _gate_ok(gate, res, d, market):
    """gate(res) -> (ok, text, why). When not ok the stored decision becomes WAIT with the reason. Any error also means WAIT."""
    try:
        ok, text, why = gate(res)
    except Exception as e:                                         # noqa: BLE001
        ok, text, why = False, "", f"analysis engine error: {e}"
    if ok:
        res["analysis_text"] = text
        return True
    d["decision"][market]["decision"] = "WAIT"
    d["decision"][market]["reasons"] = [("Professional Trade Analysis: " + why) if why else "Professional Trade Analysis: not confirmed"]
    return False


def check_active(market, last_m15, now_ts):
    """Cancels / expires this market's confirmed signals. last_m15 = the last CLOSED M15 candle (dict with close) or None.
    Returns [(status, text)]: CANCELLED (invalidation closed against it, or a module turned against it) or EXPIRED (time is up)."""
    market = _canon(market)
    out = []
    try:
        d = _load()
        res = decide(market, now_ts, d)
        for sid, a in list(d["active"].items()):
            if a["market"] != market or a["status"] != "ACTIVE":
                continue
            why = None
            if last_m15 is not None and a.get("early_exit") is not None:
                c = last_m15["close"]
                if (a["side"] == "buy" and c < a["early_exit"]) or (a["side"] == "sell" and c > a["early_exit"]):
                    why = f"a full M15 candle closed at {c:g}, beyond the invalidation level {a['early_exit']:g}"
            if why is None and res["decision"] == "NO TRADE":
                why = "a module turned against it: " + "; ".join(res["reasons"])
            if why:
                a["status"] = "CANCELLED"
                lifecycle.move(d["life"], sid, "INVALIDATED", now_ts, why)
                d["cooldown"][market] = int(now_ts)
                out.append(("CANCELLED", f"KENAN TRADER AI - [SETUP INVALIDATED]\n{market} {a['side'].upper()}\nReason: {why}.\n"
                                         "If you entered, manage or close it yourself. Signal only."))
            elif now_ts >= a["expires"]:
                a["status"] = "EXPIRED"
                lifecycle.move(d["life"], sid, "EXPIRED", now_ts)
                out.append(("EXPIRED", f"KENAN TRADER AI - SIGNAL EXPIRED\n{market} {a['side'].upper()}: its validity ended at "
                                       f"{_utc(a['expires'])}. Do not enter any more."))
            elif now_ts < a["expires"] and any("against the H1 trend" in r for r in res["reasons"]) \
                    and lifecycle.move(d["life"], sid, "WARNING", now_ts, res["reasons"][0]):
                out.append(("WARNING", f"KENAN TRADER AI - SIGNAL WARNING\n{market} {a['side'].upper()}: {res['reasons'][0]}.\n"
                                       "The confirmation no longer holds in full. Manage it yourself. Signal only."))
        main = d["main"].get(market)                               # a PENDING setup (not confirmed yet) is invalidated the same way
        if main and last_m15 is not None and main.get("early_exit") is not None and main["id"] not in d.setdefault("invalid", {}):
            c, ee = last_m15["close"], main["early_exit"]
            if (main["side"] == "buy" and c < ee) or (main["side"] == "sell" and c > ee):
                why = f"a full M15 candle closed at {c:g}, beyond the invalidation level {ee:g} before the confirmation"
                d["invalid"][main["id"]] = why
                lifecycle.move(d["life"], main["id"], "INVALIDATED", now_ts, why)
                d["cooldown"][market] = int(now_ts)
                told = main["id"] in d.get("setup_sent", {}) and not any(a.get("main_id") == main["id"] for a in d["active"].values())
                if told:
                    out.append(("INVALIDATED", f"KENAN TRADER AI - [SETUP INVALIDATED]\n{market} {main['side'].upper()}\nReason: {why}.\n"
                                               "The earlier waiting alert is cancelled. Do not enter. Signal only."))
        if out or main:
            _save(d)
    except Exception:                                              # noqa: BLE001
        pass
    return out


def cancel_signal(uid, why, now_ts=None):
    """The idea behind a confirmed signal was invalidated (SETUP INVALIDATED): the signal leaves the open trades too, so the Trades, Office and Home screens
    agree with the Opportunities list. Same effect as check_active's cancellation, without a second alert. Returns True when something changed."""
    try:
        now_ts = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
        d = _load()
        a = d["active"].get(uid)
        if not a or a.get("status") != "ACTIVE":
            return False
        a["status"] = "CANCELLED"
        lifecycle.move(d["life"], uid, "INVALIDATED", now_ts, why)
        d["cooldown"][a["market"]] = now_ts
        _save(d)
        return True
    except Exception:                                              # noqa: BLE001
        return False


def mark_break_even(ref, now_ts=None):
    """TP1 was reached and the stop was moved to break-even (by the user): CONFIRMED / WARNING -> ACTIVE_BE. Once; returns True when applied."""
    try:
        now_ts = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
        d = _load()
        for sid, a in d["active"].items():
            if a.get("main_id") == ref and lifecycle.move(d["life"], sid, "ACTIVE_BE", now_ts):
                _save(d)
                return True
    except Exception:                                              # noqa: BLE001
        pass
    return False


def record_result(ref, outcome, now_ts=None):
    """A tracked trade finished (outcome win / loss / expired...). ref = the main signal id. Returns the final state ONCE (e.g. 'TP_HIT',
    'LOSS'), or None when it is unknown or was already finished: the caller must then stay silent (no duplicate result, no second loss)."""
    try:
        now_ts = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
        new = lifecycle.from_outcome(outcome)
        d = _load()
        for sid, a in d["active"].items():
            if a.get("main_id") == ref and new:
                if lifecycle.move(d["life"], sid, new, now_ts):
                    a["status"] = new
                    if new in ("LOSS", "TP_HIT"):
                        d["cooldown"][a["market"]] = now_ts
                    _save(d)
                    return new
                return None
    except Exception:                                              # noqa: BLE001
        pass
    return None


def _age(ts, now_ts):
    m = max(0, int(now_ts - ts) // 60)
    return f"{m} min ago" if m < 120 else f"{m // 60} h ago"


def why_wait(r):
    """Plain reason a market is not confirmed (the first blocking item)."""
    if r["decision"].startswith("CONFIRMED"):
        return "confirmed"
    return r["reasons"][0] if r["reasons"] else "waiting for a main-chain signal"


def board(now_ts=None, markets_all=None):
    """Compliance board: every market (even those with no data yet), each module, the unified decision, why it is WAIT, the live score
    (or 'not computed' with the reason), the shadow score, data freshness and the active confirmed signals."""
    now_ts = int(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
    d = _load()
    try:
        import session_engine
        base = set(session_engine.TABLE)
    except Exception:                                                  # noqa: BLE001
        base = set()
    markets = sorted({_canon(x) for x in set(d["votes"]) | set(d["main"]) | set(d.get("decision", {})) | set(markets_all or ()) | base})
    lines = ["UNIFIED BOARD (information only, signals only)"]
    last_scan = max([x.get("ts", 0) for x in d.get("decision", {}).values()] or [0])
    lines.append("Last scan: " + (_age(last_scan, now_ts) if last_scan else "none recorded yet (the bot has not scanned since the state was created)"))
    for m in markets:
        r = decide(m, now_ts, d)
        main = r["main"]["side"].upper() if r["main"] else "WAIT"
        votes, _ = _live(d, m, now_ts)
        lines += [f"{m}{' (US100)' if m == 'NAS100' else ''}:", f"  SMC Prime: {r['modules']['smc']}", f"  Order Flow Pulse: {r['modules']['pulse']} (candle-based estimate, not real order flow)",
                  f"  ICT Session Scalper: {r['modules']['scalper']}", f"  Main SELECTIVE chain: {main}"]
        computed = bool(r["main"]) and r["score"] > 0
        score = f"{r['score']:.0f}/100" if computed else "not computed (" + ("a gate before scoring failed" if r["main"] else "no main-chain signal") + ")"
        lines.append(f"  Unified Decision: {r['decision']}   Confluence Score: {score}")
        lines.append(f"  Why: {why_wait(r)}")
        try:
            import shadow_score, session_engine
            sh = shadow_score.compute(r["main"], votes, now_ts, session_engine.status(m, now_ts).get("allowed"))
            lines.append("  Shadow score (directive weights, information only): "
                         + (f"{sh['score']:.0f}/100 [{shadow_score.verdict(sh)}], order flow {sh['flow']}" if sh["computed"] else "not computed"))
        except Exception:                                              # noqa: BLE001
            pass
        try:
            import shadow_score
            ev_ = shadow_score.build_evaluation(r["main"], votes)
            ds = shadow_score.calculate_trade_score(ev_, "design")
            lines.append("  Design-weights score (25/20/20/20/15, information only): " + (f"{ds['score']:.0f}/100" if ds["computed"] else "not computed"))
        except Exception:                                              # noqa: BLE001
            pass
        lines.append("  " + _concept_line(m, r["side"], now_ts))
        lines.append("  " + _ideas_line(m, r["side"], now_ts))
        if r.get("setup"):
            lines.append("  State: SETUP (score 70 to below the threshold: watch only, no entry signal)")
        cd = in_cooldown(d, m, now_ts)
        if cd:
            lines.append("  State: " + cd)
        ages = [v["ts"] for v in votes.values()] + ([r["main"]["ts"]] if r["main"] else [])
        lines.append("  Data: " + ("last signal " + _age(max(ages), now_ts) if ages else "no live signal (votes expire after 1-6 h)"))
        for why in r["reasons"][1:]:
            lines.append(f"  - {why}")
    try:
        import daily_guard
        g = daily_guard.status(daily_guard.load_rows(), now_ts)
        lines.append(f"Daily guard: {g['trades']} finished trades today, net {g['net_r']:+.1f}R (about {g['loss_pct']:.1f}% lost, limit {g['limit_pct']:.1f}%)"
                     + (" - LIMIT REACHED: no new signals today" if g["tripped"] else ""))
    except Exception:                                              # noqa: BLE001
        pass
    act = [(k, a) for k, a in d["active"].items() if a["status"] == "ACTIVE" and now_ts < a["expires"]]
    lines.append(f"Active confirmed signals: {len(act)}")
    for k, a in act:
        conflict = decide(a["market"], now_ts, d)["decision"] == "NO TRADE"
        lines.append(f"  - {a['market']} {a['side'].upper()} valid until {_utc(a['expires'])}"
                     + (" (a module turned against it: it is cancelled on the next scan)" if conflict else ""))
    try:                                                           # recent results and strategy performance from the journal
        import journal
        rows = journal.load(os.environ.get("JOURNAL_FILE") or journal.path_for(journal.DEFAULT_CSV))
        if rows:
            lines.append("Recent results: " + "; ".join(f"{r['symbol']} {r['side']} {r['result']} {float(r['R']):+.1f}R" for r in rows[-5:]))
            lines.append("Performance: " + journal.line("ALL", rows))
        else:
            lines.append("Recent results: none finished yet (unfilled signals are not counted)")
    except Exception:                                              # noqa: BLE001
        pass
    try:
        import shadow_score
        s = shadow_score.summary()
        if s["rows"]:
            lines.append(f"Shadow comparison: {s['scored']} scored, live confirmed {s['live_confirmed']}, shadow pass {s['shadow_pass']}, both {s['both']}")
    except Exception:                                                  # noqa: BLE001
        pass
    return "\n".join(lines)
