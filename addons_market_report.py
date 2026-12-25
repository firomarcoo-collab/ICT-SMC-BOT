"""Per-market report of the add-on layer: which engines are usable for each market of the project, why not, and the regime now.
  python addons_market_report.py            live candles from the project's feeds (ict_alerts.get_candles); a market without data is reported, not guessed
  python addons_market_report.py --synthetic offline dry run on invented candles: it checks the PLUMBING per market class, it says nothing about real markets
  python addons_market_report.py --market XAUUSD   one market        --json   machine readable
Reads only; never changes any setting and never trades."""
import json
import sys
import time

import addons
import markets
import regime_classifier as rc

DEFAULT_ORDER = ["XAUUSD", "US100", "US30", "BTCUSD", "EURUSD", "GBPJPY", "DAX40", "USDJPY", "GBPUSD"]     # NAS100 is the alias of US100


def _bars(name, inst, synthetic):
    if synthetic:
        import addon_testdata as td
        k = rc.market_class(name)
        vol = 0.0 if k == "forex" and False else 100.0
        return td.ranging(260, vol=vol) if k in ("index", "gold") else td.trend(260, vol=vol), "synthetic"
    import ict_alerts
    c = ict_alerts.get_candles(inst, "15m")
    h = ict_alerts.get_candles(inst, "1h")
    return (c, h), inst.get("source")


def report(names=None, synthetic=False, now_ts=None):
    import ict_alerts
    now_ts = int(now_ts or time.time())
    specs = markets.load_markets() if hasattr(markets, "load_markets") else {}
    rows = []
    for name in names or [n for n in DEFAULT_ORDER if n in ict_alerts.INSTRUMENTS]:
        inst = ict_alerts.INSTRUMENTS.get(name, {})
        row = {"market": name, "class": rc.market_class(name), "source": inst.get("source"), "feed_id": inst.get("id"), "open_now": None, "spread_known": None,
               "bars": 0, "regime": None, "engines": {}, "problems": []}
        try:
            row["open_now"] = markets.market_open(name, now_ts)
            sp = specs.get(markets.canonical(name)) if isinstance(specs, dict) else None
            row["spread_known"] = bool(sp and sp.spread is not None)
        except Exception:                                          # noqa: BLE001
            pass
        try:
            got, src = _bars(name, inst, synthetic)
            m15, h1 = (got, None) if synthetic else got
            row["bars"] = len(m15 or [])
            if not m15:
                row["problems"].append("no M15 candles from the feed")
                rows.append(row)
                continue
            ref = now_ts if not synthetic else int(m15[-1]["time"].timestamp()) + 905
            regime, results, verdict = addons.evaluate(name, "buy", m15, ref, h1)
            row["regime"] = {"name": regime["regime"], "confidence": regime["confidence"], "data_quality": regime["data_quality"], "reasons": regime["reasons"][:2]}
            row["engines"] = {k: ("OK" if v["available"] else "OFF: " + v["reason"][:90]) for k, v in results.items()}
            row["plan"] = {"used": verdict["used"], "neutral": verdict["neutral"], "need": verdict["need"]}
        except Exception as e:                                     # noqa: BLE001
            row["problems"].append(f"{type(e).__name__}: {str(e)[:100]}")
        rows.append(row)
    return {"generated": now_ts, "synthetic": synthetic, "markets": rows}


def render(rep):
    out = [f"ADD-ON MARKET REPORT ({'SYNTHETIC DRY RUN - not market data' if rep['synthetic'] else 'live feeds'})"]
    for r in rep["markets"]:
        out.append(f"\n== {r['market']} [{r['class']}] source={r['source']} bars={r['bars']} open_now={r['open_now']} spread_known={r['spread_known']}")
        if r["regime"]:
            out.append(f"   regime {r['regime']['name']} conf {r['regime']['confidence']} data-quality {r['regime']['data_quality']}: {'; '.join(r['regime']['reasons'])}")
        for k, v in r["engines"].items():
            out.append(f"   {k:15s} {v}")
        for p in r["problems"]:
            out.append("   PROBLEM: " + p)
    return "\n".join(out)


if __name__ == "__main__":
    a = sys.argv[1:]
    names = [a[a.index("--market") + 1]] if "--market" in a else None
    rep = report(names, "--synthetic" in a)
    print(json.dumps(rep, indent=1, default=str) if "--json" in a else render(rep))
