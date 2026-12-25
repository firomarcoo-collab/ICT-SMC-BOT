"""SMART MARKET AVAILABILITY ENGINE: is a market really open and tradable right now?

States: OPEN, CLOSED, HOLIDAY, EARLY_CLOSE, PRE_MARKET, POST_MARKET, DATA_UNAVAILABLE, STALE_DATA, UNKNOWN.
Only OPEN (with fresh, valid data) allows a UNIFIED CONFIRMED. Everything else is non-tradable: no CONFIRMED, no analysis alerts, no scan of a closed market.

* One calendar PER MARKET CLASS (forex, gold, US index, DAX, crypto), computed from public rules for ANY year (Easter, "third Monday", "observed" Friday /
  Monday rules): no fixed list of dates. UTC inside; local time per exchange with its own daylight-saving rule (US: 2nd Sunday March - 1st Sunday November;
  Europe: last Sunday March - last Sunday October), so the phone's clock and time zone never matter.
* Calendars are CONSERVATIVE estimates of the usual exchange / broker hours, not a broker feed. Broker-specific days are added in `market_calendar.json`
  (MARKET_CALENDAR_FILE; see validate()); `python market_availability.py --verify` prints every holiday of a year and checks the rules.
* A feed that keeps moving never proves a market is open (a PAXG stand-in trades on a gold holiday): the calendar decides first, data health second.
* When the state cannot be determined it is UNKNOWN (not tradable). Crypto is 24/7 by calendar; its data health still applies.
Pure Python, no tzdata needed, alerts only (no orders)."""
import json
import os
import time
from datetime import date, datetime, timedelta, timezone

import markets

STATES = ("OPEN", "CLOSED", "HOLIDAY", "EARLY_CLOSE", "PRE_MARKET", "POST_MARKET", "DATA_UNAVAILABLE", "STALE_DATA", "UNKNOWN")
EARLY_WINDOW_MIN = 60                                                 # EARLY_CLOSE = the last hour before an early close (no new entries; OPEN before that)
CLASSES = ("forex", "gold", "us_index", "dax", "crypto")
FX_CCY = {"USD", "EUR", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD", "SEK", "NOK", "DKK", "SGD", "HKD", "MXN", "ZAR", "TRY", "PLN", "CZK", "HUF"}


# ------------------------------------------------------------------------------------------------------------------------ calendar maths
def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mo, da = divmod(h + l - 7 * m + 114, 31)
    return date(y, mo, da + 1)


def nth_weekday(y, m, wd, n):
    d = date(y, m, 1)
    d += timedelta(days=(wd - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def last_weekday(y, m, wd):
    d = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - wd) % 7)


def us_offset_h(utc_dt):
    y = utc_dt.year
    start = datetime(y, 3, nth_weekday(y, 3, 6, 2).day, 7, tzinfo=timezone.utc)        # 02:00 EST = 07:00 UTC
    end = datetime(y, 11, nth_weekday(y, 11, 6, 1).day, 6, tzinfo=timezone.utc)        # 02:00 EDT = 06:00 UTC
    return -4 if start <= utc_dt < end else -5


def eu_offset_h(utc_dt):
    y = utc_dt.year
    start = datetime(y, 3, last_weekday(y, 3, 6).day, 1, tzinfo=timezone.utc)
    end = datetime(y, 10, last_weekday(y, 10, 6).day, 1, tzinfo=timezone.utc)
    return 2 if start <= utc_dt < end else 1


def local(ts, zone):
    """Naive local datetime of a UTC timestamp in 'NY' or 'BERLIN' (own DST rules)."""
    u = datetime.fromtimestamp(int(ts), tz=timezone.utc)
    off = us_offset_h(u) if zone == "NY" else eu_offset_h(u)
    return (u + timedelta(hours=off)).replace(tzinfo=None)


def to_utc_ts(naive_local, zone):
    """Unix time of a naive local datetime (the offset is taken at that local moment; around the changeover hour the first interpretation wins)."""
    guess = naive_local.replace(tzinfo=timezone.utc)
    for off in ((us_offset_h(guess - timedelta(hours=-5)), us_offset_h(guess - timedelta(hours=-4))) if zone == "NY" else
                (eu_offset_h(guess - timedelta(hours=1)), eu_offset_h(guess - timedelta(hours=2)))):
        t = guess - timedelta(hours=off)
        if (us_offset_h(t) if zone == "NY" else eu_offset_h(t)) == off:
            return int(t.timestamp())
    return int((guess - timedelta(hours=(-5 if zone == "NY" else 1))).timestamp())


def _observed(d, new_year=False):
    if d.weekday() == 5:
        return None if new_year else d - timedelta(days=1)             # NYSE: a Saturday 1 January is not observed on the Friday
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def nyse_holidays(y):
    """{date: name} of the NYSE full-day closures (observed rules)."""
    h = {}
    fixed = (("New Year's Day", date(y, 1, 1), True), ("Juneteenth", date(y, 6, 19), False), ("Independence Day", date(y, 7, 4), False), ("Christmas Day", date(y, 12, 25), False))
    for name, d, ny in fixed:
        o = _observed(d, ny)
        if o and (name != "Juneteenth" or y >= 2022):
            h[o] = name
    h[nth_weekday(y, 1, 0, 3)] = "Martin Luther King Jr. Day"
    h[nth_weekday(y, 2, 0, 3)] = "Presidents' Day"
    h[easter(y) - timedelta(days=2)] = "Good Friday"
    h[last_weekday(y, 5, 0)] = "Memorial Day"
    h[nth_weekday(y, 9, 0, 1)] = "Labor Day"
    h[nth_weekday(y, 11, 3, 4)] = "Thanksgiving Day"
    return h


def nyse_early(y, hol):
    """{date: name}: 13:00 New York early closes."""
    e = {nth_weekday(y, 11, 3, 4) + timedelta(days=1): "day after Thanksgiving"}
    d = date(y, 12, 24)
    if d.weekday() < 5:
        e[d] = "Christmas Eve"
    j3, j4 = date(y, 7, 3), date(y, 7, 4)
    if j3.weekday() < 5 and j4.weekday() < 5:
        e[j3] = "day before Independence Day"
    return {k: v for k, v in e.items() if k not in hol}


def xetra_holidays(y):
    e = easter(y)
    return {date(y, 1, 1): "New Year's Day", e - timedelta(days=2): "Good Friday", e + timedelta(days=1): "Easter Monday", date(y, 5, 1): "Labour Day",
            date(y, 12, 24): "Christmas Eve", date(y, 12, 25): "Christmas Day", date(y, 12, 26): "Boxing Day", date(y, 12, 31): "New Year's Eve"}


def fx_holidays(y):
    """Forex / gold: days a broker is normally shut or has no usable liquidity (conservative: Good Friday included)."""
    return {date(y, 1, 1): "New Year's Day", date(y, 12, 25): "Christmas Day", easter(y) - timedelta(days=2): "Good Friday"}


def fx_early(y):
    return {date(y, 12, 24): "Christmas Eve", date(y, 12, 31): "New Year's Eve"}


# ------------------------------------------------------------------------------------------------------------------------ market classes
def classify(name):
    """(class, profile). profile only matters for the indices: 'cash' (a ^INDEX cash feed: session hours) or 'futures' (=F feed: Globex-style hours)."""
    c = markets.canonical(name)
    if markets.is_crypto(c):
        return "crypto", None
    if c.startswith(("XAU", "XAG")):
        return "gold", None
    if c in ("NAS100", "US100", "USTEC", "US30", "US500", "SPX500", "US2000"):
        return "us_index", _profile(c)
    if c in ("DAX40", "GER40", "DE40", "DE30"):
        return "dax", _profile(c)
    if len(c) == 6 and c[:3] in FX_CCY and c[3:] in FX_CCY:
        return "forex", None
    return None, None


def _profile(c):
    p = os.environ.get("CALENDAR_PROFILE_" + c)
    if p in ("cash", "futures"):
        return p
    try:
        import ict_alerts
        for n, inst in ict_alerts.INSTRUMENTS.items():
            if markets.canonical(n) == c:
                return "cash" if str(inst.get("id", "")).startswith("^") else "futures"
    except Exception:                                                # noqa: BLE001
        pass
    return "cash" if c.startswith("DAX") else "futures"


# ------------------------------------------------------------------------------------------------------------------------ overrides
def calendar_file():
    return os.environ.get("MARKET_CALENDAR_FILE") or "market_calendar.json"


def _tokens(name, klass):
    c = markets.canonical(name)
    return {"*", c, (klass or "").upper(), "US_INDEX" if klass == "us_index" else "", "FOREX" if klass == "forex" else ""}


def load_overrides():
    """Valid entries only: {'entries': [...], 'problems': [...]}. A broken file never breaks the engine (its problems are reported by validate())."""
    out, problems = [], []
    try:
        with open(calendar_file(), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {"entries": [], "problems": []}
    except Exception as e:                                           # noqa: BLE001
        return {"entries": [], "problems": [f"{calendar_file()}: unreadable ({type(e).__name__})"]}
    for i, e in enumerate(data.get("entries") or []):
        try:
            d = date.fromisoformat(str(e["date"]))
            st = str(e.get("state", "")).upper()
            if st not in ("HOLIDAY", "CLOSED", "EARLY_CLOSE", "OPEN"):
                raise ValueError("state must be HOLIDAY / CLOSED / EARLY_CLOSE / OPEN")
            mk = [str(x).upper() for x in (e.get("markets") or [])]
            if not mk:
                raise ValueError("markets is empty")
            ent = {"date": d, "state": st, "markets": mk, "reason": str(e.get("reason") or "calendar override")[:80]}
            if st == "EARLY_CLOSE":
                hh, mm = str(e["close_local"]).split(":")
                ent["close_min"] = int(hh) * 60 + int(mm)
            out.append(ent)
        except Exception as ex:                                      # noqa: BLE001
            problems.append(f"entry {i + 1}: {ex}")
    return {"entries": out, "problems": problems}


def validate():
    return load_overrides()["problems"]


def _override(name, klass, local_date):
    ov = load_overrides()["entries"]
    toks = _tokens(name, klass)
    hits = [e for e in ov if e["date"] == local_date and toks & set(e["markets"])]
    return hits[-1] if hits else None                                # the last matching entry wins


# ------------------------------------------------------------------------------------------------------------------------ the calendar
def _mk(state, reason, tradable=None, **kw):
    return dict({"state": state, "reason": reason, "tradable": state in ("OPEN",) if tradable is None else tradable}, **kw)


def _early_or_open(lt, close_min, why, zone, name_close="early close"):
    m = lt.hour * 60 + lt.minute
    if m >= close_min:
        return _mk("CLOSED", f"{name_close} ({why}) at {close_min // 60:02d}:{close_min % 60:02d} local", closed_by="early")
    if close_min - m <= EARLY_WINDOW_MIN:
        return _mk("EARLY_CLOSE", f"{name_close} today ({why}): closes in {close_min - m} min, no new entries", closes_in_min=close_min - m)
    return _mk("OPEN", f"open; {name_close} today at {close_min // 60:02d}:{close_min % 60:02d} local ({why})", closes_in_min=close_min - m)


def calendar_state(name, now_ts):
    """The calendar verdict only (no data health). Returns {'state','reason','tradable', ...}. Never raises."""
    try:
        klass, prof = classify(name)
        if klass is None:
            return _mk("UNKNOWN", f"{markets.canonical(name)}: no calendar for this symbol")
        if klass == "crypto":
            return _mk("OPEN", "crypto trades 24/7", klass=klass)
        zone = "BERLIN" if klass == "dax" else "NY"
        lt = local(now_ts, zone)
        out = _classed(name, klass, prof, lt, zone)
        out["klass"], out["local"] = klass, lt.strftime("%a %Y-%m-%d %H:%M ") + zone
        return out
    except Exception as e:                                           # noqa: BLE001
        return _mk("UNKNOWN", f"calendar failed: {type(e).__name__}")


def _classed(name, klass, prof, lt, zone):
    d, wd, m = lt.date(), lt.weekday(), lt.hour * 60 + lt.minute
    ov = _override(name, klass, d)
    if ov and ov["state"] in ("HOLIDAY", "CLOSED"):
        return _mk(ov["state"], ov["reason"], source="override")
    if ov and ov["state"] == "EARLY_CLOSE":
        r = _early_or_open(lt, ov["close_min"], ov["reason"], zone)
        r["source"] = "override"
        return r
    force_open = bool(ov and ov["state"] == "OPEN")
    if klass in ("forex", "gold"):
        hol, early = fx_holidays(d.year), fx_early(d.year)
        if d in hol and not force_open:
            return _mk("HOLIDAY", f"{hol[d]}: forex / gold closed")
        wk_open = 17 * 60 if klass == "forex" else 18 * 60            # weekly open Sunday 17:00 (forex) / 18:00 (gold) New York
        if wd == 5 or (wd == 4 and m >= 17 * 60) or (wd == 6 and m < wk_open):
            return _mk("CLOSED", "weekend: the weekly close is Friday 17:00 New York, the open Sunday " + ("17:00" if klass == "forex" else "18:00"))
        if klass == "gold" and wd < 4 and 17 * 60 <= m < 18 * 60:
            return _mk("CLOSED", "daily gold maintenance break 17:00-18:00 New York")
        if d in early and not force_open:
            return _early_or_open(lt, 13 * 60, early[d], zone)
        return _mk("OPEN", f"{klass} session")
    if klass == "us_index":
        hol = nyse_holidays(d.year)
        early = nyse_early(d.year, hol)
        if prof == "cash":
            if d in hol and not force_open:
                return _mk("HOLIDAY", f"{hol[d]}: US exchange closed")
            if wd >= 5:
                return _mk("CLOSED", "weekend: the US cash session is Monday-Friday")
            op, cl = 9 * 60 + 30, (13 * 60 if d in early else 16 * 60)
            if m < op:
                return _mk("PRE_MARKET", f"before the US cash open 09:30 New York (opens in {op - m} min)", opens_in_min=op - m)
            if m >= cl:
                return _mk("POST_MARKET", f"after the US cash close {cl // 60:02d}:{cl % 60:02d} New York")
            if d in early:
                return _early_or_open(lt, cl, early[d], zone)
            return _mk("OPEN", "US cash session 09:30-16:00 New York", closes_in_min=cl - m)
        # futures profile (Globex hours): Sunday 18:00 - Friday 17:00 New York, daily break 17:00-18:00
        if d in hol and not force_open:
            full = hol[d] in ("Christmas Day", "New Year's Day", "Good Friday")
            if full:
                return _mk("HOLIDAY", f"{hol[d]}: US index futures closed")
            if m >= 13 * 60:
                return _mk("CLOSED", f"{hol[d]}: US index futures halted from 13:00 New York (reopen 18:00)", closed_by="holiday")
        if wd == 5 or (wd == 4 and m >= 17 * 60) or (wd == 6 and m < 18 * 60):
            return _mk("CLOSED", "weekend: US index futures close Friday 17:00 and reopen Sunday 18:00 New York")
        if wd < 4 and 17 * 60 <= m < 18 * 60:
            return _mk("CLOSED", "daily futures maintenance break 17:00-18:00 New York")
        if d in early and not force_open:
            return _early_or_open(lt, 13 * 60, early[d], zone)
        return _mk("OPEN", "US index futures session")
    if klass == "dax":
        if prof != "cash":
            return _mk("UNKNOWN", "DAX futures hours are not calendared: use a ^GDAXI cash feed or add market_calendar.json entries")
        hol = xetra_holidays(d.year)
        if d in hol and not force_open:
            return _mk("HOLIDAY", f"{hol[d]}: Xetra closed")
        if wd >= 5:
            return _mk("CLOSED", "weekend: Xetra trades Monday-Friday")
        op, cl = 9 * 60, 17 * 60 + 30
        if m < op:
            return _mk("PRE_MARKET", f"before the Xetra open 09:00 Frankfurt (opens in {op - m} min)", opens_in_min=op - m)
        if m >= cl:
            return _mk("POST_MARKET", "after the Xetra close 17:30 Frankfurt")
        return _mk("OPEN", "Xetra session 09:00-17:30 Frankfurt", closes_in_min=cl - m)
    return _mk("UNKNOWN", "unhandled market class")


# ------------------------------------------------------------------------------------------------------------------------ calendar + data
def resolve(name, now_ts=None, health=None):
    """Final availability of one market. health: a data_integrity.assess dict (or None = not checked yet). Returns
    {market, state, tradable, reason, calendar_state, local, closes_in_min, opens_in_min, data:{...}, ts}."""
    now_ts = int(now_ts if now_ts is not None else time.time())
    cal = calendar_state(name, now_ts)
    out = {"market": markets.canonical(name), "state": cal["state"], "tradable": bool(cal["tradable"]), "reason": cal["reason"], "calendar_state": cal["state"],
           "local": cal.get("local"), "closes_in_min": cal.get("closes_in_min"), "opens_in_min": cal.get("opens_in_min"), "ts": now_ts, "data": None}
    if health is not None:
        out["data"] = {"status": health.get("status"), "age_s": health.get("age_s"), "candle_ts": health.get("candle_ts"), "source": health.get("source"), "ok": health.get("ok")}
    if cal["state"] not in ("OPEN", "EARLY_CLOSE") or health is None:
        return out
    probs = " ".join(health.get("problems") or [])
    if health.get("status") == "missing" or "feed unreachable" in probs or "no candles" in probs:
        out.update(state="DATA_UNAVAILABLE", tradable=False, reason="the data feed is not available: " + (probs or "no candles"))
    elif not health.get("ok") or health.get("status") == "stale":
        out.update(state="STALE_DATA", tradable=False, reason="data is old or invalid: " + (probs or "stale"))
    elif cal["state"] == "EARLY_CLOSE":
        out["tradable"] = False                                      # the last hour before an early close: analysis continues, no new entry
    return out


def calendar_open(name, now_ts):
    """True when the calendar allows trading (state OPEN or the final EARLY_CLOSE hour). Unknown = False (never guessed open)."""
    return calendar_state(name, now_ts)["state"] in ("OPEN", "EARLY_CLOSE")


def can_analyse(name, now_ts, health=None):
    """(ok, resolved). A market is analysed only when it is OPEN / EARLY_CLOSE by the calendar and its data feed is usable."""
    r = resolve(name, now_ts, health)
    return r["state"] in ("OPEN", "EARLY_CLOSE"), r


def block_reason(name, now_ts, health=None):
    """'' when a CONFIRMED may be issued, else the reason (state + why). The guard in front of the final decision."""
    r = resolve(name, now_ts, health)
    return "" if r["tradable"] else f"{r['state']}: {r['reason']}"


# ------------------------------------------------------------------------------------------------------------------------ report, priority, transitions
def report(names, now_ts=None, health=None, scores=None):
    """The priority report: open / closed / closing soon / invalid data / eligible (ordered by the latest opportunity score, not by a fixed list)."""
    now_ts = int(now_ts if now_ts is not None else time.time())
    health = health or {}
    rows = [resolve(n, now_ts, health.get(n) or health.get(markets.canonical(n))) for n in names]
    out = {"ts": now_ts, "markets": rows, "open": [], "closed": [], "closing_soon": [], "invalid_data": [], "eligible": []}
    for r in rows:
        if r["state"] in ("DATA_UNAVAILABLE", "STALE_DATA"):
            out["invalid_data"].append(r["market"])
        elif r["state"] in ("OPEN", "EARLY_CLOSE"):
            out["open"].append(r["market"])
            if r["state"] == "EARLY_CLOSE" or (r.get("closes_in_min") is not None and r["closes_in_min"] <= EARLY_WINDOW_MIN):
                out["closing_soon"].append(r["market"])
            if r["tradable"] or r["state"] == "EARLY_CLOSE":
                out["eligible"].append(r["market"])
        else:
            out["closed"].append(r["market"])
    out["eligible"] = prioritize(out["eligible"], scores)
    return out


def prioritize(names, scores=None):
    """Eligible markets by the quality of their latest opportunity (score, higher first); ties keep the given order. No fixed ranking; nothing forces a signal."""
    scores = scores or {}
    return sorted(names, key=lambda n: -float(scores.get(n) or scores.get(markets.canonical(n)) or 0))


def render(rep):
    """The MARKET STATUS block: 'BTCUSD - OPEN - Monitoring' ... with the data time."""
    lines = ["MARKET STATUS"]
    elig = set(rep["eligible"])
    for r in rep["markets"]:
        extra = "Monitoring" if r["market"] in elig else r["reason"]
        d = r.get("data") or {}
        stamp = ""
        if d.get("candle_ts"):
            stamp = f" | data {datetime.fromtimestamp(d['candle_ts'], tz=timezone.utc):%H:%M} UTC"
        lines.append(f"{r['market']} — {r['state']} — {extra}{stamp}")
    return "\n".join(lines)


def _state_file():
    return os.environ.get("MARKET_STATUS_FILE") or "market_status.json"


def transitions(rep, notify_after=None):
    """Messages ONLY when a market's state class changed since the last call (persisted, so a Termux restart does not repeat them and a closed market
    is never announced every minute). Returns a list of texts. Never raises."""
    texts = []
    try:
        try:
            with open(_state_file(), encoding="utf-8") as f:
                last = json.load(f)
        except Exception:                                            # noqa: BLE001
            last = {}
        new = dict(last)
        for r in rep["markets"]:
            grp = "OPEN" if r["state"] in ("OPEN",) else r["state"]
            old = last.get(r["market"])
            new[r["market"]] = grp
            if old is not None and old != grp:
                texts.append(f"{r['market']}: {old} -> {grp} — {r['reason']}")
            elif old is None and grp not in ("OPEN",):
                texts.append(f"{r['market']}: {grp} — {r['reason']}")
        if new != last:
            tmp = _state_file() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(new, f)
            os.replace(tmp, _state_file())
    except Exception:                                                # noqa: BLE001
        pass
    return texts


# ------------------------------------------------------------------------------------------------------------------------ verification
def verify(year=None):
    """Self-check of the rules (Easter against known dates, holidays on the right weekday, overrides valid). Returns (ok, lines)."""
    year = year or datetime.now(timezone.utc).year
    lines, ok = [], True
    known = {2024: date(2024, 3, 31), 2025: date(2025, 4, 20), 2026: date(2026, 4, 5), 2027: date(2027, 3, 28), 2028: date(2028, 4, 16), 2029: date(2029, 4, 1), 2030: date(2030, 4, 21)}
    for y, d in known.items():
        if easter(y) != d:
            ok = False
            lines.append(f"EASTER MISMATCH {y}: {easter(y)} != {d}")
    tg = nth_weekday(year, 11, 3, 4)
    if tg.weekday() != 3:
        ok = False
        lines.append("Thanksgiving is not a Thursday")
    for name, hol in (("NYSE", nyse_holidays(year)), ("Xetra", xetra_holidays(year)), ("Forex/Gold", fx_holidays(year))):
        lines.append(f"{name} {year}: " + ", ".join(f"{d:%m-%d} {n}" for d, n in sorted(hol.items())))
        if name == "NYSE" and any(d.weekday() >= 5 for d in hol):
            ok = False
            lines.append("NYSE holiday on a weekend (observed rule broken)")
    lines.append(f"NYSE early closes {year}: " + ", ".join(f"{d:%m-%d} {n}" for d, n in sorted(nyse_early(year, nyse_holidays(year)).items())))
    for p in validate():
        ok = False
        lines.append("OVERRIDE PROBLEM: " + p)
    lines.append("Rules are conservative estimates of the usual hours; broker-specific days belong in " + calendar_file())
    return ok, lines


if __name__ == "__main__":
    import sys
    if "--verify" in sys.argv:
        y = int(sys.argv[sys.argv.index("--year") + 1]) if "--year" in sys.argv else None
        good, ls = verify(y)
        print("\n".join(ls))
        print("VERIFY OK" if good else "VERIFY FAILED")
        sys.exit(0 if good else 1)
    names = ["BTCUSD", "XAUUSD", "EURUSD", "GBPUSD", "NAS100", "US30", "DAX40"]
    print(render(report(names)))
