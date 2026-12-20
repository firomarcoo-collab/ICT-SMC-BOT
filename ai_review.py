"""Automatic assessment of a CONFIRMED signal (ai_verdict / ai_score / ai_summary / ai_risk_note) for the app cards.

This is NOT a language model and needs no key, no network and no cost: it is a transparent rule set over facts the bot already measured (confluence score,
H1 relation, session, room, spread-side VWAP check, R:R, feed delay). The app labels it "تقييم آلي". A missing fact gives N/A, never an invented value.
Alerts only: nothing here can open, change or block a trade; it only describes one. Every function never raises.

    ai_verdict   APPROVE (score 80+ and R:R >= 1:2 and no warning) / CAUTION / REJECT (R:R < 1:1.5 or a vetoed VWAP stretch) / N/A
    ai_score     0-100: the confluence score minus small, listed penalties
    ai_summary   one short Arabic sentence
    ai_risk_note the warnings in Arabic ('' when there is none)
"""
from __future__ import annotations

NA = {"ai_verdict": "N/A", "ai_score": None, "ai_summary": "AI: N/A", "ai_risk_note": "", "ai_status": "no_data", "ai_pack": None}


def rr_of(entry, sl, tp):
    try:
        risk = abs(float(entry) - float(sl))
        return abs(float(tp) - float(entry)) / risk if risk else None
    except (TypeError, ValueError):
        return None


def assess(score, side, entry, sl, tp2, h1=None, counter_trend=False, qx=None, session=None, feed_lag_min=0):
    """score = the unified confluence score (0-100). Returns the four ai_* fields."""
    try:
        if score is None or entry is None or sl is None:
            return dict(NA)
        q = qx or {}
        pen, notes = 0, []
        rr = rr_of(entry, sl, tp2)
        if counter_trend:
            pen += 5
            notes.append("عكس اتجاه H1: استخدم نصف المخاطرة")
        if not session:
            pen += 8
            notes.append("خارج جلسات لندن/نيويورك")
        if q.get("vwap_ok") is False:
            pen += 15
            notes.append("السعر ممتد عن VWAP (احتمال مطاردة)")
        room = q.get("room")
        if room is not None and room < 1.5:
            pen += 8
            notes.append(f"المساحة للهدف {room:.1f}× الوقف فقط")
        if q.get("regime") == "range":
            pen += 5
            notes.append("سوق جانبي (ADX منخفض)")
        if rr is not None and rr < 2:
            pen += 8
            notes.append(f"R:R الحقيقي 1:{rr:.1f} أقل من 1:2")
        if feed_lag_min:
            pen += 3
            notes.append(f"البيانات متأخرة حتى {feed_lag_min} دقيقة: تحقق من السعر الحي")
        ai = max(0, min(100, int(round(float(score) - pen))))
        if rr is not None and rr < 1.5 or q.get("vwap_ok") is False and (q.get("vwap_z") or 0) and abs(q.get("vwap_z")) >= 2:
            verdict = "REJECT"
        elif ai >= 80 and not notes:
            verdict = "APPROVE"
        else:
            verdict = "CAUTION"
        h1txt = "عكس H1" if counter_trend else ("مع H1" if h1 in ("up", "down") else "H1 غير معروف")
        side_ar = "شراء" if str(side).lower() in ("buy", "long") else "بيع"
        summary = (f"{side_ar}: توافق {float(score):.0f}/100، {h1txt}"
                   + (f"، R:R 1:{rr:.1f}" if rr is not None else "")
                   + (f"، {session}" if session else "")
                   + ("." if not notes else f". {len(notes)} تحذير."))
        return {"ai_verdict": verdict, "ai_score": ai, "ai_summary": summary, "ai_risk_note": "؛ ".join(notes)}
    except Exception:                                              # noqa: BLE001
        return dict(NA)


def _pack_notes(pack):
    """Extra warnings (Arabic) and a compact, app-ready dict from the skills package (strategy_skills.ai_input_package). Missing parts are skipped."""
    notes, brief = [], {}
    if not pack:
        return notes, brief
    r = pack.get("rsi")
    if r:
        brief["rsi"] = r["value"]
        brief["rsi_zone"] = r["zone"]
        if r.get("divergence"):
            brief["divergence"] = r["divergence"]
        if r.get("verdict") == "opposes":
            notes.append(f"RSI {r['value']} ({'تشبع شرائي' if r['zone'] == 'overbought' else 'تشبع بيعي' if r['zone'] == 'oversold' else 'دايفرجنس ' + str(r.get('divergence'))}) يعاكس الصفقة")
    st = pack.get("structure")
    if st and st.get("event"):
        brief["structure"] = f"{st['event']} {st['direction']}"
    fv = pack.get("fvg") or []
    if fv:
        brief["fvg"] = [{"side": g["side"], "ce": round(g["ce"], 5), "state": g["state"]} for g in fv[:2]]
    cl = pack.get("classical") or {}
    fb = cl.get("false_breakout")
    if fb:
        brief["false_breakout"] = fb["type"]
        if fb["favours"] != pack.get("side"):
            notes.append("اختراق كاذب في عكس اتجاه الصفقة")
    brief["session"] = pack.get("session")
    news = pack.get("news")
    if news:
        brief["news"] = news
        notes.append(f"خبر عالي التأثير قريب: {news}")
    return notes, brief


def for_signal(res, now_ts, feed_lag_sec=0, bars=None):
    """Assessment of a unified CONFIRMED result dict (reads its main chain, qx, session) plus the skills package on the closed confirmation bars.
    Fields: ai_verdict / ai_score / ai_summary / ai_risk_note / ai_status ('local' with bars, 'limited' without) / ai_pack. Never raises, never needs a network."""
    try:
        import protocol_grading
        import strategy_skills
        m = res["main"]
        s = m.get("setup") or {}
        qx = m.get("qx") or s.get("qx") or {}
        zone = protocol_grading.killzone(now_ts)[0]
        out = assess(res.get("score"), res.get("side"), m.get("entry"), m.get("sl"), m.get("tp2"),
                     (m.get("trends") or {}).get("h1"), bool(res.get("counter_trend")), qx, zone, int(feed_lag_sec // 60))
        if out.get("ai_verdict") == "N/A":
            return out
        try:
            pack = strategy_skills.ai_input_package(res.get("market"), res.get("side"), bars or [], now_ts, m.get("entry"), m.get("sl"), m.get("tp2"),
                                                    res.get("score"), bool(res.get("counter_trend")))
        except Exception:                                          # noqa: BLE001
            pack = None
        notes, brief = _pack_notes(pack)
        out["ai_status"] = "local" if bars else "limited"
        out["ai_pack"] = brief or None
        if notes:
            out["ai_risk_note"] = "؛ ".join(([out["ai_risk_note"]] if out["ai_risk_note"] else []) + notes)
            out["ai_score"] = max(0, out["ai_score"] - 5 * len(notes))
            if out["ai_verdict"] == "APPROVE":
                out["ai_verdict"] = "CAUTION"
        return out
    except Exception:                                              # noqa: BLE001
        return dict(NA)
