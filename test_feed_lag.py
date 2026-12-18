"""Yahoo futures feeds run ~10 minutes behind: US100 / US30 must still be scanned and able to confirm, with a visible delay warning."""
import ict_alerts as ia
import unified_engine as ue


def test_default_lag_only_for_yahoo_futures(monkeypatch):
    for k in ("FEED_LAG_MIN", "FEED_LAG_MIN_US100"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setitem(ia.INSTRUMENTS["US100"], "id", "NQ=F")
    monkeypatch.setitem(ia.INSTRUMENTS["US30"], "id", "^DJI")
    assert ia.feed_lag_sec("US100") == 12 * 60
    assert ia.feed_lag_sec("US30") == 0                    # cash index: strict
    assert ia.feed_lag_sec("BTCUSD") == 0                  # Binance: strict


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("FEED_LAG_MIN", "3")
    assert ia.feed_lag_sec("BTCUSD") == 180
    monkeypatch.setenv("FEED_LAG_MIN_BTCUSD", "0")
    assert ia.feed_lag_sec("BTCUSD") == 0
    monkeypatch.setenv("FEED_LAG_MIN_BTCUSD", "bad")
    assert ia.feed_lag_sec("BTCUSD") == 180


def test_confirmation_window_grows_with_the_lag(monkeypatch):
    monkeypatch.delenv("CONFIRM_FRESH_S", raising=False)
    monkeypatch.setattr(ue, "FEED_LAG", {})
    assert ue.fresh_limit("US100") == 420 and ue.fresh_limit() == 420
    ue.FEED_LAG[ue._canon("US100")] = 720
    assert ue.fresh_limit("US100") == 1140 and ue.fresh_limit("XAUUSD") == 420
    monkeypatch.setenv("CONFIRM_FRESH_S", "0")                # check switched off stays off
    assert ue.fresh_limit("US100") == 0
