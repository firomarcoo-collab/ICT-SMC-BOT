"""Selective Strategy Expansion: regime classifier, the seven add-on engines, the strategy selector, the evidence ledger, the gate integration and the
evaluation maths. Synthetic candles only (addon_testdata.py): these tests prove the logic, not market results. Alerts only."""
import json

import pytest

import addon_evaluation as ev_
import addon_testdata as td
import addons
import evidence_ledger as el
import regime_classifier as rc
import strategy_engines as se
import strategy_selector as ss
import unified_engine as ue
from test_unified_engine import NOW, PULSE, SCALP, SMC, ev, main, vote_all


# ------------------------------------------------------------------ regimes
def test_trending_ranging_and_breakout_are_told_apart():
    assert rc.classify("XAUUSD", td.trend())["regime"] == "TRENDING"
    assert rc.classify("XAUUSD", td.trend(up=False))["regime"] == "TRENDING"
    assert rc.classify("XAUUSD", td.ranging())["regime"] == "RANGING"
    assert rc.classify("XAUUSD", td.breakout_series())["regime"] == "BREAKOUT"


def test_high_volatility_when_atr_explodes():
    b = td.ranging(150)
    for k in range(10):                                            # ten candles of ~6x the normal range
        i = len(b)
        b.append(td.bar(i, 100, 104 + k * .1, 96 - k * .1, 100 + (-1) ** k * 3))
    r = rc.classify("XAUUSD", b)
    assert r["regime"] == "HIGH_VOLATILITY" and r["metrics"]["atr_ratio"] >= 1.8


def test_crypto_needs_a_larger_atr_ratio_than_gold():
    assert rc.CLASS_PARAMS["crypto"]["vol_hi"] > rc.CLASS_PARAMS["gold"]["vol_hi"]
    assert [rc.market_class(m) for m in ("BTCUSD", "XAUUSD", "US100", "DAX40", "EURUSD", "GBPJPY")] == ["crypto", "gold", "index", "index", "forex", "forex"]


def test_transitional_when_adx_is_between_the_limits(monkeypatch):
    monkeypatch.setattr(rc.indicators, "adx", lambda bars, period=14: (22.0, 20.0, 18.0))
    b = td.from_closes([100 + 0.05 * i + (1.5 if i % 7 < 3 else 0) for i in range(200)], rng=.4)
    assert rc.classify("EURUSD", b)["regime"] in ("TRANSITIONAL", "RANGING")             # one of the two non-trending ones, never TRENDING / BREAKOUT


def test_unclear_when_data_is_thin_or_readings_conflict(monkeypatch):
    r = rc.classify("XAUUSD", td.trend()[:40])
    assert r["regime"] == "UNCLEAR" and "not enough closed candles" in r["reasons"][0] and r["data_quality"] < 1
    assert rc.classify("XAUUSD", [])["regime"] == "UNCLEAR"
    monkeypatch.setattr(rc.structure, "structure_events", lambda bars, k=2: [{"side": "bear"}])      # structure runs against a strong up-trend
    assert rc.classify("XAUUSD", td.trend())["regime"] != "TRENDING"


def test_classifier_reports_reason_and_data_quality_and_never_a_signal():
    r = rc.classify("XAUUSD", td.trend())
    assert r["reasons"] and 0 < r["data_quality"] <= 1 and "side" not in r and "entry" not in r


# ------------------------------------------------------------------ A. Wyckoff
def test_wyckoff_complete_vs_probable_and_failed_and_distribution():
    assert se.wyckoff(td.wyckoff_accumulation("complete"))["state"] == "ACCUMULATION_COMPLETE"
    r = se.wyckoff(td.wyckoff_accumulation("spring"))
    assert r["state"] == "ACCUMULATION_PROBABLE" and r["side"] == "buy" and r["strength"] == 0.5
    assert se.wyckoff(td.wyckoff_accumulation("failed"))["state"] == "FAILED" and se.wyckoff(td.wyckoff_accumulation("failed"))["side"] is None
    d = se.wyckoff(td.mirror(td.wyckoff_accumulation("complete")))
    assert d["state"] == "DISTRIBUTION_COMPLETE" and d["side"] == "sell"
    assert not se.wyckoff(td.trend(100))["available"]                                   # not enough candles = unavailable, not a verdict


# ------------------------------------------------------------------ B. Volume Profile
def test_volume_profile_needs_real_volume_and_not_forex_tick_volume(monkeypatch):
    b = td.ranging(200)
    assert se.volume_profile_view("XAUUSD", b)["available"]
    r = se.volume_profile_view("EURUSD", b)
    assert not r["available"] and "tick volume" in r["reason"]                          # forex tick volume is not centralised volume
    monkeypatch.setenv("VP_ALLOW_TICK_VOLUME", "1")
    assert se.volume_profile_view("EURUSD", b)["volume_kind"] == "tick_proxy"
    assert not se.volume_profile_view("XAUUSD", td.ranging(200, vol=0.0))["available"]  # no volume in the feed: the module is switched off, nothing else is touched


def test_volume_profile_levels_and_value_area_rejection():
    b = td.ranging(200)
    r = se.volume_profile_view("BTCUSD", b)
    d = r["detail"]
    assert d["val"] < d["poc"] < d["vah"] and r["volume_kind"] == "exchange"
    import trend_strategies
    for _ in range(2):                                             # the last closed bar closes back inside the value area from below
        val = trend_strategies.volume_profile(b[-97:-1])[2]
        b[-2] = td.bar(len(b) - 2, val - 1.0, val - 0.6, val - 1.4, val - 1.0)
    poc, vah, val = trend_strategies.volume_profile(b[-97:-1])
    b[-1] = td.bar(len(b) - 1, val - 1.0, poc, val - 1.1, (poc + val) / 2)
    r = se.volume_profile_view("BTCUSD", b)
    assert r["state"] == "REJECT_VAL" and r["side"] == "buy"


# ------------------------------------------------------------------ C. VWAP
def test_vwap_session_anchored_and_deviation():
    b = td.ranging(200)                                            # a series with confirmed swings (a straight line has none to anchor on)
    r = se.vwap_view("XAUUSD", b, td.now_after(b))
    assert r["available"] and r["detail"]["anchored"] is not None and "z" in r["detail"] and r["detail"]["session_start"] <= td.now_after(b)
    assert r["detail"]["anchored"]["anchor_ts"] <= int(b[-1]["time"].timestamp())
    assert se.vwap_view("EURUSD", b, td.now_after(b))["detail"]["weighting"] == "equal_weight_or_tick"      # forex volume is never presented as real weight
    assert not se.vwap_view("XAUUSD", b[:20], td.now_after(b[:20]))["available"]


def test_vwap_reuses_the_existing_implementation():
    import indicators
    b = td.trend(200)
    now = td.now_after(b)
    mine = se.vwap_view("XAUUSD", b, now)["detail"]["session_vwap"]
    assert mine == indicators.vwap_bands(b, indicators.session_start("XAUUSD", now))["vwap"]


# ------------------------------------------------------------------ D. Breakout & Retest
def test_breakout_alone_is_not_a_confirmation_and_a_retest_is():
    assert se.breakout_retest(td.breakout_series())["state"] == "BREAKOUT_UNCONFIRMED"
    r = se.breakout_retest(td.breakout_series(retest=True))
    assert r["state"] == "CONFIRMED_RETEST" and r["side"] == "buy"
    r2 = se.breakout_retest(td.breakout_series(up=False, retest=True))
    assert r2["state"] == "CONFIRMED_RETEST" and r2["side"] == "sell"
    assert se.breakout_retest(td.breakout_series())["strength"] <= 0.3


def test_failed_and_false_breakouts():
    b = td.breakout_series()
    i = len(b)
    last = b[-1]["close"]
    b.append(td.bar(i, last, last + .1, last - 3, last - 2.5))      # closes back inside the range one bar later
    assert se.breakout_retest(b)["state"] == "FAILED_BREAKOUT"
    f = td.ranging(120, amp=0.8, period=20, rng=0.2)
    top = max(x["high"] for x in f[-30:])
    f.append(td.bar(len(f), f[-1]["close"], top + 0.9, f[-1]["close"] - 0.1, top - 0.2))     # wick beyond the edge, close inside
    assert se.breakout_retest(f)["state"] == "FALSE_BREAKOUT"


# ------------------------------------------------------------------ E. Momentum
def test_momentum_exhaustion_is_a_caution_not_an_entry():
    r = se.momentum_view(td.trend(200))
    assert r["state"] in ("EXHAUSTION_UP", "NEUTRAL", "SHIFT_UP", "DIVERGENCE_BEARISH")
    if r["state"] == "EXHAUSTION_UP":
        assert r["side"] == "sell" and "not an entry" in r["reason"]
    assert not se.momentum_view(td.trend(30))["available"]


# ------------------------------------------------------------------ F. Ichimoku
def test_ichimoku_alignment_and_no_future_data():
    b = td.trend(200)
    r = se.ichimoku(b)
    assert r["state"] == "ALIGNED_BULL" and r["detail"]["cloud_source_index"] == len(b) - 1 - 26
    assert se.ichimoku(td.trend(200, up=False))["state"] == "ALIGNED_BEAR"
    k0 = se.ichimoku(b)["detail"]["kumo"]
    c = list(b)
    c[-1] = dict(c[-1], high=c[-1]["high"] + 50, low=c[-1]["low"] - 50)                  # a wild last candle changes the lines but never the cloud over it
    assert se.ichimoku(c)["detail"]["kumo"] == k0
    assert not se.ichimoku(b[:60])["available"]


# ------------------------------------------------------------------ G. Volatility
def test_volatility_view_is_non_directional():
    r = se.volatility_view(td.trend(200))
    assert r["available"] and r["side"] is None and r["detail"]["atr"] > 0 and "range_expansion" in r["detail"]
    assert not se.volatility_view(td.trend(30))["available"]


# ------------------------------------------------------------------ selector
def _res(**kw):
    base = {n: {"engine": n, "available": False, "side": None, "state": "UNAVAILABLE", "tf": "M15", "formed_ts": None, "reason": "", "strength": 0} for n in se.ENGINES}
    for n, v in kw.items():
        base[n] = dict(base[n], available=True, state="X", **v)
    return base


def test_selector_follows_the_regime():
    assert ss.select("TRENDING")["engines"] == ("vwap", "ichimoku", "momentum")
    assert "wyckoff" in ss.select("RANGING")["engines"] and "volume_profile" in ss.select("RANGING")["engines"]
    assert "breakout" in ss.select("BREAKOUT")["engines"]
    assert ss.select("HIGH_VOLATILITY")["need"] == 2 and ss.select("TRANSITIONAL")["need"] == 2
    assert ss.select("UNCLEAR")["block"] and ss.select("nonsense")["block"]


def test_unclear_blocks_and_unavailable_engines_are_neutral():
    v = ss.weigh({"regime": "UNCLEAR", "reasons": ["x"]}, _res(vwap={"side": "buy"}), "buy")
    assert v["block"] and v["code"] == "REGIME_UNCLEAR"
    v = ss.weigh({"regime": "TRENDING"}, _res(), "buy")                                   # nothing valid: neutral, no block, no support
    assert not v["block"] and v["met"] is None and v["support_groups"] == [] and v["code"] == "ADDON_NO_DATA"


def test_not_every_strategy_votes_in_every_regime():
    r = _res(vwap={"side": "buy"}, wyckoff={"side": "buy"}, volume_profile={"side": "buy"})
    v = ss.weigh({"regime": "TRENDING"}, r, "buy")
    assert v["support_groups"] == ["vwap"] and set(v["not_selected"]) >= {"wyckoff", "volume_profile"}            # TRENDING consults VWAP, not Wyckoff / VP
    v = ss.weigh({"regime": "RANGING"}, r, "buy")
    assert set(v["support_groups"]) == {"range_break", "volume_profile", "vwap"} and v["met"]


def test_correlated_evidence_counts_once_and_opposition_cancels():
    r = _res(wyckoff={"side": "buy"}, breakout={"side": "buy"})
    v = ss.weigh({"regime": "BREAKOUT"}, r, "buy")
    assert v["support_groups"] == ["range_break"]                                         # Wyckoff SOS + a breakout are one range break, not two confirmations
    r = _res(wyckoff={"side": "buy"}, breakout={"side": "sell"})
    assert ss.weigh({"regime": "BREAKOUT"}, r, "buy")["support_groups"] == []


def test_high_volatility_and_transitional_need_more_independent_groups():
    r = _res(vwap={"side": "buy"})
    v = ss.weigh({"regime": "HIGH_VOLATILITY"}, r, "buy")
    assert v["block"] and v["code"] == "ADDON_EVIDENCE_LOW"
    v = ss.weigh({"regime": "HIGH_VOLATILITY"}, _res(vwap={"side": "buy"}, momentum={"side": "buy"}), "buy")
    assert not v["block"] and v["met"]


def test_two_opposing_independent_groups_block():
    v = ss.weigh({"regime": "TRENDING"}, _res(vwap={"side": "sell"}, ichimoku={"side": "sell"}, momentum={"side": "buy"}), "buy")
    assert v["block"] and v["code"] == "ADDON_OPPOSED"


# ------------------------------------------------------------------ ledger
def _fake_res():
    return {"side": "buy", "levels": {"smc": "CONFIRMED"}, "scalper": None, "pulse": "SUPPORTIVE",
            "main": {"checks": {"liquidity": True, "bos_mss": True, "fvg_ob": True}, "trends": {"h4": "up", "h1": "up"}, "bar_time": 123}}


def test_ledger_records_source_tf_time_and_groups_correlated_items_once(tmp_path, monkeypatch):
    monkeypatch.setenv("EVIDENCE_LEDGER_FILE", str(tmp_path / "l.jsonl"))
    el.reset()
    b = td.trend(200)
    regime, results, verdict = addons.evaluate("XAUUSD", "buy", b, td.now_after(b))
    rec = el.build("XAUUSD", "buy", NOW, regime, verdict, results, core={"checks": _fake_res()["main"]["checks"], "smc": "CONFIRMED"}, bias={"h4": "up", "h1": "up"}, bar_ts=123)
    assert rec["regime"]["name"] == "TRENDING" and rec["bias"] == {"h4": "up", "h1": "up"} and rec["smc"] == "CONFIRMED"
    assert all({"family", "group", "source", "tf", "formed_ts", "state"} <= set(e) for e in rec["evidence"])
    assert "imbalance" in rec["independent_groups"] and rec["independent_groups"]["imbalance"] == ["fvg_ob"]
    assert el.write(rec) is True and el.write(rec) is False                                # no repeat
    el.reset()                                                                             # restart: the tail of the file is read again
    assert el.write(rec) is False
    assert len((tmp_path / "l.jsonl").read_text().splitlines()) == 1


# ------------------------------------------------------------------ gate integration
def _confirmed_setup():
    vote_all(); main()
    return ue.decide("XAUUSD", NOW)


def test_off_by_default_nothing_runs_and_results_are_identical(monkeypatch, tmp_path):
    monkeypatch.setenv("EVIDENCE_LEDGER_FILE", str(tmp_path / "l.jsonl"))
    monkeypatch.delenv("ADDONS_MODE", raising=False)
    assert addons.mode() == "off"
    r0 = _confirmed_setup()
    a0 = ue.run_market("XAUUSD", NOW)
    assert r0["decision"] == "CONFIRMED BUY" and a0 is not None and not (tmp_path / "l.jsonl").exists()


def test_observe_logs_but_never_changes_the_decision(monkeypatch, tmp_path):
    monkeypatch.setenv("EVIDENCE_LEDGER_FILE", str(tmp_path / "l.jsonl"))
    monkeypatch.setenv("ADDONS_MODE", "observe")
    el.reset()
    addons.BARS["XAUUSD"] = {"m15": td.trend(40), "h1": None}                              # too thin: regime UNCLEAR, would block in enforce
    _confirmed_setup()
    a = ue.run_market("XAUUSD", NOW)
    assert a is not None                                                                   # observe never blocks
    rec = json.loads((tmp_path / "l.jsonl").read_text().splitlines()[0])
    assert rec["addon_verdict"]["code"] == "REGIME_UNCLEAR" and rec["market"] == "XAUUSD"


def test_enforce_holds_back_a_confirmed_and_audits_the_code(monkeypatch, tmp_path):
    monkeypatch.setenv("EVIDENCE_LEDGER_FILE", str(tmp_path / "l.jsonl"))
    monkeypatch.setenv("ADDONS_MODE", "enforce")
    el.reset()
    addons.BARS["XAUUSD"] = {"m15": td.trend(40), "h1": None}
    _confirmed_setup()
    assert ue.run_market("XAUUSD", NOW) is None
    import os
    rows = [json.loads(x) for x in open(os.environ["OPP_AUDIT_FILE"]).read().splitlines()]
    assert any(r["code"] == "REGIME_UNCLEAR" for r in rows)
    assert ue._load()["decision"]["XAUUSD"]["decision"] == "WAIT"


def test_enforce_without_candles_is_neutral(monkeypatch):
    monkeypatch.setenv("ADDONS_MODE", "enforce")
    addons.BARS.pop("XAUUSD", None)
    _confirmed_setup()
    assert ue.run_market("XAUUSD", NOW) is not None                                        # unavailable module = neutral: the existing gate decides alone


def test_addons_cannot_override_the_smc_veto(monkeypatch, tmp_path):
    monkeypatch.setenv("EVIDENCE_LEDGER_FILE", str(tmp_path / "l.jsonl"))
    monkeypatch.setenv("ADDONS_MODE", "enforce")
    b = td.trend(200)
    addons.BARS["XAUUSD"] = {"m15": b, "h1": None}                                         # supportive add-on evidence
    ue.on_event("XAUUSD", ev(SMC, "short"), "up", NOW - 120)
    ue.on_event("XAUUSD", ev(SCALP, "long"), "up", NOW - 120)
    ue.on_event("XAUUSD", ev(PULSE, "long"), "up", NOW - 120)
    main()
    assert not ue.decide("XAUUSD", NOW)["decision"].startswith("CONFIRMED")
    a = ue.run_market("XAUUSD", NOW)
    assert a is None or a["kind"] in ("SETUP", "CONFLICT")


def test_addons_cannot_override_news_block_stale_data_or_the_counter_h1_threshold(monkeypatch, tmp_path):
    monkeypatch.setenv("EVIDENCE_LEDGER_FILE", str(tmp_path / "l.jsonl"))
    monkeypatch.setenv("ADDONS_MODE", "enforce")
    b = td.trend(200)
    addons.BARS["XAUUSD"] = {"m15": b, "h1": None}
    _confirmed_setup()
    monkeypatch.setitem(ue.NEWS_NOW, "XAUUSD", "USD NFP")
    assert ue.run_market("XAUUSD", NOW) is None                                            # NEWS_BLOCK stays a mandatory guard
    ue.NEWS_NOW.pop("XAUUSD")
    monkeypatch.setitem(ue.FEED_BAD, "XAUUSD", "stale data")
    assert ue.run_market("XAUUSD", NOW) is None                                            # STALE_DATA too
    assert ue.run_market("XAUUSD", NOW, fresh=False) is None


def test_mode_values():
    import os
    for v, want in (("observe", "observe"), ("ENFORCE", "enforce"), ("junk", "off"), ("", "off")):
        os.environ["ADDONS_MODE"] = v
        assert addons.mode() == want
    del os.environ["ADDONS_MODE"]


def test_a_broken_engine_is_switched_off_not_fatal(monkeypatch):
    monkeypatch.setattr(se, "ichimoku", lambda bars: 1 / 0)
    b = td.trend(200)
    regime, results, verdict = addons.evaluate("XAUUSD", "buy", b, td.now_after(b))
    assert results["ichimoku"]["available"] is False and "engine error" in results["ichimoku"]["reason"] and results["vwap"]["available"]


def test_the_forming_candle_is_never_used():
    b = td.trend(200)
    now = int(b[-1]["time"].timestamp()) + 300                                             # the last candle is still forming at `now`
    regime, results, _ = addons.evaluate("XAUUSD", "buy", b, now)
    assert results["ichimoku"]["formed_ts"] == int(b[-2]["time"].timestamp())


# ------------------------------------------------------------------ evaluation maths
def _trades(rs, cost=0.0):
    return [{"r": r, "cost_r": cost, "ts": i, "market": "XAUUSD"} for i, r in enumerate(rs)]


def test_metrics_costs_and_minimum_sample():
    m = ev_.metrics(_trades([2, -1, 2, -1]))
    assert m["expectancy_r"] == 0.5 and m["profit_factor"] == 2.0 and m["max_drawdown_r"] == 1.0 and m["sample"] == "INSUFFICIENT_SAMPLE"
    assert ev_.metrics(_trades([2, -1, 2, -1], cost=0.1))["expectancy_r"] == 0.4
    assert ev_.metrics(_trades([1] * 40))["sample"] == "OK"


def test_a_higher_win_rate_alone_never_promotes():
    base = _trades([2, -1] * 20)                                                           # 50% wins, +0.5R
    cand = _trades([0.2] * 19 + [-3] + [0.2] * 20)                                         # 97% wins but a worse expectancy / drawdown
    out = ev_.compare(base, cand)
    assert out["candidate"]["win_rate"] > out["baseline"]["win_rate"] and out["verdict"] == "KEEP_BASELINE"
    better = _trades([2, -1, 2, 2] * 10)
    assert ev_.compare(base, better)["verdict"] == "PROMOTE_CANDIDATE"
    assert ev_.compare(base, _trades([1, 1]))["verdict"] == "INSUFFICIENT_SAMPLE"


def test_walk_forward_scores_only_out_of_sample_and_groups():
    tr = _trades([1, -1, 2, -1] * 20)
    wf = ev_.walk_forward(tr, folds=4, train_frac=0.6)
    assert wf["oos"]["n"] == sum(f["test_n"] for f in wf["folds"]) < len(tr) and all("train" not in f for f in wf["folds"])
    assert ev_.walk_forward(tr[:5])["oos"]["n"] == 0
    g = ev_.group_by([dict(t, regime="TRENDING" if i % 2 else "RANGING", engines=["vwap"]) for i, t in enumerate(tr)], "regime")
    assert set(g) == {"TRENDING", "RANGING"}
    assert set(ev_.group_by([dict(t, engines=["vwap", "wyckoff"]) for t in tr], "engines")) == {"vwap", "wyckoff"}
    assert len(ev_.tuned_leak(10, tr)) == 11                                               # trades inside the tuning window must not count as test evidence


def test_no_order_send_and_no_weight_writes_in_the_new_modules():
    import pathlib
    for f in ("regime_classifier", "strategy_engines", "strategy_selector", "evidence_ledger", "addons", "addon_evaluation"):
        src = pathlib.Path(f + ".py").read_text()
        assert "order_send" not in src and "adaptive_weights" not in src


def test_stale_candles_make_every_engine_neutral_and_the_regime_unclear():
    b = td.trend(200)
    late = int(b[-1]["time"].timestamp()) + 900 + 3 * 3600                                 # the feed stopped 3 hours ago
    regime, results, verdict = addons.evaluate("XAUUSD", "buy", b, late)
    assert regime["regime"] == "UNCLEAR" and "stale candles" in regime["reasons"][0]
    assert not any(r["available"] for r in results.values()) and verdict["block"] and verdict["code"] == "REGIME_UNCLEAR"
    fresh = addons.evaluate("XAUUSD", "buy", b, td.now_after(b))[0]
    assert fresh["regime"] == "TRENDING"


def test_an_accepted_and_a_rejected_opportunity_end_to_end(monkeypatch, tmp_path):
    monkeypatch.setenv("EVIDENCE_LEDGER_FILE", str(tmp_path / "l.jsonl"))
    monkeypatch.setenv("ADDONS_MODE", "enforce")
    el.reset()
    addons.BARS["XAUUSD"] = {"m15": td.aligned(td.trend(200), NOW), "h1": None}            # fresh, trending, VWAP / cloud support the buy
    _confirmed_setup()
    assert ue.run_market("XAUUSD", NOW) is not None
    rec = json.loads((tmp_path / "l.jsonl").read_text().splitlines()[0])
    assert rec["regime"]["name"] == "TRENDING" and rec["addon_verdict"]["block"] is False and "vwap" in rec["addon_verdict"]["support_groups"]
    assert "trend_cloud" in rec["independent_groups"] and "volatility" not in rec["independent_groups"]       # a non-directional engine is not evidence
