"""Confirmation diagnostics: PASS / FAIL / PENDING / DATA UNAVAILABLE per mandatory condition, 0/0 no longer shown as a result, status of several profiles,
single-profile status, and the proof that diagnostics never change a decision."""
import json

import confirmation_diagnostics as cdx
import opportunities
import unified_engine as ue
import vote_evaluator as ve
from test_diagnostics import NOW, smc_event

ALL = {"liquidity": True, "bos_mss": True, "fvg_ob": True, "retest": False, "confirm": False, "htf": True}


def by(rows):
    return {r["key"]: r for r in rows}


def status(checks, reasons=("x",), ts=NOW - 30, action="WAIT"):
    return {"ts": ts, "action": action, "reasons": list(reasons), "checks": checks, "profile": "p"}


def test_structure_standing_retest_and_confirmation_are_pending_not_failed():
    r = by(cdx.from_status(status(ALL), NOW))
    assert r["liquidity"]["state"] == r["bos_mss"]["state"] == r["fvg_ob"]["state"] == cdx.PASS
    assert r["retest"]["state"] == r["confirm"]["state"] == cdx.PENDING
    assert r["displacement"]["state"] == cdx.UNAVAILABLE and r["data"]["state"] == cdx.PASS


def test_a_missing_structure_is_a_real_fail_and_the_later_events_then_fail_too():
    r = by(cdx.from_status(status({**ALL, "bos_mss": False}), NOW))
    assert r["bos_mss"]["state"] == cdx.FAIL
    assert r["retest"]["state"] == r["confirm"]["state"] == cdx.FAIL                 # without the structure the retest / confirmation cannot be pending


def test_stale_data_makes_everything_data_unavailable_not_pass_or_fail():
    r = cdx.from_status(status({}, ["data status STALE: no signal"]), NOW)
    st = by(r)
    assert st["data"]["state"] == cdx.UNAVAILABLE and "STALE" in st["data"]["reason"]
    assert all(st[k]["state"] == cdx.UNAVAILABLE for k in ("htf", "liquidity", "bos_mss", "displacement", "fvg_ob", "retest", "confirm"))
    assert not any(x["state"] in (cdx.PASS, cdx.FAIL) for x in r)


def test_confirmation_candle_too_old_is_pending_and_the_rest_not_evaluated():
    st = by(cdx.from_status(status({}, ["the confirmation candle is too old (M15)"]), NOW))
    assert st["confirm"]["state"] == cdx.PENDING and "next closed candle" in st["confirm"]["reason"]
    assert st["data"]["state"] == cdx.PASS and st["liquidity"]["state"] == cdx.UNAVAILABLE and "not evaluated" in st["liquidity"]["reason"]


def test_not_enough_candles_is_data_unavailable():
    st = by(cdx.from_status(status({}, ["not enough closed M15 candles (30)"]), NOW))
    assert st["data"]["state"] == cdx.UNAVAILABLE


def test_no_status_at_all_and_an_old_status_say_the_scan_is_not_reaching_the_market():
    assert all(r["state"] == cdx.UNAVAILABLE for r in cdx.from_status(None, NOW))
    old = cdx.from_status(status(ALL, ts=NOW - 3600), NOW)
    assert all(r["state"] == cdx.UNAVAILABLE and "not reaching" in r["reason"] for r in old)


def test_live_main_signal_reports_its_own_mandatory_conditions():
    main = {"checks": {"liquidity": True, "bos_mss": True, "fvg_ob": True, "retest": True, "confirm": False, "htf": True}, "parts": {"displacement": 5}}
    st = by(cdx.from_main(main))
    assert st["displacement"]["state"] == cdx.PASS and st["confirm"]["state"] == cdx.FAIL
    assert [r["key"] for r in cdx.from_main(main) if r["state"] == cdx.FAIL] == ["confirm"]       # same set as unified_engine.mandatory(main)
    assert ue.mandatory(main) == ["closed M15 confirmation candle"]


def test_build_reads_the_stored_state_and_never_raises():
    ue.on_event("US30", smc_event(), "down", NOW)
    ue.record_main_status("US30", {"action": "WAIT", "reasons": ["r"], "checks": ALL}, NOW - 10, "balanced")
    assert by(cdx.build("US30", NOW))["retest"]["state"] == cdx.PENDING
    assert cdx.build(object(), NOW) == [] or isinstance(cdx.build(object(), NOW), list)
    assert "PENDING" in cdx.text(cdx.build("US30", NOW), "US30")
    assert cdx.compact(cdx.build("US30", NOW))[0][1] in (cdx.PASS, cdx.UNAVAILABLE)


def test_zero_of_zero_is_no_longer_shown_when_nothing_was_evaluated():
    out = ve.evaluate({}, None, None, None, NOW, None, None, {})
    assert out["evaluated"] is False and ve.compact(out)["families"] is None and ve.compact(out)["needed"] is None


def test_the_families_are_still_numbers_when_a_main_signal_exists():
    main = {"side": "buy", "entry": 100.0, "sl": 99.0, "checks": {"liquidity": True, "bos_mss": True, "fvg_ob": True, "retest": True, "confirm": True, "htf": True},
            "trends": {"h1": "up", "h4": "up"}}
    out = ve.evaluate({}, None, main, "buy", NOW, None, None, {})
    c = ve.compact(out)
    assert out["evaluated"] is True and isinstance(c["families"], int) and isinstance(c["needed"], int)


def test_the_closest_profile_stays_the_headline_instead_of_the_last_one_written():
    far = {"action": "WAIT", "reasons": ["a"], "checks": {"liquidity": False, "bos_mss": False}}
    near = {"action": "WAIT", "reasons": ["b"], "checks": ALL}
    ue.record_main_status("BTCUSD", near, NOW, "scalp")
    ue.record_main_status("BTCUSD", far, NOW + 1, "strict")                         # written last, but further from passing
    ms = ue._load()["main_status"]["BTCUSD"]
    assert ms["profile"] == "scalp" and ms["checks"] == ALL and set(ms["profiles"]) == {"scalp", "strict"}
    ue.record_main_status("BTCUSD", near, NOW + 600, "strict")                      # a later scan replaces it (outside the same-scan window)
    assert ue._load()["main_status"]["BTCUSD"]["profile"] == "strict"


def test_an_enter_result_always_replaces_a_wait_headline():
    ue.record_main_status("BTCUSD", {"action": "WAIT", "reasons": [], "checks": ALL}, NOW, "scalp")
    ue.record_main_status("BTCUSD", {"action": "ENTER", "reasons": [], "checks": {"liquidity": True}}, NOW + 1, "strict")
    assert ue._load()["main_status"]["BTCUSD"]["action"] == "ENTER"


def test_a_single_profile_scan_keeps_its_status(monkeypatch):
    import ict_alerts
    src = open(ict_alerts.__file__, encoding="utf-8").read()
    assert "if len(candidates[0]) < 2:" in src and "unified_engine.record_main_status(market, r, now_ts, cfg.profile)" in src


def test_the_card_gets_the_diagnostic_list_and_decisions_are_untouched():
    ue.on_event("US30", smc_event(), "down", NOW)
    ue.record_main_status("US30", {"action": "WAIT", "reasons": ["no live"], "checks": ALL}, NOW - 5, "balanced")
    before = json.dumps(ue.decide("US30", NOW), sort_keys=True, default=str)
    cdx.build("US30", NOW)
    cdx.compact(cdx.build("US30", NOW))
    assert json.dumps(ue.decide("US30", NOW), sort_keys=True, default=str) == before
    assert not ue.decide("US30", NOW)["decision"].startswith("CONFIRMED")


# ---- the opportunity card (what the app reads) ----
import pytest                                                                          # noqa: E402

import opportunities as op                                                             # noqa: E402
from test_unified_engine import vote_all                                               # noqa: E402


@pytest.fixture
def snap(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "snap.json"))
    return tmp_path / "snap.json"


def test_an_armed_card_without_a_main_signal_carries_the_diagnostic_list(snap):
    from test_unified_engine import NOW as UNOW
    op.observe("XAUUSD", "buy", "RETEST", 1993.0, None, UNOW - 600, "up")
    vote_all(h1="up")
    ue.record_main_status("XAUUSD", {"action": "WAIT", "reasons": ["no valid retest"], "checks": ALL}, UNOW - 20, "scalp")
    ue.run_market("XAUUSD", UNOW)
    assert op.note_decision("XAUUSD", UNOW) == "NO_MAIN_SIGNAL"
    row = json.load(open(snap))["opps_rows"][0]
    diag = {x[0]: x[1] for x in row["diag"]}
    assert row["status"] == "AWAITING_CONFIRMATION" and diag["Liquidity sweep"] == "PASS" and diag["Zone retest"] == "PENDING"
    assert diag["Displacement"] == "DATA UNAVAILABLE" and row["votes"]["families"] is None and row["votes"]["needed"] is None
