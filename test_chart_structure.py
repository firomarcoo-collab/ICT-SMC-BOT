from datetime import datetime, timedelta, timezone

import chart_structure as cs
import protocol_grading as pg
from test_indicators_quant import mk


def wave(points, per=6):
    """Closes that move linearly between the given turning points."""
    out = []
    for a, b in zip(points, points[1:]):
        out += [a + (b - a) * k / per for k in range(per)]
    out.append(points[-1])
    return out


UP = wave([100, 110, 104, 116, 108, 122, 114, 128])


def test_zigzag_alternates_and_finds_the_turns():
    bars = mk(UP, spread=0.4)
    pv = cs.zigzag(bars, atr=2.0, mult=1.5)
    kinds = [p["kind"] for p in pv]
    assert len(pv) >= 5 and all(a != b for a, b in zip(kinds, kinds[1:]))
    assert max(p["price"] for p in pv if p["kind"] == "high") >= 127
    assert cs.zigzag(bars[:3], atr=2.0) == [] and cs.zigzag(bars, atr=None)[:0] == []


def test_structure_up_trend_bos_and_choch():
    bars = mk(UP + [131.0], spread=0.4)
    s = cs.structure(bars, atr=2.0)
    assert s and s["trend"] == "up" and s["event"] == "BOS" and s["direction"] == "up"
    down = mk(UP + [103.0], spread=0.4)
    s2 = cs.structure(down, atr=2.0)
    assert s2["event"] == "CHoCH" and s2["direction"] == "down"
    assert cs.structure(mk([100] * 5), atr=2.0) is None


def test_liquidity_pools_eqh_eql_and_room():
    eq = wave([100, 110, 102, 110.1, 101.8, 109.95, 105])
    bars = mk(eq, spread=0.4)
    lv = cs.liquidity_levels(bars, atr=2.0)
    assert any(l["kind"] == "EQH" and 109.5 <= l["price"] <= 110.6 and l["touches"] >= 3 and l["strength"] == "strong" for l in lv)
    assert any(l["kind"] == "EQL" for l in lv)
    br = cs.barrier_room(lv, "buy", 105.0, 103.0)
    assert br["level"]["kind"] == "EQH" and abs(br["room"] - 2.5) < 0.4 and br["clear"] is True
    assert cs.barrier_room(lv, "buy", 109.0, 108.0)["clear"] is False            # 1 stop of room only
    assert cs.barrier_room([], "sell", 100, 101) == {"room": 99.0, "level": None, "clear": True}
    assert cs.barrier_room(lv, "buy", None, 1) is None


def test_kalman_view_supports_trend_and_flags_overextension():
    up = mk([100 + i * 0.15 for i in range(80)], spread=1.0)
    v = cs.kalman_view(up, "buy")
    assert v and v["slope"] == "up" and v["supports"] is True
    assert cs.kalman_view(up, "sell")["supports"] is False
    fast = mk([100 + i * 0.5 for i in range(80)], spread=0.6)
    assert cs.kalman_view(fast, "buy")["overextended"] is True                    # a steep run lags the filter: do not chase
    spike = mk([100.0] * 60 + [100 + i * 6 for i in range(1, 4)], spread=0.5)
    assert cs.kalman_view(spike, "buy")["overextended"] is True
    assert cs.kalman_view(up[:10], "buy") is None


def test_absorption_view_needs_volume():
    flat = mk([100.0] * 40, vol=100.0, spread=2.0)
    flat[-1].update(volume=400.0, open=100.0, close=100.1)
    a = cs.absorption_view(flat, zone=(99, 101))
    assert a and a["absorbed"] is True and a["at_zone"] is True
    assert cs.absorption_view(mk([100.0] * 40, vol=0)) is None


def test_amd_accumulation_then_manipulation(monkeypatch):
    day = datetime(2026, 12, 16, 0, 0, tzinfo=timezone.utc)         # Amman = UTC+3
    bars = []
    def add(h_amman, mi, o, h, l, c):
        t = day + timedelta(hours=h_amman - 3, minutes=mi)
        bars.append({"time": t, "open": o, "high": h, "low": l, "close": c, "volume": 100.0})
    for k in range(20):                                              # 03:00-08:00 Amman range 99..101
        add(3 + k // 4, (k % 4) * 15, 100, 101, 99, 100)
    now_open = bars[10]["time"].timestamp() + 900
    assert cs.amd_view(bars[:11], now_open, "buy")["phase"] == "accumulation"
    add(8, 0, 100, 100.5, 98.2, 99.6)                                # sweep of the Asian low, closes back inside
    add(8, 15, 99.6, 101.5, 99.5, 101.3)                             # moves away from the trap (distribution)
    now = bars[-1]["time"].timestamp() + 900
    v = cs.amd_view(bars, now, "buy")
    assert v and v["phase"] in ("manipulation", "distribution") and v["aligned"] is True
    assert cs.amd_view(bars, now, "sell")["aligned"] is False
    assert cs.amd_view([], now, "buy") is None


def test_matrix_extra_accepts_kalman_and_signal_view_has_new_keys():
    import indicators_quant as iq
    base = {"side": "buy", "checks": {}, "trends": {}, "qx": {"adx": 10, "kalman": "supports"}, "setup": {}}
    assert pg.matrix_quant(base, 0)["parts"]["extra"] == 15
    base["qx"]["kalman"] = "against"
    assert pg.matrix_quant(base, 0)["parts"]["extra"] == 0
    v = iq.signal_view([], [], [], 0, "buy")
    assert "amd" in v and "kalman" in v
    assert "AMD aligned" not in iq.view_line({"amd": "manipulation"}) and "Kalman supports" in iq.view_line({"kalman": "supports"})
