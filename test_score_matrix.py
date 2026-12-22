import unified_engine as ue
from test_unified_confirm import BUY, NOW, go


def test_default_model_is_the_matrix_and_legacy_is_a_switch(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)
    assert ue.score_model() == "quant" and ue.setup_min() == 65
    monkeypatch.setenv("SCORE_MODEL", "matrix")
    assert ue.score_model() == "matrix"
    monkeypatch.setenv("SCORE_MODEL", "legacy")
    assert ue.score_model() == "legacy" and ue.setup_min() == ue.SETUP_MIN


def test_matrix_replaces_the_score_and_records_the_legacy_one(monkeypatch):
    monkeypatch.setenv("SCALPER_ROLE", "required")                       # these assertions are about the old module-weighted arithmetic; the context role has test_scalper_context.py
    monkeypatch.setenv("SCORE_MODEL", "matrix")
    go(BUY, direction="long")
    r = ue.decide("XAUUSD", NOW)
    assert "matrix" in r and set(r["matrix"]) == {"htf", "kill_zone", "sweep", "structure", "momentum", "clear_path"}
    assert r["score"] == float(sum(r["matrix"].values())) and "legacy_score" in r


def test_bands_confirmed_at_80_setup_65_to_79_ignored_below(monkeypatch):
    monkeypatch.setenv("SCALPER_ROLE", "required")                       # these assertions are about the old module-weighted arithmetic; the context role has test_scalper_context.py
    import protocol_grading as pg
    monkeypatch.setenv("SCORE_MODEL", "matrix")
    go(BUY, direction="long")
    for total, want_confirmed, want_setup in ((82, True, False), (80, True, False), (72, False, True), (65, False, True), (64, False, False)):
        monkeypatch.setattr(pg, "matrix_score", lambda m, n, t=total: {"total": t, "parts": {"htf": 25, "kill_zone": 15, "sweep": 20, "structure": 20, "momentum": 0, "clear_path": 0}, "grade": "x"})
        r = ue.decide("XAUUSD", NOW)
        assert r["decision"].startswith("CONFIRMED") is want_confirmed, total
        assert bool(r.get("setup")) is want_setup, total
