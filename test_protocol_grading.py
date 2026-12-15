import os
from datetime import datetime, timedelta, timezone

import protocol_grading as pg

AMMAN = timezone(timedelta(hours=3))


def ts(h, m=0, day=14):
    return datetime(2026, 12, day, h, m, tzinfo=AMMAN).timestamp()


def bar(t, o, h, l, c):
    return {"time": datetime.fromtimestamp(t, timezone.utc), "open": o, "high": h, "low": l, "close": c}


def test_killzones_amman_time():
    assert pg.killzone(ts(10, 30))[0] == "London"
    assert pg.killzone(ts(12, 0))[0] is None
    assert pg.killzone(ts(15, 29))[0] is None
    assert pg.killzone(ts(15, 30))[0] == "New York"
    assert pg.killzone(ts(18, 30))[0] is None
    assert pg.killzone(ts(4, 0))[0] is None


def test_premium_discount_and_dead_zone():
    assert pg.check_premium_discount(100, 0, 1000, "buy")["ok"] is True
    assert pg.check_premium_discount(900, 0, 1000, "buy")["ok"] is False
    assert pg.check_premium_discount(900, 0, 1000, "sell")["ok"] is True
    for p in (450, 500, 550):
        r = pg.check_premium_discount(p, 0, 1000, "buy")
        assert r["zone"] == "equilibrium" and r["ok"] is False
    assert pg.check_premium_discount(100, None, None, "buy")["ok"] is None


def test_grade_rules():
    pri = {"a": True, "b": True}
    assert pg.grade_setup(pri, {"x": True, "y": True})["grade"] == "A+"
    assert pg.grade_setup(pri, {"x": True, "y": False})["grade"] == "B"
    assert pg.grade_setup(pri, {"x": False, "y": False})["grade"] == "REJECT"
    assert pg.grade_setup({"a": True, "b": False}, {"x": True})["grade"] == "REJECT"
    assert pg.grade_setup({"a": True, "b": None}, {"x": True})["grade"] == "REJECT"     # unknown is not a pass


def test_risk_by_grade_halved_and_lot(monkeypatch):
    monkeypatch.delenv("PROTOCOL_RISK_APLUS", raising=False)
    monkeypatch.delenv("PROTOCOL_RISK_B", raising=False)
    a = pg.calculate_risk_and_lots(10000, "A+", 2000, 1990, contract=100)
    assert a["risk_pct"] == 1.0 and a["lot"] == 0.1                       # $100 / (10 * 100)
    b = pg.calculate_risk_and_lots(10000, "B", 2000, 1990, contract=100)
    assert b["risk_pct"] == 0.5 and b["lot"] == 0.05
    h = pg.calculate_risk_and_lots(10000, "A+", 2000, 1990, contract=100, last_lost=True)
    assert h["risk_pct"] == 0.5
    monkeypatch.setenv("PROTOCOL_RISK_APLUS", "9")
    assert pg.calculate_risk_and_lots(10000, "A+", 2000, 1990, contract=100)["risk_pct"] == 2.0   # capped
    n = pg.calculate_risk_and_lots(10000, "B", 2000, 1990)
    assert n["lot"] is None and "lot not calculated" in n["note"]
    assert pg.calculate_risk_and_lots(0, "B", 2000, 1990, contract=100)["lot"] is None


def row(t, r):
    return {"time_utc": t.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M"), "R": str(r)}


def test_breaker_two_losses_in_a_row_same_amman_day():
    now = ts(16, 0)
    rows = [row(datetime.fromtimestamp(ts(10, 0), AMMAN), -1), row(datetime.fromtimestamp(ts(11, 0), AMMAN), -1)]
    b = pg.breaker(rows, now)
    assert b["halt"] and b["streak"] == 2 and b["last_lost"]
    rows2 = [row(datetime.fromtimestamp(ts(10, 0), AMMAN), -1), row(datetime.fromtimestamp(ts(11, 0), AMMAN), 2.0)]
    assert not pg.breaker(rows2, now)["halt"]
    old = [row(datetime.fromtimestamp(ts(10, 0, day=12), AMMAN), -1), row(datetime.fromtimestamp(ts(11, 0, day=12), AMMAN), -1)]
    assert not pg.breaker(old, now)["halt"]                                # other day
    assert pg.breaker(None, now)["halt"] is False


def test_ladder():
    L = pg.ladder("buy", 100, 90)
    assert [round(s["price"], 2) for s in L] == [120, 135, 150] and [s["share"] for s in L] == [0.5, 0.3, 0.2] and [s["r"] for s in L] == [2.0, 3.5, 5.0]
    S = pg.ladder("sell", 100, 110, 5)                                      # the old runner argument is ignored: no invented target
    assert [s["price"] for s in S] == [80, 65, 50]


def test_asian_range_and_sweeps():
    bars = []
    t0 = ts(3, 0)
    for i in range(20):                                                    # 03:00-08:00 Amman
        bars.append(bar(t0 + i * 900, 100, 101, 99, 100))
    t = ts(8, 0)
    while t < ts(10, 15):
        bars.append(bar(t, 100, 100.5, 99.5, 100))
        t += 900
    bars.append(bar(ts(10, 15), 100, 102, 99.8, 100.5))                    # wicks above the Asian high 101, closes back inside
    now = ts(10, 30)
    ar = pg.asian_range(bars, now)
    assert ar["high"] == 101 and ar["low"] == 99 and ar["complete"]
    sw = pg.detect_liquidity_sweep(bars, now)
    assert any(s["side"] == "sell" and s["level"] == "Asian high" for s in sw)
    assert not any(s["side"] == "buy" and s["level"] == "Asian high" for s in sw)


def fake_res(**over):
    m = {"entry": 1920.0, "sl": 1910.0, "tp2": 1965.0, "leg": {"low": 1900.0, "high": 2100.0},
         "checks": {"liquidity": True, "bos_mss": True, "fvg_ob": True, "htf": True, "confirm_m5": True, "confirm_m15": True}, "score_parts": {"displacement": 12}, "trends": {"h4": "up", "h1": "up"}}
    m.update(over)
    return {"side": "buy", "main": m}


def test_evaluate_accept_and_reject_paths():
    ctx = {"sweeps": [{"side": "buy", "level": "Asian low", "kind": "asian"}]}
    ok = pg.evaluate(fake_res(), ts(11, 0), ctx, 10000, [], 100)
    assert ok["grade"] == "A+" and ok["verdict"] == "ACCEPT" and ok["risk"]["lot"] == 0.1 and "TP3 (1:5)" in pg.format_block(ok, "XAUUSD")
    assert "داخل نافذة لندن أو نيويورك" in pg.reasons_ar(ok)
    out = pg.evaluate(fake_res(), ts(13, 0), ctx, 10000, [], 100)             # outside the kill zones: still a trade, at best Grade B, half the risk of A+
    assert out["grade"] == "B" and out["verdict"] == "ACCEPT" and out["missing"] == ["in_kill_zone"] and out["risk"]["risk_pct"] == 0.5
    weak = pg.evaluate(fake_res(), ts(13, 0), None, 10000, [], 100)           # outside AND no Asian/PDH sweep known: two secondary items missing
    assert weak["grade"] == "REJECT"
    mid = pg.evaluate(fake_res(entry=2000.0, sl=1990.0, tp2=2045.0), ts(11, 0), ctx, 10000, [], 100)
    assert mid["pd"]["zone"] == "equilibrium" and mid["verdict"] == "REJECT"
    halted = [row(datetime.fromtimestamp(ts(10, 0), AMMAN), -1), row(datetime.fromtimestamp(ts(10, 40), AMMAN), -1)]
    assert pg.evaluate(fake_res(), ts(11, 0), ctx, 10000, halted, 100)["verdict"] == "REJECT"
    txt = pg.format_block(ok, "XAUUSD", 2, False)
    assert "observing only" in txt and "TP1 (1:2)" in txt and "no pending order" in txt


def test_never_raises_and_enforce_default_off(monkeypatch):
    monkeypatch.delenv("PROTOCOL_ENFORCE", raising=False)
    assert pg.enforce() is False
    assert pg.check("NOPE", {}, ts(11, 0)) is None or isinstance(pg.check("NOPE", {}, ts(11, 0)), dict)


def test_confirmed_alert_shows_protocol_block_and_blocks_nothing_by_default(monkeypatch):
    import unified_engine as ue
    from test_unified_confirm import BUY, go, NOW
    monkeypatch.delenv("PROTOCOL_ENFORCE", raising=False)
    go(BUY, direction="long")
    a = ue.run_market("XAUUSD", NOW)
    assert a and "UNIFIED CONFIRMED" in a["text"] and "PROTOCOL GRADE (observing only, nothing is blocked)" in a["text"]
    st = ue._load()["stats"]
    assert st["protocol_checked"] == 1 and st.get("protocol_blocked", 0) == 0
    act = list(ue._load()["active"].values())[0]
    assert len(act["ladder"]) == 3 and act["ladder"][0] != act["ladder"][2] and isinstance(act["why_ar"], list) and act["grade"] in ("A+", "B", "REJECT")
    assert act["skill"]["decision"] in ("ENTER", "WAIT", "IGNORE") and 0 <= act["skill"]["count"] <= 4


def test_enforce_holds_a_rejected_signal_as_wait(monkeypatch):
    import unified_engine as ue
    from test_unified_confirm import BUY, go, NOW
    monkeypatch.setenv("PROTOCOL_ENFORCE", "1")
    monkeypatch.setattr(pg, "killzone", lambda t: (None, "outside the kill zones"))
    monkeypatch.setattr(pg, "grade_setup", lambda p, s: {"grade": "REJECT", "missing": [], "failed": ["liquidity_sweep"]})
    go(BUY, direction="long")
    assert ue.run_market("XAUUSD", NOW) is None
    st = ue._load()
    assert st["stats"]["protocol_blocked"] == 1 and "protocol reject" in st["decision"]["XAUUSD"]["reasons"][0]


def test_m15_and_m5_must_both_confirm_and_the_analyst_4_of_4_view():
    ctx = {"sweeps": [{"side": "buy", "level": "Asian low", "kind": "asian"}]}
    ok = pg.evaluate(fake_res(), ts(11, 0), ctx, 10000, [], 100)
    assert ok["skill"]["count"] == 4 and ok["skill"]["decision"] == "ENTER" and "Analyst 4/4 view: 4/4 -> ENTER" in pg.format_block(ok, "XAUUSD")
    c = dict(fake_res()["main"]["checks"], confirm_m5=False)
    bad = pg.evaluate(fake_res(checks=c), ts(11, 0), ctx, 10000, [], 100)
    assert bad["verdict"] == "REJECT" and "m15_m5_confirmation" in bad["failed"] and bad["skill"]["decision"] == "WAIT"
    assert "Session + closed M15/M5 confirmation" in bad["skill"]["missing"]
    old = fake_res(checks={k: v for k, v in c.items() if not k.startswith("confirm_m")})                # a setup from before the flags: unknown is not a pass
    assert pg.evaluate(old, ts(11, 0), ctx, 10000, [], 100)["verdict"] == "REJECT"
    off = pg.evaluate(fake_res(), ts(13, 0), ctx, 10000, [], 100)
    assert off["skill"]["decision"] == "WAIT" and off["skill"]["count"] == 3 and off["grade"] == "B"


def main_sig(**over):
    m = {"side": "buy", "checks": {"liquidity": True, "bos_mss": True, "fvg_ob": True, "htf": True, "sr": True}, "trends": {"h4": "up", "h1": "up"},
         "vwap": {"agree": True}, "adx": {"agree": True}, "quant": {"rvol": 1.8}}
    m.update(over)
    return m


def test_decision_matrix_weights_and_bands():
    s = pg.matrix_score(main_sig(), ts(11, 0))                                         # in the London kill zone
    assert s["parts"] == {"htf": 25, "kill_zone": 15, "sweep": 20, "structure": 20, "momentum": 10, "clear_path": 10} and s["total"] == 100 and s["grade"] == "CONFIRMED"
    off = pg.matrix_score(main_sig(), ts(13, 0))                                       # outside the kill zones: 85, still confirmed
    assert off["total"] == 85 and off["grade"] == "CONFIRMED"
    setup = pg.matrix_score(main_sig(trends={"h4": "up", "h1": "down"}, quant={"rvol": 0.8}), ts(13, 0))   # htf 12, no zone, rvol low: 12+20+20+5+10 = 67
    assert setup["total"] == 67 and setup["grade"] == "SETUP"
    weak = pg.matrix_score(main_sig(checks={"liquidity": False, "bos_mss": True, "fvg_ob": False}, vwap={"agree": False}, adx={"agree": False}, quant={}), ts(13, 0))
    assert weak["grade"] == "IGNORE" and weak["parts"]["sweep"] == 0 and weak["parts"]["structure"] == 10


def test_momentum_uses_adx_when_the_feed_has_no_volume_and_never_guesses():
    s = pg.matrix_score(main_sig(quant={"rvol": None}), ts(11, 0))
    assert s["parts"]["momentum"] == 10                                                # VWAP 5 + ADX trend strength 5
    n = pg.matrix_score(main_sig(quant={"rvol": None}, adx={"agree": False}), ts(11, 0))
    assert n["parts"]["momentum"] == 5
    assert pg.matrix_score({"side": "buy"}, ts(11, 0))["total"] == 25                  # nothing known: only kill zone 15 + path 10 (the chain vetoed conflicts before scoring)


def test_the_stored_main_layout_is_read_through_its_setup(monkeypatch):
    m0 = {"side": "buy", "entry": 1920.0, "sl": 1910.0, "tp2": 1965.0, "checks": {"liquidity": True, "bos_mss": True, "fvg_ob": True, "htf": True},
          "parts": {"displacement": 12}, "trends": {"h4": "up", "h1": "up"},
          "setup": {"leg": {"low": 1900.0, "high": 2100.0}, "vwap": {"agree": True}, "adx": {"agree": True}, "quant": {"rvol": 2.0}}}
    rep = pg.evaluate({"side": "buy", "main": m0}, ts(11, 0), {"sweeps": [{"side": "buy", "level": "Asian low", "kind": "asian"}]}, 10000, [], 100)
    assert rep["pd"]["zone"] == "discount" and rep["secondary"]["displacement_strong"] is True and rep["score"]["total"] >= 85    # the leg and parts are found in the real layout


def test_block_shows_the_matrix_and_the_signal_stores_it():
    ctx = {"sweeps": [{"side": "buy", "level": "Asian low", "kind": "asian"}]}
    res = fake_res()
    res["main"].update(vwap={"agree": True}, adx={"agree": True}, quant={"rvol": 1.8}, trends={"h4": "up", "h1": "up"})
    rep = pg.evaluate(res, ts(11, 0), ctx, 10000, [], 100)
    assert rep["score"]["total"] == 100 and "Decision matrix: 100/100 -> CONFIRMED (htf 25, kill_zone 15" in pg.format_block(rep, "XAUUSD")
