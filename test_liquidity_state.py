"""Liquidity sweep states (phase D). Candles are INVENTED (logic only, not market evidence)."""
from datetime import datetime, timezone

import liquidity_state as ls

T0 = 1_800_000_000


def mk(seq, step=900):
    return [{"time": datetime.fromtimestamp(T0 + i * step, tz=timezone.utc), "open": o, "high": h, "low": l, "close": c, "volume": 100.0} for i, (o, h, l, c) in enumerate(seq)]


def leg(a, b, n, w=0.5):
    out = []
    for i in range(n):
        o, c = a + (b - a) * i / n, a + (b - a) * (i + 1) / n
        out.append((o, max(o, c) + w / 2, min(o, c) - w / 2, c))
    return out


def base():
    s = leg(100, 100.5, 40)
    s += leg(100.5, 103, 8) + leg(103, 101.8, 6) + leg(101.8, 104.2, 8) + leg(104.2, 102.8, 6) + leg(102.8, 105.0, 8) + leg(105.0, 103.4, 6) + leg(103.4, 105.0, 6)
    return s


SWEEP = (104.7, 105.9, 104.2, 104.3)                                        # wick through the high, close back inside
DISP = [(104.3, 104.4, 102.6, 102.8), (102.8, 103.0, 101.4, 101.6), (101.6, 101.9, 100.9, 101.2)]


def mirror(seq):
    return [(200 - o, 200 - l, 200 - h, 200 - c) for o, h, l, c in seq]


def best(bars):
    r = ls.analyse("XAUUSD", bars)
    assert r["status"] == "OK"
    return r


def test_level_taken_reclaimed_rejected_displaced_and_broken_is_a_confirmed_sweep():
    r = best(mk(base() + [SWEEP] + DISP))
    s = r["best"]
    assert s["state"] == "SWEEP_CONFIRMED" and s["side"] == "sell" and all(s["checks"].values()) and s["missing"] == []


def test_the_mirror_image_is_a_confirmed_buy_side_sweep():
    r = best(mk(mirror(base() + [SWEEP] + DISP)))
    s = r["best"]
    assert s["state"] == "SWEEP_CONFIRMED" and s["side"] == "buy" and s["type"] == "SSL"


LV = {"name": "EQH", "type": "BSL", "price": 105.0, "scope": "internal"}


def cls(extra, lv=LV, sweep=SWEEP):
    import indicators_quant as iq
    bars = mk(base() + [sweep] + extra)
    return ls.classify(bars, lv, len(base()), iq.atr14(bars))


def test_wick_through_the_level_without_displacement_or_structure_is_only_taken():
    s = cls([(104.3, 104.6, 104.0, 104.3)] * 2)
    assert s["state"] == "LIQUIDITY_TAKEN" and "displacement" in s["missing"] and "structure" in s["missing"] and s["checks"]["reclaim"]


def test_the_injected_level_is_confirmed_only_when_all_four_confirmations_exist():
    s = cls(DISP)
    assert s["state"] == "SWEEP_CONFIRMED" and all(s["checks"].values())


def test_confirmations_that_never_complete_become_a_failed_sweep():
    s = cls([(104.3, 104.6, 104.0, 104.3)] * (ls.CONFIRM_BARS + 3))
    assert s["state"] == "SWEEP_FAILED" and "never completed" in s["reason"]


def test_price_still_beyond_the_level_waits_for_the_reclaim_close():
    s = cls([], sweep=(104.8, 105.9, 104.7, 105.6))
    assert s["state"] == "RECLAIM_PENDING" and s["missing"] == ["reclaim close"] and not s["checks"]["reclaim"]


def test_two_closes_well_beyond_the_level_is_acceptance_not_a_sweep():
    s = cls([(105.6, 106.3, 105.5, 106.2)], sweep=(104.8, 105.9, 104.7, 105.6))
    assert s["state"] == "SWEEP_FAILED" and "acceptance" in s["reason"]


def test_no_reclaim_inside_the_window_fails():
    s = cls([(105.6, 105.9, 105.4, 105.7)] * (ls.RECLAIM_BARS + 1), sweep=(104.8, 105.9, 104.7, 105.4))
    assert s["state"] == "SWEEP_FAILED"


def test_overrun_smaller_than_the_minimum_cannot_confirm():
    s = cls(DISP, sweep=(104.7, 105.01, 104.2, 104.3))
    assert s["overrun_atr"] < ls.MIN_OVERRUN_ATR and s["state"] != "SWEEP_CONFIRMED"


def test_a_future_candle_never_changes_the_state_computed_on_the_closed_prefix():
    import indicators_quant as iq
    bars = mk(base() + [SWEEP] + DISP)
    k = len(base())
    prefix = bars[: k + 1]                                                  # up to and including the sweep candle
    a = ls.classify(prefix, LV, k, iq.atr14(prefix))
    assert a == ls.classify(list(prefix), LV, k, iq.atr14(prefix)) and a["state"] == "LIQUIDITY_TAKEN"
    assert ls.classify(bars, LV, k, iq.atr14(bars))["state"] == "SWEEP_CONFIRMED"           # the displacement + CHoCH only exist later


def test_the_sell_side_level_is_mirrored_for_a_buy_side_sweep():
    import indicators_quant as iq
    bars = mk(mirror(base() + [SWEEP] + DISP))
    lv = {"name": "EQL", "type": "SSL", "price": 95.0, "scope": "internal"}
    s = ls.classify(bars, lv, len(base()), iq.atr14(bars))
    assert s["state"] == "SWEEP_CONFIRMED" and s["side"] == "buy"


def test_few_candles_and_garbage_are_unverified_and_never_raise():
    assert ls.analyse("XAUUSD", mk(base())[:20])["status"] == "UNVERIFIED"
    assert ls.analyse("XAUUSD", None)["status"] == "UNVERIFIED"
    assert ls.analyse("XAUUSD", [{"bad": 1}] * 80)["status"] == "UNVERIFIED"


def test_overrun_smaller_than_the_minimum_cannot_confirm():
    tiny = (104.7, 105.01, 104.2, 104.3)
    s = best(mk(base() + [tiny] + DISP))["best"]
    assert s["state"] != "SWEEP_CONFIRMED" or s["overrun_atr"] >= ls.MIN_OVERRUN_ATR
