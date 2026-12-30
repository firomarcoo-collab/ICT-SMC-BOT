"""Extras for the alerts: trading sessions, lot size, high-impact news. Standard library only."""
import json
import os
import math
import urllib.request
from datetime import datetime, timedelta, timezone

NEWS_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"

# Contract sizes are NOT guessed any more: they come from markets.json (see markets.py).

# Which news currencies matter for each symbol.
CURRENCIES = {"BTCUSD": {"USD"}, "XAUUSD": {"USD"}, "US100": {"USD"},
              "US30": {"USD"}, "EURUSD": {"USD", "EUR"}, "GBPJPY": {"GBP", "JPY"}, "GBPUSD": {"GBP", "USD"}, "USDJPY": {"USD", "JPY"},
              "JPYGBP": {"GBP", "JPY"}, "DAX40": {"EUR", "USD"}}


# ===== Sessions =====

def _local_hour(ts, zone, utc_fallback_offset):
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return dt.astimezone(ZoneInfo(zone)).hour
    except Exception:  # no timezone database on the phone: use winter hours
        return (dt + timedelta(hours=utc_fallback_offset)).hour


def active_sessions(ts):
    """London and New York cash hours 08:00-17:00 local time. Empty on the weekend."""
    if datetime.fromtimestamp(ts, tz=timezone.utc).weekday() >= 5:
        return []
    out = []
    if 8 <= _local_hour(ts, "Europe/London", 0) < 17:
        out.append("London")
    if 8 <= _local_hour(ts, "America/New_York", -5) < 17:
        out.append("New York")
    return out


def session_text(ts):
    s = active_sessions(ts)
    if not s:
        return "outside London / New York hours"
    return " + ".join(s) + (" (overlap)" if len(s) == 2 else "")


# ===== Lot size =====

def lot_size(balance, risk_percent, risk_distance, contract):
    """Lot so that hitting the stop loses about balance * risk_percent / 100.
    Rounded DOWN to 0.01. Returns (lot, money_at_risk)."""
    if balance <= 0 or risk_distance <= 0 or contract <= 0:
        return 0.0, 0.0
    money = balance * risk_percent / 100.0
    lot = math.floor(money / (risk_distance * contract) * 100) / 100
    return lot, money


def lot_line(balance, risk_percent, risk_distance, contract):
    if not balance:
        return ""
    lot, money = lot_size(balance, risk_percent, risk_distance, contract)
    if lot < 0.01:
        return (f"Lot: below 0.01 for {risk_percent}% risk (${money:.2f}); "
                f"the stop is too wide for your balance\n")
    return (f"Lot: {lot:.2f} (risk about ${money:.2f} = {risk_percent}% of ${balance:g}; "
            f"assumes 1 lot = {contract:g} units)\n")


def lot_text(balance, risk_percent, setup, spec, assumed_contract=None):
    """Lot line for an alert. Uses the verified broker specification; without it, it says so
    (or uses your own CONTRACT_<SYMBOL> assumption and labels it as an assumption)."""
    if not balance:
        return ""
    risk = abs(setup["entry"] - setup["sl"])
    if spec is not None and spec.verified():
        import markets
        pct = spec.risk_percent if spec.risk_percent else risk_percent
        lot, money, reason = markets.lot_for_risk(spec, balance, pct, setup["entry"], setup["sl"])
        if lot <= 0:
            return f"Lot: none ({reason})\n"
        return f"Lot: {lot:.2f} (risk about {money:.2f} = {pct}% of {balance:g}; broker specification)\n"
    if assumed_contract:
        return lot_line(balance, risk_percent, risk, assumed_contract).replace(
            "assumes", "YOUR ASSUMPTION:")
    return "Lot: not calculated, broker specification not verified (run: python markets.py)\n"


# ===== News =====

def parse_news(data):
    """Keep only high-impact events: [{'ts', 'title', 'currency'}]."""
    out = []
    for e in data:
        if str(e.get("impact", "")).lower() != "high":
            continue
        try:
            ts = int(datetime.fromisoformat(e["date"]).timestamp())
        except Exception:
            continue
        out.append({"ts": ts, "title": e.get("title", "?"), "currency": e.get("country", "")})
    return out


def fetch_news():
    req = urllib.request.Request(NEWS_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return parse_news(json.loads(resp.read().decode()))


INVESTING_URL = "https://sa.investing.com/economic-calendar"
INVESTING_CACHE = "investing_news_cache.json"
INVESTING_STATE = {"error": None}     # last problem of the Investing.com layer (shown by the diagnostic and the log); the backup calendar keeps working
INVESTING_TIMEOUT = 8                     # hard limit in seconds: a blocked or slow site never stalls the bot
_INV_CUR = {"USD", "EUR", "GBP", "JPY", "AUD", "CAD", "CHF", "NZD", "CNY"}


def parse_investing(html, tz_offset_h=0.0, tz_zone=None):
    """High-impact (3 bulls) rows of the Investing.com calendar page -> [{'ts','title','currency'}]. The row layout
    (tr.js-event-item with data-event-datetime, td.sentiment data-img_key=bull3, td.flagCur) is NOT verified against the live page from the build
    sandbox, so anything that does not match is skipped and an empty list is a normal result (the caller then falls back). tz_offset_h = the
    page's clock minus UTC (env INVESTING_TZ_OFFSET_H). tz_zone ('NY' | 'BERLIN' | 'UTC', env INVESTING_TZ_ZONE) wins over the offset and follows daylight saving."""
    import re
    out = []
    for row in re.findall(r"<tr[^>]*js-event-item[^>]*>.*?</tr>", html or "", flags=re.S):
        try:
            m = re.search(r'data-event-datetime="(\d{4})/(\d{2})/(\d{2}) (\d{2}):(\d{2}):(\d{2})"', row)
            if not m or "bull3" not in row:
                continue
            y, mo, d, h, mi, se = map(int, m.groups())
            if tz_zone:                                            # DST-aware page clock (NY / BERLIN / UTC) instead of one fixed offset all year
                import market_availability
                ts = int(datetime(y, mo, d, h, mi, se, tzinfo=timezone.utc).timestamp()) if tz_zone == "UTC" else \
                    market_availability.to_utc_ts(datetime(y, mo, d, h, mi, se), tz_zone)
            else:
                ts = int(datetime(y, mo, d, h, mi, se, tzinfo=timezone.utc).timestamp() - tz_offset_h * 3600)
            cur = next((c for c in re.findall(r"\b([A-Z]{3})\b", re.sub(r"<[^>]+>", " ", row)) if c in _INV_CUR), "")
            t = re.search(r'class="[^"]*event[^"]*"[^>]*>\s*<a[^>]*>(.*?)</a>', row, flags=re.S)
            title = re.sub(r"<[^>]+>|\s+", " ", t.group(1)).strip() if t else "High-impact event"
            if cur:
                out.append({"ts": ts, "title": title, "currency": cur})
        except Exception:                                          # noqa: BLE001
            continue
    return out


def diagnose_investing(html, tz_offset_h=0.0):
    """What the parser sees in a saved Investing.com page: dict(rows, high_rows, parsed, skipped, layout_changed, sample). layout_changed is True when the
    page has event rows (or looks like a calendar) but nothing could be parsed, the sign that the HTML structure moved. Never raises."""
    import re
    html = html or ""
    rows = re.findall(r"<tr[^>]*js-event-item[^>]*>.*?</tr>", html, flags=re.S)
    high = [r for r in rows if "bull3" in r]
    ev = parse_investing(html, tz_offset_h)
    looks_calendar = bool(rows) or "economic-calendar" in html.lower() or "economicCalendarData" in html
    return {"rows": len(rows), "high_rows": len(high), "parsed": len(ev), "skipped": len(high) - len(ev),
            "layout_changed": looks_calendar and bool(high or rows) and not ev and len(high) > 0 or (looks_calendar and not rows and len(html) > 20000),
            "tz_offset_h": tz_offset_h,
            "sample": [dict(e, utc=datetime.fromtimestamp(e["ts"], tz=timezone.utc).strftime("%Y-%m-%d %H:%M")) for e in ev[:3]]}


def investing_zone():
    """DST-aware timezone of the Investing.com page clock from env INVESTING_TZ_ZONE (NY | BERLIN | UTC), else None (the fixed INVESTING_TZ_OFFSET_H is used)."""
    z = str(os.environ.get("INVESTING_TZ_ZONE") or "").strip().upper()
    return z if z in ("NY", "BERLIN", "UTC") else None


def fetch_investing(now_ts=None, cache_path=None, max_age=3600):
    """Investing.com events with a cache file and a hard timeout. A fresh cache (< max_age) is used without a request; a failed request returns the stale
    cache, and no cache returns []. Never raises."""
    now_ts = now_ts or int(datetime.now(timezone.utc).timestamp())
    path = cache_path or os.environ.get("INVESTING_CACHE_FILE") or INVESTING_CACHE
    cached = None
    try:
        with open(path, encoding="utf-8") as f:
            cached = json.load(f)
        if now_ts - cached.get("fetched", 0) < max_age:
            return cached.get("events", [])
    except Exception:                                              # noqa: BLE001
        cached = None
    try:
        req = urllib.request.Request(INVESTING_URL, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
        with urllib.request.urlopen(req, timeout=INVESTING_TIMEOUT) as resp:
            html = resp.read(2_000_000).decode("utf-8", "replace")
        tz = float(os.environ.get("INVESTING_TZ_OFFSET_H") or 0)
        ev = parse_investing(html, tz, investing_zone())
        if not ev and diagnose_investing(html, tz)["layout_changed"]:
            INVESTING_STATE["error"] = "layout changed: the page has events but none could be parsed (run: python extras.py investing-diag page.html)"
        elif ev:
            INVESTING_STATE["error"] = None
        if ev:
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"fetched": now_ts, "events": ev}, f)
            return ev
    except Exception:                                              # noqa: BLE001
        pass
    return cached.get("events", []) if cached else []


def fetch_news_combined():
    """The calendar the bot uses: the Investing.com events (cached, hard timeout) UNIONED with the existing JSON calendar. Either source failing
    (blocked, offline) leaves the other; both failing raises like fetch_news, so news_status reports MISSING instead of 'no news'."""
    events, errors = [], []
    try:
        events += fetch_news()
    except Exception as e:                                         # noqa: BLE001
        errors.append(str(e)[:60])
    inv = fetch_investing()
    events += inv
    if not events and errors:
        raise RuntimeError("; ".join(errors) + "; investing: empty")
    seen, out = set(), []
    for e in sorted(events, key=lambda e: e["ts"]):                # the same event from both sources (same currency within 5 min) counts once
        k = (e["currency"], e["ts"] // 300)
        if k not in seen:
            seen.add(k)
            out.append(e)
    return out


def news_status(ok_ts, error, now_ts, enabled=True, stale_after=6 * 3600):
    """(state, text) for the calendar data: 'off', 'unavailable' (never loaded), 'stale' (last good load older than
    stale_after, or the latest refresh failed) or 'ok'. An unknown calendar is never reported as 'no news'."""
    if not enabled:
        return "off", "news filter is OFF"
    if ok_ts is None:
        return "unavailable", "NEWS DATA MISSING: the calendar never loaded" + (f" ({error})" if error else "") + ", check the news yourself"
    age = now_ts - ok_ts
    if age > stale_after:
        return "stale", f"NEWS DATA STALE: last good calendar {age // 3600}h ago" + (f" ({error})" if error else "") + ", check the news yourself"
    return "ok", ""


NEWS_BEFORE_MIN = 15    # no new signal from this many minutes before a high-impact event ...
NEWS_AFTER_MIN = 30     # ... until this many minutes after it (NEWS_BEFORE_MIN / NEWS_AFTER_MIN env variables change it)


def near_news(events, name, now_ts, before=None, after=None):
    """Events for this symbol that start within `before` seconds, or began less than `after` ago.
    Default window: 15 minutes before to 30 minutes after the event."""
    before = (float(os.environ.get("NEWS_BEFORE_MIN") or NEWS_BEFORE_MIN) if before is None else before / 60) * 60
    after = (float(os.environ.get("NEWS_AFTER_MIN") or NEWS_AFTER_MIN) if after is None else after / 60) * 60
    wanted = CURRENCIES.get(name, {"USD"})
    return [e for e in events
            if e["currency"] in wanted and -after <= e["ts"] - now_ts <= before]


def news_line(events, name, now_ts):
    near = near_news(events, name, now_ts)
    if not near:
        return ""
    parts = []
    for e in sorted(near, key=lambda e: e["ts"]):
        mins = round((e["ts"] - now_ts) / 60)
        when = f"in {mins} min" if mins >= 0 else f"{-mins} min ago"
        parts.append(f"{e['currency']} {e['title']} {when}")
    return "WARNING high-impact news: " + "; ".join(parts) + "\n"


# ===== Multi-timeframe trend =====

TF_ORDER = ["1d", "4h", "1h", "15m", "5m", "1m"]


def trend_line(cache, name, tf, side):
    """e.g. 'Trends: 1d up | 4h up | 1h flat | 5m down' plus whether higher timeframes agree.
    cache: {(name, tf): 'up'|'down'|'flat'}."""
    parts = [(t, cache.get((name, t))) for t in TF_ORDER if cache.get((name, t))]
    if not parts:
        return ""
    line = "Trends: " + " | ".join(f"{t} {v}" for t, v in parts) + "\n"
    if side and tf in TF_ORDER:
        higher = [v for t, v in parts if TF_ORDER.index(t) < TF_ORDER.index(tf)]
        want = "up" if side == "buy" else "down"
        if higher:
            agree = sum(1 for v in higher if v == want)
            against = sum(1 for v in higher if v not in (want, "flat"))
            if against:
                line += f"Higher timeframes: {against} against this {side.upper()} (counter-trend)\n"
            elif agree:
                line += f"Higher timeframes: {agree} agree with this {side.upper()}\n"
    return line


# ===== US market open (09:30 New York) =====

US_BEFORE = 30 * 60   # the window starts 30 minutes before the open
US_AFTER = 120 * 60   # and lasts 2 hours after it


def us_open_ts(ts):
    """Timestamp of the 09:30 New York open on the New York date of `ts`; None on weekends."""
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        local = dt.astimezone(ZoneInfo("America/New_York"))
        if local.weekday() >= 5:
            return None
        return int(local.replace(hour=9, minute=30, second=0, microsecond=0).timestamp())
    except Exception:  # no timezone database: use winter time (UTC-5)
        local = dt - timedelta(hours=5)
        if local.weekday() >= 5:
            return None
        base = local.replace(hour=9, minute=30, second=0, microsecond=0)
        return int((base + timedelta(hours=5)).replace(tzinfo=timezone.utc).timestamp())


def us_open_state(ts):
    """None outside the window, else minutes relative to the open (negative = before)."""
    open_ts = us_open_ts(ts)
    if open_ts is None:
        return None
    delta = ts - open_ts
    if -US_BEFORE <= delta <= US_AFTER:
        return round(delta / 60)
    return None


def us_open_line(ts):
    m = us_open_state(ts)
    if m is None:
        return ""
    when = f"opens in {-m} min" if m < 0 else f"opened {m} min ago"
    return f"US OPEN window: US stocks {when}. Expect fast moves and wider spreads.\n"


# ===== US stock-index feed hours =====
# The free Yahoo feeds for the Dow (^DJI) and Nasdaq (^NDX) only update during the US cash session,
# 09:30-16:00 New York time, Monday to Friday. Outside it the candles are stale, so the bot says
# "market closed" instead of scanning. (The CFD on MT5 trades longer; this is about the DATA feed.
# US holidays are not listed: on a holiday the normal stale-data check still blocks.)

def _ny(ts):
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return dt.astimezone(ZoneInfo("America/New_York"))
    except Exception:  # no timezone database: winter time
        return dt - timedelta(hours=5)


def us_cash_closed(ts):
    """'' while the US cash session is open, else a short text with the time until the next open."""
    local = _ny(ts)
    minutes = local.hour * 60 + local.minute
    if local.weekday() < 5 and 9 * 60 + 30 <= minutes < 16 * 60:
        return ""
    day = local.replace(hour=9, minute=30, second=0, microsecond=0)
    nxt = day if (local.weekday() < 5 and minutes < 9 * 60 + 30) else day + timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += timedelta(days=1)
    wait = int((nxt - local).total_seconds() // 60)
    h, m = divmod(wait, 60)
    return f"opens in {h}h {m:02d}m" if h < 48 else f"opens in {h // 24}d {h % 24}h"


def dax_cash_closed(ts):
    """'' while the Xetra cash session (09:00-17:30 Frankfurt time, Monday to Friday) is open, else the wait."""
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        local = dt.astimezone(ZoneInfo("Europe/Berlin"))
    except Exception:  # no timezone database: winter time
        local = dt + timedelta(hours=1)
    minutes = local.hour * 60 + local.minute
    if local.weekday() < 5 and 9 * 60 <= minutes < 17 * 60 + 30:
        return ""
    day = local.replace(hour=9, minute=0, second=0, microsecond=0)
    nxt = day if (local.weekday() < 5 and minutes < 9 * 60) else day + timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += timedelta(days=1)
    h, m = divmod(int((nxt - local).total_seconds() // 60), 60)
    return f"opens in {h}h {m:02d}m" if h < 48 else f"opens in {h // 24}d {h % 24}h"


def us_next_open_ts(ts):
    """Unix time of the next 09:30 New York cash open after `ts` (Monday to Friday)."""
    local = _ny(ts)
    day = local.replace(hour=9, minute=30, second=0, microsecond=0)
    if not (local.weekday() < 5 and local.hour * 60 + local.minute < 9 * 60 + 30):
        day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return int(ts + (day - local).total_seconds())


def us_session_event(was_open, now_ts, markets_text="US30 / US100"):
    """(is_open, message_or_None): a message only when the US cash session just opened or closed.
    was_open None = first look (a status line is returned instead of an event)."""
    is_open = not us_cash_closed(now_ts)
    if was_open is None:
        if is_open:
            return is_open, f"{markets_text}: MARKET IS OPEN now (US session until 16:00 New York): scanning"
        nxt = datetime.fromtimestamp(us_next_open_ts(now_ts))
        return is_open, (f"{markets_text}: market closed, {us_cash_closed(now_ts)} "
                         f"(opens {nxt:%a %H:%M} your phone's time); the bot starts scanning them then")
    if is_open and not was_open:
        return is_open, f"US MARKET OPEN: {markets_text} are open now and being scanned (session until 16:00 New York)"
    if was_open and not is_open:
        nxt = datetime.fromtimestamp(us_next_open_ts(now_ts))
        return is_open, f"{markets_text}: US session closed. Next open {nxt:%a %H:%M} your phone's time"
    return is_open, None


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "investing-diag":     # python extras.py investing-diag saved_page.html   (INVESTING_TZ_OFFSET_H is honoured)
        with open(sys.argv[2], encoding="utf-8", errors="replace") as f:
            print(json.dumps(diagnose_investing(f.read(), float(os.environ.get("INVESTING_TZ_OFFSET_H") or 0)), indent=2, ensure_ascii=False))
    else:
        print("usage: python extras.py investing-diag saved_page.html")
