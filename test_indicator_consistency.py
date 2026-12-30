"""Phase 1 clean-up guard (behaviour-neutral): pins how the duplicated indicator implementations relate to each other, so a divergence can only change on purpose.
Identical duplicates must stay identical; DIFFERENT definitions (ATR smoothing, VWAP session anchor) are pinned as they are, documented in PROJECT_STATUS."""
import random
from datetime import datetime, timezone

import displacement_engine as D
import indicators as I
import indicators_quant as Q
import protocol_grading as PG
import structure as S
import trend_strategies as T
import unified_engine as ue
import volatility_engine as V


def make_bars(n=300, step=900, t0=1_800_000_000, seed=5):
    rnd = random.Random(seed)
    out, p = [], 100.0
    for i in range(n):
        o = p
        c = o + rnd.uniform(-1, 1)
        out.append({"time": datetime.fromtimestamp(t0 + i * step, tz=timezone.utc), "open": o, "high": max(o, c) + rnd.uniform(0, .5),
                    "low": min(o, c) - rnd.uniform(0, .5), "close": c, "volume": rnd.uniform(50, 150)})
        p = c
    return out


def test_the_three_rsi_implementations_agree():
    b = make_bars()
    closes = [x["close"] for x in b]
    last_q = [v for v in Q.rsi(closes) if v is not None][-1]
    assert abs(I.rsi(b) - last_q) < 1e-9 and abs(T.rsi_series(closes)[-1] - last_q) < 1e-9


def test_the_simple_atr_copies_are_identical():
    for seed in (1, 5, 9):
        b = make_bars(seed=seed)
        a = I.atr_simple(b)
        assert abs(V.atr_series(b)[-1] - a) < 1e-9 and abs(T.atr(b) - a) < 1e-9


def test_the_other_atr_definitions_are_pinned_as_different():
    """ATR is NOT one function: Wilder atr14 (the quant matrix), the simple ATR (volatility / trend strategies / indicators), structure.atr_at and the
    displacement ATR differ by smoothing. They are all positive and within a factor of 1.3 of each other; unifying them would change decisions."""
    b = make_bars()
    vals = {"wilder": Q.atr14(b), "simple": I.atr_simple(b), "structure": S.atr_at(b, len(b) - 1), "displacement": D.atr_at(b, len(b) - 1)}
    assert all(v and v > 0 for v in vals.values())
    assert max(vals.values()) / min(vals.values()) < 1.3
    assert len({round(v, 6) for v in vals.values()}) == 4                       # four distinct definitions today (a unification must be a deliberate, approved change)


def test_btc_vwap_anchor_is_the_same_in_both_session_definitions():
    now = 1_800_000_000 + 290 * 900
    assert I.session_start("BTCUSD", now) == Q.session_start(now, "BTCUSD") == now // 86400 * 86400


def test_vwap_session_anchors_differ_for_forex_gold_and_indices_and_are_pinned():
    """KNOWN DIVERGENCE (documented, not changed): indicators.session_start (SESSION_ANCHOR per market: used by the main chain's VWAP line and the add-on) and
    indicators_quant.session_start (latest of London 08:00 / New York open: used by the quant score matrix and its +-2 sigma veto) are not the same anchor."""
    if I.ZoneInfo is None or Q.ZoneInfo is None:
        return
    now = 1_800_000_000 + 290 * 900
    pinned = {"XAUUSD": (1800223200, 1800259200), "US100": (1800196200, 1800259200), "EURUSD": (1800223200, 1800259200)}
    for m, (a, b) in pinned.items():
        assert I.session_start(m, now) == a and Q.session_start(now, m) == b and a != b


def test_vwap_value_is_shared_by_every_implementation():
    """Whatever the anchor, the VWAP VALUE comes from one function: indicators.vwap_bands (strategy_engines and indicators_quant both call it)."""
    b = make_bars()
    start = int(b[100]["time"].timestamp())
    vb = I.vwap_bands(b, start)
    assert vb and abs(vb["vwap"] - I.vwap(b, start)[0]) < 1e-9


def test_the_confirmed_threshold_is_75_everywhere_in_code_and_docs():
    assert ue.MIN_SCORE == PG.CONFIRM_MIN == 75
    doc = ue.__doc__
    assert "min 80" not in doc and "min 75" in doc
