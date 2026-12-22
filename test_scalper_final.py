"""Final checks of the Scalper context weight: applied once, bar boundaries, every session factor, old data. Alerts only."""
from datetime import datetime, timezone

import pytest

import opportunities as op
import unified_engine as ue
from test_matrix_quant import QX
from test_scalper_context import ASIA, LONDON, OFF, SMC, SCALP
from test_unified_engine import CHECKS, NOW, REPORT, SETUP, ev, main

AL = dict(SETUP, trends={"h4": "up", "h1": "up", "m15": "up"})
CT = dict(SETUP, trends={"h4": "up", "h1": "down", "m15": "up", "fib_leg": "up"}, score100=95)          # counter-H1, H4 aligned: bar 85
CT4 = dict(SETUP, trends={"h4": "down", "h1": "down", "m15": "up", "fib_leg": "up"}, score100=95)       # H4 also against: bar 90
CT_QX = dict(QX, room=2.0, amd="manipulation/aligned")


@pytest.fixture(autouse=True)
def quant(monkeypatch):
    monkeypatch.delenv("SCORE_MODEL", raising=False)           # the default model, not the legacy pin of conftest
    ue.FEED_BAD.clear(); ue.NEWS_NOW.clear()


def put(setup, scalper=None, h1="up", now=NOW, checks=None):
    ue.on_event("XAUUSD", ev(SMC), h1, now - 120)
    if scalper:
        ue.on_event("XAUUSD", ev(SCALP, scalper), h1, now - 120)
    main(setup=setup, checks=checks)


# ---- 2. applied once per decision, however often the card or the event is processed ---------------------------------------------------
def test_points_are_not_accumulated_by_repeats(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "s.json")); monkeypatch.setenv("OPP_AUDIT_FILE", str(tmp_path / "a.jsonl"))
    op._SCALPER_SEEN.clear()
    op.observe("XAUUSD", "buy", "RETEST", 1993.0, None, NOW - 300, "up")
    put(dict(AL, qx=dict(QX, rvol=1.0, displacement=False)), "short")
    first = ue.decide("XAUUSD", NOW)
    for _ in range(4):                                                   # re-decide, re-notify, re-process the same events
        ue.on_event("XAUUSD", ev(SCALP, "short"), "up", NOW - 120)
        ue.run_market("XAUUSD", NOW); op.note_decision("XAUUSD", NOW)
        again = ue.decide("XAUUSD", NOW)
        assert again["score"] == first["score"] and again["scalper"]["points"] == first["scalper"]["points"]
    rows = (tmp_path / "a.jsonl").read_text().count("SCALPER_CONTRARY")
    assert rows == 1                                                     # one audit line for the state, not one per refresh
    card = [c for c in op._items(op._snap()[1]).values() if c["market"] == "XAUUSD"][0]
    assert card["votes"]["scalper"]["points"] == first["scalper"]["points"]


def test_points_are_computed_from_the_current_vote_not_added_to_the_stored_score():
    put(dict(AL, qx=dict(QX, rvol=1.0, displacement=False)), "long")
    a = ue.decide("XAUUSD", NOW)["score"]
    ue.on_event("XAUUSD", ev(SCALP, "long"), "up", NOW - 60)               # the same vote arrives again, newer
    b = ue.decide("XAUUSD", NOW)["score"]
    assert a == b
    ue.on_event("XAUUSD", ev(SCALP, "short"), "up", NOW - 30)              # it flips: the old bonus is gone, only the new penalty counts
    c = ue.decide("XAUUSD", NOW)
    assert c["scalper"]["state"] == "CONTRARY" and c["score"] == round(80.0 + c["scalper"]["points"], 1)


# ---- 3. bar boundaries: 75 aligned, 85 counter-H1, 90 when H4 also opposes --------------------------------------------------------------
QX_VARIANTS = [dict(QX), dict(QX, rvol=1.0, displacement=False), dict(QX, rvol=1.0, displacement=False, adx=22), dict(QX, rvol=None, displacement=False, adx=22),
               dict(QX, vwap_z=2.4, vwap_ok=False, vwap_reason="no BUY above +2 sigma"), dict(QX, room=1.0), dict(QX, rvol=1.0, adx=22, room=1.0)]


@pytest.mark.parametrize("setup,h1", [(AL, "up"), (CT, "down"), (CT4, "down")])
@pytest.mark.parametrize("qxv", range(len(QX_VARIANTS)))
def test_a_bonus_never_crosses_a_bar_or_a_veto(setup, h1, qxv):
    st = dict(setup, qx=dict(QX_VARIANTS[qxv], **({"room": 2.0, "amd": "manipulation/aligned"} if setup is not AL else {})))
    put(st, None, h1)
    base = ue.decide("XAUUSD", NOW)
    ue.on_event("XAUUSD", ev(SCALP, "long"), h1, NOW - 100)
    sup = ue.decide("XAUUSD", NOW)
    need = 90.0 if setup is CT4 else 85.0 if setup is CT else 75.0
    assert sup["score"] >= base["score"] - 1e-9
    if base["decision"] != "CONFIRMED BUY":
        assert sup["decision"] != "CONFIRMED BUY" and sup["score"] < need                  # no promotion by the bonus
    if QX_VARIANTS[qxv].get("vwap_ok") is False:
        assert sup["score"] <= 64.0                                                         # the quant veto cap holds


def test_exactly_at_the_bar_still_confirms_and_just_under_does_not():
    put(dict(AL, qx=dict(QX, rvol=1.0, displacement=False)), None)                     # quant 80
    assert ue.decide("XAUUSD", NOW)["decision"] == "CONFIRMED BUY"
    ue.on_event("XAUUSD", ev(SCALP, "short"), "up", NOW - 100)                          # 80 - 7.5..15 -> under 75
    assert ue.decide("XAUUSD", NOW)["decision"] == "WAIT"


@pytest.mark.parametrize("lost", ["liquidity", "bos_mss", "fvg_ob", "retest", "confirm"])
def test_a_supporting_scalper_cannot_replace_a_mandatory_condition(lost):
    put(dict(AL, qx=dict(QX)), "long", checks=dict(CHECKS, **{lost: False}))
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "WAIT" and "mandatory" in r["reasons"][0] and ue.run_market("XAUUSD", NOW) is None


def test_smc_veto_and_quant_veto_hold_with_every_other_vote_agreeing():
    ue.on_event("XAUUSD", ev(SCALP), "up", NOW - 100)
    main(setup=dict(AL, qx=dict(QX)))
    assert ue.decide("XAUUSD", NOW)["reasons"][0].startswith("Level 1")


# ---- 4. every session factor and the BTCUSD exception ------------------------------------------------------------------------------------
def at(h, mo=12, d=16):
    return int(datetime(2026, mo, d, h, 0, tzinfo=timezone.utc).timestamp())


@pytest.mark.parametrize("market", ["XAUUSD", "GBPUSD", "EURUSD", "USDJPY"])
def test_session_factors_for_the_forex_and_gold_markets(market):
    f = ue.scalper_factor
    assert f(market, at(3)) == 0.6                                       # 12:00 Tokyo: Asia only
    assert f(market, at(10)) == 1.0                                      # London morning, New York not yet open (05:00 NY)
    assert f(market, at(14)) == 1.2                                      # 09:00 New York: the London / NY overlap
    assert f(market, at(19)) == 1.0                                      # New York afternoon, London closed
    assert f(market, at(23) + 1800) == 0.5                               # 23:30 UTC: no session
    assert f(market, None) == 0.5


@pytest.mark.parametrize("market", ["US100", "US30"])
def test_indices_use_the_cash_session_and_never_exceed_the_overlap_factor(market):
    f = ue.scalper_factor
    assert f(market, at(15)) == 1.0                                      # 10:00 New York, inside the cash session (overlap flag does not apply to indices)
    assert f(market, at(23) + 1800) == 0.5 and f(market, at(3)) in (0.6, 0.5)


@pytest.mark.parametrize("h", [0, 3, 8, 10, 14, 19, 23])
def test_btcusd_is_exempt_at_every_hour(h):
    assert ue.scalper_factor("BTCUSD", at(h)) == 1.0 == ue.scalper_factor("BTCUSD", None)


def test_factor_is_applied_to_the_points_and_the_overlap_boost_stays_bounded():
    for m, now in (("XAUUSD", at(14)), ("XAUUSD", at(3)), ("BTCUSD", at(3))):
        v = ev(SCALP); v["side"] = "buy"
        sup = ue.scalper_adjust(m, now, "SUPPORT", v)
        assert sup["points"] <= 8.0 * 1.2 + 1e-9 and sup["factor"] == ue.scalper_factor(m, now)
        con = ue.scalper_adjust(m, now, "CONTRARY", dict(v, side="sell"))
        assert -15.0 * 1.2 - 1e-9 <= con["points"] < 0


# ---- 5. old data and the card / open-trade payloads ------------------------------------------------------------------------------------------
def test_old_decision_records_without_votes_or_scalper_still_load(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "s.json")); monkeypatch.setenv("OPP_AUDIT_FILE", str(tmp_path / "a.jsonl"))
    d = ue._load()
    d.setdefault("decision", {})["XAUUSD"] = {"decision": "WAIT", "score": 50, "modules": {}, "reasons": ["score 50/100 is below the minimum 75"], "side": "buy", "ts": NOW}
    ue._save(d)                                                          # a record written by an older version: no "votes" key at all
    op.observe("XAUUSD", "buy", "RETEST", 1993.0, None, NOW - 300, "up")
    assert op.note_decision("XAUUSD", NOW) == "LOW_SCORE"
    d["decision"]["XAUUSD"]["votes"] = {"for": ["SMC Prime"], "against": [], "conflicts": [], "families": 5, "needed": 6}      # votes without "scalper"
    ue._save(d)
    op.note_decision("XAUUSD", NOW + 5)
    d["decision"]["XAUUSD"]["votes"] = None
    ue._save(d)
    assert op.note_decision("XAUUSD", NOW + 10) == "LOW_SCORE"
    assert op._votes_text({"for": [], "against": []}).startswith(" | votes") and "Scalper" not in op._votes_text({"for": [], "against": []})


def test_open_trade_and_snapshot_rows_carry_votes_scalper(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "s.json"))
    put(dict(AL, qx=dict(QX)), "long")
    a = ue.run_market("XAUUSD", NOW)
    assert a
    act = ue._load()["active"][a["id"]]
    assert act["votes"]["scalper"]["state"] == "SUPPORT" and set(act["votes"]["scalper"]) == {"state", "points", "factor"}
    assert ue._load()["decision"]["XAUUSD"]["votes"]["scalper"]["state"] == "SUPPORT"
