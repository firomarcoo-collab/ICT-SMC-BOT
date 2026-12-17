"""Probes free public price sources for US100 / US30 / XAUUSD from THIS phone (the sandbox cannot reach them). Read-only: prints OK / FAILED with the last
candle age so we can choose a working source. Nothing is changed and nothing is traded. Usage: python probe_index_feeds.py"""
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

YH = "https://{h}.finance.yahoo.com/v8/finance/chart/{s}?interval=5m&range=5d"
CANDIDATES = {
    "US100": ["^NDX", "NQ=F", "^IXIC", "QQQ"],
    "US30": ["^DJI", "YM=F", "DIA"],
    "XAUUSD": ["GC=F", "XAUUSD=X", "GLD"],
}


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode()


def probe_yahoo(sym):
    out = []
    for h in ("query1", "query2"):
        try:
            d = json.loads(get(YH.format(h=h, s=urllib.request.quote(sym))))
            res = d["chart"]["result"][0]
            ts = [t for t, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]) if c is not None]
            age = (time.time() - ts[-1]) / 60
            out.append(f"{h}: OK {len(ts)} candles, last {age:.0f} min old")
        except urllib.error.HTTPError as e:
            out.append(f"{h}: FAILED HTTP {e.code}")
        except Exception as e:                                     # noqa: BLE001
            out.append(f"{h}: FAILED {type(e).__name__}: {str(e)[:40]}")
    return out


if __name__ == "__main__":
    print("UTC now", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "(US index spot is live only 13:30-20:00 UTC; futures trade ~24h)")
    for market, syms in CANDIDATES.items():
        for s in syms:
            print(f"{market:7s} yahoo {s:9s}", " | ".join(probe_yahoo(s)))
