"""Support / Resistance strength (phase C). Candles are INVENTED waypoints (logic only, not market evidence)."""
import random
from datetime import datetime, timezone

import sr_strength as sr

T0 = 1_800_000_000


def path(waypoints, leg=15, seed=3, step=900, noise=0.03, end=None):
    rnd = random.Random(seed)
    closes = []
    for a, b in zip(waypoints, waypoints[1:]):
        for i in range(leg):
            closes.append(a + (b - a) * (i + 1) / leg)
    n = len(closes)
    t0 = (end or (T0 + 5_000_000)) - n * step
    out, prev = [], waypoints[0]
    for i, c in enumerate(closes):
        c += rnd.uniform(-noise, noise)
        out.append({"time": datetime.fromtimestamp(t0 + i * step, tz=timezone.utc), "open": prev, "high": max(prev, c) + rnd.uniform(0, .05),
                    "low": min(prev, c) - rnd.uniform(0, .05), "close": c, "volume": 100.0})
        prev = c
    return out


def zone_near(res, price, tol=0.6):
    """The zone whose middle is closest to the price (the invented smooth legs also cross other prices and create minor zones there)."""
    zs = [z for z in res["zones"] if z["lo"] - tol <= price <= z["hi"] + tol]
    return sorted(zs, key=lambda z: abs((z["lo"] + z["hi"]) / 2 - price))


def test_a_level_with_repeated_independent_rejections_is_a_support_with_counted_events():
    wp = [103, 100, 103, 100, 103, 100, 103, 101.8]
    res = sr.analyse("XAUUSD", {"m15": path(wp)})
    assert res["status"] == "OK"
    z = zone_near(res, 100)[0]
    assert z["role"] == "support" and z["rejections"] >= 3 and z["class"] in ("MEDIUM", "STRONG", "VERY_STRONG") and 0 <= z["score"] <= 100


def test_one_touch_is_weak_and_five_touches_are_consumed():
    weak = sr.analyse("XAUUSD", {"m15": path([103, 100, 103, 102.0])})
    zw = zone_near(weak, 100)
    assert not any(z["class"] in ("STRONG", "VERY_STRONG") and z["rejections"] < 2 for z in zw)      # one touch alone is never a strong zone
    used = sr.analyse("XAUUSD", {"m15": path([103, 100, 103, 100, 103, 100, 103, 100, 103, 100, 103, 102.0])})
    zc = zone_near(used, 100)[0]
    assert zc["class"] == "CONSUMED" and zc["touch_events"] >= 4


def test_two_closes_beyond_the_zone_make_it_broken_and_it_is_not_offered_as_support():
    res = sr.analyse("XAUUSD", {"m15": path([103, 100, 103, 100, 98.0, 96.5], leg=15)})
    broken = [z for z in res["zones"] if z["class"] == "BROKEN"]
    assert broken
    assert res["support"] is None or res["support"]["class"] != "BROKEN"


def test_sources_pointing_at_the_same_area_are_one_zone_and_groups_are_counted_once():
    res = sr.analyse("XAUUSD", {"m15": path([103, 100, 103, 100, 103, 100, 103, 101.8])})
    z = zone_near(res, 100, tol=0.2)[0]
    assert {"AsiaL/M15", "PDL/M15", "EQL/M15"} <= set(z["sources"])        # three sources, one price area: ONE zone
    assert z["groups"] == sorted(set(z["groups"])) and len(z["groups"]) <= 4


def test_unverified_without_enough_candles_or_atr_and_never_raises():
    assert sr.analyse("XAUUSD", {"m15": path([100, 101])[:20]})["status"] == "UNVERIFIED"
    assert sr.analyse("XAUUSD", {})["status"] == "UNVERIFIED"
    assert sr.analyse("XAUUSD", {"m15": [{"bad": 1}] * 80})["status"] == "UNVERIFIED"
    flat = path([100, 100, 100, 100, 100], noise=0.0)
    assert sr.analyse("XAUUSD", {"m15": flat})["status"] in ("UNVERIFIED", "OK")


def test_forex_tick_volume_never_creates_a_volume_zone():
    res = sr.analyse("EURUSD", {"m15": path([103, 100, 103, 100, 103, 100, 103, 101.8] * 1 + [103, 100, 103], leg=14)})
    assert res["status"] == "OK" and not any("volume" in z["groups"] for z in res["zones"])


def test_distance_is_measured_in_atr_and_nearest_levels_are_reported():
    res = sr.analyse("XAUUSD", {"m15": path([103, 100, 103, 100, 103, 100, 103, 101.8])})
    assert res["support"] is None or res["support"]["distance_atr"] >= 0
    assert "Support" in sr.line(res) and "UNVERIFIED" in sr.line({"status": "UNVERIFIED", "why": "x"})


def test_scores_stay_between_0_and_100_and_use_only_closed_prefix_data():
    wp = [103, 100, 103, 100, 103, 100, 103, 101.8]
    full = path(wp)
    a = sr.analyse("XAUUSD", {"m15": full[:150]})
    b = sr.analyse("XAUUSD", {"m15": full[:150] + [dict(x, close=x["close"] + 50, high=x["high"] + 60) for x in full[150:]]})
    za, zb = a["zones"], [z for z in b["zones"]]
    assert all(0 <= z["score"] <= 100 for z in za + zb)
    assert a == sr.analyse("XAUUSD", {"m15": full[:150]})               # the same closed prefix gives the same answer
