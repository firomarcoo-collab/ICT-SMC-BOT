"""Replay of the correlator (opportunities.py) over several pairs: symbol isolation after normalization, the strict lifecycle, duplicate merge, the audit log with its
explicit reason codes, the adaptive 300 s / 60 s cadence and the deterministic skills. Signals only; no network."""
import json

import pytest

import markets
import opportunities as op
import strategy_skills as sk
from test_unified_engine import NOW

PAIRS = {"XAUUSD": (2000.0, 1990.0), "USDJPY": (150.0, 149.4), "GBPJPY": (190.0, 189.2), "BTCUSD": (60000.0, 59400.0), "NAS100": (18000.0, 17940.0)}


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("APP_SNAPSHOT_FILE", str(tmp_path / "snap.json"))
    monkeypatch.setenv("OPP_AUDIT_FILE", str(tmp_path / "audit.jsonl"))
    monkeypatch.setattr("protocol_grading.killzone", lambda ts: ("London", "London kill zone"), raising=False)
    return tmp_path


def rows(env):
    return json.load(open(env / "snap.json"))["opps_rows"]


def audit_codes(env):
    p = env / "audit.jsonl"
    return [json.loads(x)["code"] for x in p.read_text().splitlines()] if p.exists() else []


def side_of(entry, sl):
    return "buy" if entry > sl else "sell"


@pytest.mark.parametrize("sym", list(PAIRS))
def test_each_pair_has_its_own_card_through_the_whole_lifecycle(env, sym):
    entry, sl = PAIRS[sym]
    for suffix in ("", ".m", "pro"):                        # broker spellings normalize to one symbol
        if suffix == "pro" and markets.canonical(sym + suffix) != sym:
            continue
        op.observe(sym + suffix if suffix != "pro" else sym, "buy", "STATE_FLIP", sl, None, NOW - 900, "up")
    op.observe(sym, "buy", "RETEST", sl * 1.0002, None, NOW - 600, "up")
    r = [x for x in rows(env) if x["market"] == sym]
    assert len(r) == 1 and r[0]["label"] == "ARMED"
    op.confirm(sym, "buy", f"{sym}-UNI-1", entry, sl, [entry * 1.01], sl, "up", NOW, 2, "A", 80, False, "M15" if sym in ("BTCUSD", "GBPJPY") else "M5")
    r = [x for x in rows(env) if x["market"] == sym and x["status"] not in ("EXPIRED", "INVALIDATED")]
    assert len(r) == 1 and r[0]["status"] == "CONFIRMED_ENTRY" and r[0]["confirm_tf"] == ("M15" if sym in ("BTCUSD", "GBPJPY") else "M5")
    assert {x["market"] for x in rows(env) if x["status"] == "CONFIRMED_ENTRY"} == {sym}      # no other pair was touched


def test_pairs_are_isolated_from_each_other(env):
    op.observe("XAUUSD", "buy", "RETEST", 1993.0, None, NOW - 300, "up")
    op.observe("USDJPY", "buy", "RETEST", 149.4, None, NOW - 300, "up")
    op.observe("XAUUSD", "sell", "SETUP_INVALIDATED", 1993.0, None, NOW - 100, "up")      # another side of gold: does not close the buy
    st = {(x["market"], x["side"]): x["status"] for x in rows(env)}
    assert st[("USDJPY", "buy")] == "AWAITING_CONFIRMATION" and st[("XAUUSD", "buy")] == "AWAITING_CONFIRMATION"


def test_counter_trend_confirmed_is_flagged(env, monkeypatch):
    op.observe("GBPJPY", "sell", "RETEST", 189.9, None, NOW - 600, "up", tf="M15")
    op.confirm("GBPJPY", "sell", "GBPJPY-UNI-9", 189.6, 190.4, [187.0], 190.4, "up", NOW, 3, "B", 87, True, "M15")
    r = [x for x in rows(env) if x["status"] == "CONFIRMED_ENTRY"]
    assert len(r) == 1 and r[0]["h1_tag"] == "COUNTER_H1" and r[0]["score"] == 87
    assert sk.confluence_verdict(80, True, 2.0) == (False, ["COUNTER_H1_GATED"])           # counter-trend needs 85
    assert sk.confluence_verdict(86, True, 2.0) == (True, [])
    assert sk.confluence_verdict(74, False, 2.0)[1] == ["LOW_SCORE"] and sk.confluence_verdict(80, False, 1.2)[1] == ["LOW_RR"]
    assert sk.confluence_verdict(80, False, 1.7)[1] == ["LOW_RR"] and sk.min_rr() == __import__("unified_engine").min_net_rr()     # one floor, 2.0
    monkeypatch.setenv("MIN_NET_RR", "1.5")
    assert sk.confluence_verdict(80, False, 1.7)[1] == [] and sk.min_rr() == __import__("unified_engine").min_net_rr()


def test_invalidated_is_final_for_the_cycle(env):
    op.observe("BTCUSD", "buy", "IFVG_RETEST", 59500.0, None, NOW - 600, "up", tf="M15")
    op.observe("BTCUSD", "buy", "SETUP_INVALIDATED", 59500.0, None, NOW - 300, "up", tf="M15")
    assert [x["status"] for x in rows(env)] == ["INVALIDATED"]
    assert op.observe("BTCUSD", "buy", "ZONE_ENTRY", 59510.0, None, NOW - 60, "up", tf="M15") is None   # no promotion in the same cycle
    assert [x["status"] for x in rows(env)] == ["INVALIDATED"] and "DUPLICATE_SUPPRESSED" in audit_codes(env)


def test_duplicate_cards_merge_into_one_with_the_latest_stage(env):
    op.observe("USDJPY", "sell", "STATE_FLIP", 150.5, None, NOW - 900, "down")
    op.observe("USDJPY", "sell", "ZONE_ENTRY", 150.52, None, NOW - 500, "down")
    op.observe("USDJPY", "sell", "REVERSAL_STAGE3", 150.51, None, NOW - 100, "down")
    r = rows(env)
    assert len(r) == 1 and r[0]["label"] == "ARMED"                                         # WATCH never overwrites the later ARMED stage


def test_audit_codes_are_the_requested_ones():
    assert set(op.CODES) == {"TTL_EXPIRED", "NO_CONFIRM_CANDLE", "LOW_SCORE", "COUNTER_H1_GATED", "INVALIDATION_MISMATCH", "MARKET_CLOSED", "DUPLICATE_SUPPRESSED"}
    k = op.reason_kind
    assert k("market closed (weekend)") == "MARKET_CLOSED" and k("confirmation expired") == "TTL_EXPIRED"
    assert k("score 60 below the threshold 75") == "LOW_SCORE" and k("counter-H1 needs a score of 85") == "COUNTER_H1_GATED"


def test_unmatched_confirmation_is_audited_as_invalidation_mismatch(env):
    op.confirm("US30", "buy", "US30-UNI-1", 39000.0, 38900.0, [39200.0], 38900.0, "up", NOW, 2, "A", 80, False, "M5")
    assert "INVALIDATION_MISMATCH" in audit_codes(env)


# ---- adaptive cadence ------------------------------------------------------------------------------------------------------------
def test_adaptive_cadence_fast_cap_and_return_to_idle(env, monkeypatch):
    monkeypatch.setenv("FAST_MAX", "2")
    monkeypatch.setenv("FAST_HOLD_S", "600")
    names = ["XAUUSD", "USDJPY", "GBPJPY", "EURUSD"]
    assert op.fast_markets(names, NOW) == set()                                               # nothing armed: everyone IDLE (300 s)
    op.observe("XAUUSD", "buy", "RETEST", 1993.0, None, NOW - 60, "up")                       # ARMED
    op.observe("USDJPY", "buy", "STATE_FLIP", 149.4, None, NOW - 60, "up")                    # WATCH
    op.observe("GBPJPY", "buy", "STATE_FLIP", 189.2, None, NOW - 60, "up")                    # WATCH, over the cap
    fast = op.fast_markets(names, NOW)
    assert len(fast) == 2 and "XAUUSD" in fast                                                # ARMED has priority, the cap holds
    assert op.scan_due("XAUUSD", NOW, True)[0] is True and op.scan_due("EURUSD", NOW - NOW % 300 + 200, False)[0] is False
    d = json.load(open(env / "snap.json"))
    for m in list(d["opps"]):
        d["opps"][m]["status"] = "EXPIRED"
    json.dump(d, open(env / "snap.json", "w"))
    assert len(op.fast_markets(names, NOW + 300)) == 2                                        # the 10-minute timer still holds them
    assert op.fast_markets(names, NOW + 700) == set()                                         # timer over: back to 5 minutes


def test_weekend_market_is_never_fast(env, monkeypatch):
    monkeypatch.setattr(markets, "market_open", lambda m, now=None: m == "BTCUSD")
    op.observe("XAUUSD", "buy", "RETEST", 1993.0, None, NOW - 60, "up")
    op.observe("BTCUSD", "buy", "RETEST", 59500.0, None, NOW - 60, "up")
    assert op.fast_markets(["XAUUSD", "BTCUSD"], NOW) == {"BTCUSD"}


# ---- skills -----------------------------------------------------------------------------------------------------------------------
def bar(o, h, l, c, i=0):
    return {"open": o, "high": h, "low": l, "close": c, "time": i}


def test_fvg_ce_and_inversion():
    bars = [bar(10, 10.5, 9.5, 10), bar(10, 12, 10, 11.8), bar(11.8, 12.6, 11.0, 12.4), bar(12.4, 12.5, 11.4, 11.5)]
    g = sk.fvg_scan(bars)[0]
    assert g["side"] == "buy" and (g["lo"], g["hi"], g["ce"]) == (10.5, 11.0, 10.75) and g["state"] == "open"
    bars.append(bar(11.5, 11.6, 10.0, 10.2))                                               # a body closes through the gap -> IFVG
    g = sk.fvg_scan(bars)[0]
    assert g["state"] == "inverted" and g["ifvg_side"] == "sell"


def test_sessions():
    day = 1_800_000_000 - 1_800_000_000 % 86400
    assert [sk.session_label(day + h * 3600) for h in (3, 9, 14, 18, 22)] == ["Asia", "London", "Overlap", "NY", "Off"]


def test_rsi_state_and_practical_rr():
    up = [bar(i, i + 1, i - 1, i + 0.8) for i in range(1, 60)]
    r = sk.rsi_state(up, "buy")
    assert r["zone"] == "overbought" and r["verdict"] == "opposes"                           # buying into overbought opposes
    assert sk.practical_rr(100, 98, 103) == 1.5 and sk.practical_rr(100, 100, 103) is None


def test_ai_package_never_invents_and_never_raises():
    p = sk.ai_input_package("XAUUSD", "buy", [], NOW, entry=2000, sl=1990, tp=2020, score=82, counter_trend=True)
    assert p["status"] == "local" and p["rr"] == 2.0 and p["structure"] is None and p["rsi"] is None and p["warning"] == "عكس H1 - مخاطرة مخفّفة"


# ---- news -------------------------------------------------------------------------------------------------------------------------
def test_investing_parser_and_safe_fallback(tmp_path, monkeypatch):
    import extras
    html = ('<table><tr id="eventRowId_1" class="js-event-item" data-event-datetime="2026/12/21 15:30:00"><td class="sentiment" data-img_key="bull3"></td>'
            '<td class="flagCur"><span></span> USD</td><td class="event"><a href="#">Core CPI</a></td></tr>'
            '<tr class="js-event-item" data-event-datetime="2026/12/21 16:00:00"><td data-img_key="bull1"></td><td> EUR</td></tr></table>')
    ev = extras.parse_investing(html)
    assert len(ev) == 1 and ev[0]["currency"] == "USD" and ev[0]["title"] == "Core CPI"
    assert extras.parse_investing("<html>blocked</html>") == [] and extras.parse_investing(None) == []
    def boom(*a, **k):
        raise OSError("blocked")
    monkeypatch.setattr(extras.urllib.request, "urlopen", boom)
    assert extras.fetch_investing(NOW, str(tmp_path / "c.json")) == []                      # blocked, no cache: empty, never raises
    json.dump({"fetched": NOW - 99999, "events": ev}, open(tmp_path / "c.json", "w"))
    assert extras.fetch_investing(NOW, str(tmp_path / "c.json")) == ev                      # blocked: the stale cache is used
    monkeypatch.setattr(extras, "fetch_news", lambda: (_ for _ in ()).throw(OSError("down")))
    monkeypatch.setenv("INVESTING_CACHE_FILE", str(tmp_path / "c.json"))
    assert extras.fetch_news_combined()                                                     # the other source keeps the news filter alive


def test_ai_review_uses_the_package_and_falls_back(monkeypatch):
    import ai_review
    up = [bar(i, i + 1, i - 1, i + 0.8, i) for i in range(1, 60)]
    res = {"market": "XAUUSD", "side": "buy", "score": 90, "counter_trend": False,
           "main": {"entry": 2000.0, "sl": 1990.0, "tp2": 2025.0, "trends": {"h1": "up"}, "qx": {"vwap_ok": True, "room": 2.0}}}
    lim = ai_review.for_signal(res, NOW, 0, None)                                          # no candles: still answers, status says so
    assert lim["ai_verdict"] in ("APPROVE", "CAUTION") and lim["ai_status"] == "limited"
    full = ai_review.for_signal(res, NOW, 0, up)                                           # buying into an overbought run: the RSI note appears
    assert full["ai_status"] == "local" and "RSI" in full["ai_risk_note"] and full["ai_verdict"] == "CAUTION" and full["ai_pack"]["rsi_zone"] == "overbought"
    assert ai_review.for_signal({}, NOW)["ai_verdict"] == "N/A"


def test_investing_diagnostic_offset_and_layout_change(tmp_path, monkeypatch):
    import extras
    row = ('<tr class="js-event-item" data-event-datetime="2026/12/21 15:30:00"><td data-img_key="bull3"></td><td> USD</td>'
           '<td class="event"><a>CPI</a></td></tr>')
    d0, d3 = extras.diagnose_investing(row), extras.diagnose_investing(row, 3.0)
    assert d0["parsed"] == 1 and d0["sample"][0]["utc"] == "2026-12-21 15:30" and d3["sample"][0]["utc"] == "2026-12-21 12:30"   # page clock UTC+3 -> UTC
    moved = '<tr class="evt-row" data-time="x"><td class="bull3">USD</td></tr>' * 3 + "economic-calendar" + " " * 25000
    assert extras.diagnose_investing(moved)["layout_changed"] is True and extras.diagnose_investing("<html>blocked</html>")["layout_changed"] is False
    # the news block keeps working through the backup source when the layout moved
    class R:                                                                                  # a fake response holding the moved layout
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1): return moved.encode()
    monkeypatch.setattr(extras.urllib.request, "urlopen", lambda *a, **k: R())
    monkeypatch.setenv("INVESTING_CACHE_FILE", str(tmp_path / "c.json"))
    assert extras.fetch_investing(NOW) == [] and "layout changed" in extras.INVESTING_STATE["error"]
    monkeypatch.setattr(extras, "fetch_news", lambda: [{"ts": NOW + 600, "title": "NFP", "currency": "USD"}])
    ev = extras.fetch_news_combined()
    assert extras.near_news(ev, "XAUUSD", NOW)[0]["title"] == "NFP"                          # the high-impact block still sees the backup calendar


# ---- smoke: recorded-style candles + repository hygiene ---------------------------------------------------------------------------
def _walk(n, start, step, seed):
    import random
    r, p, out = random.Random(seed), start, []
    for i in range(n):
        o = p
        p = max(1.0, p + r.uniform(-1, 1.05) * step)
        out.append({"open": o, "high": max(o, p) + r.random() * step * 0.4, "low": min(o, p) - r.random() * step * 0.4, "close": p, "time": i})
    return out


@pytest.mark.parametrize("sym,start,step,tf", [("XAUUSD", 2000.0, 1.2, "M5"), ("BTCUSD", 60000.0, 90.0, "M15")])
def test_smoke_skills_on_recorded_style_candles(sym, start, step, tf):
    import ai_review
    bars = _walk(300, start, step, 7)
    assert sk.fvg_scan(bars) and sk.rsi_state(bars, "buy")["zone"] in ("overbought", "oversold", "neutral")
    cv = sk.classical_view(bars)
    assert isinstance(cv["levels"], list) and sk.structure_view(bars) is not None
    entry = bars[-1]["close"]
    res = {"market": sym, "side": "buy", "score": 82, "counter_trend": False, "main": {"entry": entry, "sl": entry - 10 * step, "tp2": entry + 25 * step,
           "trends": {"h1": "up"}, "qx": {"vwap_ok": True, "room": 2.0}}}
    a = ai_review.for_signal(res, NOW, 0, bars)
    assert a["ai_verdict"] in ("APPROVE", "CAUTION", "REJECT") and a["ai_status"] == "local" and isinstance(a["ai_summary"], str)
    json.dumps(a, default=str)                                                               # the snapshot must be able to store it


def test_no_secret_or_runtime_files_are_tracked():
    import re
    import subprocess
    import os
    root = os.path.dirname(os.path.abspath(__file__))
    files = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True).stdout.split()
    if not files:
        pytest.skip("not a git checkout")
    bad_names = [f for f in files if f.endswith((".jsonl", ".env", ".log")) or f in ("investing_news_cache.json", "offsets.json", "signals_state.json")]
    assert bad_names == []
    pat = re.compile(r"(sk-ant-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|\b\d{8,10}:[A-Za-z0-9_-]{35}\b)")
    hits = []
    for f in files:
        if f.endswith((".py", ".kt", ".md", ".json", ".yml", ".txt", ".example", ".xml", ".kts", ".gradle")):
            try:
                if pat.search(open(os.path.join(root, f), encoding="utf-8", errors="ignore").read()):
                    hits.append(f)
            except OSError:
                pass
    assert hits == []                                                                        # file names only; values are never printed


def test_micro_fvg_is_ignored():
    """Found on the real XAUUSD M5 export: gaps of a few cents were listed as FVGs. Below FVG_MIN_ATR x ATR a gap is noise."""
    bars = [bar(100 + (i % 2) * 2, 103 + (i % 2) * 2, 99 + (i % 2) * 2, 101 + (i % 2) * 2, i) for i in range(30)]
    bars += [bar(101, 101.5, 100.5, 101.2), bar(101.2, 101.3, 101.0, 101.25), bar(101.6, 101.9, 101.55, 101.8)]      # a 0.05 gap (101.5 to 101.55) on an ATR of about 3
    assert [g for g in sk.fvg_scan(bars) if g["index"] == len(bars) - 2] == []
    assert any(g["index"] == len(bars) - 2 for g in sk.fvg_scan(bars, min_atr=0))


# ---- candle quality, spread guard, counter-trend target, audit categories --------------------------------------------------------
def test_confirmation_candle_quality():
    import selective
    ok = {"open": 100, "high": 102.2, "low": 99.9, "close": 102.0}
    assert selective.confirm_candle_quality(ok, "buy") == ""
    assert "doji" in selective.confirm_candle_quality({"open": 100, "high": 103, "low": 97, "close": 100.4}, "buy")
    assert "extreme tail" in selective.confirm_candle_quality({"open": 100, "high": 106, "low": 99.8, "close": 102.0}, "buy")      # a long upper wick closing a buy
    assert "extreme tail" in selective.confirm_candle_quality({"open": 102, "high": 102.2, "low": 96, "close": 100.0}, "sell")
    assert selective.confirm_candle_quality({"open": 100, "high": 106, "low": 99.8, "close": 102.0}, "sell") == ""             # the same tail is fine FOR a sell


def test_spread_guard_is_relative_to_the_invalidation_distance():
    import selective
    assert selective.spread_vs_invalidation(0.2, 10.0) == "" and "SPREAD_TOO_WIDE" in selective.spread_vs_invalidation(2.0, 10.0)
    assert selective.spread_vs_invalidation(None, 10.0) == ""                                   # unknown: cost_check decides


def test_counter_trend_needs_a_named_target_and_rr_two():
    base = {"side": "buy", "entry": 100.0, "sl": 99.0, "tp2": 102.0, "qx": {"room": 2.5, "amd": None}}
    ok = [p for p in sk.counter_trend_problems(base, NOW) if "kill zone" not in p]
    assert ok == []
    assert any("no clear liquidity target" in p for p in sk.counter_trend_problems(dict(base, qx={"room": 99.0}), NOW))
    assert any("needs >= 2.0x" in p for p in sk.counter_trend_problems(dict(base, qx={"room": 1.8}), NOW))
    assert any("R:R to TP2 is 1:1.5" in p for p in sk.counter_trend_problems(dict(base, tp2=101.5), NOW))
    assert sk.confluence_verdict(90, True, 2.0) == (True, [])


def test_audit_separates_time_market_from_technical(env):
    for code in ("MARKET_CLOSED", "WAITING_CONFIRMATION_CANDLE", "TTL_EXPIRED"):
        op.audit(code, "XAUUSD", "buy", "x", NOW)
    for code in ("LOW_RR", "INVALIDATION_MISMATCH", "LOW_SCORE", "COUNTER_H1_GATED"):
        op.audit(code, "XAUUSD", "buy", "x", NOW)
    rows_ = [json.loads(x) for x in (env / "audit.jsonl").read_text().splitlines()]
    cat = {r["code"]: r["category"] for r in rows_}
    assert {c for c, k in cat.items() if k == "TIME_MARKET"} == {"MARKET_CLOSED", "WAITING_CONFIRMATION_CANDLE", "TTL_EXPIRED"}
    assert {c for c, k in cat.items() if k == "TECHNICAL"} == {"LOW_RR", "INVALIDATION_MISMATCH", "LOW_SCORE", "COUNTER_H1_GATED"}
    assert op.category("DUPLICATE_SUPPRESSED") == "HOUSEKEEPING"
