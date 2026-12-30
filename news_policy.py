"""News protection policy per market (Phase A).

Why: a calendar that failed to load is NOT evidence of "no news". Before this module the only switch was NEWS_STRICT=1 (default off): a missing or
stale calendar only produced a warning line. Now every market class has its own policy:

  forex, gold, us_index, dax  -> STRICT : calendar missing / stale  => CONFIRMED is blocked (NEWS_DATA_UNRELIABLE); the market stays monitored
  crypto (BTCUSD ...)         -> WARN   : an independent policy; the forex calendar being down never stops BTC by itself
                                         (NEWS_POLICY_BTCUSD=strict makes it strict, =off ignores the calendar)

Env:  NEWS_STRICT   auto (default, per market) | 1 (legacy: strict for every market) | 0 (never block on calendar reliability)
      NEWS_POLICY_BTCUSD   warn (default) | strict | off      (also NEWS_POLICY_CRYPTO)
Decisions only: this module never trades, never raises, and writes nothing.
"""
import os

CODE = "NEWS_DATA_UNRELIABLE"
STRICT_CLASSES = ("forex", "gold", "us_index", "dax")


def market_class(name):
    try:
        import market_availability
        return market_availability.classify(name)[0]
    except Exception:                                              # noqa: BLE001
        return None


def mode():
    v = str(os.environ.get("NEWS_STRICT", "auto")).strip().lower()
    return v if v in ("1", "0", "auto") else "auto"


def policy(name):
    """'strict' | 'warn' | 'off' for this market."""
    m = mode()
    if m == "0":
        return "off"
    if m == "1":
        return "strict"
    klass = market_class(name)
    if klass == "crypto":
        v = str(os.environ.get("NEWS_POLICY_BTCUSD") or os.environ.get("NEWS_POLICY_CRYPTO") or "warn").strip().lower()
        return v if v in ("strict", "warn", "off") else "warn"
    if klass in STRICT_CLASSES:
        return "strict"
    return "strict"                                                # unknown class: protect (never assume "no news")


def assess(name, news_status):
    """Dict: policy, state ('ok'|'off'|'unavailable'|'stale'|None), reliable (bool), block (bool: CONFIRMED must not be listed), code, reason.
    news_status = extras.news_status(...) tuple, or None when the filter was never evaluated."""
    pol = policy(name)
    state = news_status[0] if news_status else None
    text = news_status[1] if news_status else ""
    unreliable = state in ("unavailable", "stale")
    block = unreliable and pol == "strict"
    return {"policy": pol, "state": state, "reliable": not unreliable, "block": block, "code": CODE if block else None,
            "reason": (text or "news calendar unreliable") if unreliable else "", "warn": unreliable and pol == "warn"}


def block_reason(name, news_status):
    """Reason text when this market must not get a CONFIRMED because the calendar cannot be trusted, else None."""
    a = assess(name, news_status)
    return a["reason"] if a["block"] else None


# ----- unified engine bridge: ict_alerts sets it every cycle, the unified final gate reads it -----
UNRELIABLE = {}                                                    # canonical market -> reason ('' / missing = calendar reliable or not enforced)


def set_for(market, name, news_status):
    try:
        import markets
        key = markets.canonical(str(market))
    except Exception:                                              # noqa: BLE001
        key = str(market).strip().upper()
    why = block_reason(name, news_status)
    if why:
        UNRELIABLE[key] = why
    else:
        UNRELIABLE.pop(key, None)
    return why
