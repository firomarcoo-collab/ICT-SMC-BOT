"""Counter-H1 CONFIRMED path, per-pair lifecycle isolation, broker suffixes and the dead-cycle block. Signals only."""
import json

import pytest

import markets
import opportunities as op
import strategy_skills as sk
import unified_engine as ue
from test_unified_engine import NOW, SETUP, CHECKS, vote_all, main

QX = {"room": 2.0, "amd": "manipulation/aligned"}
CT_BUY = dict(SETUP, trends={"h4": "up", "h1": "down", "m15": "up", "fib_leg": "up"}, qx=QX, score100=95)
AL_BUY = dict(SETUP, trends={"h4": "up", "h1": "up", "m15": "up", "fib_leg": "up"})
T = 1_800_000_000


@pytest.fixture(autouse=True)
def kill_zone(monkeypatch, tmp_path):
    import protocol_grading
    monkeypatch.setattr(protocol_grading, "killzone", lambda ts: ("London", "London kill zone"))
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "snap.json"))


def go(setup):
    vote_all(h1="down")
    main(setup=setup)
    return ue.decide("XAUUSD", NOW)


def test_aligned_signal_unchanged_no_counter_flag():
    vote_all(h1="up")
    main(setup=AL_BUY)
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "CONFIRMED BUY" and not r.get("counter_trend")


def test_counter_h1_confirms_with_warning_when_all_checks_pass(monkeypatch):
    monkeypatch.setenv("SCALPER_ROLE", "required")                       # these assertions are about the old module-weighted arithmetic; the context role has test_scalper_context.py
    r = go(CT_BUY)
    assert r["decision"] == "CONFIRMED BUY", r["reasons"]
    assert r["counter_trend"]["h1"] == "down"
    a = ue.run_market("XAUUSD", NOW)
    assert a and "COUNTER-H1 TRADE" in a["text"] and "عكس H1" in a["text"]
    assert ue._load()["active"][a["id"]]["counter_trend"] is True


def test_counter_h1_needs_room_amd_killzone(monkeypatch):
    r = go(dict(CT_BUY, qx={"room": 1.0, "amd": "manipulation/aligned"}))
    assert r["decision"] == "WAIT" and "next liquidity" in " ".join(r["reasons"])
    r = go(dict(CT_BUY, qx={"room": 2.0, "amd": "manipulation"}))
    assert r["decision"] == "WAIT" and "AMD" in " ".join(r["reasons"])
    import protocol_grading
    monkeypatch.setattr(protocol_grading, "killzone", lambda ts: (None, "outside"))
    r = go(CT_BUY)
    assert r["decision"] == "WAIT" and "kill zone" in " ".join(r["reasons"])


def test_counter_h1_needs_the_higher_score(monkeypatch):
    monkeypatch.setenv("COUNTER_TREND_CONFIRM_SCORE", "101")
    r = go(CT_BUY)
    assert r["decision"] == "WAIT" and "counter-H1 needs a score" in " ".join(r["reasons"])


def test_counter_h1_can_be_switched_off_and_m15_conflict_still_blocks(monkeypatch):
    r = go(dict(CT_BUY, trends={"h4": "up", "h1": "down", "m15": "down", "fib_leg": "up"}))
    assert r["decision"] == "WAIT" and "M15 structure" in " ".join(r["reasons"])
    monkeypatch.setenv("COUNTER_TREND_CONFIRM", "0")
    r = go(CT_BUY)
    assert r["decision"] == "WAIT" and "H1 (down)" in " ".join(r["reasons"])


def test_h4_also_against_raises_the_bar(monkeypatch):
    assert sk.counter_trend_need(False) == 85 and sk.counter_trend_need(True) == 90


def test_retest_depth_and_tag():
    d = sk.retest_depth(1.07, {"low": 1.0, "high": 1.1}, "buy")        # only 30% back from the high: not OTE, premium half = wrong for a BUY
    assert d["zone"] == "premium" and d["ok"] is False and d["ote"] is False
    d = sk.retest_depth(1.03, {"low": 1.0, "high": 1.1}, "buy")        # 70% deep: OTE, discount half
    assert d["ote"] is True and d["ok"] is True
    assert sk.retest_depth(1.09, {"low": 1.0, "high": 1.1}, "buy")["ok"] is False
    assert sk.retest_depth(1, None, "buy")["ok"] is None
    assert sk.h1_tag("buy", "down") == "COUNTER_H1" and sk.h1_tag("sell", "down") == "WITH_H1" and sk.h1_tag("buy", None) == "UNKNOWN"


def test_broker_suffixes_collapse_to_one_pair():
    assert {markets.canonical(x) for x in ("XAUUSD", "XAUUSD.m", "XAUUSDm", "gold")} == {"XAUUSD"}
    assert markets.canonical("USDJPY.pro") == "USDJPY" and markets.canonical("NAS100.m") == markets.canonical("US100") == "NAS100"
    assert markets.canonical("NEWSYM") == "NEWSYM"


def test_pairs_are_isolated_and_xauusd_m_is_the_same_pair(tmp_path):
    k1 = op.observe("XAUUSD.m", "buy", "STATE_FLIP", 2000.0, None, T)
    k2 = op.observe("XAUUSD", "buy", "RETEST", 2000.3, None, T + 60)
    k3 = op.observe("USDJPY", "buy", "STATE_FLIP", 150.0, None, T)
    k4 = op.observe("BTCUSD", "buy", "STATE_FLIP", 44000.0, None, T)
    assert k1 == k2 and len({k1, k3, k4}) == 3
    rows = json.load(open(tmp_path / "snap.json"))["opps_rows"]
    assert sorted(r["market"] for r in rows) == ["BTCUSD", "USDJPY", "XAUUSD"]
    op.observe("USDJPY", "buy", "INVALIDATED", 150.0, None, T + 10)                # one pair's invalidation never touches another
    st = {r["market"]: r["status"] for r in json.load(open(tmp_path / "snap.json"))["opps_rows"]}
    assert st == {"XAUUSD": "AWAITING_CONFIRMATION", "USDJPY": "INVALIDATED", "BTCUSD": "WATCH"}


def test_per_pair_ttl(monkeypatch, tmp_path):
    monkeypatch.setenv("OPP_TTL_H_BTCUSD", "1")
    op.observe("BTCUSD", "buy", "STATE_FLIP", 44000.0, None, T)
    op.observe("XAUUSD", "buy", "STATE_FLIP", 2000.0, None, T)
    op.rows(T + 2 * 3600)
    st = {r["market"]: r["status"] for r in op.rows(T + 2 * 3600)}
    assert st == {"BTCUSD": "EXPIRED", "XAUUSD": "WATCH"}


def test_invalidated_idea_cannot_be_confirmed_or_notified_again(tmp_path):
    vote_all(h1="up")
    main(setup=AL_BUY)
    op.observe("XAUUSD", "buy", "INVALIDATED", 1995.0, None, NOW - 30)         # the idea's anchor = the main signal's invalidation level
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "CONFIRMED BUY"
    assert ue.run_market("XAUUSD", NOW) is None                                  # but the dead-cycle gate holds the alert back
    assert "invalidated earlier" in ue._load()["decision"]["XAUUSD"]["reasons"][0]


def test_confirmed_row_carries_score_tag_and_counter_flag(tmp_path):
    op.observe("XAUUSD", "buy", "RETEST", 1990.0, None, T)
    op.confirm("XAUUSD", "buy", "u1", 2000.0, 1990.0, [2020.0], 1990.0, "down", T + 5, 2, "B", 88.0, True)
    r = json.load(open(tmp_path / "snap.json"))["opps_rows"][0]
    assert r["status"] == "CONFIRMED_ENTRY" and r["label"] == "CONFIRMED" and r["h1_tag"] == "COUNTER_H1" and r["counter_trend"] and r["score"] == 88.0
