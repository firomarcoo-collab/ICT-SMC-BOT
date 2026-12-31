"""VOLUME INTELLIGENCE (phase E, analysis only: volume alone can never issue an entry - `can_confirm_alone` is always False).

It does not compute volume again: it labels HOW MUCH the volume can be trusted and then reads the existing measurements.
  source reliability  strategy_engines.volume_source:
      VERIFIED_SOURCE  real traded volume of the feed that supplies the candles (a futures contract, a crypto exchange). For crypto this is the EXCHANGE volume
                       (Binance BTCUSDT), which is NOT the MT5 broker's BTCUSD volume: it is evidence about that exchange only.
      PROXY            forex tick volume, only when VP_ALLOW_TICK_VOLUME=1: a proxy, never central traded volume
      UNVERIFIED       no volume, mostly missing volume, or forex tick volume: nothing below is reported and nothing is guessed
  measurements        indicators.rvol, indicators_quant.rvol_same_hour, volume spike, indicators.absorption (a proxy), volume profile POC / VAH / VAL
                      (strategy_engines.volume_profile_view), breakout-candle volume and the retest volume against it, and a candle-direction volume imbalance.
  The "delta" here is a candle-direction imbalance (up-candle volume minus down-candle volume): a PROXY. Real delta needs tick / order-book data that this
  project does not have, so `delta_real` is always UNVERIFIED.
Closed candles only. Any error returns UNVERIFIED."""
from __future__ import annotations

import indicators
import indicators_quant as iq
import strategy_engines

SPIKE_RVOL, IMBALANCE_LOOKBACK, BREAKOUT_LOOKBACK, RECENT = 2.0, 20, 20, 6
LABELS = {"exchange": "exchange volume of the candle feed (e.g. Binance BTCUSDT): NOT the MT5 broker volume",
          "futures_or_cfd": "volume of the futures / CFD candle feed: not necessarily the MT5 broker's volume"}


def _blank(why, status="UNVERIFIED"):
    return {"status": status, "usable": False, "kind": "none", "note": why, "can_confirm_alone": False, "delta_real": "UNVERIFIED", "metrics": {}}


def reliability(market, bars):
    """(status, kind, note) from the feed's own volume."""
    ok, kind, why = strategy_engines.volume_source(market, list(bars or [])[-96:])
    if not ok:
        return "UNVERIFIED", kind, why
    if kind == "tick_proxy":
        return "PROXY", kind, why
    return "VERIFIED_SOURCE", kind, LABELS.get(kind, kind)


def _breakout(bars):
    """The latest of the last RECENT closed candles that closed beyond the previous 20-candle extreme: {'side','rvol','retest_ratio'} or None."""
    n = len(bars)
    for i in range(n - 1, max(n - RECENT - 1, BREAKOUT_LOOKBACK), -1):
        prev = bars[i - BREAKOUT_LOOKBACK:i]
        hi, lo = max(b["high"] for b in prev), min(b["low"] for b in prev)
        avg = sum(float(b.get("volume") or 0) for b in prev) / len(prev)
        v = float(bars[i].get("volume") or 0)
        side = "up" if bars[i]["close"] > hi else "down" if bars[i]["close"] < lo else None
        if not side or avg <= 0 or v <= 0:
            continue
        after = bars[i + 1:]
        level = hi if side == "up" else lo
        retest = [float(b.get("volume") or 0) for b in after if abs(b["close"] - level) <= abs(hi - lo) * 0.1 or (b["low"] <= level <= b["high"])]
        return {"side": side, "rvol": round(v / avg, 2), "bars_ago": n - 1 - i,
                "retest_ratio": round((sum(retest) / len(retest)) / v, 2) if retest else None}
    return None


def analyse(market, bars_by_tf, source_name=None):
    """bars_by_tf: {'m15': closed candles, optionally 'h1'}. Never raises."""
    try:
        m15 = list(bars_by_tf.get("m15") or [])
        if len(m15) < 30:
            return _blank(f"{len(m15)} closed M15 candles (need 30)")
        status, kind, note = reliability(market, m15)
        out = _blank(note, status)
        out["kind"] = kind
        if source_name:
            out["source"] = source_name
        if status == "UNVERIFIED":
            return out
        m = {}
        rv = indicators.rvol(m15)
        m["rvol"] = None if rv is None else round(rv, 2)
        rs = iq.rvol_same_hour(m15)
        m["rvol_same_hour"] = None if rs is None else round(rs, 2)
        m["spike"] = bool(rv is not None and rv >= SPIKE_RVOL)
        ab = indicators.absorption(m15)
        m["absorption_proxy"] = None if ab is None else bool(ab["absorbed"])
        seg = m15[-IMBALANCE_LOOKBACK:]
        up = sum(float(b.get("volume") or 0) for b in seg if b["close"] > b["open"])
        dn = sum(float(b.get("volume") or 0) for b in seg if b["close"] < b["open"])
        m["imbalance_proxy"] = None if up + dn <= 0 else round((up - dn) / (up + dn), 2)
        m["breakout"] = _breakout(m15)
        h1 = list(bars_by_tf.get("h1") or [])
        vp = strategy_engines.volume_profile_view(market, h1 if len(h1) >= 100 else m15)
        m["profile"] = {k: round(vp["detail"][k], 4) for k in ("poc", "vah", "val")} if vp.get("available") else None
        out.update(usable=True, metrics=m)
        if status == "PROXY":
            out["note"] = note + "; every figure below is a proxy"
        return out
    except Exception as e:                                           # noqa: BLE001
        return _blank(f"error: {type(e).__name__}")


def line(res):
    if not res.get("usable"):
        return f"Volume UNVERIFIED: {res.get('note')}"
    m = res["metrics"]
    bo = m.get("breakout")
    return (f"Volume {res['status']} ({res['kind']}) RVOL {m.get('rvol')} {'SPIKE ' if m.get('spike') else ''}"
            f"imbalance(proxy) {m.get('imbalance_proxy')}" + (f" | breakout {bo['side']} RVOL {bo['rvol']}" if bo else "") + " | volume alone never confirms")
