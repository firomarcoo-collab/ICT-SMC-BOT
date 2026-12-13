"""Clear entry plan + observing-only quality checks. Signals only; no pending orders; nothing here blocks a signal."""
import entry_plan as ep
import unified_engine as ue
from test_unified_confirm import BUY, SELL, go, NOW
from test_unified_engine import CHECKS

M_BUY = {"entry": 2000.0, "sl": 1990.0, "tp2": 2030.0, "cost": 0.0, "atr15": 8.0, "early_exit": 1995.0}
M_SELL = {"entry": 2000.0, "sl": 2010.0, "tp2": 1970.0, "cost": 0.0, "atr15": 8.0, "early_exit": 2005.0}


def test_buy_plan_has_window_chase_limit_risk_and_management():
    t = "\n".join(ep.plan_lines(M_BUY, [1996.0, 2000.0], "buy", 2, 2.0))
    assert "no pending orders" in t and "Entry window: 1996.00 - 2003.33" in t              # 0.5 ATR would be 2004, but net R:R falls to 1:2 at 2003.33
    assert "skip the trade if price is already above 2003.33" in t and "Risk distance: 10.00" in t
    assert "1:3.0 at the reference, 1:2.0 at the chase limit" in t and "break-even by hand" in t and "beyond 1995.00" in t
    near = "\n".join(ep.plan_lines(dict(M_BUY, atr15=2.0), [1996.0, 2000.0], "buy", 2, 2.0))
    assert "Entry window: 1996.00 - 2001.00" in near and "already above 2001.00" in near          # a small ATR is the binding limit here


def test_sell_plan_mirror():
    t = "\n".join(ep.plan_lines(M_SELL, [2000.0, 2004.0], "sell", 2, 2.0))
    assert "Entry window: 1996.67 - 2004.00" in t and "already below 1996.67" in t


def test_chase_limit_is_cut_back_when_the_net_rr_would_fall_under_the_minimum():
    m = dict(M_BUY, tp2=2022.0)                                                              # 1:2.2 at the reference: only a little room to chase
    lim = ep.chase_limit("buy", 2000.0, 1990.0, 2022.0, 8.0, 0.0, 2.0)
    assert 2000.0 <= lim < 2004.0 and abs(ep.net_rr(lim, 1990.0, 2022.0) - 2.0) < 1e-9
    assert "1:2.0 at the chase limit" in "\n".join(ep.plan_lines(m, [1996.0, 2000.0], "buy", 2, 2.0))
    assert ep.chase_limit("buy", 2000.0, 1990.0, 2015.0, 8.0, 0.0, 2.0) == 2000.0            # reference already at the minimum: no room at all


def test_spread_cost_is_included():
    assert ep.net_rr(2000, 1990, 2030, 1.0) < ep.net_rr(2000, 1990, 2030, 0.0)
    assert ep.chase_limit("sell", 2000.0, 2010.0, 1970.0, 8.0, 1.0, 2.0) <= 2000.0


def test_missing_atr_gives_no_invented_chase_limit():
    t = "\n".join(ep.plan_lines(dict(M_BUY, atr15=None), [1996.0, 2000.0], "buy", 2, 2.0))
    assert "chase limit unavailable" in t and "Entry window" not in t and "Do not chase" not in t


def test_shadow_flags_wrong_half_regime_and_single_support():
    base = {"side": "buy", "main": {"entry": 2000.0, "leg": {"low": 1980.0, "high": 2020.0, "eq": 2000.0}}, "adaptive": {"regime": "RANGE"},
            "votes": {"smc": {"side": "buy"}, "scalper": {"side": "buy"}}}
    assert ep.shadow_flags(base) == []
    assert ep.shadow_flags(dict(base, main=dict(base["main"], entry=2005.0))) == ["wrong_half"]
    assert ep.shadow_flags(dict(base, side="sell", votes={"smc": {"side": "sell"}, "scalper": {"side": "sell"}},
                                main=dict(base["main"], entry=1995.0))) == ["wrong_half"]
    assert ep.shadow_flags(dict(base, adaptive={"regime": "ABNORMAL"}, votes={"smc": {"side": "buy"}})) == ["abnormal_regime", "single_support"]
    assert ep.shadow_flags({"side": "buy", "main": {"entry": 1.0}, "votes": {}}) == ["single_support"]           # no leg known: no invented flag
    assert "all passed" in ep.flags_line([]) and "nothing is blocked" in ep.flags_line(["wrong_half"])


def _alert(setup, direction):
    go(setup, direction=direction)
    a = ue.run_market("XAUUSD", NOW)
    assert a and "UNIFIED CONFIRMED" in a["text"]
    return a["text"]


def test_the_confirmed_alert_carries_the_plan_and_the_observing_line_and_blocks_nothing():
    text = _alert(BUY, "long")
    assert "ENTRY PLAN (a market order placed by hand; no pending orders)" in text and "Risk distance" in text
    assert "Extra quality checks (observing only, nothing is blocked)" in text
    assert text.index("Take Profit 2") < text.index("ENTRY PLAN") < text.index("Status: VALID TRADE SIGNAL")


def test_sell_alert_and_the_shadow_counters(tmp_path):
    text = _alert(SELL, "short")
    assert "Direction: SELL" in text and "ENTRY PLAN" in text
    st = ue._load().get("stats", {})
    assert st.get("shadow_checked") == 1 and all(k.startswith(("shadow_", "protocol_")) for k in st)
