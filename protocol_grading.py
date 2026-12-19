"""Institutional-protocol layer (Amman time), SIGNALS ONLY and OBSERVE-FIRST. It reuses the existing detection (ict_engine sweeps / reversal_sequence,
selective checks, extras.lot_size, daily_guard style journal) and adds what was missing: the Asian range as a sweep level, Amman-time kill zones, the 45-55%
equilibrium block, Grade A+ / B, risk by grade (halved after a losing trade), the 2-losses-a-day breaker and the 1:2 / 1:4 / runner ladder.
Default = it only REPORTS what it would decide (PROTOCOL_ENFORCE=0). PROTOCOL_ENFORCE=1 makes a REJECT hold the signal back as WAIT.
No entry is a pending order: the plan is a market order placed by hand. Nothing here promises a win rate."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except ImportError:                                               # pragma: no cover
    ZoneInfo = None

ASIAN = (3.0, 8.0)                                                # Amman hours, accumulation
KILLZONES = (("London", 10.0, 12.0), ("New York", 15.5, 18.5))    # Amman hours, manipulation / distribution
DEAD_LOW, DEAD_HIGH = 0.45, 0.55                                  # equilibrium band: no trades
LADDER = ((2.0, 0.50), (3.5, 0.30), (5.0, 0.20))                 # (R multiple, share of the position): TP1 1:2, TP2 1:3.5, TP3 1:5


CONFIRM_MIN = 75                                                    # CONFIRMED grade of the matrices (same threshold as unified_engine.MIN_SCORE)

def enforce():
    return os.environ.get("PROTOCOL_ENFORCE", "0") == "1"


def amman(ts):
    tz = ZoneInfo("Asia/Amman") if ZoneInfo else timezone(timedelta(hours=3))
    return datetime.fromtimestamp(ts, tz)


def _hour(ts):
    t = amman(ts)
    return t.hour + t.minute / 60


def killzone(ts):
    """(name or None, text) for the Amman clock time of ts."""
    t = amman(ts)
    h = _hour(ts)
    for name, a, b in KILLZONES:
        if a <= h < b:
            return name, f"{name} kill zone ({t:%H:%M} Amman)"
    return None, f"outside the kill zones ({t:%H:%M} Amman; London 10:00-12:00, New York 15:30-18:30)"


# ----------------------------------------------------------------------------------------------------------------------------- Asian range / sweeps
def _ts(bar):
    return bar["time"].timestamp()


def asian_range(m15, now_ts):
    """High / low of the Asian window (03:00-08:00 Amman) of the current Amman day (or of the previous one before 03:00). complete = the window has closed."""
    t = amman(now_ts)
    day = t.date() if _hour(now_ts) >= ASIAN[0] else (t - timedelta(days=1)).date()
    sel = [b for b in m15 if amman(_ts(b)).date() == day and ASIAN[0] <= _hour(_ts(b)) < ASIAN[1]]
    if not sel:
        return None
    end = datetime(day.year, day.month, day.day, int(ASIAN[1]), tzinfo=t.tzinfo).timestamp()
    return {"high": max(b["high"] for b in sel), "low": min(b["low"] for b in sel), "complete": now_ts >= end, "day": str(day), "end_ts": end}


def previous_day_levels(m15, now_ts):
    """(PDH, PDL) of the previous Amman calendar day from the M15 bars, or None when the bars do not cover that day."""
    prev = (amman(now_ts) - timedelta(days=1)).date()
    sel = [b for b in m15 if amman(_ts(b)).date() == prev]
    if len(sel) < 40:                                              # a day of M15 bars is 96; with under ~10 h we do not call it a day
        return None
    return max(b["high"] for b in sel), min(b["low"] for b in sel)


def _sweeps_of(level, name, kind, bars, after_ts, lookback):
    out = []
    for b in bars[-lookback:]:
        if _ts(b) < after_ts:
            continue
        if b["high"] > level and b["close"] < level and kind != "low":
            out.append({"side": "sell", "level": name, "kind": kind, "price": level, "time": b["time"].isoformat(), "extreme": b["high"]})
        if b["low"] < level and b["close"] > level and kind != "high":
            out.append({"side": "buy", "level": name, "kind": kind, "price": level, "time": b["time"].isoformat(), "extreme": b["low"]})
    return out


def detect_liquidity_sweep(m15, now_ts, lookback=8):
    """Sweeps on the last `lookback` closed M15 bars: price wicked beyond the Asian high/low, PDH/PDL or a structural swing and CLOSED back inside.
    side 'sell' = highs were swept (bearish idea), 'buy' = lows were swept. Structural swings come from the existing ict_engine detector."""
    out = []
    ar = asian_range(m15, now_ts)
    if ar and ar["complete"]:
        out += [s for s in _sweeps_of(ar["high"], "Asian high", "asian", m15, ar["end_ts"], lookback) if s["side"] == "sell"]
        out += [s for s in _sweeps_of(ar["low"], "Asian low", "asian", m15, ar["end_ts"], lookback) if s["side"] == "buy"]
    pd = previous_day_levels(m15, now_ts)
    if pd:
        start = amman(now_ts).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        out += [s for s in _sweeps_of(pd[0], "PDH", "pdh_pdl", m15, start, lookback) if s["side"] == "sell"]
        out += [s for s in _sweeps_of(pd[1], "PDL", "pdh_pdl", m15, start, lookback) if s["side"] == "buy"]
    try:
        import ict_engine
        for s in ict_engine.find_liquidity_sweeps(m15, lookback):
            out.append({"side": s["side"], "level": s["level"], "kind": "structural", "price": s["price"], "time": s["time"].isoformat(), "extreme": s["extreme"]})
    except Exception:                                              # noqa: BLE001
        pass
    return out


def market_context(m15, now_ts):
    """What the engine needs later, computed once per scan from the closed M15 bars."""
    ar = asian_range(m15, now_ts)
    return {"ts": int(now_ts), "asian": ({k: ar[k] for k in ("high", "low", "complete", "day")} if ar else None), "sweeps": detect_liquidity_sweep(m15, now_ts)}


# ----------------------------------------------------------------------------------------------------------------------------- structure helpers
def detect_mss_and_fvg(m15, side, fvg_list, ob_list, calendar="utc"):
    """The existing reversal sequence (sweep -> displacement -> MSS/CHoCH -> FVG/OB) summarised: mss, zones, the leg, and the entry reference levels of the best zone
    (proximal edge and the 50% consequent encroachment). Reference levels for a market order by hand; no pending order is implied."""
    import ict_engine
    rev = ict_engine.reversal_sequence(m15, side, fvg_list, ob_list, calendar)
    zones = rev.get("zones") or []
    best = zones[0] if zones else None
    out = {"mss": bool(rev.get("complete")), "zones": zones, "leg": rev.get("leg"), "proximal": None, "ce": None}
    if best:
        out["proximal"] = best["high"] if side == "buy" else best["low"]
        out["ce"] = (best["high"] + best["low"]) / 2
    return out


def check_premium_discount(price, leg_low, leg_high, side):
    """Dealing range check: BUY only in discount (< 45% of the range), SELL only in premium (> 55%); 45-55% is the equilibrium dead zone."""
    if leg_low is None or leg_high is None or leg_high <= leg_low:
        return {"zone": "unknown", "pos": None, "ok": None, "reason": "dealing range unknown"}
    pos = (price - leg_low) / (leg_high - leg_low)
    if DEAD_LOW <= pos <= DEAD_HIGH:
        return {"zone": "equilibrium", "pos": pos, "ok": False, "reason": f"price at {pos * 100:.0f}% of the range: equilibrium 45-55% is blocked"}
    zone = "premium" if pos > DEAD_HIGH else "discount"
    ok = (side == "buy" and zone == "discount") or (side == "sell" and zone == "premium")
    return {"zone": zone, "pos": pos, "ok": ok, "reason": "" if ok else f"a {side.upper()} in {zone} ({pos * 100:.0f}% of the range)"}


# ----------------------------------------------------------------------------------------------------------------------------- grading / risk / breaker
def grade_setup(primary, secondary):
    """primary: every one must be True or the setup is REJECTed. secondary: all True = A+, exactly one missing = B, two or more missing = REJECT."""
    bad = [k for k, v in primary.items() if v is not True]
    missing = [k for k, v in secondary.items() if v is not True]
    if bad:
        return {"grade": "REJECT", "missing": missing, "failed": bad}
    if not missing:
        return {"grade": "A+", "missing": [], "failed": []}
    if len(missing) == 1:
        return {"grade": "B", "missing": missing, "failed": []}
    return {"grade": "REJECT", "missing": missing, "failed": ["two or more secondary confluences missing"]}


def _pct(name, default, cap):
    try:
        return max(0.0, min(cap, float(os.environ.get(name) or default)))
    except ValueError:
        return default


def calculate_risk_and_lots(balance, grade, entry, sl, contract=None, last_lost=False, spec=None):
    """Risk % by grade (A+ 1.0, B 0.5, both configurable and capped at 2.0), halved after a losing trade; lot rounded DOWN to 0.01.
    The lot uses the verified broker spec (markets.lot_for_risk) or a contract size (units per 1.00 lot). Without either nothing is assumed."""
    pct = _pct("PROTOCOL_RISK_APLUS", 1.0, 2.0) if grade == "A+" else _pct("PROTOCOL_RISK_B", 0.5, 2.0)
    if last_lost:
        pct /= 2
    out = {"risk_pct": pct, "money": None, "lot": None, "note": ""}
    if not balance:
        out["note"] = "set BALANCE to see the lot"
        return out
    out["money"] = balance * pct / 100.0
    if spec is not None:
        import markets
        lot, money, why = markets.lot_for_risk(spec, balance, pct, entry, sl)
        out["lot"], out["money"] = (lot if lot > 0 else None), (money or out["money"])
        out["note"] = "" if lot > 0 else f"not sized ({why})"
        return out
    if not contract:
        out["note"] = "no verified broker spec for this symbol (markets.json): lot not calculated"
        return out
    import extras
    out["lot"], _ = extras.lot_size(balance, pct, abs(entry - sl), contract)
    if out["lot"] < 0.01:
        out["lot"], out["note"] = None, "below 0.01 lot at this risk: the stop is too wide for the balance"
    return out


def breaker(rows, now_ts, max_losses=2):
    """Halt after `max_losses` CONSECUTIVE losses in the same Amman day (journal rows, time_utc = UTC). Break-even resets the streak."""
    today = amman(now_ts).date()
    day_rows = []
    for r in rows or []:
        try:
            t = datetime.strptime(str(r.get("time_utc", ""))[:16], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            rr = float(r.get("R"))
        except (ValueError, TypeError):
            continue
        if amman(t.timestamp()).date() == today:
            day_rows.append((t, rr))
    day_rows.sort()
    streak = 0
    for _, rr in reversed(day_rows):
        if rr < 0:
            streak += 1
        else:
            break
    last_lost = bool(day_rows and day_rows[-1][1] < 0)
    return {"halt": streak >= max_losses, "streak": streak, "last_lost": last_lost, "trades_today": len(day_rows)}


def ladder(side, entry, sl, runner=None):
    """TP1 at 1:2 (close 50%, stop to break-even by hand), TP2 at 1:3.5 (close 30%), TP3 at 1:5 (the last 20%). Pure R multiples of the stop distance;
    `runner` is accepted for old callers and ignored."""
    r = abs(entry - sl)
    sgn = 1 if side == "buy" else -1
    return [{"r": k, "share": sh, "price": entry + sgn * k * r} for k, sh in LADDER]


# ----------------------------------------------------------------------------------------------------------------------------- the whole check on a unified signal
def evaluate(res, now_ts, ctx=None, balance=0.0, rows=None, contract=None, spec=None):
    """Protocol verdict for a unified CONFIRMED signal. Uses the main-chain checks, the leg, the Asian / PDH / PDL sweep context and the journal. Never raises."""
    m0 = res.get("main") or {}
    s0 = m0.get("setup") or {}
    m = dict(s0, **m0)                                              # the stored main signal keeps the full setup under "setup": read both layouts
    m["leg"] = m0.get("leg") or s0.get("leg")
    m["score_parts"] = m0.get("score_parts") or m0.get("parts") or s0.get("score_parts") or {}
    side = res.get("side") or m.get("side")
    entry, sl, tp2 = m.get("entry"), m.get("sl"), m.get("tp2")
    c = m.get("checks") or {}
    zone_name, zone_text = killzone(now_ts)
    leg = m.get("leg") or {}
    pdz = check_premium_discount(entry, leg.get("low"), leg.get("high"), side) if entry is not None else {"zone": "unknown", "ok": None, "reason": "no entry"}
    br = breaker(rows, now_ts)
    sweeps = [s for s in (ctx or {}).get("sweeps", []) if s["side"] == side]
    tr = m.get("trends") or {}
    want = "up" if side == "buy" else "down"
    primary = {"liquidity_sweep": bool(c.get("liquidity")), "mss_and_fvg_ob": bool(c.get("bos_mss") and c.get("fvg_ob")),
               "htf_alignment": bool(c.get("htf") or (tr.get("h4") == want and tr.get("h1") == want)),
               "m15_m5_confirmation": bool(c.get("confirm_m15") is True and c.get("confirm_m5") is True),
               "not_equilibrium_or_wrong_half": pdz["ok"] is not False, "daily_breaker_clear": not br["halt"]}
    risk = abs(entry - sl) if entry is not None and sl is not None else 0
    secondary = {"in_kill_zone": zone_name is not None, "asian_or_pdh_sweep": any(s["kind"] in ("asian", "pdh_pdl") for s in sweeps) if ctx else None,
                 "premium_discount_confirmed": pdz["ok"] is True,
                 "displacement_strong": (m.get("score_parts") or {}).get("displacement", 0) >= 10}
    g = grade_setup(primary, secondary)
    risk_info = calculate_risk_and_lots(balance, g["grade"] if g["grade"] != "REJECT" else "B", entry, sl, contract, br["last_lost"], spec) if entry is not None else {}
    steps = ladder(side, entry, sl, tp2) if entry is not None and sl is not None and risk else []
    return {"grade": g["grade"], "verdict": "REJECT" if g["grade"] == "REJECT" else "ACCEPT", "failed": g["failed"], "missing": g["missing"], "primary": primary,
            "secondary": secondary, "kill_zone": zone_text, "pd": pdz, "breaker": br, "risk": risk_info, "ladder": steps, "side": side,
            "sweeps": [s["level"] for s in sweeps], "skill": skill_confluence(primary, zone_name is not None),
            "score": (matrix_score if os.environ.get("SCORE_MODEL", "quant").lower() in ("matrix", "legacy") else matrix_quant)(dict(m0, side=side), now_ts)}


CHECK_TEXT = {"in_kill_zone": "Inside a kill zone (outside it the best grade is B)", "liquidity_sweep": "Liquidity sweep", "mss_and_fvg_ob": "MSS / CHoCH + FVG or OB", "htf_alignment": "H4 / H1 alignment", "m15_m5_confirmation": "Closed M15 and M5 candles both confirm",
              "not_equilibrium_or_wrong_half": "Right half of the range (not 45-55%)", "daily_breaker_clear": "Daily breaker clear (under 2 losses in a row)",
              "asian_or_pdh_sweep": "Asian / PDH / PDL swept", "premium_discount_confirmed": "Premium / discount confirmed", "displacement_strong": "Strong displacement",
              }


def matrix_score(m, now_ts):
    """The decision matrix, 0-100 (15 Dec): HTF H4/H1 direction 25, kill zone (Amman) 15, liquidity sweep 20, structural confirmation MSS + FVG/OB 20,
    momentum / volume 10 (VWAP side 5 + RVOL >= 1.5 for 5, or ADX trend strength for the 5 when the feed has no volume), clear path 10.
    `m` is the main-chain signal (stored layout). Missing data earns nothing, except the path (the chain already vetoes structural conflicts before scoring).
    >= 75 CONFIRMED, 65-74 SETUP (watch only), below 65 ignored."""
    s = m.get("setup") or {}
    c = m.get("checks") or s.get("checks") or {}
    tr = m.get("trends") or s.get("trends") or {}
    want = "up" if m.get("side") in ("buy", "long") else "down"
    n = (tr.get("h4") == want) + (tr.get("h1") == want)
    htf = 25 if n == 2 or (c.get("htf") and not tr) else 12 if n == 1 else 0
    zone = killzone(now_ts)[0] is not None
    structure = 20 if (c.get("bos_mss") and c.get("fvg_ob")) else 10 if (c.get("bos_mss") or c.get("fvg_ob")) else 0
    vw = (m.get("vwap") or s.get("vwap") or {}).get("agree")
    q = m.get("quant") or s.get("quant") or {}
    ax = (m.get("adx") or s.get("adx") or {}).get("agree")
    rv = q.get("rvol")
    vol5 = (5 if rv >= 1.5 else 0) if rv is not None else (5 if ax else 0)
    parts = {"htf": htf, "kill_zone": 15 if zone else 0, "sweep": 20 if c.get("liquidity") else 0, "structure": structure,
             "momentum": (5 if vw else 0) + vol5, "clear_path": 10 if c.get("sr") is not False else 0}
    total = sum(parts.values())
    return {"total": total, "parts": parts, "grade": "CONFIRMED" if total >= CONFIRM_MIN else "SETUP" if total >= 65 else "IGNORE"}


def matrix_quant(m, now_ts):
    """The quantitative decision matrix, 0-100 (15 Dec, second directive; default score model 'quant'):
      HTF H4/H1 direction (15) + session-VWAP position (10)                     = 25
      liquidity sweep (15) + RVOL >= 1.5 (10; n/a without volume: those 10 points leave the scale, total x 100/90, never guessed) = 25
      MSS / FVG-OB structure (15) + displacement body > 1.2 ATR (10)            = 25
      extra: ADX > 25 or RSI divergence or TTM squeeze fired or Kalman supports  = 15
      clear H1 path (room to the next H1 swing >= 1.5 x SL)                     = 10
    Vetoes (total capped at 64 = IGNORE): BUY above +2 sigma / SELL below -2 sigma of the session VWAP; ADX < 20 (range) for anything but a reversal after a sweep.
    < 65 ignored, 65-74 SETUP (watch only), >= 75 CONFIRMED. Missing data earns nothing."""
    s = m.get("setup") or {}
    c = m.get("checks") or s.get("checks") or {}
    tr = m.get("trends") or s.get("trends") or {}
    q = m.get("qx") or s.get("qx") or {}
    side = m.get("side") or s.get("side")
    want = "up" if side in ("buy", "long") else "down"
    n = (tr.get("h4") == want) + (tr.get("h1") == want)
    htf = 15 if n == 2 or (c.get("htf") and not tr) else 7 if n == 1 else 0
    z = q.get("vwap_z")
    right = z is not None and ((side in ("buy", "long") and z < 0) or (side in ("sell", "short") and z > 0))
    vwap = 10 if (q.get("vwap_ok") is not False and right) else 4 if (q.get("vwap_ok") is not False and z is not None) else 0
    rv = q.get("rvol")
    sweep = 15 if c.get("liquidity") else 0
    structure = 15 if (c.get("bos_mss") and c.get("fvg_ob")) else 8 if (c.get("bos_mss") or c.get("fvg_ob")) else 0
    extra = 15 if ((q.get("adx") or 0) > 25 or q.get("divergence") or q.get("squeeze") == "fired" or q.get("kalman") == "supports") else 0
    room = q.get("room")
    path = 10 if (room is not None and room >= 1.5) else 5 if (room is None and c.get("sr") is not False) else 0
    parts = {"htf_vwap": htf + vwap, "sweep_rvol": sweep + (10 if rv is not None and rv >= 1.5 else 0),
             "structure_disp": structure + (10 if q.get("displacement") else 0), "extra": extra, "clear_path": path}
    total = sum(parts.values())
    if rv is None:                                                 # no volume in the feed: the 10 RVOL points cannot be earned, so they are left out of the scale (90 -> 100)
        total = round(100.0 * total / 90)
    notes = []
    if q.get("vwap_ok") is False:
        notes.append(q.get("vwap_reason") or "VWAP sigma block")
    if q.get("regime") == "range" and not (s.get("mode") == "reversal" and c.get("liquidity")):
        notes.append("ADX < 20 (range): breakout setups are off, only a reversal after a liquidity sweep is allowed")
    if notes:
        total = min(total, 64)
    return {"total": total, "parts": parts, "notes": notes, "grade": "CONFIRMED" if total >= CONFIRM_MIN else "SETUP" if total >= 65 else "IGNORE"}


def skill_confluence(primary, in_zone):
    """The analyst-skill 4/4 view of the same facts: HTF bias, liquidity sweep, true body break + FVG/OB, session + closed M15/M5 confirmation.
    4/4 = ENTER, 3/4 = WAIT (names the missing one), fewer = IGNORE. Information, it decides nothing by itself."""
    items = [("HTF bias", primary["htf_alignment"]), ("Liquidity sweep", primary["liquidity_sweep"]), ("Body break (MSS) + FVG/OB", primary["mss_and_fvg_ob"]),
             ("Session + closed M15/M5 confirmation", in_zone and primary["m15_m5_confirmation"])]
    n = sum(1 for _, v in items if v)
    missing = [k for k, v in items if not v]
    return {"count": n, "items": items, "decision": "ENTER" if n == 4 else "WAIT" if n == 3 else "IGNORE", "missing": missing}


def format_block(rep, symbol, digits=2, enforce_on=None):
    enforce_on = enforce() if enforce_on is None else enforce_on
    f = lambda v: "-" if v is None else f"{v:.{digits}f}"           # noqa: E731
    box = lambda v: "[x]" if v is True else "[ ]" if v is False else "[?]"   # noqa: E731
    out = [f"PROTOCOL GRADE ({'ENFORCED' if enforce_on else 'observing only, nothing is blocked'}): {rep['grade']} -> {rep['verdict']}",
           f"Symbol: {symbol} | Direction: {str(rep['side']).upper()} | {rep['kill_zone']}"]
    for k, v in {**rep["primary"], **rep["secondary"]}.items():
        out.append(f"{box(v)} {CHECK_TEXT[k]}")
    sc = rep.get("score")
    if sc:
        out.append(f"Decision matrix: {sc['total']}/100 -> {sc['grade']} (" + ", ".join(f"{k} {v}" for k, v in sc["parts"].items()) + ")")
    sk = rep.get("skill")
    if sk:
        out.append(f"Analyst 4/4 view: {sk['count']}/4 -> {sk['decision']}" + (f" (missing: {', '.join(sk['missing'])})" if sk["missing"] else ""))
    if rep["pd"].get("reason"):
        out.append(f"Range: {rep['pd']['reason']}")
    if rep["failed"]:
        out.append("Would be rejected because: " + "; ".join(CHECK_TEXT.get(k, k) for k in rep["failed"]))
    L = rep["ladder"]
    if L:
        tags = ["Ladder TP1 (1:2): close 50%, move the stop to break-even by hand", "Ladder TP2 (1:3.5): close 30%", "Ladder TP3 (1:5): close the last 20%"]
        for st, tag in zip(L, tags):
            out.append(f"{tag}: {f(st['price'])}")
    r = rep.get("risk") or {}
    if r:
        lot = f"{r['lot']:.2f}" if r.get("lot") is not None else "not calculated"
        halved = " (halved after today's losing trade)" if rep["breaker"]["last_lost"] else ""
        out.append(f"Risk: {r['risk_pct']:g}%{halved} | Lot: {lot}" + (f" ({r['note']})" if r.get("note") else ""))
    out.append(f"Entry: market order by hand; no pending order. Losses in a row today: {rep['breaker']['streak']}.")
    return "\n".join(out)


# ----------------------------------------------------------------------------------------------------------------------------- glue used by the bot loop
CTX = {}                                                           # market -> last market_context (same process as the unified engine)


def remember_context(market, m15, now_ts):
    try:
        CTX[market] = market_context(m15, now_ts)
    except Exception:                                              # noqa: BLE001
        CTX.pop(market, None)


def check(market, res, now_ts):
    """Evaluate a unified signal with the live journal, BALANCE and the verified spec. None on any problem (the protocol never stops the bot)."""
    try:
        import daily_guard, markets
        try:
            bal = float(os.environ.get("BALANCE") or 0)
        except ValueError:
            bal = 0.0
        spec = None
        try:
            spec = markets.load_markets().get(markets.canonical(market))
        except Exception:                                          # noqa: BLE001
            pass
        return evaluate(res, now_ts, CTX.get(market), bal, daily_guard.load_rows(), None, spec)
    except Exception:                                              # noqa: BLE001
        return None


REASON_AR = {"liquidity_sweep": "سحب سيولة (Sweep)", "mss_and_fvg_ob": "كسر هيكل (MSS/BOS) مع منطقة FVG أو OB", "htf_alignment": "اتجاه H4/H1 متوافق",
             "m15_m5_confirmation": "شمعتا M15 وM5 المغلقتان تؤكدان الاتجاه", "not_equilibrium_or_wrong_half": "السعر في النصف الصحيح من النطاق (Premium/Discount)",
             "daily_breaker_clear": "لا توقف يومي بسبب الخسائر", "in_kill_zone": "داخل نافذة لندن أو نيويورك", "asian_or_pdh_sweep": "سُحبت سيولة آسيا أو PDH/PDL",
             "premium_discount_confirmed": "Premium/Discount مؤكد", "displacement_strong": "اندفاع قوي"}


def reasons_ar(rep):
    """Arabic list of the confirmations that passed (what triggered the trade)."""
    return [REASON_AR[k] for k, v in {**rep["primary"], **rep["secondary"]}.items() if v is True and k in REASON_AR]
