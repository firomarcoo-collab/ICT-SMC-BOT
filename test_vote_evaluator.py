"""The unified vote evaluator: one result (votes_for, votes_against, conflicts), no double counting of one wave, stricter when H1/H4 oppose,
and the outcome reaches the audit log, the cards and the open trade. Alerts only."""
import json

import opportunities as op
import unified_engine as ue
import vote_evaluator as ve
from test_unified_engine import CHECKS, NOW, PULSE, SCALP, SETUP, SMC, ev, main, vote_all

CT_H1 = dict(SETUP, trends={"h4": "up", "h1": "down", "m15": "up"}, score100=90)
CT_H4 = dict(SETUP, trends={"h4": "down", "h1": "down", "m15": "up"}, score100=95)
AL = dict(SETUP)


def _main(trends=None, checks=None, qx=None, zone=True):
    m = {"side": "buy", "entry": 2000.0, "sl": 1990.0, "trends": trends or {"h4": "up", "h1": "up"}, "checks": dict(CHECKS if checks is None else checks),
         "qx": qx or {}, "zone": (1999.0, 2002.0) if zone else None}
    return m


def test_votes_for_against_and_conflicts_are_one_result():
    live = {"smc": {"side": "buy", "zone": True, "entry": 2000.0}, "scalper": {"side": "sell", "zone": True, "entry": 2005.0}}
    vs = ve.evaluate(live, {"side": "buy"}, _main(), "buy", NOW)
    names = [x["module"] for x in vs["votes_for"]]
    assert "smc" in names and any("ESTIMATE" in n for n in names)
    assert [x["module"] for x in vs["votes_against"]] == ["scalper"]
    assert not vs["conflicts"] and vs["ok"] is True                                  # an opposing Scalper is a context weight: points, no conflict
    assert [x["role"] for x in vs["votes_against"]] == ["context"]
    import os
    os.environ["SCALPER_ROLE"] = "required"
    try:
        req = ve.evaluate(live, {"side": "buy"}, _main(), "buy", NOW)
    finally:
        del os.environ["SCALPER_ROLE"]
    assert any("scalper SELL against the BUY" in c for c in req["conflicts"]) and req["ok"] is False


def test_pulse_is_support_only_and_analysis_cards_are_not_votes():
    vs = ve.evaluate({"smc": {"side": "buy"}}, {"side": "buy"}, _main(), "buy", NOW)
    pulse = [x for x in vs["votes_for"] if "ESTIMATE" in x["module"]][0]
    assert pulse["role"] == "support only"
    assert any("never confirms" in p for p in vs["promotion"]) and any("ANALYSIS cards" in p for p in vs["promotion"])


def test_one_wave_counts_once():
    live = {"smc": {"side": "buy", "zone": True, "entry": 2000.0}, "scalper": {"side": "buy", "zone": True, "entry": 2001.0}}
    vs = ve.evaluate(live, None, _main(), "buy", NOW)
    assert vs["skip_zone"] == ["scalper"] and any("same wave" in o for o in vs["overlap"])
    far = {"smc": {"side": "buy", "zone": True, "entry": 2000.0}, "scalper": {"side": "buy", "zone": True, "entry": 2050.0}}
    assert ve.evaluate(far, None, _main(), "buy", NOW)["skip_zone"] == []
    # FVG, CE, OB, IFVG and displacement are ONE family, however many of them stand
    fam = ve.families(_main(qx={"displacement": True}), "buy")
    assert fam["imbalance"] is True and sum(1 for k in fam if k == "imbalance") == 1


def test_counter_or_htf_conflict_needs_more_families():
    assert ve.min_families(True) > ve.min_families(False)
    h1_opposes = ve.evaluate({}, None, _main(trends={"h4": "up", "h1": "down"}), "buy", NOW)
    assert h1_opposes["families_needed"] == ve.min_families(True) and h1_opposes["enforced"] is True and h1_opposes["ok"] is False
    aligned = ve.evaluate({}, None, _main(checks={"liquidity": True}), "buy", NOW)
    assert aligned["families_needed"] == ve.min_families(False) and aligned["enforced"] is False and aligned["ok"] is True   # observed only
    assert aligned["shortfall"].endswith("[observing]")


def test_aligned_shortfall_only_observes_unless_enforced(monkeypatch):
    vote_all(); main(setup=AL)
    monkeypatch.setenv("VOTE_MIN_FAMILIES", "8")
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"].startswith("CONFIRMED") and r["vote_summary"]["shortfall"].endswith("[observing]")
    monkeypatch.setenv("VOTE_FAMILIES_ENFORCE", "1")
    r = ue.decide("XAUUSD", NOW)
    assert not r["decision"].startswith("CONFIRMED") and "independent evidence" in r["reasons"][0]


def test_votes_reach_the_audit_the_cards_and_the_open_trade(tmp_path, monkeypatch):
    path = tmp_path / "audit.jsonl"
    monkeypatch.setenv("OPP_AUDIT_FILE", str(path))
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "snap.json"))
    op.observe("XAUUSD", "buy", "RETEST", 1993.0, None, NOW - 300, "up")
    vote_all(); main(setup=AL)
    monkeypatch.setenv("VOTE_MIN_FAMILIES", "8")
    monkeypatch.setenv("VOTE_FAMILIES_ENFORCE", "1")
    ue.run_market("XAUUSD", NOW)
    assert op.note_decision("XAUUSD", NOW) == "LOW_CONFLUENCE"
    lines = [json.loads(x) for x in path.read_text().splitlines()]
    assert any(x.get("code") == "LOW_CONFLUENCE" and "votes" in x.get("detail", "") for x in lines)
    card = [c for c in op._items(op._snap()[1]).values() if c["market"] == "XAUUSD"][0]
    assert card["votes"]["needed"] == 8 and card["votes"]["for"]
    monkeypatch.delenv("VOTE_FAMILIES_ENFORCE")
    a = ue.run_market("XAUUSD", NOW)
    assert a and ue._load()["decision"]["XAUUSD"]["votes"]["for"]
    assert list(ue._load()["active"].values())[0]["votes"]["for"]
