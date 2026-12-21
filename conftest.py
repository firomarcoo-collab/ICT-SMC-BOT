import pytest


@pytest.fixture(autouse=True)
def isolated_defaults(monkeypatch, tmp_path):
    """Older tests check the classic alert text (the KENAN layout has its own tests that set SIGNAL_FORMAT=kenan), and no test
    may write its alert / zone memory files into the project folder."""
    monkeypatch.setenv("SIGNAL_FORMAT", "classic")
    monkeypatch.setenv("ALERT_LANG", "en")                      # the shipped default is Arabic; Arabic tests set it themselves
    monkeypatch.setenv("ALERT_TEXT_DIR", str(tmp_path / "alert_texts"))
    monkeypatch.setenv("SESSION_DIR", str(tmp_path))
    monkeypatch.setenv("SIGNAL_MANAGER_FILE", str(tmp_path / "signal_manager.json"))
    monkeypatch.setenv("UNIFIED_FILE", str(tmp_path / "unified_state.json"))
    monkeypatch.setenv("STRATEGY_SHADOW_FILE", str(tmp_path / "strategy_shadow.jsonl"))
    monkeypatch.setenv("CONCEPTS_SHADOW_FILE", str(tmp_path / "concepts_shadow.jsonl"))
    monkeypatch.setenv("STRATEGY_OUTCOMES_FILE", str(tmp_path / "strategy_outcomes.jsonl"))
    monkeypatch.setenv("UNIFIED_LOG_FILE", str(tmp_path / "unified_decisions.jsonl"))
    monkeypatch.setenv("CONFIRM_FRESH_S", "0")      # older tests use fixed old candle times; the freshness tests switch it on
    monkeypatch.setenv("MARKET_HOURS_GATE", "0")    # the weekend gate has its own tests (they switch it on)
    monkeypatch.setenv("REQUIRE_SWEEP", "0")        # older detector tests have no sweep in their data; the strict tests switch it on
    for _v, _n in (("ADAPTIVE_SIGNALS_FILE", "adaptive_signals.jsonl"), ("ADAPTIVE_WEIGHTS_FILE", "adaptive_weights.json"),
                   ("ADAPTIVE_AUDIT_FILE", "adaptive_audit.jsonl")):
        monkeypatch.setenv(_v, str(tmp_path / _n))
    monkeypatch.setenv("JOURNAL_FILE", str(tmp_path / "journal.csv"))
    monkeypatch.setenv("SHADOW_FILE", str(tmp_path / "shadow_scores.jsonl"))
    monkeypatch.setenv("KENAN_V2", "0")             # the older tests pin the pre-v2 defaults; the v2 tests set KENAN_V2=1 themselves
    monkeypatch.setenv("SCORE_MODEL", "legacy")     # the older tests pin the vote-weighted score; the matrix tests set SCORE_MODEL=matrix themselves
    monkeypatch.setenv("VOTE_DEDUPE_SCORE", "0")    # the older tests pin the full vote points; test_vote_evaluator.py switches the de-duplication on
    monkeypatch.setenv("STOP_ATR_MULT", "legacy")   # older tests pin the per-class 0.5/0.7 ATR buffer; test_dynamic_stop sets it itself
    monkeypatch.setenv("FETCH_RETRIES", "0")        # no sleeping retries in tests; test_fetch_retry sets its own
    monkeypatch.setenv("FIB_GATE", "0")             # the older detector tests do not build a Fibonacci leg; the Fibonacci tests switch it on
    import session_alerts
    monkeypatch.setattr(session_alerts, "_LOADED", False)
    import alert_classes
    import ict_alerts
    monkeypatch.setattr(alert_classes, "STATE_FILE", str(tmp_path / "alerts_state.json"))
    monkeypatch.setattr(ict_alerts, "_ALERT_STATE", None)
    monkeypatch.setattr(ict_alerts, "ZONE_SEEN_FILE", str(tmp_path / "zone_seen.json"))
    import decisions
    monkeypatch.setattr(decisions, "FILE", str(tmp_path / "decisions.csv"))
    import rejections
    monkeypatch.setattr(rejections, "FILE", str(tmp_path / "rejections.log"))
    monkeypatch.setattr(rejections, "_last", {})
