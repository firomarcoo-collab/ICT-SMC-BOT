"""Per-market specifications (XAUUSD, NAS100, US30, BTCUSD) read from markets.json.

Nothing about a broker symbol is assumed: contract size, tick size, tick value, lot limits,
spread and commission stay empty (null) until you copy them from the MT5 symbol
specification. A market whose required fields are missing is "unverified", and the system
then refuses to compute a lot size instead of guessing.

Check the state with:   python markets.py
"""
import json
import math
import os
from dataclasses import dataclass, field, fields

DEFAULT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "markets.json")

# fields that must be filled (from MT5 > symbol > Specification) before a lot is computed
REQUIRED = ("broker_symbol", "product_type", "contract_size", "tick_size", "tick_value",
            "volume_min", "volume_step", "volume_max", "spread", "commission_per_lot")
PRODUCT_TYPES = ("spot_cfd", "futures_cfd", "crypto_cfd", "index_cfd", "other")


@dataclass
class MarketSpec:
    name: str                       # internal key: XAUUSD, NAS100, US30, BTCUSD
    feed_symbol: str                # key used by ict_alerts.INSTRUMENTS (free data feed)
    broker_symbol: str = None       # exact name in your MT5 (e.g. "XAUUSD", "NAS100", "USTEC")
    product_type: str = None        # one of PRODUCT_TYPES, as stated by the broker
    contract_size: float = None     # units per 1.00 lot
    tick_size: float = None         # smallest price step
    tick_value: float = None        # account-currency profit per tick per 1.00 lot
    volume_min: float = None
    volume_step: float = None
    volume_max: float = None
    spread: float = None            # typical spread in PRICE units (not points)
    commission_per_lot: float = None  # account currency, round turn, per 1.00 lot (0 if none)
    risk_percent: float = 0.25      # per-market defaults, edit in markets.json
    min_rr: float = 2.0
    notes: str = ""

    def missing(self):
        return [f for f in REQUIRED if getattr(self, f) is None]

    def verified(self):
        return not self.missing() and self.product_type in PRODUCT_TYPES


DEFAULTS = {
    "XAUUSD": MarketSpec("XAUUSD", "XAUUSD"),
    "NAS100": MarketSpec("NAS100", "US100"),
    "US30": MarketSpec("US30", "US30"),
    "BTCUSD": MarketSpec("BTCUSD", "BTCUSD"),
    "EURUSD": MarketSpec("EURUSD", "EURUSD"),
    "GBPJPY": MarketSpec("GBPJPY", "GBPJPY"),
    "GBPUSD": MarketSpec("GBPUSD", "GBPUSD"),
    "USDJPY": MarketSpec("USDJPY", "USDJPY"),
    "DAX40": MarketSpec("DAX40", "DAX40"),      # your broker may call it GER40, DE40, DE30... enter it with set_spec.py
    "JPYGBP": MarketSpec("JPYGBP", "JPYGBP"),   # rarely listed by brokers: only used if your MT5 has it
}
ALIASES = {"US100": "NAS100", "USTEC": "NAS100", "NDX": "NAS100",
           "DJ30": "US30", "DOW": "US30", "GOLD": "XAUUSD",
           "GER40": "DAX40", "DE40": "DAX40", "GER30": "DAX40", "DE30": "DAX40", "DAX": "DAX40"}


FOREX = ("EURUSD", "GBPJPY", "JPYGBP", "GBPUSD", "USDJPY")


def pip_size(name):
    """Price size of one pip for a forex pair: 0.01 when the quote currency is JPY, else 0.0001.
    None for non-forex markets (gold, indices, crypto), which have no pip."""
    c = name.strip().upper()
    if c not in FOREX:
        return None
    return 0.01 if c.endswith("JPY") else 0.0001


BROKER_SUFFIXES = (".M", ".PRO", ".RAW", ".ECN", ".C", ".A", ".R", ".I", ".STD", "#", "_M", "-M")


def strip_broker_suffix(name):
    """XAUUSD.m / EURUSD.pro / XAUUSDm / NAS100# -> the plain symbol. A bare trailing M or C is removed only when what is left is a known market,
    so an unknown symbol is never cut by mistake."""
    n = name.strip().upper()
    for s in BROKER_SUFFIXES:
        if n.endswith(s) and len(n) > len(s):
            return n[: -len(s)]
    if len(n) > 4 and n[-1] in ("M", "C") and (n[:-1] in DEFAULTS or n[:-1] in ALIASES):
        return n[:-1]
    return n


def canonical(name):
    name = strip_broker_suffix(name)
    return ALIASES.get(name, name)


def feed_name(name):
    """Name used by the data feed / alerts (NAS100 and USTEC give US100)."""
    c = canonical(name)
    return DEFAULTS[c].feed_symbol if c in DEFAULTS else name.strip().upper()


def load_markets(path=DEFAULT_FILE):
    """Returns {name: MarketSpec}. Unknown keys in the file are ignored; bad numbers raise."""
    out = {k: MarketSpec(**{f.name: getattr(v, f.name) for f in fields(v)}) for k, v in DEFAULTS.items()}
    try:
        with open(path) as f:
            data = json.load(f)
    except FileNotFoundError:
        return out
    known = {f.name for f in fields(MarketSpec)}
    for key, values in data.items():
        key = canonical(key)
        if key not in out or not isinstance(values, dict):
            continue
        for k, v in values.items():
            if k in known and k not in ("name", "feed_symbol"):
                if v is not None and k not in ("broker_symbol", "product_type", "notes"):
                    v = float(v)
                setattr(out[key], k, v)
    return out


def loss_per_lot(spec, distance):
    """Account-currency loss per 1.00 lot when price moves `distance` against the trade."""
    return distance / spec.tick_size * spec.tick_value


def lot_for_risk(spec, balance, risk_percent, entry, sl):
    """Returns (lot, money_at_risk, reason). lot is 0 with a reason when it cannot be sized.
    The lot is rounded DOWN to the broker's volume step, never up."""
    if not spec.verified():
        return 0.0, 0.0, f"specs not verified (missing: {', '.join(spec.missing()) or 'product_type'})"
    distance = abs(entry - sl)
    if balance <= 0 or distance <= 0:
        return 0.0, 0.0, "balance or stop distance is zero"
    money = balance * risk_percent / 100.0
    raw = money / loss_per_lot(spec, distance)
    lot = math.floor(raw / spec.volume_step + 1e-9) * spec.volume_step
    lot = round(min(lot, spec.volume_max), 8)
    if lot < spec.volume_min:
        need = spec.volume_min * loss_per_lot(spec, distance) / balance * 100
        return 0.0, money, f"stop too wide: the minimum lot would risk {need:.2f}% (limit {risk_percent}%)"
    return lot, money, ""


def cost_in_price(spec):
    """Spread plus round-turn commission, expressed in price units; None when unknown."""
    if spec.spread is None or spec.commission_per_lot is None or not spec.verified():
        return None
    return spec.spread + spec.commission_per_lot / (spec.tick_value / spec.tick_size)


def status_table(markets):
    lines = []
    for name in ("XAUUSD", "NAS100", "US30", "BTCUSD"):
        m = markets[name]
        if m.verified():
            lines.append(f"{name}: verified ({m.broker_symbol}, {m.product_type})")
        else:
            lines.append(f"{name}: NOT verified, missing: {', '.join(m.missing())}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(status_table(load_markets()))


CRYPTO = ("BTCUSD", "ETHUSD", "BTCUSDT", "ETHUSDT", "SOLUSD", "XRPUSD", "LTCUSD", "BNBUSD")


def is_crypto(name):
    n = canonical(name)
    return n in CRYPTO or n.startswith(("BTC", "ETH")) and n.endswith(("USD", "USDT"))


def weekend_closed(now_ts):
    """True from Friday 22:00 UTC to Sunday 22:00 UTC (forex, gold and index CFDs are closed; the exact broker hour moves by about an hour with
    daylight saving, so this is a conservative approximation, not a broker clock)."""
    import time as _t
    t = _t.gmtime(int(now_ts))
    wd, hr = t.tm_wday, t.tm_hour                                  # Monday = 0
    return (wd == 4 and hr >= 22) or wd == 5 or (wd == 6 and hr < 22)


def market_open(name, now_ts):
    """Crypto trades 24/7; every other market is closed during the weekend window above."""
    return True if is_crypto(name) else not weekend_closed(now_ts)
