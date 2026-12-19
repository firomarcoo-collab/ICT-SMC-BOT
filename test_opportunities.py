"""One lifecycle per opportunity: grouping, forward-only states, CONFIRMED_ENTRY only from the unified engine, INVALIDATED leaves the entries."""
import json

import opportunities as op

T = 1_800_000_000


def setup(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "snap.json"))


def snap(tmp_path):
    return json.load(open(tmp_path / "snap.json"))


def test_alerts_of_one_idea_share_one_row_and_only_move_forward(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    k1 = op.observe("XAUUSD", "buy", "STATE_FLIP", 2000.0, {"low": 2001, "high": 2003, "kind": "IFVG"}, T, "up", "M15", 2)
    k2 = op.observe("XAUUSD", "buy", "REVERSAL_STAGE3", 2000.5, None, T + 900, "up")           # anchor within 0.4%: same idea
    k3 = op.observe("XAUUSD", "buy", "IFVG_RETEST", 2000.2, None, T + 1800)
    assert k1 == k2 == k3
    rows = snap(tmp_path)["opps_rows"]
    assert len(rows) == 1 and rows[0]["status"] == "AWAITING_CONFIRMATION" and [h[0] for h in rows[0]["history"]] == ["STATE_FLIP", "REVERSAL_STAGE3", "IFVG_RETEST"]
    op.observe("XAUUSD", "buy", "STATE_FLIP", 2000.0, None, T + 2000)                          # an older stage never moves it back
    assert snap(tmp_path)["opps_rows"][0]["status"] == "AWAITING_CONFIRMATION"


def test_different_side_or_far_anchor_is_another_opportunity(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    op.observe("XAUUSD", "buy", "STATE_FLIP", 2000.0, None, T)
    op.observe("XAUUSD", "sell", "STATE_FLIP", 2000.0, None, T)
    op.observe("XAUUSD", "buy", "STATE_FLIP", 2100.0, None, T)
    assert len(snap(tmp_path)["opps_rows"]) == 3


def test_watch_classes_never_confirm_only_confirm_does(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    for cls in ("STATE_FLIP", "REVERSAL_STAGE3", "RETEST", "ZONE_ENTRY", "IFVG_RETEST", "IFVG_CONFIRMED", "IFVG_SIGNAL", "SMC_SIGNAL", "CONFIRMED"):
        op.observe("US100", "sell", cls, 18000.0, None, T)
    assert snap(tmp_path)["opps_rows"][0]["status"] == "AWAITING_CONFIRMATION"                 # even a module's own CONFIRMED stays a candidate
    op.confirm("US100", "sell", "uid1", 17990.0, 18040.0, [17890.0, 17815.0, 17740.0], 18030.0, "down", T + 60, 1, "A+")
    r = snap(tmp_path)["opps_rows"]
    assert len(r) == 1 and r[0]["status"] == "CONFIRMED_ENTRY" and r[0]["uid"] == "uid1" and r[0]["targets"][0] == 17890.0 and r[0]["h1"] == "down"
    assert r[0]["invalidation"] == 18030.0 and r[0]["grade"] == "A+"


def test_invalidated_alert_ends_the_idea_and_removes_the_confirmed_entry(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    op.observe("BTCUSD", "buy", "RETEST", 44000.0, None, T)
    op.confirm("BTCUSD", "buy", "u2", 44100.0, 43800.0, [44700.0], 43900.0, "up", T + 60)
    op.observe("BTCUSD", "buy", "INVALIDATED", 43900.0, None, T + 600)
    r = snap(tmp_path)["opps_rows"]
    assert r[0]["status"] == "INVALIDATED" and not [x for x in r if x["status"] == "CONFIRMED_ENTRY"]
    assert op.observe("BTCUSD", "buy", "STATE_FLIP", 44000.0, None, T + 900) is None          # a late alert of the dead idea does not re-open it
    assert [x["status"] for x in snap(tmp_path)["opps_rows"]] == ["INVALIDATED"]
    op.observe("BTCUSD", "buy", "STATE_FLIP", 46000.0, None, T + 900)                          # a clearly different anchor is a new cycle
    st = sorted(x["status"] for x in snap(tmp_path)["opps_rows"])
    assert st == ["INVALIDATED", "WATCH"]


def test_confirm_without_an_earlier_alert_creates_a_confirmed_row(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    op.confirm("EURUSD", "sell", "u3", 1.1, 1.102, [1.096], 1.101, None, T, 5)
    assert snap(tmp_path)["opps_rows"][0]["status"] == "CONFIRMED_ENTRY"


def test_expiry_and_sorting(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    op.observe("XAUUSD", "buy", "STATE_FLIP", 2000.0, None, T)
    op.observe("US30", "sell", "RETEST", 40000.0, None, T + 100)
    op.confirm("BTCUSD", "buy", "u4", 44100.0, 43800.0, [], 43900.0, "up", T + 200)
    assert [r["status"] for r in op.rows(T + 300)] == ["CONFIRMED_ENTRY", "AWAITING_CONFIRMATION", "WATCH"]
    rows = op.rows(T + 7 * 3600)                                                               # nothing new for 6 h: watch ideas expire
    assert {r["market"]: r["status"] for r in rows}["XAUUSD"] == "EXPIRED"
    assert {r["market"]: r["status"] for r in rows}["BTCUSD"] == "EXPIRED"                     # the confirmed window (4 h) also ended


def test_sync_follows_the_unified_cancel(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    import unified_engine as ue
    op.confirm("XAUUSD", "buy", "uX", 2000.0, 1990.0, [2020.0], 1992.0, "up", T)
    monkeypatch.setattr(ue, "_load", lambda: {"active": {"uX": {"status": "CANCELLED"}}})
    assert op.sync_unified("XAUUSD", T + 100) is True
    assert snap(tmp_path)["opps_rows"][0]["status"] == "INVALIDATED"
    monkeypatch.setattr(ue, "_load", lambda: {"active": {}})
    assert op.sync_unified("XAUUSD", T + 200) is False


def test_never_raises_on_bad_input(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    assert op.observe("XAUUSD", None, "STATE_FLIP", "bad", None, T) is None or True
    assert op.confirm(None, None, None) is None or True


def test_ict_alerts_hooks_feed_the_lifecycle(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    import ict_alerts as ia
    import unified_engine as ue
    from test_unified_engine import ev, vote_all, main, NOW
    class S:                                                       # the alert-state shape: setups[sid] = the tracked idea
        setups = {"s1": {"market": "XAUUSD", "side": "buy", "extreme": 1990.0, "zone": {"kind": "IFVG", "low": 1999.0, "high": 2002.0}}}
    ia._opportunity(S, "XAUUSD", "STATE_FLIP", "s1", "up", NOW - 900, 2)
    ia._opportunity(S, "XAUUSD", "IFVG_RETEST", "s1", "up", NOW - 600, 2)
    assert snap(tmp_path)["opps_rows"][0]["status"] == "AWAITING_CONFIRMATION"
    vote_all(); main()
    r = ue.decide("XAUUSD", NOW)
    assert r["decision"] == "CONFIRMED BUY"
    alert = ue.run_market("XAUUSD", NOW, 2, fresh=True)
    assert alert and alert["id"]
    ia._opportunity_confirmed("XAUUSD", alert, 2, NOW)
    rows = snap(tmp_path)["opps_rows"]
    assert len(rows) == 1 and rows[0]["status"] == "CONFIRMED_ENTRY" and rows[0]["entry"] and rows[0]["sl"] and rows[0]["targets"]
    ia._opportunity(S, "XAUUSD", "INVALIDATED", "s1", "up", NOW + 300, 2)
    assert snap(tmp_path)["opps_rows"][0]["status"] == "INVALIDATED"
