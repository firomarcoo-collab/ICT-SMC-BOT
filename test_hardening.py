"""Pre-trial hardening: TP_DYNAMIC floor, feed_guard log de-duplication / safe rotation, damaged-log tolerance, defaults (every enforce mode closed)."""
import json
import os
import random

import pytest

import adaptive_learning_engine as ale
import adaptive_proposals as ap
import feed_guard as fg
import opportunities
import opportunity_history as oh
import performance_report as pr
import run_context as rc
import safe_io
import selective as sl
import target_engine as te
import unified_engine as ue
from test_selective import CFG, NOW, scenario
from test_unified_engine import CHECKS, NOW as UNOW, SETUP, vote_all, main

T = 1_800_000_000


# ---------------- 1. TP_DYNAMIC never offered below the floor ----------------

def lv(price):
    return [{"name": "EQH", "price": price, "tf": "H1", "scope": "internal"}]


def plan_with(monkeypatch, level, entry=100.0, sl_=99.0, tp=102.0, atr=1.0, spread=None):
    monkeypatch.setattr(te, "opposing_liquidity", lambda *a, **k: lv(level))
    return te.plan("XAUUSD", "buy", entry, sl_, tp, atr, spread, [], [])


def test_dynamic_target_that_meets_the_floor_is_offered(monkeypatch):
    p = plan_with(monkeypatch, 103.0)
    assert p["tp_dynamic"] is not None and p["rr_dynamic"] >= te.min_rr() and p["tp_dynamic"] > 102.0 and p["tp_dynamic_rejected"] is None


def test_boundary_exactly_at_the_floor_is_accepted(monkeypatch):
    p = plan_with(monkeypatch, 102.1, tp=101.5)                               # current 1.5R; candidate 2.1R minus the 0.1 ATR buffer = exactly 2.0R
    assert p["tp_dynamic"] is not None and abs(p["rr_dynamic"] - 2.0) < 0.011


def test_candidate_that_falls_under_the_floor_after_the_buffer_is_rejected_and_the_original_is_kept(monkeypatch):
    p = plan_with(monkeypatch, 102.05)                                        # 2.05R before the buffer, 1.95R after it
    assert p["tp_dynamic"] is None and p["rr_dynamic"] is None and p["tp_current"] == 102.0
    assert p["tp_dynamic_rejected"]["r"] < te.min_rr() and any(n.startswith("TP_DYNAMIC_REJECTED") for n in p["notes"])
    assert "rejected" in te.info_line(p) and "original TP kept" in te.info_line(p)


def test_audit_case_current_tp_already_below_the_floor(monkeypatch):
    p = plan_with(monkeypatch, 102.02, tp=101.87)                             # current 1.87R, candidate 1.92R: an "improvement" but still under the floor
    assert p["tp_dynamic"] is None and p["tp_dynamic_rejected"] and any(n.startswith("TP_BELOW_FLOOR") for n in p["notes"])
    assert p["tp_current"] == 101.87                                          # the original target is never altered by this module


def test_spread_in_the_buffer_can_push_a_candidate_under_the_floor(monkeypatch):
    assert plan_with(monkeypatch, 102.4, spread=0.0)["tp_dynamic"] is not None
    p = plan_with(monkeypatch, 102.4, spread=0.5)                             # 0.1 ATR + 0.5 spread = 0.6 buffer: 1.8R
    assert p["tp_dynamic"] is None and p["tp_dynamic_rejected"]


def test_candidate_not_farther_than_the_current_tp_is_not_a_change(monkeypatch):
    p = plan_with(monkeypatch, 102.2, tp=102.5)                               # candidate 2.1R, current 2.5R: nothing to improve
    assert p["tp_dynamic"] is None and p["tp_dynamic_rejected"] is None


def test_fuzz_no_dynamic_target_is_ever_below_the_floor_or_nearer_than_the_original(monkeypatch):
    rnd = random.Random(21)
    for _ in range(20000):
        side = rnd.choice(["buy", "sell"]); sgn = 1 if side == "buy" else -1
        entry = rnd.uniform(50, 5000); atr = entry * rnd.uniform(0.001, 0.02); risk = atr * rnd.uniform(0.5, 3)
        tp = entry + sgn * rnd.choice([2.0, 2.0, rnd.uniform(1.0, 3.5)]) * risk
        levels = sorted([{"name": "L", "price": entry + sgn * rnd.uniform(0.1, 8) * risk, "tf": "H1", "scope": "x"} for _ in range(rnd.randint(0, 4))],
                        key=lambda x: sgn * (x["price"] - entry))
        monkeypatch.setattr(te, "opposing_liquidity", lambda *a, _l=levels, **k: list(_l))
        p = te.plan("X", side, entry, entry - sgn * risk, tp, atr, rnd.choice([None, atr * 0.05, atr * 0.5]), [], [])
        assert p["tp_current"] == tp
        if p["tp_dynamic"] is not None:
            assert p["rr_dynamic"] >= te.min_rr() - 1e-9 and sgn * (p["tp_dynamic"] - tp) > 0


def test_enforce_keeps_the_original_tp_when_the_dynamic_one_is_rejected(monkeypatch):
    monkeypatch.setenv("TARGET_ENGINE", "off")
    ref = sl.evaluate("XAUUSD", scenario(), NOW, CFG, spread=.2)["setup"]
    risk = abs(ref["entry"] - ref["sl"])
    monkeypatch.setattr(te, "opposing_liquidity", lambda *a, **k: lv(ref["entry"] + 2.02 * risk))   # candidate 2.02R minus buffer: under 2R
    monkeypatch.setenv("TARGET_ENGINE", "enforce")
    r = sl.evaluate("XAUUSD", scenario(), NOW, CFG, spread=.2)
    assert r["action"] == "BUY" and r["setup"]["tp"] == ref["tp"] and r["setup"]["sl"] == ref["sl"]
    assert r["setup"]["target_plan"]["tp_dynamic"] is None and r["setup"]["target_plan"]["tp_dynamic_rejected"]


# ---------------- 2. feed_guard: candle_quality de-duplication and safe log rotation ----------------

def _stale(i=0):
    return {"time": __import__("datetime").datetime(2026, 12, 19, 0, 0, tzinfo=__import__("datetime").timezone.utc)}


def test_candle_quality_is_logged_once_per_window_with_a_repeat_counter(monkeypatch):
    fg.reset()
    calls = []
    monkeypatch.setattr(fg, "_event", lambda kind, src, **kw: calls.append((kind, src, kw)))
    for i in range(50):                                                       # a closed market: the reason text changes ("1029 min old", "1030 min old" ...)
        fg._quality_event("EURUSD", "5m", f"market closed or data delayed (last candle {1029 + i} min old)", T + i * 20)
    assert len(calls) == 1 and calls[0][2]["suppressed_since_last"] == 0
    fg._quality_event("EURUSD", "15m", "market closed or data delayed (last candle 1029 min old)", T + 100)     # another timeframe: its own line
    fg._quality_event("GBPUSD", "5m", "market closed or data delayed (last candle 1029 min old)", T + 100)      # another market: its own line
    fg._quality_event("EURUSD", "5m", "duplicate candles: 3", T + 100)                                           # another problem: its own line
    assert len(calls) == 4
    fg._quality_event("EURUSD", "5m", "market closed or data delayed (last candle 3000 min old)", T + 50 * 20 + 1900)   # window over: logged again
    assert len(calls) == 5 and calls[-1][2]["suppressed_since_last"] == 49


def test_dedupe_does_not_touch_the_breaker_or_the_other_events(monkeypatch):
    fg.reset()
    monkeypatch.setenv("FEED_GUARD_MODE", "enforce")
    for i in range(3):
        fg.record("h", False, "x", now=T + i)
    for i in range(20):
        fg._quality_event("EURUSD", "5m", "stale", T + i)
    assert fg._st("h")["state"] == fg.OPEN
    kinds = [json.loads(x)["event"] for x in open(fg._log_file()).read().splitlines()]
    assert kinds.count("candle_quality") == 1 and "open" in kinds


def test_log_rotation_renames_never_deletes_and_keeps_the_circuit_state(monkeypatch, tmp_path):
    fg.reset()
    monkeypatch.setenv("FEED_LOG_MAX_BYTES", "600")
    monkeypatch.setenv("FEED_GUARD_MODE", "enforce")
    for i in range(3):
        fg.record("api.x", False, "HTTP 500", now=T + i)                      # OPEN breaker, saved to feed_guard.json
    fg.save(force=True)
    state_before = open(fg._file()).read()
    for i in range(40):
        fg._event("probe", "api.x", n=i, pad="x" * 40)
    folder = os.path.dirname(fg._log_file())
    parts = sorted(f for f in os.listdir(folder) if f.startswith("feed_guard.jsonl"))
    assert len(parts) >= 2                                                    # rotated at least once
    total = 0
    for f in parts:
        total += len([1 for line in open(os.path.join(folder, f)) if line.strip()])
    assert total >= 40 + 1                                                    # every line is still on disk (40 probes + the earlier 'open' event)
    assert open(fg._file()).read() == state_before                            # the breaker state file was not touched by the rotation
    fg.reset(); fg.load()
    assert fg._st("api.x")["state"] == fg.OPEN                                # and the circuit state survives a restart after rotation
    assert fg.allow("api.x", now=T + 5) is False


def test_failed_rotation_or_unwritable_log_never_stops_monitoring(monkeypatch, tmp_path):
    fg.reset()
    monkeypatch.setenv("FEED_LOG_MAX_BYTES", "10")
    fg._event("a", "s", pad="y" * 50)
    monkeypatch.setattr(os, "rename", lambda *a, **k: (_ for _ in ()).throw(OSError("read-only")))
    fg._event("b", "s", pad="y" * 50)                                         # rename fails: keeps appending to the same file
    assert len(open(fg._log_file()).read().splitlines()) == 2
    monkeypatch.setenv("FEED_GUARD_LOG", str(tmp_path))                       # the log path is a directory: cannot be opened
    assert fg.record("s", False, "x", now=T) in (fg.CLOSED, fg.OPEN) and fg.allow("s", now=T) is True


# ---------------- 3. damaged logs and state files ----------------

BLOBS = {"empty": b"", "truncated": b'{"id": "a", "statu', "binary": b"\x00\xff\xfe\x80 garbage \xc3\x28\n", "list_rows": b"[]\n[1,2]\n\"x\"\n",
         "wrong_shape": b'{"markets": 5}\n{"id": 1}\n{"type": "signal"}\n{"type": "result", "id": "a"}\n', "mixed": b'{bad\n{"type":"signal","id":"ok","market":"X","R":1}\n\xff\n'}


@pytest.mark.parametrize("name", sorted(BLOBS))
def test_every_reader_survives_every_kind_of_damage(name, tmp_path, monkeypatch):
    blob = BLOBS[name]
    for env in ("ADAPTIVE_SIGNALS_FILE", "OPP_HISTORY_FILE", "RUN_CONTEXT_FILE", "MANUAL_TRADES_FILE", "WEIGHT_PROPOSALS_FILE", "OPP_AUDIT_FILE",
                "ADAPTIVE_AUDIT_FILE"):
        p = tmp_path / (env + ".dat")
        p.write_bytes(blob)
        monkeypatch.setenv(env, str(p))
    (tmp_path / "w.json").write_bytes(blob)
    monkeypatch.setenv("ADAPTIVE_WEIGHTS_FILE", str(tmp_path / "w.json"))
    oh.reset(); rc.reset_cache()
    assert isinstance(ale._read(ale.signals_file()), list) and isinstance(ale.closed(), list) and isinstance(ale._load_w()["versions"], list)
    assert isinstance(rc.load_all(), dict) and isinstance(oh.read(), list)
    oh.observe({"a": {"status": "WATCH", "market": "X", "side": "buy"}}, T)
    rep = pr.build()
    assert rep["virtual"]["overall"]["n"] >= 0 and isinstance(pr.render(rep), str)
    out = ap.propose(write=False)
    assert out["applied"] is False and isinstance(ap.render(out), str)
    assert ap.stable_version() in (0,) or isinstance(ap.stable_version(), int)
    assert ap._latest_proposals() is None or isinstance(ap._latest_proposals(), dict)
    assert ale.stats([])["n"] == 0


def test_healthy_sections_survive_a_damaged_source(tmp_path, monkeypatch):
    from test_performance_adaptive import put
    for i in range(35):
        put(i, r=2.0 if i % 2 else -1.0)
    (tmp_path / "hist").write_bytes(b"\x00\xff garbage\n[1]\n")
    monkeypatch.setenv("OPP_HISTORY_FILE", str(tmp_path / "hist"))
    oh.reset()
    rep = pr.build()
    assert rep["virtual"]["overall"]["n"] == 35 and rep["funnel"]["per_market"] == {} and rep["errors"] == []


def test_a_failing_section_is_reported_not_fatal(monkeypatch):
    from test_performance_adaptive import put
    put(1)
    monkeypatch.setattr(pr, "funnel", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    rep = pr.build()
    assert rep["errors"] == ["funnel: RuntimeError"] and rep["virtual"]["overall"]["n"] == 1
    assert "DATA PROBLEMS" in pr.render(rep) and "funnel" in pr.render(rep)


def test_rows_with_missing_fields_are_skipped_not_fatal():
    ale._append(ale.signals_file(), {"type": "signal", "id": "a"})                                   # no market / entry / ts
    ale._append(ale.signals_file(), {"type": "result", "id": "a"})                                   # no R
    ale._append(ale.signals_file(), {"type": "result", "R": 1.0})                                    # no id
    ale._append(ale.signals_file(), {"type": "signal", "id": "b", "market": "X", "side": "buy", "ts": T, "entry": 1.0, "agree": ["smc"]})
    ale._append(ale.signals_file(), {"type": "result", "id": "b", "R": "not a number"})
    assert ale.closed() == [] and pr.build()["virtual"]["overall"]["n"] == 0


def test_healthy_files_give_the_same_rows_as_before():
    from test_performance_adaptive import put
    for i in range(5):
        put(i, r=2.0 if i % 2 else -1.0)
    rows = ale.closed()
    assert [r["R"] for r in rows] == [-1.0, 2.0, -1.0, 2.0, -1.0] and all(r["outcome"] in ("win", "loss") for r in rows)


def test_safe_io_helpers(tmp_path):
    p = tmp_path / "x.jsonl"
    p.write_bytes(b'{"a":1}\n[2]\n{bad\n\xff\n{"b":2}\n')
    assert safe_io.read_jsonl(str(p)) == [{"a": 1}, {"b": 2}] and safe_io.read_jsonl(str(tmp_path / "none")) == []
    q = tmp_path / "x.json"
    q.write_text("[1]")
    assert safe_io.read_json(str(q), {"d": 1}) == {"d": 1}


# ---- a damaged report / learning log can never reach the trading decision ----

def test_damaged_logs_do_not_change_the_live_decision(tmp_path, monkeypatch):
    vote_all(); main()
    clean = ue.decide("XAUUSD", UNOW)["decision"]
    for env in ("ADAPTIVE_SIGNALS_FILE", "ADAPTIVE_WEIGHTS_FILE", "OPP_HISTORY_FILE", "RUN_CONTEXT_FILE", "WEIGHT_PROPOSALS_FILE"):
        p = tmp_path / env
        p.write_bytes(b"\x00\xff{ garbage\n[1]\n")
        monkeypatch.setenv(env, str(p))
    monkeypatch.setenv("ADAPTIVE_MODE", "apply")
    oh.reset(); rc.reset_cache()
    assert ue.decide("XAUUSD", UNOW)["decision"] == clean == "CONFIRMED BUY"
    assert ale.record_signal("S9", "XAUUSD", "buy", {"entry": 1, "sl": 0.5, "tp2": 2}, {"smc": "buy"}, 80, T) in (True, False)   # never raises
    opportunities.audit("LOW_RR", "XAUUSD", "buy", "x", T)                      # the audit line is still written with a damaged context file


def test_a_damaged_history_file_does_not_stop_the_snapshot_from_saving(tmp_path, monkeypatch):
    (tmp_path / "h").write_bytes(b"\x00\xff garbage")
    monkeypatch.setenv("OPP_HISTORY_FILE", str(tmp_path / "h"))
    oh.reset()
    opportunities.watch("XAUUSD", "buy", 2000.0, "test", tf="M15", now=T) if hasattr(opportunities, "watch") else None
    import app_snapshot
    d = app_snapshot._load()
    opportunities._store(app_snapshot, d)                                      # must not raise
    assert os.path.exists(os.environ["APP_SNAPSHOT_FILE"])


# ---------------- 4. defaults: every enforce mode closed, Alerts Only ----------------

def test_every_enforce_mode_is_closed_by_default(monkeypatch):
    import addons, btc_monitor, mtf_conflict, perf_gate
    for k in ("FEED_GUARD_MODE", "PERF_GATE", "TARGET_ENGINE", "MTF_CONFLICT", "ADAPTIVE_MODE", "ADDONS_MODE", "ADAPTIVE_AUTO_ACTIVATE", "BTC_INTENSIVE",
              "NEWS_STRICT", "NEWS_POLICY_BTCUSD"):
        monkeypatch.delenv(k, raising=False)
    assert fg.mode() == "observe" and perf_gate.mode() == "observe" and te.mode() == "observe" and mtf_conflict.mode() == "observe"
    assert ale.mode() == "observe" and addons.mode() == "off" and os.environ.get("ADAPTIVE_AUTO_ACTIVATE") is None and btc_monitor.mode() == "on"
    import news_policy
    assert news_policy.policy("BTCUSD") == "warn" and news_policy.policy("EURUSD") == "strict"


def test_no_trade_execution_in_any_new_or_changed_module():
    for name in ("safe_io", "feed_guard", "target_engine", "performance_report", "adaptive_proposals", "run_context", "opportunity_history", "btc_monitor",
                 "perf_gate", "mtf_conflict", "news_policy", "adaptive_learning_engine", "selective", "unified_engine", "ict_alerts", "opportunities"):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name + ".py"), encoding="utf-8").read()
        for banned in ("order_send", "OrderSend", "MetaTrader5", "BuyLimit", "SellLimit", "trade.Buy", "trade.Sell"):
            assert banned not in src.replace("NO order_send", "").replace("no order_send", ""), (name, banned)
