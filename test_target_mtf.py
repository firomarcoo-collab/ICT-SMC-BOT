"""Phases E and F: liquidity targets, Spread-to-ATR, liquidity-aware TP, multi-timeframe conflict detector."""
import json
import os
from datetime import datetime, timedelta, timezone

import mtf_conflict as mc
import selective as sl
import target_engine as te
import unified_engine
from test_selective import CFG, NOW, scenario


def flat(n=40, price=100.0, rng=1.0, high_at=None):
    t0 = datetime(2026, 1, 5, tzinfo=timezone.utc)
    bars = []
    for i in range(n):
        h = price + rng / 2
        if high_at and i == high_at[0]:
            h = high_at[1]
        bars.append({"time": t0 + timedelta(hours=i), "open": price, "high": h, "low": price - rng / 2, "close": price, "volume": 1.0})
    return bars


def no_levels(monkeypatch):
    monkeypatch.setattr(te.st, "liquidity_levels", lambda bars, *a, **k: [])


# ---------------- E: Spread-to-ATR ----------------

def test_spread_to_atr_is_per_market_and_never_treats_unknown_as_zero(monkeypatch):
    assert te.spread_to_atr("XAUUSD", 0.1, 2.0)["status"] == "ok"
    assert te.spread_to_atr("XAUUSD", 0.5, 2.0)["status"] == "WIDE"
    assert te.spread_to_atr("XAUUSD", None, 2.0)["status"] == "UNKNOWN"
    assert te.spread_to_atr("XAUUSD", 0.1, 0)["status"] == "UNKNOWN"
    monkeypatch.setenv("SPREAD_ATR_MAX_BTCUSD", "0.5")
    assert te.spread_to_atr("BTCUSD", 0.4, 1.0)["status"] == "ok"           # its own limit
    assert te.spread_to_atr("XAUUSD", 0.4, 1.0)["status"] == "WIDE"         # the other market keeps the default


# ---------------- E: targets ----------------

def test_nearest_opposing_liquidity_buy_and_sell(monkeypatch):
    no_levels(monkeypatch)
    up = flat(high_at=(15, 103.5))
    lv = te.opposing_liquidity("buy", 100.0, up, [], 1.0)
    assert lv and lv[0]["price"] == 103.5 and lv[0]["tf"] == "H1"
    assert te.opposing_liquidity("sell", 100.0, up, [], 1.0) == []           # nothing below for a sell in this series


def test_swept_swing_is_not_a_target(monkeypatch):
    no_levels(monkeypatch)
    bars = flat(high_at=(15, 103.5))
    bars[30]["high"] = 104.0                                                  # price traded through it afterwards: the liquidity is gone
    assert not [x for x in te.opposing_liquidity("buy", 100.0, bars, [], 1.0) if x["price"] == 103.5]


def test_dynamic_tp_only_moves_farther_and_keeps_the_stop(monkeypatch):
    no_levels(monkeypatch)
    h1 = flat(high_at=(15, 103.5))
    p = te.plan("XAUUSD", "buy", 100.0, 99.0, 102.0, 1.0, 0.1, h1, [])
    assert p["status"] == "OK" and not p["blocked"]
    assert p["tp_dynamic"] is not None and p["tp_dynamic"] > 102.0 and p["rr_dynamic"] > p["rr_current"]
    assert p["tp_dynamic"] < 103.5                                           # stops BEFORE the liquidity
    sell = te.plan("XAUUSD", "sell", 100.0, 101.0, 98.0, 1.0, 0.1, h1, [])   # no liquidity below: keep the TP
    assert sell["tp_dynamic"] is None and sell["status"] == "NO_LIQUIDITY"


def test_liquidity_before_the_rr_floor_is_flagged(monkeypatch):
    no_levels(monkeypatch)
    p = te.plan("XAUUSD", "buy", 100.0, 99.0, 102.0, 1.0, 0.1, flat(high_at=(15, 101.5)), [])
    assert p["blocked"] and any(n.startswith("LIQUIDITY_IN_PATH") for n in p["notes"]) and p["nearest"]["r"] == 1.5


def test_unrealistic_far_target_is_ignored(monkeypatch):
    no_levels(monkeypatch)
    p = te.plan("XAUUSD", "buy", 100.0, 99.0, 102.0, 1.0, 0.1, flat(high_at=(15, 112.0)), [])
    assert p["tp_dynamic"] is None and not p["blocked"]                       # 12R is not a take-profit


def test_untrusted_data_gives_no_target(monkeypatch):
    no_levels(monkeypatch)
    h1 = flat(high_at=(15, 103.5))
    assert te.plan("X", "buy", 100.0, 99.0, 102.0, 1.0, 0.1, h1, [], data_ok=False)["status"] == "UNTRUSTED"
    assert te.plan("X", "buy", 100.0, 99.0, 102.0, 0.0, 0.1, h1, [])["status"] == "UNTRUSTED"
    assert te.plan("X", "buy", 100.0, 100.0, 102.0, 1.0, 0.1, h1, [])["status"] == "UNTRUSTED"   # no stop distance


def test_too_close_current_tp_is_noted(monkeypatch):
    no_levels(monkeypatch)
    p = te.plan("X", "buy", 100.0, 99.9, 100.3, 1.0, 0.0, flat(), [])
    assert any(n.startswith("TARGET_TOO_CLOSE") for n in p["notes"])


def test_shadow_log_is_append_only_and_deduped(tmp_path):
    p = {"status": "OK", "spread": {}, "nearest": None, "blocked": False, "tp_current": 1, "tp_dynamic": None, "rr_current": 2, "rr_dynamic": None, "notes": []}
    te.log_plan("X", "buy", p, 1000, key=("k1",))
    te.log_plan("X", "buy", p, 1060, key=("k1",))
    te.log_plan("X", "buy", p, 1120, key=("k2",))
    lines = open(os.environ["TARGET_PLAN_LOG"]).read().splitlines()
    assert len(lines) == 2 and json.loads(lines[0])["market"] == "X"


# ---------------- E: wiring in selective.evaluate ----------------

def test_observe_changes_nothing_but_records(monkeypatch):
    monkeypatch.setenv("TARGET_ENGINE", "off")
    base = sl.evaluate("XAUUSD", scenario(), NOW, CFG, spread=.2)
    monkeypatch.setenv("TARGET_ENGINE", "observe")
    obs = sl.evaluate("XAUUSD", scenario(), NOW, CFG, spread=.2)
    assert base["action"] == obs["action"] == "BUY"
    for k in ("entry", "sl", "tp", "tp1"):
        assert base["setup"][k] == obs["setup"][k]
    assert obs["setup"]["target_plan"]["mode"] == "observe" and obs["setup"]["mtf"] is not None


def test_enforce_blocks_wide_spread_and_liquidity_in_path_and_improves_tp(monkeypatch):
    monkeypatch.setenv("TARGET_ENGINE", "enforce")
    plan_ok = {"status": "OK", "spread": {"ratio": 0.3, "limit": 0.15, "status": "WIDE"}, "nearest": None, "blocked": False, "tp_current": 0,
               "tp_dynamic": None, "rr_current": 2, "rr_dynamic": None, "notes": [], "mode": "enforce"}
    monkeypatch.setattr(te, "plan", lambda *a, **k: dict(plan_ok))
    r = sl.evaluate("XAUUSD", scenario(), NOW, CFG, spread=.2)
    assert r["action"] == "WAIT" and any("SPREAD_TO_ATR_WIDE" in x for x in r["reasons"])
    plan_ok.update(spread={"ratio": 0.01, "limit": 0.15, "status": "ok"}, blocked=True, notes=["LIQUIDITY_IN_PATH: test"])
    r = sl.evaluate("XAUUSD", scenario(), NOW, CFG, spread=.2)
    assert r["action"] == "WAIT" and "LIQUIDITY_IN_PATH: test" in r["reasons"]
    monkeypatch.setenv("TARGET_ENGINE", "off")
    ref = sl.evaluate("XAUUSD", scenario(), NOW, CFG, spread=.2)["setup"]
    monkeypatch.setenv("TARGET_ENGINE", "enforce")
    plan_ok.update(blocked=False, notes=[], tp_dynamic=ref["tp"] + 1.0, rr_dynamic=3.0)
    r = sl.evaluate("XAUUSD", scenario(), NOW, CFG, spread=.2)
    assert r["action"] == "BUY" and r["setup"]["tp"] == ref["tp"] + 1.0 and r["setup"]["sl"] == ref["sl"] and r["setup"]["entry"] == ref["entry"]


def test_a_failing_plan_never_blocks_a_valid_setup(monkeypatch):
    monkeypatch.setenv("TARGET_ENGINE", "enforce")
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(te, "plan", boom)
    assert sl.evaluate("XAUUSD", scenario(), NOW, CFG, spread=.2)["action"] == "BUY"


# ---------------- F: multi-timeframe conflict ----------------

def A(side, h4, h1, m15, ev=None, atr=1.0):
    return mc.assess(side, {"h4": h4, "h1": h1, "m15": m15}, ev, atr)


def test_aligned_and_natural_differences_are_not_conflicts():
    assert A("buy", "up", "up", "up")["verdict"] == "ALIGNED"
    a = A("buy", "up", "up", "down")
    assert a["verdict"] == "NORMAL" and not a["blocks"] and "retracement" in a["reasons"][0]
    a = A("buy", "up", "down", "up")                                        # H1 pullback inside an H4 move that agrees
    assert a["verdict"] == "NORMAL" and not a["blocks"]
    assert A("sell", "down", "up", "down")["verdict"] == "NORMAL"


def test_real_conflict_needs_h4_and_h1_against_and_m15_not_turned():
    a = A("buy", "down", "down", "down")
    assert a["verdict"] == "CONFLICT" and a["blocks"] and "BOTH against" in a["reasons"][0]
    a = A("buy", "down", "down", "up")                                      # M15 already turned: a labelled counter-trend reversal
    assert a["verdict"] == "COUNTER" and not a["blocks"]
    a = A("buy", "down", "up", "down")                                      # only H4 against: single evidence
    assert a["verdict"] == "COUNTER" and not a["blocks"]
    a = A("sell", "up", "up", "up")
    assert a["blocks"]


def test_unknown_timeframes_are_neutral_and_listed_as_unverified():
    a = A("buy", "unknown", "up", "up")
    assert a["verdict"] == "ALIGNED" and a["unverified"] == ["H4"] and "unverified" in mc.info_line(a)
    assert not A("buy", "unknown", "down", "down")["blocks"]                 # one known opposition only


def test_same_evidence_is_counted_once():
    same = {"h4": {"level": 100.0}, "h1": {"level": 100.2}}
    a = A("buy", "down", "down", "down", same, atr=1.0)
    assert a["independent"] == 1 and a["verdict"] != "CONFLICT" and not a["blocks"] and "ONE piece of evidence" in a["reasons"][0]
    apart = {"h4": {"level": 100.0}, "h1": {"level": 104.0}}
    assert A("buy", "down", "down", "down", apart, atr=1.0)["blocks"]


def test_modes_and_gate_integration(monkeypatch):
    a = A("buy", "down", "down", "down")
    res = {"main": {"entry": 100, "sl": 99, "tp2": 103, "setup": {"mtf": a}}, "side": "buy", "score": 99}
    unified_engine.NEWS_NOW.clear()
    monkeypatch.setenv("MTF_CONFLICT", "observe")
    got = unified_engine._final_gate(res, "EURUSD", 1_000_000, True)
    assert not got or got[0] != "MTF_CONFLICT"                              # observe: no effect even with a perfect score
    monkeypatch.setenv("MTF_CONFLICT", "enforce")
    got = unified_engine._final_gate(res, "EURUSD", 1_000_000, True)
    assert got and got[0] == "MTF_CONFLICT" and "BOTH against" in got[1]     # enforce: points cannot override it
    res["main"]["setup"]["mtf"] = A("buy", "up", "up", "down")
    got = unified_engine._final_gate(res, "EURUSD", 1_000_000, True)
    assert not got or got[0] != "MTF_CONFLICT"


def test_info_lines_for_the_alert():
    m = {"setup": {"mtf": A("buy", "up", "down", "up"), "target_plan": {"status": "OK", "mode": "observe", "spread": {"ratio": 0.05, "limit": 0.15, "status": "ok"},
         "nearest": {"name": "EQH", "tf": "H1", "price": 103.5, "r": 3.5}, "blocked": False, "tp_dynamic": 103.3, "rr_dynamic": 3.3}}}
    txt = unified_engine._target_mtf_lines(m)
    assert "MTF: NORMAL" in txt and "Targets:" in txt and "[info only]" in txt and "EQH" in txt
    assert unified_engine._target_mtf_lines({}) == ""


def test_new_modules_cannot_trade_or_touch_weights():
    for mod in (te, mc):
        src = open(mod.__file__, encoding="utf-8").read()
        for banned in ("order_send", "OrderSend", "notify(", "weights", "unified_engine"):
            assert banned not in src, (mod.__name__, banned)
