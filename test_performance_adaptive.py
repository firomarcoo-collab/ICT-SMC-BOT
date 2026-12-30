"""Phases G and H: unified performance report, run context, opportunity history, weight proposals (propose only), walk-forward, approval, rollback."""
import hashlib
import json
import os

import adaptive_learning_engine as ale
import adaptive_proposals as ap
import opportunities
import opportunity_history as oh
import performance_report as pr
import run_context as rc

T = 1_800_000_000


def put(i, market="XAUUSD", regime="STRONG_BULL", session="LONDON", agree=("smc",), r=2.0, side="buy", ctx="c1", ts=None, **extra):
    ts = ts if ts is not None else T + i * 1800
    sid = f"{market}-UNI-{side}-p{i}"
    row = {"type": "signal", "id": sid, "ts": ts, "market": market, "side": side, "regime": regime, "session": session, "agree": list(agree), "against": [],
           "score": 85, "entry": 100.0 + i * 0.37, "sl": 99.0 + i * 0.37, "tp2": 102.0 + i * 0.37, "ctx": ctx}
    row.update(extra)
    ale._append(ale.signals_file(), row)
    ale._append(ale.signals_file(), {"type": "result", "id": sid, "ts": ts + 900, "outcome": "win" if r > 0 else "loss", "R": r})
    return sid


def edge(n=120, **kw):
    for i in range(n):
        put(i, r=-1.0 if i % 4 == 3 else 2.0, **kw)


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest() if os.path.exists(path) else None


# ---------------- G ----------------

def test_empty_data_gives_an_honest_empty_report():
    rep = pr.build()
    assert rep["virtual"]["overall"]["n"] == 0 and rep["manual"]["overall"]["n"] == 0
    txt = pr.render(rep)
    assert "no closed trades" in txt and "no opportunity history recorded yet" in txt and "none recorded" in txt


def test_small_samples_withhold_win_rate_and_profit_factor():
    for i in range(8):
        put(i, r=2.0 if i % 2 else -1.0)
    o = pr.build()["virtual"]["overall"]
    assert o["n"] == 8 and o["win_rate"] is None and o["pf"] is None and "insufficient sample (8/30)" in o["note"]
    assert o["avg_r"] == 0.5 and o["first"] and o["last"]                    # n and period are always there
    assert "win rate" not in pr._line("x", o).replace("win rate and profit factor withheld", "")


def test_enough_data_shows_rates_drawdown_and_conflicting_results_are_measured():
    for i in range(40):
        put(i, r=2.0 if i % 2 else -1.0)                                      # alternating: PF 2.0, win rate 50%
    o = pr.build()["virtual"]["overall"]
    assert o["sufficient"] and o["win_rate"] == 50.0 and o["pf"] == 2.0 and o["max_dd"] == 1.0 and o["avg_r"] == 0.5
    for i in range(40, 80):                                                   # conflicting later results: all losses
        put(i, r=-1.0)
    o = pr.build()["virtual"]["overall"]
    assert o["n"] == 80 and o["avg_r"] < 0.5 and o["max_dd"] >= 40


def test_duplicates_and_invalid_rows_are_counted_once_or_dropped():
    put(1)
    ale._append(ale.signals_file(), {"type": "result", "id": "XAUUSD-UNI-buy-p1", "ts": T + 2000, "outcome": "loss", "R": -1.0})   # second result, same id
    put(2, ts=T + 5 * 1800)
    row = [r for r in ale._read(ale.signals_file()) if r.get("id") == "XAUUSD-UNI-buy-p2" and r["type"] == "signal"][0]
    ale._append(ale.signals_file(), dict(row, id="XAUUSD-UNI-buy-p2b"))      # the same idea again under another id
    ale._append(ale.signals_file(), {"type": "result", "id": "XAUUSD-UNI-buy-p2b", "ts": T + 99999, "outcome": "win", "R": 2.0})
    put(3, untrusted=True)                                                    # flagged untrusted
    ale._append(ale.signals_file(), {"type": "signal", "id": "NOMARKET", "ts": T, "side": "buy", "agree": []})   # no market, no result
    rep = pr.build()["virtual"]
    assert rep["overall"]["n"] == 2 and rep["dropped"]["repeated_idea"] == 1 and rep["dropped"]["invalid"] == 1
    assert rep["unresolved"] == 1                                             # the signal without a result is NOT a win


def test_markets_sessions_sides_strategies_are_separate():
    put(1, "XAUUSD", session="LONDON", side="buy", agree=("smc", "scalper"))
    put(2, "BTCUSD", session="ASIA", side="sell", agree=("smc",), r=-1.0)
    v = pr.build()["virtual"]
    assert set(v["per_market"]) == {"XAUUSD", "BTCUSD"} and set(v["per_session"]) == {"LONDON", "ASIA"}
    assert set(v["per_side"]) == {"buy", "sell"} and v["per_strategy"]["smc"]["n"] == 2 and v["per_strategy"]["scalper"]["n"] == 1
    assert "BTCUSDT" in v["feed_note"]


def test_manual_trades_are_kept_apart_and_btc_is_not_mixed():
    put(1, "BTCUSD", r=2.0)
    pr.manual_add("BTCUSD", "buy", -1.0, "MT5 fill", now_ts=T)
    rep = pr.build()
    assert rep["virtual"]["per_market"]["BTCUSD"]["n"] == 1 and rep["manual"]["per_market"]["BTCUSD"]["n"] == 1
    assert rep["virtual"]["overall"]["avg_r"] == 2.0 and rep["manual"]["overall"]["avg_r"] == -1.0
    for bad in (("BTCUSD", "hold", 1), ("BTCUSD", "buy", "x")):
        try:
            pr.manual_add(*bad)
            assert False
        except ValueError:
            pass


def test_version_comparison_needs_enough_data_on_both_sides():
    with open(rc._file(), "w") as f:
        f.write(json.dumps({"ctx": "c1", "program_version": "v1", "weights_fp": "aa"}) + "\n" + json.dumps({"ctx": "c2", "program_version": "v2", "weights_fp": "bb"}) + "\n")
    for i in range(5):
        put(i, ctx="c1", r=2.0)
    for i in range(5, 8):
        put(i, ctx="c2", r=-1.0)
    steps = pr.build()["virtual"]["version_comparison"]["ALL"]["steps"]
    assert steps[0]["from"] == "v1" and steps[0]["to"] == "v2" and not steps[0]["comparable"] and "not comparable" in steps[0]["note"]
    for i in range(8, 20):
        put(i, ctx="c2", r=-1.0)
    for i in range(20, 26):
        put(i, ctx="c1", r=2.0, ts=T - 10_000 + i)                           # older c1 rows (chronology is by close time)
    rep = pr.build()["virtual"]
    assert rep["per_program_version"]["v2"]["n"] == 15 and rep["per_weights"]["bb"]["n"] == 15
    st = rep["version_comparison"]["ALL"]["steps"][0]
    assert st["comparable"] and st["delta_avg_r"] < 0


def test_run_context_has_version_weights_settings_and_never_a_secret(monkeypatch):
    monkeypatch.setenv("APP_VERSION", "test-1")
    monkeypatch.setenv("TARGET_ENGINE", "observe")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "SECRET-TOKEN-123")
    monkeypatch.setenv("API_KEY", "SECRET-KEY-456")
    rc.reset_cache()
    c = rc.context()
    blob = json.dumps(c)
    assert c["program_version"] == "test-1" and c["settings"]["TARGET_ENGINE"] == "observe" and c["weights"]["strategy_weights"]
    assert "SECRET" not in blob and "TELEGRAM" not in blob and "API_KEY" not in blob
    cid = rc.stamp()
    rc.stamp()
    lines = open(rc._file()).read().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["ctx"] == cid and "SECRET" not in lines[0]


def test_every_opportunity_audit_line_and_signal_carries_the_context():
    opportunities.audit("LOW_RR", "XAUUSD", "buy", "x", T)
    row = json.loads(open(os.environ["OPP_AUDIT_FILE"]).read().splitlines()[-1])
    assert row["ctx"] and row["ctx"] != "unknown"
    assert ale.record_signal("S1", "XAUUSD", "buy", {"entry": 1, "sl": 0.5, "tp2": 2}, {"smc": "buy"}, 80, T)
    sig = [r for r in ale._read(ale.signals_file()) if r.get("id") == "S1"][0]
    assert sig["ctx"] and sig["ctx"] != "unknown"


def test_opportunity_history_counts_each_status_once_and_survives_restart():
    items = {"a": {"market": "XAUUSD", "side": "buy", "status": "WATCH"}}
    assert oh.observe(items, T) == 1
    assert oh.observe(items, T + 60) == 0                                     # a rescan does not repeat the line
    items["a"]["status"] = "CONFIRMED_ENTRY"
    assert oh.observe(items, T + 120) == 1
    oh.reset()                                                                # restart: the last status is read back from the file
    assert oh.observe(items, T + 180) == 0
    items["a"]["status"] = "EXPIRED"
    oh.observe(items, T + 240)
    items["b"] = {"market": "BTCUSD", "side": "sell", "status": "INVALIDATED"}
    oh.observe(items, T + 300)
    f = pr.build()["funnel"]
    assert f["per_market"]["XAUUSD"] == {"WATCH": 1, "CONFIRMED_ENTRY": 1, "EXPIRED": 1} and f["per_market"]["BTCUSD"] == {"INVALIDATED": 1}
    assert f["n_status_changes"] == 4


def test_rejection_reasons_are_counted_from_the_audit_log():
    for code in ("LOW_RR", "LOW_RR", "NEWS_BLOCK"):
        opportunities.audit(code, "XAUUSD", "buy", "", T)
    opportunities.audit("SCALPER_WATCH", "XAUUSD", "buy", "", T)             # context notes are not refusals
    rs = {r["code"]: r["count"] for r in pr.build()["funnel"]["rejections"]}
    assert rs == {"LOW_RR": 2, "NEWS_BLOCK": 1}


# ---------------- H ----------------

def test_empty_data_proposes_nothing():
    out = ap.propose()
    assert out["rows"] == 0 and out["proposals"] == [] and out["applied"] is False and "none: the evidence" in ap.render(out)


def test_small_samples_never_change_the_evaluation():
    edge(12)
    out = ap.propose()
    assert out["proposals"] == [] and all(r["status"] == "REJECTED_SMALL_SAMPLE" for r in out["rejected"]) and "only 12 closed trades" in out["rejected"][0]["why"]


def test_a_stable_edge_is_proposed_with_a_reason_and_is_never_applied(tmp_path):
    edge(120)
    ale.update()
    w_before = sha(ale.weights_file())
    live_before = ale.factors_for("XAUUSD", "STRONG_BULL")
    out = ap.propose()
    p = [x for x in out["proposals"] if x["key"] == "XAUUSD|STRONG_BULL|smc"][0]
    assert p["status"] == "PROPOSED" and 1.0 < p["proposed"] <= 1.15 and "NOT applied" in p["why"] and "walk-forward" in p["why"]
    assert p["walk_forward"]["used"] >= 3 and not p["walk_forward"]["leak"]
    assert sha(ale.weights_file()) == w_before                                # the weights file is untouched
    assert ale.factors_for("XAUUSD", "STRONG_BULL") == live_before and ale._load_w()["active"] == 0
    rec = json.loads(open(ap.proposals_file()).read().splitlines()[-1])
    assert rec["proposals"] and rec["ctx"]
    ap.propose()                                                              # same data: no second record
    assert len(open(ap.proposals_file()).read().splitlines()) == 1


def test_unstable_or_conflicting_history_is_not_proposed():
    for i in range(60):
        put(i, r=-1.0 if i % 4 == 3 else 2.0)
    for i in range(60, 120):
        put(i, r=-1.0)
    out = ap.propose()
    assert not [x for x in out["proposals"] if x["key"] == "XAUUSD|STRONG_BULL|smc"]


def test_noise_across_many_keys_is_not_proposed():
    for m, mk in enumerate(("AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH")):
        for i in range(40):
            put(m * 100 + i, market=mk, r=2.0 if i % 2 else -1.0)
    out = ap.propose()
    assert out["proposals"] == [] and out["keys_tested"] == 8


def test_duplicate_rows_do_not_inflate_a_sample():
    edge(20)
    for i in range(20):                                                       # the same 20 ideas again under other ids
        sid = f"XAUUSD-UNI-buy-dup{i}"
        base = [r for r in ale._read(ale.signals_file()) if r.get("id") == f"XAUUSD-UNI-buy-p{i}" and r["type"] == "signal"][0]
        ale._append(ale.signals_file(), dict(base, id=sid))
        ale._append(ale.signals_file(), {"type": "result", "id": sid, "ts": base["ts"] + 900, "outcome": "win", "R": 2.0})
    assert ap.propose(write=False)["rows"] == 20


def test_markets_and_sessions_are_analysed_separately():
    edge(40, market="XAUUSD", session="LONDON")
    edge(40, market="BTCUSD", session="ASIA")
    out = ap.propose(write=False)
    assert {"XAUUSD|LONDON|smc", "BTCUSD|ASIA|smc"} <= set(out["sessions"]) and out["sessions"]["XAUUSD|LONDON|smc"]["n"] == 40


def test_no_future_data_reaches_a_proposal():
    edge(120)
    cut = T + 119 * 1800 + 900
    before = ap.propose(as_of=cut, write=False)
    for i in range(200, 300):                                                 # the future: a collapse
        put(i, r=-1.0)
    after = ap.propose(as_of=cut, write=False)
    key = lambda o: [(p["key"], p["proposed"], p["n"]) for p in o["proposals"]]
    assert key(before) == key(after) and before["rows"] == after["rows"] == 120
    # walk-forward never trains on rows that closed after its test chunk
    pairs = sorted((t, r) for t, r in [(T + i, 2.0 if i % 4 else -1.0) for i in range(100)])
    assert ap.walk_forward(pairs)["leak"] is False
    shuffled = pairs[50:] + pairs[:50]                                        # out of chronological order: detected, not trusted
    assert ap.walk_forward(shuffled)["leak"] is True


def test_engine_never_auto_activates_and_approval_needs_a_note(monkeypatch):
    monkeypatch.setenv("ADAPTIVE_MODE", "apply")
    edge(120)
    out = ale.update()
    assert out["validated"] and ale._load_w()["active"] == 0                  # apply mode alone no longer activates anything
    assert any(r.get("event") == "version_awaiting_approval" for r in ale._read(ale.audit_file()))
    assert set(ale.factors_for("XAUUSD", "STRONG_BULL").values()) == {1.0}
    assert ap.approve(1, "")[0] is False                                      # no note
    assert "no walk-forward proposal" in ap.approve(1, "ok")[1]               # no proposal record yet
    ap.propose()
    assert ap.approve(99, "ok")[0] is False
    ok, msg = ap.approve(1, "reviewed the report")
    assert ok and ale._load_w()["active"] == 1
    assert any(r.get("event") == "approved_activation" and r["note"] == "reviewed the report" for r in ale._read(ale.audit_file()))
    assert any(v > 1.0 for v in ale.factors_for("XAUUSD", "STRONG_BULL").values())


def test_observe_mode_approval_does_not_change_the_live_decision(monkeypatch):
    edge(120)
    ale.update()
    ap.propose()
    ok, msg = ap.approve(1, "approved")
    assert ok and "observe" in msg and set(ale.factors_for("XAUUSD", "STRONG_BULL").values()) == {1.0}


def test_unvalidated_version_cannot_be_approved():
    edge(60)
    for i in range(60, 110):
        put(i, r=-1.0)                                                        # a version created on a good start, then results change
    d = ale._load_w()
    d["versions"].append({"version": 1, "ts": T, "factors": {"XAUUSD|STRONG_BULL|smc": 1.2}, "validated": False, "why": "test"})
    ale._save_w(d)
    assert "not validated" in ap.approve(1, "try")[1]


def test_previous_versions_can_be_restored_and_are_never_deleted():
    edge(120)
    ale.update()
    ap.propose()
    assert ap.approve(1, "go")[0]
    n_versions = len(ale._load_w()["versions"])
    assert ale.rollback_to(0, "back to base") and ale._load_w()["active"] == 0
    assert ap.stable_version() == 0                                           # version 1 was rolled back: it is no longer "stable"
    assert ale.rollback_to(1, "restore") and ale._load_w()["active"] == 1     # an earlier stored version can come back
    ok, msg = ap.rollback_to_stable()
    assert ok and ale._load_w()["active"] == 0 and len(ale._load_w()["versions"]) == n_versions
    assert ale.rollback_to(7, "nope") is False


def test_weight_audit_reports_live_weights_without_changing_them():
    edge(40)
    out = ap.propose(write=False)
    a = out["audit"]["smc"]
    assert a["live_weight"] == 35 and a["agree"]["n"] == 40 and "evidence" in a["reading"] or "average" in a["reading"]
    import unified_engine
    assert unified_engine.WEIGHTS == {"smc": 35, "pulse": 30, "scalper": 35}


def test_modules_cannot_trade_notify_or_touch_the_confirmation_rules():
    for mod in (pr, ap, rc, oh):
        src = open(mod.__file__, encoding="utf-8").read()
        for banned in ("order_send", "OrderSend", "notify(", "confluence_verdict", "SMC Prime veto"):
            assert banned not in src, (mod.__name__, banned)
