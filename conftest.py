import pytest


@pytest.fixture(autouse=True)
def isolated_defaults(monkeypatch, tmp_path):
    """Older tests check the classic alert text (the KENAN layout has its own tests that set SIGNAL_FORMAT=kenan), and no test
    may write its alert / zone memory files into the project folder."""
    for _m in ("opportunity_history", "run_context"):         # in-process caches of the new recorders must not leak from one test (one tmp folder) to the next
        try:
            _mod = __import__(_m)
            getattr(_mod, "reset", getattr(_mod, "reset_cache", lambda: None))()
        except Exception:                                      # noqa: BLE001
            pass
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
    # every other runtime file: a test must never touch the real logs of a running bot (see the session guard at the end of this file)
    for _v, _n in (("OPP_AUDIT_FILE", "opportunity_audit.jsonl"), ("APP_SNAPSHOT_FILE", "app_snapshot.json"), ("STATE_FILE", "signals_state.json"),
                   ("RESULTS_FILE", "results.csv"), ("INVESTING_CACHE_FILE", "investing_news_cache.json"), ("OFFSETS_FILE", "offsets.json"),
                   ("REVIEW_FILE", "ai_review.json"), ("ALERTS_STATE_FILE", "alerts_state.json"), ("DECISIONS_FILE", "decisions.csv"),
                   ("REJECTIONS_FILE", "rejections.log"), ("ZONE_SEEN_FILE", "zone_seen.json"), ("XAUUSD_TRIAL_FILE", "xauusd_trial.jsonl"), ("EVIDENCE_LEDGER_FILE", "evidence_ledger.jsonl"), ("MARKET_STATUS_FILE", "market_status.json"), ("MARKET_CALENDAR_FILE", "market_calendar.json"), ("FEED_GUARD_FILE", "feed_guard.json"), ("FEED_GUARD_LOG", "feed_guard.jsonl"), ("PERF_STATE_FILE", "perf_state.json"), ("PERF_METRICS_FILE", "perf_metrics.jsonl"), ("BTC_STATE_FILE", "btc_state.json"), ("BTC_LOG_FILE", "btc_log.jsonl"), ("TARGET_PLAN_LOG", "target_plan.jsonl"), ("RUN_CONTEXT_FILE", "run_context.jsonl"), ("OPP_HISTORY_FILE", "opportunity_history.jsonl"), ("MANUAL_TRADES_FILE", "manual_trades.jsonl"), ("WEIGHT_PROPOSALS_FILE", "weight_proposals.jsonl")):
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


# ---- session guard: pytest must leave the real runtime files of the project folder exactly as they were -------------------------------
import glob
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_RUNTIME = ["*.jsonl", "*_state.json", "state*.json", "app_snapshot.json", "results.csv", "journal.csv", "decisions.csv", "rejections.log", "offsets.json",
            "zone_seen.json", "alerts_state.json", "signals_state.json", "adaptive_weights.json", "investing_news_cache.json", "signal_manager.json", "feed_guard.json", "perf_state.json", "btc_state.json"]
_TRACKED = {"markets.json"}                                     # configuration shipped with the repo, not a runtime file


def _runtime_stamp():
    out = {}
    for pat in _RUNTIME:
        for f in glob.glob(os.path.join(_HERE, pat)):
            if os.path.basename(f) not in _TRACKED and os.path.isfile(f):
                st = os.stat(f)
                out[f] = (st.st_size, st.st_mtime_ns)
    return out


_BEFORE = {}


def pytest_sessionstart(session):
    _BEFORE.clear()
    _BEFORE.update(_runtime_stamp())


def pytest_sessionfinish(session, exitstatus):
    after = _runtime_stamp()
    touched = sorted(os.path.basename(f) for f in set(after) | set(_BEFORE) if after.get(f) != _BEFORE.get(f))
    if touched and not os.environ.get("ALLOW_RUNTIME_WRITES"):
        print("\nRUNTIME FILES TOUCHED BY THE TESTS: " + ", ".join(touched))
        session.exitstatus = 1
