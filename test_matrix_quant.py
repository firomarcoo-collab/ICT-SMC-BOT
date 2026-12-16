"""The quantitative 0-100 matrix (25/25/25/15/10) and its vetoes."""
import protocol_grading as pg
import indicators_quant as iq
import unified_engine as ue
from test_unified_confirm import BUY, NOW, go

CH = {"liquidity": True, "bos_mss": True, "fvg_ob": True, "sr": True}
QX = {"vwap_z": -1.0, "vwap_ok": True, "rvol": 1.8, "displacement": True, "adx": 28, "room": 2.0, "regime": "trend", "divergence": None, "squeeze": None}


def m(**kw):
    q = dict(QX, **kw.pop("qx", {}))
    return {"side": "buy", "checks": dict(CH, **kw.pop("checks", {})), "trends": {"h4": "up", "h1": "up"}, "qx": q, "setup": {"mode": kw.pop("mode", "continuation")}}


def test_full_marks_is_100_and_confirmed():
    r = pg.matrix_quant(m(), 0)
    assert r["total"] == 100 and r["grade"] == "CONFIRMED" and r["parts"] == {"htf_vwap": 25, "sweep_rvol": 25, "structure_disp": 25, "extra": 15, "clear_path": 10}


def test_no_volume_earns_nothing_for_rvol_but_can_still_confirm():
    r = pg.matrix_quant(m(qx={"rvol": None}), 0)
    assert r["parts"]["sweep_rvol"] == 15 and r["total"] == 100 and r["grade"] == "CONFIRMED"      # 90 of 90 reachable points, scaled
    weak = pg.matrix_quant(m(qx={"rvol": None, "displacement": False, "adx": 22}), 0)
    assert weak["total"] == round(100 * 65 / 90) == 72 and weak["grade"] == "SETUP"


def test_bands():
    assert pg.matrix_quant(m(qx={"rvol": 1.0, "displacement": False}), 0)["total"] == 80                 # exactly 80 = CONFIRMED
    r = pg.matrix_quant(m(qx={"rvol": 1.0, "displacement": False, "adx": 22}), 0)
    assert r["total"] == 65 and r["grade"] == "SETUP"
    low = pg.matrix_quant(m(checks={"liquidity": False, "bos_mss": False}, qx={"rvol": 1.0, "displacement": False, "adx": 10, "regime": "trend"}), 0)
    assert low["grade"] == "IGNORE" and low["total"] < 65


def test_vwap_sigma_block_caps_to_ignore():
    r = pg.matrix_quant(m(qx={"vwap_z": 2.4, "vwap_ok": False, "vwap_reason": "no BUY above +2 sigma"}), 0)
    assert r["total"] <= 64 and r["grade"] == "IGNORE" and r["notes"]


def test_range_regime_blocks_breakouts_but_allows_reversal_after_sweep():
    assert pg.matrix_quant(m(qx={"regime": "range", "adx": 15}), 0)["grade"] == "IGNORE"
    assert pg.matrix_quant(m(qx={"regime": "range", "adx": 15}, mode="reversal"), 0)["total"] > 64


def test_room_needs_one_and_a_half_stops():
    assert pg.matrix_quant(m(qx={"room": 1.2}), 0)["parts"]["clear_path"] == 0
    assert pg.matrix_quant(m(qx={"room": 1.5}), 0)["parts"]["clear_path"] == 10


def test_extra_any_of_three():
    assert pg.matrix_quant(m(qx={"adx": 20, "divergence": "bullish"}), 0)["parts"]["extra"] == 15
    assert pg.matrix_quant(m(qx={"adx": 20, "squeeze": "fired"}), 0)["parts"]["extra"] == 15
    assert pg.matrix_quant(m(qx={"adx": 20, "squeeze": "on"}), 0)["parts"]["extra"] == 0


def test_h1_room_and_view_line_and_displacement():
    from test_indicators_quant import mk
    h1 = mk([100, 101, 102, 105, 103, 101, 100, 101, 102, 103], step=60)
    assert iq.h1_room(h1, "buy", 102.0, 100.0) is not None
    assert iq.h1_room(h1, "buy", 102.0, 102.0) is None
    bars = mk([100] * 30)
    bars.append({**bars[-1], "open": 100, "close": 110, "high": 110, "low": 100})
    assert iq.recent_displacement(bars, "buy", 1.0) is True and iq.recent_displacement(bars, "sell", 1.0) is False
    line = iq.view_line({"rvol": 1.8, "adx": 28, "vwap_zone": "discount"})
    assert line == "RVOL: 1.8x | ADX: 28 | VWAP: Discount"
    assert "n/a" in iq.view_line({})  or iq.view_line(None) == "Quant: n/a"


def test_engine_uses_the_quant_matrix_by_default(monkeypatch):
    monkeypatch.setenv("SCORE_MODEL", "quant")
    go(BUY, direction="long")
    r = ue.decide("XAUUSD", NOW)
    assert set(r["matrix"]) == {"htf_vwap", "sweep_rvol", "structure_disp", "extra", "clear_path"} and "legacy_score" in r
