import daily_guard as dg
import journal as jn
import unified_engine as ue
from test_unified_engine import NOW, vote_all, main
from datetime import datetime, timezone

DAY = datetime.fromtimestamp(NOW, tz=timezone.utc).strftime("%Y-%m-%d")


def row(r, day=DAY):
    return {"time_utc": f"{day} 10:00", "symbol": "XAUUSD", "side": "buy", "result": "loss", "R": str(r), "mfe_r": "0", "mae_r": "1", "session": "London"}


def test_below_the_limit_is_not_tripped():
    s = dg.status([row(-1), row(-1)], NOW, risk=1.0, limit=3.0)
    assert not s["tripped"] and s["loss_pct"] == 2.0 and s["trades"] == 2


def test_limit_reached_trips():
    s = dg.status([row(-1)] * 3, NOW, risk=1.0, limit=3.0)
    assert s["tripped"] and s["loss_pct"] == 3.0


def test_wins_offset_losses_and_other_days_are_ignored():
    s = dg.status([row(-1)] * 3 + [row(2.0)] + [row(-5, "2020-01-01")], NOW, risk=1.0, limit=3.0)
    assert not s["tripped"] and s["net_r"] == -1.0 and s["trades"] == 4


def test_uses_the_risk_percent_of_the_user(monkeypatch):
    monkeypatch.setenv("RISK_PERCENT", "0.5")
    assert not dg.status([row(-1)] * 5, NOW)["tripped"]            # 5R x 0.5% = 2.5%
    assert dg.status([row(-1)] * 6, NOW)["tripped"]                # 6R x 0.5% = 3.0%


def test_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("DAILY_GUARD", "0")
    assert not dg.status([row(-1)] * 9, NOW, risk=1.0, limit=3.0)["tripped"]


def test_empty_or_bad_rows_never_trip():
    assert not dg.status([], NOW)["tripped"]
    assert not dg.status([{"time_utc": f"{DAY} 10:00", "R": "x"}], NOW)["tripped"]


def _lose(tmp_path, n):
    for _ in range(n):
        jn.append(str(tmp_path / "journal.csv"), row(-1))


def test_tripped_guard_blocks_a_confirmation_and_notifies_once(tmp_path, monkeypatch):
    monkeypatch.setenv("RISK_PERCENT", "1.0")
    _lose(tmp_path, 3)
    vote_all(); main()
    assert ue.run_market("XAUUSD", NOW) is None
    assert "daily loss limit" in ue._load()["decision"]["XAUUSD"]["reasons"][0]
    first = ue.guard_notice(NOW)
    assert first and "DAILY LOSS LIMIT" in first and "not touched" in first
    assert ue.guard_notice(NOW + 60) is None                       # once per day


def test_guard_does_not_touch_other_days_or_small_losses(tmp_path, monkeypatch):
    monkeypatch.setenv("RISK_PERCENT", "1.0")
    _lose(tmp_path, 2)
    vote_all(); main()
    a = ue.run_market("XAUUSD", NOW)
    assert a is not None and a["decision"].startswith("CONFIRMED") if "decision" in a else a is not None
    assert ue.guard_notice(NOW) is None


def test_board_shows_the_guard():
    assert "Daily guard: 0 finished trades today" in ue.board(NOW)
