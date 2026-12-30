"""Adaptive learning engine: recording, minimum samples, smoothing, per-market learning, out-of-sample validation, rollback, safety."""
import adaptive_learning_engine as ale
import unified_engine as ue
from test_unified_engine import NOW, SETUP, CHECKS, vote_all, main


def sig(i, market="XAUUSD", regime="STRONG_BULL", agree=("smc", "scalper", "pulse"), side="buy"):
    ale._append(ale.signals_file(), {"type": "signal", "id": f"{market}-UNI-{side}-m{i}", "ts": 1000 + i, "market": market, "side": side, "regime": regime,
                                     "agree": list(agree), "against": [], "score": 85, "entry": 100.0, "sl": 99.0, "tp1": 101.0, "tp2": 102.0})


def res(i, outcome, market="XAUUSD", side="buy", t=None):
    ale._append(ale.signals_file(), {"type": "result", "id": f"{market}-UNI-{side}-m{i}", "ts": t or 5000 + i, "outcome": outcome,
                                     "R": 2.0 if outcome == "win" else -1.0})


def fill(n, wins, market="XAUUSD", regime="STRONG_BULL", agree=("smc", "scalper", "pulse"), start=0):
    for i in range(start, start + n):
        sig(i, market, regime, agree)
        res(i, "win" if (i - start) < wins else "loss", market)


def test_stats_use_profit_factor_expectancy_drawdown_and_confidence():
    s = ale.stats([2, -1, 2, -1, -1, 2])
    assert s["n"] == 6 and s["wins"] == 3 and s["pf"] == 2.0 and s["expectancy"] == 0.5 and s["max_dd"] == 2.0 and s["ci_low"] < s["expectancy"]
    assert ale.stats([])["n"] == 0


def test_minimum_sample_keeps_the_factor_at_one():
    f, why = ale.factor([2.0] * 29)                                  # 29 perfect trades: still below the minimum of 30
    assert f == 1.0 and "not enough" in why


def test_small_sample_is_smoothed_and_bounded():
    f, _ = ale.factor([2.0, -1.0] * 15 + [2.0] * 5)                   # n=35, clearly positive
    assert 1.0 < f <= 1.3
    f2, _ = ale.factor([2.0] * 400)                                  # an absurdly good history can never pass the upper bound
    assert f2 <= 1.3
    f3, _ = ale.factor([-1.0] * 60)
    assert f3 == 0.7                                                  # and a bad one never goes below the lower bound


def test_no_boost_when_the_gain_is_not_significant_or_the_recent_half_is_negative():
    noisy = [3.0, -1.0, -1.0, 0.0] * 9                                 # positive mean but weak statistics
    f, why = ale.factor(noisy)
    assert f == 1.0 and "no boost" in why
    decaying = [2.0] * 25 + [-1.0] * 15                               # good early, bad now
    f, why = ale.factor(decaying)
    assert f == 1.0 and "no boost" in why


def test_learning_is_market_specific():
    fill(40, 30, "XAUUSD")                                            # gold: strong
    fill(40, 8, "BTCUSD", start=100)                                  # bitcoin: weak
    c = ale.candidate(ale.closed())
    assert c["XAUUSD|STRONG_BULL|smc"] > 1.0 and c["BTCUSD|STRONG_BULL|smc"] < 1.0


def test_only_closed_signals_are_used():
    fill(10, 8)
    sig(999)                                                           # open signal, no result
    assert len(ale.closed()) == 10 and len(ale.by_key(ale.closed())[("smc", "XAUUSD", "STRONG_BULL")]) == 10


def test_result_is_written_once_and_losses_are_minus_one_r():
    sig(1)
    assert ale.record_result("m1", "loss") and not ale.record_result("m1", "loss")
    assert ale.closed()[0]["R"] == -1.0
    assert not ale.record_result("unknown", "win")
    sig(2); assert not ale.record_result("m2", "not_filled")           # unfilled / expired signals never count


def test_validation_is_out_of_sample_and_blocks_a_factor_the_test_part_contradicts():
    for i in range(60):                                                # first 70% great, last 30% terrible: the boost must not be validated
        sig(i); res(i, "win" if i < 42 else "loss", t=5000 + i)
    ok, why, cand = ale.validate(ale.closed())
    assert not ok and "out-of-sample average R" in why and "disagrees" in why


def test_validation_passes_when_the_edge_persists():
    for i in range(80):
        sig(i); res(i, "win" if i % 4 else "loss", t=5000 + i)         # 75% wins at 2R throughout
    ok, why, cand = ale.validate(ale.closed())
    assert ok and cand and all(f >= 1.0 for f in cand.values())


def test_observe_mode_never_changes_the_live_score(monkeypatch):
    for i in range(80):
        sig(i); res(i, "win" if i % 4 else "loss", t=5000 + i)
    ale.update()
    vote_all(); main(setup=dict(SETUP, trends={"h4": "up", "h1": "up", "m15": "up", "fib_leg": "up", "regime": "STRONG_BULL"}))
    r = ue.decide("XAUUSD", NOW)
    assert r["adaptive"]["mode"] == "observe" and not r["adaptive"]["applied"] and r["score"] == 100.0


def test_apply_mode_uses_only_validated_active_versions_and_cannot_cross_mandatory_rules(monkeypatch):
    monkeypatch.setenv("ADAPTIVE_MODE", "apply")
    monkeypatch.setenv("ADAPTIVE_AUTO_ACTIVATE", "1")      # these tests cover the activation path itself: activation is no longer automatic by default
    for i in range(80):
        sig(i); res(i, "win" if i % 4 else "loss", t=5000 + i)
    out = ale.update()
    assert out["validated"] and ale._load_w()["active"] == out["new_version"]
    f = ale.factors_for("XAUUSD", "STRONG_BULL")
    assert all(0.7 <= v <= 1.3 for v in f.values()) and any(v > 1.0 for v in f.values())
    # a mandatory condition missing stays WAIT whatever the factors are
    vote_all(); main(setup=dict(SETUP, trends={"h4": "up", "h1": "up", "m15": "up", "fib_leg": "up", "regime": "STRONG_BULL"}),
                      checks=dict(CHECKS, liquidity=False))
    assert ue.decide("XAUUSD", NOW)["decision"] == "WAIT"


def test_unvalidated_version_is_never_active_in_apply_mode(monkeypatch):
    monkeypatch.setenv("ADAPTIVE_MODE", "apply")
    for i in range(60):
        sig(i); res(i, "win" if i < 42 else "loss", t=5000 + i)
    out = ale.update()
    assert not out["validated"] and ale._load_w()["active"] == 0
    assert set(ale.factors_for("XAUUSD", "STRONG_BULL").values()) == {1.0}


def test_rollback_to_the_last_validated_version_when_results_get_worse(monkeypatch):
    monkeypatch.setenv("ADAPTIVE_MODE", "apply")
    monkeypatch.setenv("ADAPTIVE_AUTO_ACTIVATE", "1")      # these tests cover the activation path itself: activation is no longer automatic by default
    for i in range(80):
        sig(i); res(i, "win" if i % 4 else "loss", t=5000 + i)
    ale.update()
    d = ale._load_w()
    assert d["active"] == 1
    d["versions"][0]["activated_ts"] = 6000                            # went live at t=6000
    ale._save_w(d)
    for i in range(200, 215):                                          # 15 bad signals after activation
        sig(i); res(i, "loss", t=7000 + i)
    out = ale.update()
    assert out["rolled_back"] == 1 and ale._load_w()["active"] == 0
    assert any(r.get("event") == "rollback" for r in ale._read(ale.audit_file()))


def test_audit_log_records_every_version():
    for i in range(80):
        sig(i); res(i, "win" if i % 4 else "loss", t=5000 + i)
    ale.update()
    ev = [r["event"] for r in ale._read(ale.audit_file())]
    assert "version_created" in ev


def test_confirmed_signal_is_recorded_once_with_its_context(monkeypatch):
    monkeypatch.setenv("CONFIRM_FRESH_S", "0")
    vote_all(); main(setup=dict(SETUP, trends={"h4": "up", "h1": "up", "m15": "up", "fib_leg": "up", "regime": "STRONG_BULL"}))
    assert ue.run_market("XAUUSD", NOW)
    ue.run_market("XAUUSD", NOW + 60)
    rows = [r for r in ale._read(ale.signals_file()) if r["type"] == "signal"]
    assert len(rows) == 1 and rows[0]["regime"] == "STRONG_BULL" and set(rows[0]["agree"]) == {"smc", "scalper", "pulse"} and rows[0]["side"] == "buy"


def test_regime_detection_labels():
    flat = [{"high": 100.2, "low": 99.8, "close": 100.0, "open": 100.0, "time": i} for i in range(160)]
    assert ale.detect_regime(flat, "up", "up", 30) in ("STRONG_BULL", "LOW_VOL")
    assert ale.detect_regime(flat, "up", "down", 30) == "REVERSAL"
    assert ale.detect_regime([], "up", "up", 30) in ale.REGIMES
    spike = flat[:-1] + [{"high": 130, "low": 99, "close": 129, "open": 100, "time": 999}]
    assert ale.detect_regime(spike, "up", "up", 30) == "ABNORMAL"


def test_quality_bands_and_report_text():
    assert [ale.quality(x) for x in (65, 75, 85, 95, None)] == ["REJECT", "WAIT", "QUALIFIED SETUP", "HIGH CONFLUENCE", "NOT COMPUTED"]
    fill(12, 8)
    t = ale.summary_text(open_signals=2)
    assert "ADAPTIVE LEARNING REPORT" in t and "still open: 2" in t and "profit factor" in t and "not win probabilities" in t
    assert "Best so far" in t and "SMC Prime" in t


def test_empty_report_says_nothing_to_learn_from():
    assert "No closed signals yet" in ale.summary_text()
