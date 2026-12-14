"""Clear entry plan for a unified CONFIRMED alert + extra quality checks that only OBSERVE (shadow).
Signals only: the plan describes a market order the trader places by hand; there are no pending / limit orders. Nothing here blocks a signal: the shadow
checks are counted (validation_report.py) so that after two weeks the numbers can decide which of them should become mandatory."""
from __future__ import annotations

import os

SHADOW_TEXT = {"wrong_half": "entry is in the wrong half of the leg (BUY above / SELL below the equilibrium)",
               "abnormal_regime": "market regime ABNORMAL (volatility spike)",
               "single_support": "fewer than two level strategies (SMC Prime, Scalper) agree",
               "kalman_overextended": "price is more than 2 ATR away from its Kalman line in the trade direction (overextended, chasing)",
               "vwap_extreme": "price is beyond the +/-2 sigma VWAP band on the trade side (BUY above +2 sigma / SELL below -2 sigma)",
               "weak_adx": "ADX under 20: no trend strength, a continuation setup is unreliable"}


def chase_atr():
    try:
        return max(0.0, float(os.environ.get("CHASE_ATR", "0.5")))
    except ValueError:
        return 0.5


def net_rr(entry, sl, tp, cost=0.0):
    risk = abs(entry - sl) + cost
    return (abs(tp - entry) - cost) / risk if risk > 0 else 0.0


def chase_limit(side, ref, sl, tp2, atr, cost=0.0, min_rr=2.0):
    """The worst price at which the trade is still worth a market order: at most `chase_atr` ATR beyond the reference AND the net R:R to TP2 still >= min_rr.
    None when the ATR is unknown (then nothing is invented)."""
    if not atr:
        return None
    k = 1 + min_rr
    if side == "buy":
        by_rr = (tp2 - cost * k + min_rr * sl) / k
        return max(ref, min(ref + chase_atr() * atr, by_rr))
    by_rr = (tp2 + cost * k + min_rr * sl) / k
    return min(ref, max(ref - chase_atr() * atr, by_rr))


def plan_lines(m, zs, side, digits=2, min_rr=2.0):
    ref, sl, tp2 = m["entry"], m["sl"], m["tp2"]
    cost = float(m.get("cost") or 0.0)
    atr = m.get("atr15")
    lim = chase_limit(side, ref, sl, tp2, atr, cost, min_rr)
    f = lambda v: f"{v:.{digits}f}"                                                # noqa: E731
    out = ["ENTRY PLAN (a market order placed by hand; no pending orders):"]
    if lim is None:
        out.append(f"- Preferred entry: at or near {f(ref)} (chase limit unavailable: ATR missing, so check the price yourself)")
    else:
        lo, hi = (min(zs), lim) if side == "buy" else (lim, max(zs))
        lo, hi = min(lo, hi), max(lo, hi)
        out.append(f"- Entry window: {f(lo)} - {f(hi)} | preferred: at or near {f(ref)}")
        out.append(f"- Do not chase: skip the trade if price is already {'above' if side == 'buy' else 'below'} {f(lim)} "
                   f"(at most {chase_atr():g} ATR from the reference and net R:R still 1:{min_rr:g} or better)")
    risk = abs(ref - sl)
    line = f"- Risk distance: {f(risk)} price units | net R:R to TP2 after spread: 1:{net_rr(ref, sl, tp2, cost):.1f} at the reference"
    if lim is not None:
        line += f", 1:{net_rr(lim, sl, tp2, cost):.1f} at the chase limit"
    out.append(line)
    ee = m.get("early_exit")
    out.append("- Management: TP1 reached -> move the stop to break-even by hand; TP2 reached -> close"
               + (f"; a full M15 candle closing beyond {f(ee)} -> exit early." if ee is not None else "."))
    return out


def shadow_flags(res):
    """Codes of the extra checks this CONFIRMED signal would NOT have passed. Observed only: nothing is blocked."""
    m = res.get("main") or {}
    side = res.get("side")
    flags = []
    leg = m.get("leg") or {}
    if leg.get("eq") is not None and side in ("buy", "sell"):
        if (side == "buy" and m.get("entry") > leg["eq"]) or (side == "sell" and m.get("entry") < leg["eq"]):
            flags.append("wrong_half")
    if ((res.get("adaptive") or {}).get("regime")) == "ABNORMAL":
        flags.append("abnormal_regime")
    agree = [k for k, v in (res.get("votes") or {}).items() if v.get("side") == side]
    if len(agree) < 2:
        flags.append("single_support")
    q = m.get("quant") or (m.get("setup") or {}).get("quant") or {}
    st, z, adx_v = q.get("stretch"), q.get("vwap_z"), q.get("adx")
    if st is not None and ((side == "buy" and st >= 2.0) or (side == "sell" and st <= -2.0)):
        flags.append("kalman_overextended")
    if z is not None and ((side == "buy" and z >= 2.0) or (side == "sell" and z <= -2.0)):
        flags.append("vwap_extreme")
    if adx_v is not None and adx_v < 20:
        flags.append("weak_adx")
    return flags


def quant_line(res):
    """One line of the quant readings (observed only; a missing value is said to be missing, never guessed)."""
    m = res.get("main") or {}
    q = m.get("quant") or (m.get("setup") or {}).get("quant") or {}
    f = lambda v, fmt: "n/a" if v is None else format(v, fmt)           # noqa: E731
    ab = q.get("absorbed")
    return (f"Quant (observing): Kalman stretch {f(q.get('stretch'), '+.1f')} ATR | VWAP z {f(q.get('vwap_z'), '+.1f')} | RVOL {f(q.get('rvol'), '.1f')} "
            f"| ADX {f(q.get('adx'), '.0f')} | absorption {'yes' if ab else 'no' if ab is not None else 'n/a (no volume)'}")


def flags_line(flags):
    if not flags:
        return "Extra quality checks (observing only, nothing is blocked): all passed (premium/discount half, regime, two level strategies)"
    return "Extra quality checks (observing only, nothing is blocked): would flag -> " + "; ".join(SHADOW_TEXT[f] for f in flags)
