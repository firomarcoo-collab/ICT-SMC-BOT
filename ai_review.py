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

NA = {"ai_verdict": "N/A", "ai_score": None, "ai_summary": "AI: N/A", "ai_risk_note": ""}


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


def for_signal(res, now_ts, feed_lag_sec=0):
    """Assessment of a unified CONFIRMED result dict (reads its main chain, qx, session). Never raises."""
    try:
        import protocol_grading
        m = res["main"]
        s = m.get("setup") or {}
        qx = m.get("qx") or s.get("qx") or {}
        zone = protocol_grading.killzone(now_ts)[0]
        return assess(res.get("score"), res.get("side"), m.get("entry"), m.get("sl"), m.get("tp2"),
                      (m.get("trends") or {}).get("h1"), bool(res.get("counter_trend")), qx, zone, int(feed_lag_sec // 60))
    except Exception:                                              # noqa: BLE001
        return dict(NA)
