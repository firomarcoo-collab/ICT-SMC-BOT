"""SUPPORT / RESISTANCE STRENGTH (phase C, analysis only: it never confirms an entry).

Zones come from the pieces that already exist and are merged so one price area is ONE zone, whatever number of sources point at it:
  swing     chart_structure.liquidity_levels (ZigZag clusters, EQH / EQL / SR)
  period    structure.liquidity_levels (PDH / PDL / PWH / PWL / Asian range / EQH / EQL, with the swept flag)
  imbalance structure.fvgs (valid / tested) and structure.order_blocks
  volume    strategy_engines.volume_profile_view POC / VAH / VAL, only when the volume is a reliable kind (never forex tick volume)
Each zone gets a 0-100 Strength Score and a class: VERY_STRONG / STRONG / MEDIUM / WEAK / BROKEN / CONSUMED / UNVERIFIED.
Interactions are measured once per zone on the M15 candles (closed only): consecutive touching candles are ONE event, events must be 5+ candles apart, and an
event counts as a rejection only if price moved 0.8 ATR away within 6 candles. Source groups are counted once each (correlated evidence is not added up).
Scoring (the numbers are first-observation estimates, not tuned on results): independent rejections 0-30, rejection quality 0-15, independent source groups
0-20, time-frame weight 0-15, freshness 0-10, room (distance in ATR) 0-10; a zone tested 4+ times is CONSUMED, two closes beyond it is BROKEN.
UNVERIFIED when there are too few closed M15 candles or no ATR. Closed candles only; any error returns []."""
from __future__ import annotations

import chart_structure
import indicators_quant as iq
import strategy_engines
import structure

CLASSES = ("VERY_STRONG", "STRONG", "MEDIUM", "WEAK", "BROKEN", "CONSUMED", "UNVERIFIED")
MIN_M15 = 60
HALF_BAND_ATR, MERGE_ATR, TOUCH_ATR, MOVE_AWAY_ATR, BREAK_ATR = 0.15, 0.30, 0.10, 0.8, 0.25
EVENT_GAP, AWAY_WINDOW, CONSUMED_AT = 5, 6, 4
TF_WEIGHT = {"h4": 15, "h1": 10, "m15": 5}
LOOKBACK = 400


def _candidates(bars_by_tf, market, atr15):
    """[(lo, hi, group, source, tf)] from every existing level builder."""
    out = []
    for tf, bars in bars_by_tf.items():
        if tf not in TF_WEIGHT or len(bars or []) < 40:
            continue
        atr = iq.atr14(bars) or atr15
        half = HALF_BAND_ATR * atr
        try:
            for lv in chart_structure.liquidity_levels(bars, atr):
                out.append((lv["price"] - half, lv["price"] + half, "swing", lv["kind"], tf))
        except Exception:                                            # noqa: BLE001
            pass
        try:
            for lv in structure.liquidity_levels(bars):
                grp = "swing" if lv["name"] in ("EQH", "EQL") else "period"
                out.append((lv["price"] - half, lv["price"] + half, grp, lv["name"], tf))
        except Exception:                                            # noqa: BLE001
            pass
        try:
            for z in structure.fvgs(bars)[-6:]:
                out.append((z["low"], z["high"], "imbalance", "FVG", tf))
            for z in structure.order_blocks(bars, structure.structure_events(bars))[-4:]:
                out.append((z["low"], z["high"], "imbalance", z.get("kind", "OB"), tf))
        except Exception:                                            # noqa: BLE001
            pass
        if tf in ("h1", "m15"):
            try:
                vp = strategy_engines.volume_profile_view(market, bars)
                if vp.get("available"):
                    d = vp["detail"]
                    for name in ("poc", "vah", "val"):
                        out.append((d[name] - half, d[name] + half, "volume", name.upper(), tf))
            except Exception:                                        # noqa: BLE001
                pass
    return out


def _merge(cands, gap):
    cands = sorted(cands, key=lambda c: c[0])
    zones = []
    for lo, hi, grp, src, tf in cands:
        if zones and lo <= zones[-1]["hi"] + gap:
            z = zones[-1]
            z["hi"] = max(z["hi"], hi)
            z["lo"] = min(z["lo"], lo)
            z["groups"].add(grp)
            z["sources"].append(f"{src}/{tf.upper()}")
            z["tfs"].add(tf)
        else:
            zones.append({"lo": lo, "hi": hi, "groups": {grp}, "sources": [f"{src}/{tf.upper()}"], "tfs": {tf}})
    return zones


def _interactions(z, bars, atr):
    """Independent touch events on M15: {'events', 'rejections', 'avg_wick_atr', 'last_touch_age', 'broke'}. Closed candles only, no look-ahead per event."""
    lo, hi = z["lo"] - TOUCH_ATR * atr, z["hi"] + TOUCH_ATR * atr
    events, i, n = [], 0, len(bars)
    while i < n:
        b = bars[i]
        if b["low"] <= hi and b["high"] >= lo:
            j = i
            while j + 1 < n and bars[j + 1]["low"] <= hi and bars[j + 1]["high"] >= lo:
                j += 1
            events.append((i, j))
            i = j + EVENT_GAP + 1
        else:
            i += 1
    rej, wicks = 0, []
    mid = (z["lo"] + z["hi"]) / 2
    for a, b_ in events:
        before = bars[a - 1]["close"] if a > 0 else bars[a]["open"]
        from_above = before > z["hi"]
        seg = bars[b_ + 1:b_ + 1 + AWAY_WINDOW]
        if not seg:
            continue
        away = (max(x["high"] for x in seg) - mid if from_above else mid - min(x["low"] for x in seg)) / atr
        if away >= MOVE_AWAY_ATR:
            rej += 1
            tb = bars[a]
            wicks.append(((min(tb["open"], tb["close"]) - tb["low"]) if from_above else (tb["high"] - max(tb["open"], tb["close"]))) / atr)
    broke = False                                    # broken = two closes beyond the FAR side of the zone, judged from the side the last event approached from
    if events and len(bars) >= 2:
        a_last = events[-1][0]
        was_above = (bars[a_last - 1]["close"] if a_last > 0 else bars[a_last]["open"]) > z["hi"]     # approached from above: it acted as a support
        if events[-1][1] < n - 2:
            last2 = bars[-2:]
            broke = all(x["close"] < z["lo"] - BREAK_ATR * atr for x in last2) if was_above else all(x["close"] > z["hi"] + BREAK_ATR * atr for x in last2)
    return {"events": len(events), "rejections": rej, "avg_wick_atr": (sum(wicks) / len(wicks)) if wicks else 0.0,
            "last_touch_age": (n - 1 - events[-1][1]) if events else None, "broke": bool(broke)}


def score_zone(z, it, price, atr):
    parts = {"rejections": min(30, 10 * it["rejections"]),
             "quality": min(15, round(15 * min(1.0, it["avg_wick_atr"] / 0.6))),
             "sources": {1: 5, 2: 12, 3: 17}.get(len(z["groups"]), 20),
             "timeframe": max(TF_WEIGHT[t] for t in z["tfs"])}
    age = it["last_touch_age"]
    parts["freshness"] = 0 if age is None else 10 if age <= 40 else 6 if age <= 150 else 3
    dist = abs((z["lo"] + z["hi"]) / 2 - price) / atr
    parts["room"] = 10 if dist >= 2 else 6 if dist >= 1 else 2
    total = sum(parts.values())
    if it["broke"]:
        cls = "BROKEN"
    elif it["events"] >= CONSUMED_AT:
        cls = "CONSUMED"
    else:
        cls = "VERY_STRONG" if total >= 80 else "STRONG" if total >= 65 else "MEDIUM" if total >= 45 else "WEAK"
    return total, cls, parts, dist


def analyse(market, bars_by_tf, now_ts=None, max_zones=12):
    """{'status': 'OK'|'UNVERIFIED', 'why', 'zones': [...], 'support': nearest below, 'resistance': nearest above} - never raises."""
    out = {"market": market, "status": "UNVERIFIED", "why": "", "zones": [], "support": None, "resistance": None}
    try:
        m15 = list(bars_by_tf.get("m15") or [])[-LOOKBACK:]
        if len(m15) < MIN_M15:
            out["why"] = f"{len(m15)} closed M15 candles (need {MIN_M15})"
            return out
        atr = iq.atr14(m15)
        if not atr:
            out["why"] = "ATR unavailable"
            return out
        zones = _merge(_candidates(bars_by_tf, market, atr), MERGE_ATR * atr)
        price = m15[-1]["close"]
        res = []
        for z in zones:
            it = _interactions(z, m15, atr)
            score, cls, parts, dist = score_zone(z, it, price, atr)
            role = "inside" if z["lo"] <= price <= z["hi"] else "support" if z["hi"] < price else "resistance"
            res.append({"lo": round(z["lo"], 6), "hi": round(z["hi"], 6), "role": role, "score": score, "class": cls, "parts": parts, "distance_atr": round(dist, 2),
                        "groups": sorted(z["groups"]), "sources": sorted(set(z["sources"]))[:6], "touch_events": it["events"], "rejections": it["rejections"]})
        res.sort(key=lambda r: r["distance_atr"])
        out.update(status="OK", zones=res[:max_zones])
        live = [r for r in res if r["class"] not in ("BROKEN",)]
        sup = [r for r in live if r["role"] == "support"]
        rsi = [r for r in live if r["role"] == "resistance"]
        out["support"], out["resistance"] = (sup[0] if sup else None), (rsi[0] if rsi else None)
        return out
    except Exception as e:                                           # noqa: BLE001
        out["why"] = f"error: {type(e).__name__}"
        return out


def line(res):
    def f(z):
        return "n/a" if not z else f"{z['lo']:.2f}-{z['hi']:.2f} {z['class']} {z['score']}/100 ({z['distance_atr']:.1f} ATR)"
    if res.get("status") != "OK":
        return f"S/R UNVERIFIED: {res.get('why')}"
    return f"Support {f(res['support'])} | Resistance {f(res['resistance'])}"
