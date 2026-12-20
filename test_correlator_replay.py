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


def test_counter_trend_confirmed_is_flagged(env):
    op.observe("GBPJPY", "sell", "RETEST", 189.9, None, NOW - 600, "up", tf="M15")
    op.confirm("GBPJPY", "sell", "GBPJPY-UNI-9", 189.6, 190.4, [187.0], 190.4, "up", NOW, 3, "B", 87, True, "M15")
    r = [x for x in rows(env) if x["status"] == "CONFIRMED_ENTRY"]
    assert len(r) == 1 and r[0]["h1_tag"] == "COUNTER_H1" and r[0]["score"] == 87
    assert sk.confluence_verdict(80, True, 2.0) == (False, ["COUNTER_H1_GATED"])           # counter-trend needs 85
    assert sk.confluence_verdict(86, True, 2.0) == (True, [])
    assert sk.confluence_verdict(74, False, 2.0)[1] == ["LOW_SCORE"] and sk.confluence_verdict(80, False, 1.2)[1] == ["LOW_RR"]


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
