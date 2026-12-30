"""Before / after comparison of the selective-scan cadence. A SIMULATION on a fake clock (no market data, no network, no runtime files):
it replays the real scheduler (opportunities.scan_due) and the real gate (perf_gate.decide) and counts how many analyses each would run in 24 h.
It also times the real CPU cost of the new helpers. It does NOT measure the CPU / network of a real phone: use PERF_MONITOR=1 on the bot for that.
Usage: python perf_compare.py [markets] [fast_markets] [fast_hours]"""
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("PERF_STATE_FILE", os.path.join(tempfile.mkdtemp(prefix="perf_cmp_"), "perf_state.json"))   # the simulation never touches the bot's real state

import opportunities
import perf_gate as pg
import btc_monitor as bm


def simulate(markets=8, fast=2, fast_hours=6, enforce=True, day=86400, start=1_800_000_000 - 1_800_000_000 % 86400):
    pg.reset()
    last_bucket, scans, skipped = {}, 0, 0
    for tick in range(0, day, 60):
        now = start + tick + 8
        fast_now = set(range(fast)) if tick < fast_hours * 3600 else set()
        for m in range(markets):
            due, bucket = opportunities.scan_due(m, now, m in fast_now)
            if not due or last_bucket.get(m) == bucket:
                continue
            run, why = pg.decide(m, now)
            pg.account(m, now, run, why)
            if enforce and not run:
                skipped += 1
                continue
            last_bucket[m] = bucket
            scans += 1
            pg.done(m, now)
    return scans, skipped


if __name__ == "__main__":
    a = [int(x) for x in sys.argv[1:4]] or []
    n, f, h = (a + [8, 2, 6][len(a):])[:3]
    old, _ = simulate(n, f, h, enforce=False)
    new, skipped = simulate(n, f, h, enforce=True)
    t = time.process_time()
    for i in range(100000):
        pg.decide(1, 1_800_000_000 + i)
    gate_us = (time.process_time() - t) / 100000 * 1e6
    print(json.dumps({"simulation": True, "markets": n, "fast_markets": f, "fast_hours": h, "analyses_24h_old": old, "analyses_24h_new": new,
                      "reduction_pct": round((old - new) / old * 100, 1), "gate_cpu_us_per_decision": round(gate_us, 2)}, indent=1))
