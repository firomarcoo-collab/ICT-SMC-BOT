"""Automatic assessment fields for the app cards: transparent, never raises, N/A on missing facts."""
import ai_review as ai


def test_approve_when_clean_and_high():
    r = ai.assess(88, "buy", 2000, 1990, 2025, "up", False, {"room": 2.5, "regime": "trend", "vwap_ok": True}, "London", 0)
    assert r["ai_verdict"] == "APPROVE" and r["ai_score"] == 88 and r["ai_risk_note"] == "" and "R:R 1:2.5" in r["ai_summary"]


def test_caution_lists_every_warning():
    r = ai.assess(82, "sell", 2000, 2010, 1985, "up", True, {"room": 1.0}, None, 10)
    assert r["ai_verdict"] == "CAUTION" and r["ai_score"] < 82
    for w in ("عكس اتجاه H1", "خارج جلسات", "المساحة", "R:R", "متأخرة"):
        assert w in r["ai_risk_note"]


def test_reject_on_tiny_rr_or_vetoed_vwap():
    assert ai.assess(90, "buy", 2000, 1990, 2010, "up", False, {}, "NY")["ai_verdict"] == "REJECT"          # R:R 1:1
    assert ai.assess(90, "buy", 2000, 1990, 2030, "up", False, {"vwap_ok": False, "vwap_z": 2.4}, "NY")["ai_verdict"] == "REJECT"


def test_missing_data_is_na_and_never_raises():
    assert ai.assess(None, "buy", 1, 1, 1)["ai_verdict"] == "N/A"
    assert ai.assess(80, "buy", "x", None, None)["ai_verdict"] == "N/A"
    assert ai.for_signal({}, 0)["ai_verdict"] == "N/A"


def test_confirmed_signal_record_carries_ai_fields():
    import unified_engine as ue
    from test_unified_engine import NOW, SETUP, vote_all, main
    vote_all(h1="up")
    main(setup=dict(SETUP, trends={"h4": "up", "h1": "up", "m15": "up", "fib_leg": "up"}))
    a = ue.run_market("XAUUSD", NOW)
    rec = ue._load()["active"][a["id"]]
    assert rec["ai_verdict"] in ("APPROVE", "CAUTION", "REJECT", "N/A") and "ai_summary" in rec and rec["score"] is not None
