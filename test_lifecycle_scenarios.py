"""Diagnostic scenarios: real event chains through the alert side (opportunities.observe), the unified engine (decide / run_market / check_active) and the
sync back into the opportunity rows the app shows. Each scenario states WHICH rule decided. Signals only."""
import json
import logging

import pytest

import ict_alerts
import markets
import opportunities as op
import unified_engine as ue
from test_unified_engine import NOW, SETUP, vote_all, main

UP = {"h4": "up", "h1": "up", "m15": "up", "fib_leg": "up"}


@pytest.fixture(autouse=True)
def snap(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "snap.json"))
    import protocol_grading
    monkeypatch.setattr(protocol_grading, "killzone", lambda ts: ("London", "London kill zone"))
    return tmp_path / "snap.json"


def rows(snap):
    return json.load(open(snap))["opps_rows"]


def live(snap):
    return [r for r in rows(snap) if r["status"] not in ("INVALIDATED", "EXPIRED")]


def setup(**kw):
    return dict(SETUP, trends=UP, confirm_tf="M5", confirm_bar_time=NOW - 400, **kw)


def confirm_now():
    vote_all(h1="up")
    main(setup=setup(), at=NOW - 60)
    uni = ue.run_market("XAUUSD", NOW)
    assert uni, ue._load()["decision"]["XAUUSD"]["reasons"]
    ict_alerts._opportunity_confirmed("XAUUSD", uni, 2, NOW)
    return uni


# ---- A: WATCH -> ARMED -> CONFIRMED, one card -------------------------------------------------------------------------------------
def test_watch_retest_confirmed_is_one_card_with_the_confirmation_tf(snap):
    k1 = op.observe("XAUUSD.m", "buy", "STATE_FLIP", 1993.0, None, NOW - 900, "up")
    k2 = op.observe("XAUUSD", "buy", "RETEST", 1993.5, None, NOW - 600, "up")
    k3 = op.observe("XAUUSD", "buy", "IFVG_RETEST", 1996.0, None, NOW - 300, "up")     # same idea, another alert class, anchor within 0.4%
    assert k1 == k2 == k3 and [r["label"] for r in rows(snap)] == ["ARMED"]
    uni = confirm_now()
    r = live(snap)
    assert len(r) == 1 and r[0]["status"] == "CONFIRMED_ENTRY" and r[0]["label"] == "CONFIRMED" and r[0]["confirm_tf"] == "M5"
    assert r[0]["h1_tag"] == "WITH_H1" and r[0]["uid"] == uni["id"] and r[0]["history"][-1][0] == "CONFIRMED"
    assert ue.run_market("XAUUSD", NOW + 30) is None                                    # no second CONFIRMED for the same cycle


def test_confirm_matches_the_idea_even_when_the_anchor_is_far_from_the_stop(snap):
    """The idea's anchor (sweep extreme) used to be compared with the stop within 0.4%: a wider stop left an orphan ARMED card next to the confirmed one."""
    op.observe("XAUUSD", "buy", "RETEST", 2004.0, None, NOW - 600, "up")               # 9.5 away from the early exit (> 0.4% of 2000 = 8) but inside 1.5x the risk
    op.observe("XAUUSD", "buy", "RETEST", 1999.0, None, NOW - 500, "up", tf="M5")       # another time frame: its own card, also the same idea
    confirm_now()
    r = live(snap)
    assert [x["status"] for x in r] == ["CONFIRMED_ENTRY"]                              # the siblings were merged, nothing stays stuck ARMED


# ---- B: stuck ideas say WHY ----------------------------------------------------------------------------------------------------
def test_stuck_armed_idea_reports_the_blocking_rule(monkeypatch, snap, caplog):
    op.observe("XAUUSD", "buy", "RETEST", 1993.0, None, NOW - 600, "up")
    monkeypatch.setenv("CONFIRM_FRESH_S", "420")                                       # B1: the confirmation candle is too old
    vote_all(h1="up")
    main(setup=dict(SETUP, trends=UP, confirm_tf="M5", confirm_bar_time=NOW - 2000), at=NOW - 60)
    assert ue.run_market("XAUUSD", NOW) is None
    with caplog.at_level(logging.INFO):
        kind = op.note_decision("XAUUSD", NOW, logging.getLogger("t"))
    r = rows(snap)[0]
    assert kind == "TTL_EXPIRED" and r["status"] == "AWAITING_CONFIRMATION" and "expired" in r["blocked_by"] and "stays ARMED" in caplog.text
    monkeypatch.setenv("CONFIRM_FRESH_S", "0")                                         # B2: the weekend gate
    monkeypatch.setenv("MARKET_HOURS_GATE", "1")
    monkeypatch.setattr(markets, "weekend_closed", lambda ts: True)
    main(setup=setup(), at=NOW - 60)
    ue.run_market("XAUUSD", NOW + 5)
    assert op.note_decision("XAUUSD", NOW + 5) == "MARKET_CLOSED" and rows(snap)[0]["blocked_kind"] == "MARKET_CLOSED"
    monkeypatch.setenv("MARKET_HOURS_GATE", "0")                                       # B3: against H1 without the proof a counter-H1 trade needs
    vote_all(h1="down")
    main(setup=dict(SETUP, trends={"h4": "up", "h1": "down", "m15": "up", "fib_leg": "up"}, confirm_tf="M5", confirm_bar_time=NOW - 400), at=NOW - 60)
    ue.run_market("XAUUSD", NOW + 10)
    assert op.note_decision("XAUUSD", NOW + 10) == "COUNTER_H1_GATED" and "counter-H1" in rows(snap)[0]["blocked_by"]


def test_reason_families():
    k = op.reason_kind
    assert k("confirmation expired: the M5 confirmation candle closed 900s ago") == "TTL_EXPIRED"
    assert k("the confirmation candle is too old (M5)") == "WAITING_CONFIRMATION_CANDLE" and k("the confirmation candle is a doji / indecision (body 10%)") == "NO_CONFIRM_CANDLE"
    assert k("score 60 below the threshold 75") == "LOW_SCORE" and k("net R:R 1.2 is below 2.0") == "LOW_RR"
    assert k("mandatory condition missing: retest") == "MANDATORY_MISSING" and k("counter-H1 needs a score of 85") == "COUNTER_H1_GATED"
    assert k("market closed (weekend)") == "MARKET_CLOSED"


# ---- C: INVALIDATED closes the cycle on every screen ------------------------------------------------------------------------
def test_invalidated_after_armed_closes_the_cycle(snap):
    op.observe("XAUUSD", "buy", "RETEST", 1993.0, None, NOW - 600, "up")
    op.observe("XAUUSD", "buy", "SETUP_INVALIDATED", 1993.0, None, NOW - 300, "up")
    r = rows(snap)
    assert [x["status"] for x in r] == ["INVALIDATED"]
    assert op.observe("XAUUSD", "buy", "RETEST", 1993.5, None, NOW - 200, "up") is None   # a late alert does not re-open it
    vote_all(h1="up")
    main(setup=setup(), at=NOW - 60)
    assert ue.run_market("XAUUSD", NOW) is None and "invalidated earlier" in ue._load()["decision"]["XAUUSD"]["reasons"][0]


def test_engine_invalidation_of_a_pending_setup_closes_the_armed_card(snap):
    """check_active invalidated the pending main setup (M15 closed beyond the early exit) but no opportunity row heard about it: the card stayed ARMED."""
    op.observe("XAUUSD", "buy", "RETEST", 1993.0, None, NOW - 600, "up")
    vote_all(h1="up")
    main(setup=setup(), at=NOW - 60)
    ue.check_active("XAUUSD", {"close": 1990.0}, NOW)                                  # full M15 candle closed under the 1995 early exit
    assert op.sync_unified("XAUUSD", NOW) is True
    r = rows(snap)[0]
    assert r["status"] == "INVALIDATED" and "invalidation level" in r["why"]
    assert op.sync_unified("XAUUSD", NOW + 1) is False                                 # processed once


def test_setup_invalidated_alert_cancels_the_confirmed_signal_everywhere(snap):
    uni = confirm_now()
    op.observe("XAUUSD", "buy", "SETUP_INVALIDATED", 1993.0, None, NOW + 60, "up")
    assert rows(snap)[0]["status"] == "INVALIDATED"
    st = ue._load()
    assert st["active"][uni["id"]]["status"] == "CANCELLED" and st["life"][uni["id"]]["state"] == "INVALIDATED"      # Trades / Office / Home agree
    import app_snapshot
    opens, closed = app_snapshot.trade_rows(st, NOW + 61)
    assert not [t for t in opens if t["id"] == uni["id"]] and [t for t in closed if t["id"] == uni["id"]]


# ---- D: trade ends -> the confirmed card follows -------------------------------------------------------------------------------
def test_confirmed_card_follows_the_trade_state_and_validity(snap):
    uni = confirm_now()
    assert op.sync_unified("XAUUSD", NOW + 5) in (True, False)
    r = rows(snap)[0]
    assert r["status"] == "CONFIRMED_ENTRY" and r["valid"] is True and r["trade_state"] == "CONFIRMED"
    a = ue._load()["active"][uni["id"]]
    op.sync_unified("XAUUSD", a["expires"] + 10)                                       # the entry window is over: still followed, but not enterable
    assert rows(snap)[0]["valid"] is False
    import lifecycle
    st = ue._load()
    lifecycle.move(st["life"], uni["id"], "TP_HIT", NOW + 900, "target")
    ue._save(st)
    op.sync_unified("XAUUSD", NOW + 901)
    r = rows(snap)[0]
    assert r["status"] == "EXPIRED" and "trade closed: TP_HIT" in r["why"]


def test_tick_expires_ideas_without_a_new_alert(snap):
    op.observe("EURUSD", "buy", "STATE_FLIP", 1.1, None, NOW, "up")
    op.tick(NOW + 7 * 3600)
    assert rows(snap)[0]["status"] == "EXPIRED"


# ---- D: the open list only receives entries that pass the final gate; notifications open the right tab -----------------------------------
def test_final_gate_keeps_a_news_blocked_entry_out_of_open_and_audits_it(monkeypatch, tmp_path, snap):
    monkeypatch.setenv("OPP_AUDIT_FILE", str(tmp_path / "audit.jsonl"))
    vote_all(h1="up")
    main(setup=setup(), at=NOW - 60)
    ue.NEWS_NOW["XAUUSD"] = "USD CPI"
    try:
        assert ue.run_market("XAUUSD", NOW) is None
        d = ue._load()
        assert d["active"] == {} and "not listed as open" in d["decision"]["XAUUSD"]["reasons"][0]
        assert "NEWS_BLOCK" in (tmp_path / "audit.jsonl").read_text()
    finally:
        ue.NEWS_NOW.clear()
    uni = ue.run_market("XAUUSD", NOW + 5)                                            # the news window is over: the same entry is listed
    assert uni and uni["id"] in ue._load()["active"]


def test_final_gate_codes(monkeypatch):
    res = {"main": {"entry": 2000.0, "sl": 1990.0, "tp2": 2020.0, "early_exit": 1995.0, "trends": {"h4": "up"}}, "side": "buy", "score": 80, "counter_trend": False}
    assert ue._final_gate(res, "XAUUSD", NOW, True) is None
    assert ue._final_gate(res, "XAUUSD", NOW, False)[0] == "FEED_LATE"
    assert ue._final_gate(dict(res, score=70), "XAUUSD", NOW, True)[0] == "LOW_SCORE"
    assert ue._final_gate(dict(res, counter_trend=True, score=80), "XAUUSD", NOW, True)[0] == "COUNTER_H1_GATED"
    assert ue._final_gate(dict(res, main=dict(res["main"], tp2=2012.0)), "XAUUSD", NOW, True)[0] == "LOW_RR"
    assert ue._final_gate(dict(res, main=dict(res["main"], early_exit=2005.0)), "XAUUSD", NOW, True)[0] == "INVALIDATION_MISMATCH"


def test_notification_payload_carries_tab_and_target():
    import alert_backend
    got = []
    alert_backend.register(got.append)
    try:
        ict_alerts.notify("[UNIFIED CONFIRMED BUY] XAUUSD entry", entry=True, side="buy", decision_id="d1", target_id="XAUUSD-UNI-buy-s1")
        ict_alerts.notify("IFVG CONFIRMED XAUUSD ANALYSIS ONLY", entry=True, side="buy", decision_id="d2")
    finally:
        alert_backend.register(None)
    assert (got[0]["kind"], got[0]["tab"], got[0]["target"]) == ("CONFIRMED", "open", "XAUUSD-UNI-buy-s1")
    assert (got[1]["kind"], got[1]["tab"], got[1]["target"]) == ("ENTRY", "opps", "")        # an analysis alert never lands on the empty open list


def test_final_gate_checks_the_strategy_votes_when_reported():
    res = {"main": {"entry": 2000.0, "sl": 1990.0, "tp2": 2020.0, "early_exit": 1995.0, "trends": {"h4": "up"}}, "side": "buy", "score": 80, "counter_trend": False,
           "levels": {"smc": "CONFIRMED", "scalper": "CONFIRMED"}, "pulse": "SUPPORTIVE"}
    assert ue._final_gate(res, "XAUUSD", NOW, True) is None
    assert ue._final_gate(dict(res, levels={"smc": "CONFIRMED", "scalper": "SETUP"}), "XAUUSD", NOW, True)[0] == "MODULES"
    assert ue._final_gate(dict(res, counter_trend=True, score=90, pulse="CONFLICTED"), "XAUUSD", NOW, True)[0] == "MODULES"
