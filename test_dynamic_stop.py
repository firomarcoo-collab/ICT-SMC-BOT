import pytest
import stop_engine as se


def test_default_buffer_is_a_quarter_atr_plus_spread(monkeypatch):
    monkeypatch.delenv("STOP_ATR_MULT", raising=False)
    assert se.hard_sl("buy", 2000.0, 4.0, 0.3, se.AssetClass.GOLD) == pytest.approx(2000 - 1.0 - 0.3)
    assert se.hard_sl("sell", 1.1000, 0.0010, 0.0001, se.AssetClass.FOREX_MAJOR) == pytest.approx(1.1000 + 0.00025 + 0.0001)


def test_legacy_and_override(monkeypatch):
    monkeypatch.setenv("STOP_ATR_MULT", "legacy")
    assert se.hard_sl("buy", 2000.0, 4.0, 0.3, se.AssetClass.GOLD) == pytest.approx(2000 - 2.8 - 0.3)
    monkeypatch.setenv("STOP_ATR_MULT", "0.4")
    assert se.hard_sl("buy", 2000.0, 4.0, 0.0, se.AssetClass.GOLD) == pytest.approx(2000 - 1.6)
    monkeypatch.setenv("STOP_ATR_MULT", "bad")
    assert se.atr_mult(se.AssetClass.GOLD) == 0.25
