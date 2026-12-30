"""One lifecycle per trade OPPORTUNITY (alerts only, nothing here places an order and nothing here decides a trade).

The bot sends many alerts for the same idea: STATE FLIP, REVERSAL STAGE 3, ZONE APPROACH / ENTRY, RETEST, IFVG RETEST, IFVG CONFIRMED, SETUP INVALIDATED and
finally the unified CONFIRMED BUY / SELL. This module groups them under ONE unified key (market + side + the invalidation anchor of the idea) and keeps one state:

    WATCH                  STATE_FLIP / REVERSAL_STAGE3 / ZONE_APPROACH: the idea exists, nothing to do
    AWAITING_CONFIRMATION  ZONE_ENTRY / RETEST / IFVG_RETEST / IFVG_CONFIRMED / any module signal: price is at the zone, the confirmation is still missing
    CONFIRMED_ENTRY        ONLY when the unified engine issues CONFIRMED BUY / SELL (retest + closed confirmation candle in the direction + invalidation intact + room
                           to the target + the other gates are all checked THERE, this module does not re-decide anything and never promotes on its own)
    INVALIDATED            SETUP INVALIDATED, or the confirmed signal was cancelled by the unified engine
    EXPIRED                nothing new for TTL_WATCH / the confirmation window ended

States only move forward (WATCH < AWAITING < CONFIRMED_ENTRY); INVALIDATED and EXPIRED are final. The rows live in the app snapshot file under "opps" so the
Android app shows them without any extra plumbing. Every function never raises.
"""
from __future__ import annotations

import os
import time

RANK = {"WATCH": 1, "AWAITING_CONFIRMATION": 2, "CONFIRMED_ENTRY": 3}
FINAL = ("INVALIDATED", "EXPIRED", "MARKET_CLOSED", "MARKET_SUSPENDED")   # the last two: the MARKET stopped (calendar / data), the analysis itself was not refuted
STAGE = {"STATE_FLIP": "WATCH", "REVERSAL_STAGE3": "WATCH", "ZONE_APPROACH": "WATCH",
         "ZONE_ENTRY": "AWAITING_CONFIRMATION", "RETEST": "AWAITING_CONFIRMATION", "IFVG_RETEST": "AWAITING_CONFIRMATION",
         "IFVG_CONFIRMED": "AWAITING_CONFIRMATION", "IFVG_HOLD": "WATCH"}
TTL_WATCH = 6 * 3600            # an idea with no new alert for 6 h is EXPIRED
TTL_CONFIRMED = 4 * 3600        # a confirmed entry is shown for the signal's validity window, then it leaves the list
KEEP = 24 * 3600                # final / expired rows stay visible for a day
TOL = 0.004                     # two anchors within 0.4% of the price belong to the same idea
MAX_ROWS = 40
CYCLE = 6 * 3600                # after INVALIDATED the same idea (same pair, side, anchor) cannot be promoted again for this long
LABEL = {"WATCH": "WATCH", "AWAITING_CONFIRMATION": "ARMED", "CONFIRMED_ENTRY": "CONFIRMED", "INVALIDATED": "INVALIDATED", "EXPIRED": "EXPIRED",
         "MARKET_CLOSED": "MARKET CLOSED", "MARKET_SUSPENDED": "MARKET SUSPENDED"}


def ttl_watch(market):
    """Own time-to-live per pair: OPP_TTL_H_<MARKET> (hours) > OPP_TTL_H > 6 h. Pairs never share a clock."""
    try:
        v = os.environ.get("OPP_TTL_H_" + str(market).upper()) or os.environ.get("OPP_TTL_H")
        return float(v) * 3600 if v else TTL_WATCH
    except ValueError:
        return TTL_WATCH


def _canon(market):
    try:
        import markets
        return markets.canonical(str(market))
    except Exception:                                              # noqa: BLE001
        return str(market)


def _side(s):
    return {"long": "buy", "short": "sell"}.get(str(s).lower(), str(s).lower())


def _snap():
    import app_snapshot
    return app_snapshot, app_snapshot._load()


def _items(d):
    return d.setdefault("opps", {})


def _same_idea(it, market, side, anchor, price, tf=None):
    if it["market"] != market or it["side"] != side or it["status"] in FINAL:
        return False
    if tf and it.get("tf") and it["tf"] != tf:                     # alerts of another time frame are another card (confirm() passes no tf)
        return False
    a, b = it.get("anchor"), anchor
    if a is None or b is None:
        return True
    return abs(a - b) <= TOL * max(abs(price or a), 1e-9)


def is_dead(market, side, anchor, now=None):
    """True when the same idea (pair + side + anchor within 0.4%) was closed as INVALIDATED less than CYCLE ago: it can neither be re-armed nor confirmed.
    Another pair, the other side or a clearly different anchor is a new cycle. Never raises (False on any problem)."""
    try:
        now = int(now or time.time())
        market, side = _canon(market), _side(side)
        _, d = _snap()
        for it in _items(d).values():
            if it["market"] != market or it["side"] != side or it["status"] != "INVALIDATED" or now - it.get("ts", 0) > CYCLE:
                continue
            a = it.get("anchor")
            if a is None or anchor is None or abs(a - anchor) <= TOL * max(abs(anchor), 1e-9):
                return True
        return False
    except Exception:                                              # noqa: BLE001
        return False


def _span(price, entry=None, sl=None):
    """How far an alert's anchor (the sweep / zone extreme) may be from the confirmed setup's own levels (stop, early exit) and still be the SAME idea:
    0.4% of the price, or 1.5x the trade's risk when that is wider (a gold stop is wider than 0.4% of the price on a quiet day, a JPY stop much narrower)."""
    base = TOL * max(abs(price or 0), 1e-9)
    try:
        return max(base, 1.5 * abs(float(entry) - float(sl)))
    except (TypeError, ValueError):
        return base


def _near(items, market, side, level, span, statuses=None):
    """Open ideas of this market and side whose anchor lies within `span` of `level`, nearest first (newest first on a tie)."""
    out = []
    for k, it in items.items():
        if it["market"] != market or it["side"] != side or it["status"] in FINAL:
            continue
        if statuses and it["status"] not in statuses:
            continue
        a = it.get("anchor")
        if a is None or level is None:
            out.append((0.0, -it.get("ts", 0), k))
        elif abs(a - level) <= span:
            out.append((abs(a - level), -it.get("ts", 0), k))
    return [k for _, _, k in sorted(out)]


def _find(items, market, side, anchor, tf=None):
    price = anchor
    for k, it in sorted(items.items(), key=lambda kv: -kv[1].get("ts", 0)):
        if _same_idea(it, market, side, anchor, price, tf):
            return k
    return None


def _session(now):
    try:
        import protocol_grading
        name, text = protocol_grading.killzone(now)
        return name or "outside kill zones"
    except Exception:                                              # noqa: BLE001
        return ""


ORDER = {"CONFIRMED_ENTRY": 0, "AWAITING_CONFIRMATION": 1, "WATCH": 2, "INVALIDATED": 3, "EXPIRED": 4, "MARKET_CLOSED": 5, "MARKET_SUSPENDED": 5}


def _store(mod, d):
    """Saves the snapshot with a ready-sorted list for the app (d['opps_rows']: confirmed entries first, newest first inside each state)."""
    for it in _items(d).values():
        it["label"] = LABEL.get(it["status"], it["status"])
    d["opps_rows"] = sorted(_items(d).values(), key=lambda it: (ORDER.get(it["status"], 9), -it.get("ts", 0)))
    try:                                                           # one history line per status change (performance report funnel), stamped with the run context
        import opportunity_history
        opportunity_history.observe(_items(d), time.time())
    except Exception:                                              # noqa: BLE001
        pass
    mod._save(d)


def _prune(items, now):
    for k, it in list(items.items()):
        age = now - it.get("ts", now)
        st = it["status"]
        if st == "CONFIRMED_ENTRY" and now - it.get("confirmed_ts", it["ts"]) > TTL_CONFIRMED:
            it["status"], it["ts"] = "EXPIRED", int(now)
        elif st in ("WATCH", "AWAITING_CONFIRMATION") and age > ttl_watch(it.get("market")):
            it["status"], it["ts"] = "EXPIRED", int(now)
        elif st in FINAL and age > KEEP:
            items.pop(k, None)
    if len(items) > MAX_ROWS:
        for k in sorted(items, key=lambda k: items[k].get("ts", 0))[: len(items) - MAX_ROWS]:
            items.pop(k, None)


def _close_invalidated(items, key, cls, now, why):
    """INVALIDATED is final for the idea. A confirmed entry behind it is cancelled in the unified engine too (one truth for all screens)."""
    it = items[key]
    if it["status"] in FINAL and it["status"] == "INVALIDATED":
        return
    if it["status"] == "CONFIRMED_ENTRY" and it.get("uid"):
        try:
            import unified_engine
            unified_engine.cancel_signal(it["uid"], why, now)
        except Exception:                                          # noqa: BLE001
            pass
    it.update(status="INVALIDATED", ts=now, why=it.get("why") or why)
    it.setdefault("history", []).append([cls, now])


def observe(market, side, cls, anchor=None, zone=None, now=None, h1=None, tf="M15", digits=2):
    """One alert of the idea arrived. Creates or advances the opportunity (never backwards, never to CONFIRMED_ENTRY: only confirm() does that).
    An alert class ending in INVALIDATED ends the idea. Returns the opportunity key or None."""
    try:
        now = int(now or time.time())
        market, side = _canon(market), _side(side)
        mod, d = _snap()
        items = _items(d)
        key = _find(items, market, side, anchor, tf)
        if cls.endswith("INVALIDATED"):
            hit = _near(items, market, side, anchor, _span(anchor))              # every open card of this idea closes (also a confirmed entry)
            if key and key not in hit:
                hit.insert(0, key)
            if not hit:                                            # never seen before: still recorded, so a later promotion of this idea is blocked
                key = f"{market}|{side}|{anchor:.{digits}f}#inv{now}" if anchor is not None else f"{market}|{side}|{now}#inv"
                items[key] = {"key": key, "market": market, "side": side, "status": "WATCH", "anchor": anchor, "zone": zone, "tf": tf,
                              "h1": h1, "session": _session(now), "first": now, "ts": now, "history": [], "digits": digits}
                hit = [key]
            for k2 in hit:
                _close_invalidated(items, k2, cls, now, "setup invalidated")
            _prune(items, now)
            _store(mod, d)
            return hit[0]
        stage = STAGE.get(cls, "AWAITING_CONFIRMATION")             # any other module signal is a candidate: waiting for the unified engine
        if key is None and is_dead(market, side, anchor, now):     # the idea was invalidated in this cycle: it is not re-opened by a late alert
            audit("DUPLICATE_SUPPRESSED", market, side, f"{cls} after INVALIDATED (same cycle)", now)
            return None
        if key is None:
            key = f"{market}|{side}|{anchor:.{digits}f}" if anchor is not None else f"{market}|{side}|{now}"
            if key in items:                                       # a finished idea with the same anchor: the new one gets its own row
                key += f"#{now}"
            items[key] = {"key": key, "market": market, "side": side, "status": stage, "anchor": anchor, "zone": zone, "tf": tf,
                          "h1": h1, "session": _session(now), "first": now, "ts": now, "history": [], "digits": digits}
        it = items[key]
        if RANK.get(stage, 0) > RANK.get(it["status"], 0):
            it["status"] = stage
        it["ts"] = now
        if zone:
            it["zone"] = zone
        if h1:
            it["h1"] = h1
        it["history"].append([cls, now])
        it["history"] = it["history"][-12:]
        _prune(items, now)
        _store(mod, d)
        return key
    except Exception:                                              # noqa: BLE001
        return None


def confirm(market, side, uid, entry=None, sl=None, targets=None, invalidation=None, h1=None, now=None, digits=2, grade=None, score=None,
            counter_trend=False, confirm_tf=None):
    """The unified engine issued CONFIRMED BUY / SELL (uid = its id): the matching open idea becomes CONFIRMED_ENTRY, or a new one is created already
    confirmed. This is the ONLY way to reach CONFIRMED_ENTRY."""
    try:
        now = int(now or time.time())
        market, side = _canon(market), _side(side)
        if isinstance(invalidation, dict):                         # the unified engine stores {'level', 'hard_sl', 'timeframe', ...}
            invalidation = invalidation.get("level") if invalidation.get("level") is not None else invalidation.get("hard_sl")
        mod, d = _snap()
        items = _items(d)
        level = invalidation if invalidation is not None else sl
        span = _span(level, entry, sl)
        near = _near(items, market, side, level, span)             # the idea's anchor (sweep / zone extreme) lies near the setup's stop, not on it
        key = near[0] if near else None
        if key is None:                                            # nothing near: the newest open idea of this market and side
            open_ = sorted((k for k, it in items.items() if it["market"] == market and it["side"] == side and it["status"] not in FINAL),
                           key=lambda k: -items[k].get("ts", 0))
            key = open_[0] if open_ else None
        for k2 in near:                                            # the same idea seen at other anchors: one confirmed card, not a confirmed + stuck ARMED pair
            if k2 != key and items[k2]["status"] in ("WATCH", "AWAITING_CONFIRMATION"):
                items[k2].update(status="EXPIRED", ts=now, why="merged into the confirmed entry")
                audit("DUPLICATE_SUPPRESSED", market, side, f"card {k2} merged into the confirmed entry", now)
        if key is None:
            audit("INVALIDATION_MISMATCH", market, side, f"confirmed {uid} matched no open idea (stop/invalidation {level}); a new card was created", now)
            key = f"{market}|{side}|{uid}"
            items[key] = {"key": key, "market": market, "side": side, "anchor": invalidation, "zone": None, "tf": "M15", "first": now, "history": [],
                          "digits": digits, "session": _session(now)}
        it = items[key]
        it.update(status="CONFIRMED_ENTRY", uid=uid, entry=entry, sl=sl, targets=targets or [], invalidation=invalidation, confirmed_ts=now, ts=now,
                  grade=grade, session=_session(now), digits=digits, score=score, counter_trend=bool(counter_trend),
                  confirm_tf=confirm_tf)
        if h1:
            it["h1"] = h1
        try:
            import strategy_skills
            it["h1_tag"] = strategy_skills.h1_tag(side, it.get("h1"))
        except Exception:                                          # noqa: BLE001
            pass
        it.setdefault("history", []).append(["CONFIRMED", now])
        _prune(items, now)
        _store(mod, d)
        return key
    except Exception:                                              # noqa: BLE001
        return None


LIVE_STATES = ("CONFIRMED", "WARNING", "ACTIVE_BE", "TP1_HIT", "TP2_HIT")      # trade states that are still followed (the Trades > open list)


def sync_unified(market, now=None):
    """One truth for every screen: follows the unified engine's own lifecycle for this market.
    - a confirmed signal that was cancelled / expired / closed (target, stop) leaves the confirmed entries (INVALIDATED / EXPIRED), and a confirmed row carries
      `valid` (entry window still open) and `trade_state`, the same fields the Trades screen shows;
    - a PENDING main setup the engine invalidated (a full M15 candle closed beyond its invalidation level before the confirmation, SETUP INVALIDATED) closes the
      matching WATCH / ARMED cards, which used to stay ARMED until their TTL. Reads the unified state file; changes only this module's rows."""
    try:
        import unified_engine
        now = int(now or time.time())
        market = _canon(market)
        st = unified_engine._load()
        act, life = st.get("active", {}), st.get("life", {})
        mod, d = _snap()
        items, changed = _items(d), False
        for it in items.values():
            if it["market"] != market or it["status"] != "CONFIRMED_ENTRY" or not it.get("uid"):
                continue
            a = act.get(it["uid"])
            if not a:
                continue
            state = (life.get(it["uid"]) or {}).get("state") or a.get("status")
            valid = bool(a.get("expires") and now < a["expires"] and state in LIVE_STATES)
            if it.get("trade_state") != state or it.get("valid") != valid:
                it.update(trade_state=state, valid=valid)
                changed = True
            if a.get("status") in ("CANCELLED", "INVALIDATED") or state == "INVALIDATED":
                it.update(status="INVALIDATED", ts=now, why="the confirmed signal was cancelled (invalidation closed against it or a module turned)")
                changed = True
            elif a.get("status") == "EXPIRED" or state == "EXPIRED":
                it.update(status="EXPIRED", ts=now, why="the signal's validity ended")
                changed = True
            elif state and state not in LIVE_STATES:                # target / stop reached: the trade is closed, not a confirmed entry any more
                it.update(status="EXPIRED", ts=now, why=f"trade closed: {state}")
                changed = True
        main = (st.get("main") or {}).get(market)
        seen = d.setdefault("opps_invalid_seen", [])
        if main and main.get("id") in (st.get("invalid") or {}) and main["id"] not in seen:
            level = main.get("early_exit") if main.get("early_exit") is not None else main.get("sl")
            span = _span(level, main.get("entry"), main.get("sl"))
            for k in _near(items, market, _side(main["side"]), level, span, ("WATCH", "AWAITING_CONFIRMATION")):
                _close_invalidated(items, k, "SETUP_INVALIDATED", now, str(st["invalid"][main["id"]]))
                changed = True
            seen.append(main["id"])
            del seen[:-50]
            changed = True
        if changed:
            _prune(items, now)
            _store(mod, d)
        return changed
    except Exception:                                              # noqa: BLE001
        return False


KINDS = (("market closed", "MARKET_CLOSED"), ("independent evidence", "LOW_CONFLUENCE"), ("level 1", "MODULES"), ("level 2", "MODULES"), ("conflict:", "MODULES"), ("spread is", "SPREAD_TOO_WIDE"), ("too old", "WAITING_CONFIRMATION_CANDLE"), ("news", "NEWS_BLOCK"), ("invalidation", "INVALIDATION_MISMATCH"), ("invalidated", "INVALIDATED"),
         ("expired", "TTL_EXPIRED"), ("feed", "FEED_LATE"),
         ("counter-h1", "COUNTER_H1_GATED"), ("countertrend", "COUNTER_H1_GATED"), ("h1", "COUNTER_H1_GATED"), ("h4", "COUNTER_H1_GATED"),
         ("r:r", "LOW_RR"), ("reward", "LOW_RR"), ("net rr", "LOW_RR"), ("score", "LOW_SCORE"), ("points", "LOW_SCORE"),
         ("confirmation candle", "NO_CONFIRM_CANDLE"), ("doji", "NO_CONFIRM_CANDLE"), ("extreme tail", "NO_CONFIRM_CANDLE"), ("not bullish", "NO_CONFIRM_CANDLE"), ("not bearish", "NO_CONFIRM_CANDLE"),
         ("correlat", "CORRELATION"), ("mandatory", "MANDATORY_MISSING"), ("no live signal", "NO_MAIN_SIGNAL"),
         ("module", "MODULES"), ("pulse", "MODULES"))
CODES = ("TTL_EXPIRED", "NO_CONFIRM_CANDLE", "LOW_SCORE", "COUNTER_H1_GATED", "INVALIDATION_MISMATCH", "MARKET_CLOSED", "DUPLICATE_SUPPRESSED")   # the audit codes asked for


def reason_kind(text):
    """The audit code of a refusal reason: TTL_EXPIRED, NO_CONFIRM_CANDLE, LOW_SCORE, COUNTER_H1_GATED, INVALIDATION_MISMATCH, MARKET_CLOSED, DUPLICATE_SUPPRESSED
    (plus LOW_RR, NEWS_BLOCK, MANDATORY_MISSING, NO_MAIN_SIGNAL, CORRELATION, FEED_LATE, MODULES, INVALIDATED, OTHER)."""
    t = str(text).lower()
    for needle, kind in KINDS:
        if needle in t:
            return kind
    return "OTHER"


TIME_MARKET = {"MARKET_CLOSED", "MARKET_SUSPENDED", "MARKET_UNKNOWN", "WAITING_CONFIRMATION_CANDLE", "TTL_EXPIRED", "FEED_LATE", "NEWS_BLOCK"}       # about WHEN: the clock, the market, the data, the news
HOUSEKEEPING = {"DUPLICATE_SUPPRESSED"}                                                                      # an alert merged or dropped as a repeat
# everything else is TECHNICAL: the setup itself failed a rule (LOW_RR, LOW_SCORE, COUNTER_H1_GATED, INVALIDATION_MISMATCH, NO_CONFIRM_CANDLE, SPREAD_TOO_WIDE, MODULES ...)


def category(code):
    if str(code).startswith("SCALPER_"):
        return "CONTEXT"                                           # ICT Session Scalper state notes: information, never a refusal
    return "TIME_MARKET" if code in TIME_MARKET else "HOUSEKEEPING" if code in HOUSEKEEPING else "TECHNICAL"


def audit(code, market, side=None, detail="", now=None):
    """One line in the audit log (OPP_AUDIT_FILE, default opportunity_audit.jsonl): why an idea was held back, merged or closed. Never raises."""
    try:
        import json
        path = os.environ.get("OPP_AUDIT_FILE") or "opportunity_audit.jsonl"
        row = {"ts": int(now or time.time()), "market": _canon(market), "side": side, "code": code, "category": category(code), "detail": str(detail)[:420]}
        try:
            import run_context
            row["ctx"] = run_context.stamp()
        except Exception:                                          # noqa: BLE001
            pass
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:                                              # noqa: BLE001
        pass


def _votes_text(v):
    if not v:
        return ""
    sc = v.get("scalper")
    sct = (f"; Scalper {sc['state']} {sc['points']:+.1f}" if sc else "") + (f"; tally {v['tally']}" if v.get("tally") else "")
    return (f" | votes for: {', '.join(v.get('for') or []) or '-'}; against: {', '.join(v.get('against') or []) or '-'}; "
            f"conflicts: {'; '.join(v.get('conflicts') or []) or '-'}; independent families {v.get('families')}/{v.get('needed')}{sct}")[:300]


_SCALPER_SEEN = {}                                                 # market -> (scalper state, side) last written to the audit


def note_decision(market, now=None, logger=None):
    """Copies the unified engine's latest refusal into the WATCH / ARMED cards of this market so a stuck idea says WHY (and the log prints it once per change):
    blocked_by = the first reason, blocked_kind = its family. A confirmed decision clears it. Never raises; returns the kind or None."""
    try:
        import unified_engine
        now = int(now or time.time())
        market = _canon(market)
        dec = (unified_engine._load().get("decision") or {}).get(market)
        if not dec:
            return None
        mod, d = _snap()
        items, changed, kind = _items(d), False, None
        sc = (dec.get("votes") or {}).get("scalper")
        if sc and sc.get("state") in ("ABSENT", "CONTRARY", "IGNORED") and _SCALPER_SEEN.get(market) != (sc["state"], dec.get("side")):
            audit("SCALPER_" + sc["state"], market, dec.get("side"), f"ICT Session Scalper {sc['state']} ({sc['points']:+.1f} points, session factor {sc['factor']}): context weight, no veto", now)
        if sc:
            _SCALPER_SEEN[market] = (sc["state"], dec.get("side"))
        try:                                                       # per-condition PASS / FAIL / PENDING / DATA UNAVAILABLE (read-only; never decides anything)
            import confirmation_diagnostics as cdx
            diag = cdx.compact(cdx.build(market, now))
        except Exception:                                          # noqa: BLE001
            diag = []
        reasons = dec.get("reasons") or []
        text = str(reasons[0]) if reasons else ""
        if str(dec.get("decision", "")).startswith("CONFIRMED"):
            text = ""
        kind = reason_kind(text) if text else None
        for it in items.values():
            if it["market"] != market or it["status"] not in ("WATCH", "AWAITING_CONFIRMATION"):
                continue
            if diag and it.get("diag") != diag:
                it["diag"] = diag
                changed = True
            if it.get("blocked_kind") != kind or it.get("blocked_by") != (text[:200] or None):
                if text:
                    audit(kind, market, it["side"], f"{LABEL[it['status']]}: {text}" + _votes_text(dec.get("votes")), now)
                if logger and text:
                    logger.info("opportunity %s %s %s stays %s: %s -> %s", market, it["side"], it.get("anchor"), LABEL[it["status"]], kind, text[:160])
                it.update(blocked_by=text[:200] or None, blocked_kind=kind, blocked_ts=now, score=(dec.get("score") if text else it.get("score")), votes=dec.get("votes"))
                changed = True
        if changed:
            _store(mod, d)
        return kind
    except Exception:                                              # noqa: BLE001
        return None


def tick(now=None):
    """Housekeeping once per scan: expired cards leave WATCH / ARMED even when no new alert arrives (the app reads the file, so it must not show a dead idea)."""
    try:
        now = int(now or time.time())
        mod, d = _snap()
        before = {k: it["status"] for k, it in _items(d).items()}
        _prune(_items(d), now)
        if before != {k: it["status"] for k, it in _items(d).items()} or len(before) != len(_items(d)):
            _store(mod, d)
    except Exception:                                              # noqa: BLE001
        pass


def rows(now=None):
    """Rows for the app / reports: confirmed entries first, then awaiting, watch, then the finished ones (newest first inside each state)."""
    try:
        now = int(now or time.time())
        mod, d = _snap()
        items = _items(d)
        _prune(items, now)
        out = sorted(items.values(), key=lambda it: (ORDER.get(it["status"], 9), -it.get("ts", 0)))
        return out
    except Exception:                                              # noqa: BLE001
        return []


# ===================================================================================================================== adaptive scan cadence
IDLE_S, FAST_S = 300, 60


def _fast_cfg():
    def num(name, default):
        try:
            return float(os.environ.get(name) or default)
        except ValueError:
            return float(default)
    return int(num("FAST_MAX", 4)), num("FAST_HOLD_S", 1800), num("FAST_NEAR_SCORE", 60)


def market_hold(market, state, reason, now=None):
    """The MARKET stopped (not the idea): calendar CLOSED / HOLIDAY / PRE / POST -> MARKET_CLOSED for every open idea of that market (a confirmed entry loses its
    entry validity too); STALE_DATA / DATA_UNAVAILABLE -> MARKET_SUSPENDED for CONFIRMED entries only (a watch idea is not thrown away for a data hiccup).
    Both are separate from INVALIDATED (the setup was not refuted) and are written to the audit log. Returns the number of rows changed. Never raises."""
    try:
        now = int(now or time.time())
        market = _canon(market)
        new = "MARKET_SUSPENDED" if state in ("STALE_DATA", "DATA_UNAVAILABLE") else "MARKET_CLOSED"
        mod, d = _snap()
        n = 0
        for it in _items(d).values():
            if it["market"] != market or it["status"] in FINAL:
                continue
            if new == "MARKET_SUSPENDED" and it["status"] != "CONFIRMED_ENTRY":
                continue
            if it["status"] == "CONFIRMED_ENTRY":
                try:
                    import unified_engine
                    unified_engine.suspend_entry(market, new, f"{state}: {reason}", now)
                except Exception:                                  # noqa: BLE001
                    pass
            it.update(status=new, ts=now, why=f"{state}: {reason}"[:160])
            it.setdefault("history", []).append([new, now])
            n += 1
        if n:
            _store(mod, d)
            audit(new, market, None, f"{n} idea(s) stopped: {state}: {reason}", now)
        return n
    except Exception:                                              # noqa: BLE001
        return 0


def fast_markets(markets, now=None):
    """The markets to scan every 60 s: an open WATCH / ARMED idea, or a unified score close to the trigger. IDLE markets stay on 300 s.
    At most FAST_MAX (default 4) markets are fast at a time (ARMED first, then WATCH, then the highest score); a market stays fast for FAST_HOLD_S (30 min)
    after its last trigger and then returns to 5 min by itself. A closed market is never fast. Never raises (on error: nobody is fast)."""
    try:
        import markets as mk
        now = int(now or time.time())
        cap, hold, near = _fast_cfg()
        mod, d = _snap()
        until = d.setdefault("fast_until", {})
        prio = {}
        for it in _items(d).values():
            if it["status"] in ("WATCH", "AWAITING_CONFIRMATION"):
                m = _canon(it["market"])
                p = 2 if it["status"] == "AWAITING_CONFIRMATION" else 1
                prio[m] = max(prio.get(m, 0), p)
        for m, dec in (d.get("decision") or {}).items():
            sc = dec.get("score") if isinstance(dec, dict) else None
            if sc is not None and sc >= near and now - dec.get("ts", 0) < 900:
                prio[_canon(m)] = max(prio.get(_canon(m), 0), 0.5 + min(sc, 100) / 1000)
        for m in prio:
            until[m] = now + hold                                  # (re)start the return-to-5m timer
        live = [m for m in {_canon(x) for x in markets} if until.get(m, 0) > now and mk.market_open(m, now)]
        live.sort(key=lambda m: -prio.get(m, 0))
        chosen = set(live[:cap])
        for m in list(until):
            if until[m] <= now:
                del until[m]
        _store(mod, d)
        return chosen
    except Exception:                                              # noqa: BLE001
        return set()


def scan_due(market, now, fast):
    """(due, bucket): a fast market is due once per minute, an idle one once per M5 candle (inside its first 3 minutes, as before)."""
    now = int(now)
    if fast:
        return True, ("f", now // FAST_S)
    return now % IDLE_S < 180, ("s", now // IDLE_S)
