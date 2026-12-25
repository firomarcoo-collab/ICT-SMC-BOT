"""Add-on layer entry point (Selective Strategy Expansion). ADDONS_MODE = off (default: nothing runs, results unchanged) | observe (compute + write the
evidence ledger + audit, never changes a decision) | enforce (a regime UNCLEAR / opposing groups / too little independent evidence keeps a CONFIRMED on WATCH,
audit code REGIME_UNCLEAR / ADDON_OPPOSED / ADDON_EVIDENCE_LOW). The add-ons never create an entry and never override SMC Prime, NEWS_BLOCK, STALE_DATA or
the Spread Guard. Any internal error = neutral (no effect)."""
import os

import evidence_ledger
import regime_classifier
import selective
import strategy_engines as se
import strategy_selector

BARS = {}                                                          # market -> {'m15': closed bars, 'h1': closed bars}; set by ict_alerts before run_market


def mode():
    m = os.environ.get("ADDONS_MODE", "off").lower()
    return m if m in ("observe", "enforce") else "off"


def _stale(closed, now_ts):
    """'' when the newest closed candle is recent, else the reason. ADDON_MAX_AGE_BARS (default 4 M15 bars)."""
    try:
        if not closed:
            return ""
        end = int(closed[-1]["time"].timestamp()) + 900
        limit = int(float(os.environ.get("ADDON_MAX_AGE_BARS") or 4)) * 900
        if now_ts - end > limit:
            return f"stale candles: the newest closed M15 candle ended {int(now_ts - end)} s ago (limit {limit} s)"
    except Exception:                                              # noqa: BLE001
        return ""
    return ""


def evaluate(market, side, bars_m15, now_ts, bars_h1=None):
    """Runs the classifier + every engine on CLOSED candles and weighs them for `side`. Returns (regime, results, verdict). Never raises."""
    closed = selective.closed_only(bars_m15 or [], 900, now_ts)
    h1 = selective.closed_only(bars_h1 or [], 3600, now_ts) if bars_h1 else None
    regime = regime_classifier.classify(market, closed, h1)
    results = {}
    stale = _stale(closed, now_ts)
    if stale:                                                      # old candles: no regime, every engine neutral (the same idea as STALE_DATA)
        regime = dict(regime, regime="UNCLEAR", confidence=0.0, reasons=[stale] + list(regime.get("reasons") or []))
        results = {n: se._unavailable(n, stale) for n in se.ENGINES}
        return regime, results, strategy_selector.weigh(regime, results, side)
    for name, fn in (("wyckoff", lambda: se.wyckoff(closed)), ("volume_profile", lambda: se.volume_profile_view(market, closed)),
                     ("vwap", lambda: se.vwap_view(market, closed, now_ts)), ("breakout", lambda: se.breakout_retest(closed)),
                     ("momentum", lambda: se.momentum_view(closed)), ("ichimoku", lambda: se.ichimoku(closed)), ("volatility", lambda: se.volatility_view(closed))):
        try:
            results[name] = fn()
        except Exception as e:                                     # noqa: BLE001  (a broken engine is switched off, the rest go on)
            results[name] = se._unavailable(name, f"engine error: {type(e).__name__}")
    return regime, results, strategy_selector.weigh(regime, results, side)


def review(res, market, now_ts):
    """Called for a decision that is about to be CONFIRMED. Returns (code, why) to hold it back (enforce mode only) or None. Observe mode only logs."""
    if mode() == "off":
        return None
    try:
        b = BARS.get(market) or {}
        side = res.get("side")
        if not b.get("m15") or not side:
            return None                                            # no candles for the add-ons: neutral
        regime, results, verdict = evaluate(market, side, b["m15"], now_ts, b.get("h1"))
        main = res.get("main") or {}
        rec = evidence_ledger.build(market, side, now_ts, regime, verdict, results,
                                    core={"checks": main.get("checks"), "smc": (res.get("levels") or {}).get("smc"), "scalper": res.get("scalper"), "pulse": res.get("pulse")},
                                    bias=main.get("trends"), bar_ts=main.get("bar_time"))
        evidence_ledger.write(rec)
        if verdict.get("block"):
            try:
                import opportunities
                opportunities.audit(verdict["code"], market, side, ("[" + mode() + "] " + "; ".join(verdict["reasons"]))[:200], now_ts)
            except Exception:                                      # noqa: BLE001
                pass
            if mode() == "enforce":
                return verdict["code"], "; ".join(verdict["reasons"])
    except Exception:                                              # noqa: BLE001
        return None
    return None
