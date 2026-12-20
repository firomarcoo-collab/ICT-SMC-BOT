import csv
from datetime import datetime, timezone

import backtest_runner
import export_candles


def test_export_roundtrips_through_the_backtest_loader(tmp_path):
    bars = [{"time": datetime.fromtimestamp(1_800_000_000 + 300 * i, tz=timezone.utc), "open": 2000 + i, "high": 2002 + i, "low": 1999 + i, "close": 2001 + i} for i in range(5)]
    def get(inst, tf):
        if tf == "1h":
            raise OSError("feed down")
        return bars
    done, problems = export_candles.export(["XAUUSD", "NOPE"], str(tmp_path), get=get)
    assert [n for _, n in done] == [5, 5] and any("XAUUSD 1h" in p for p in problems) and any("NOPE" in p for p in problems)
    back, bad = backtest_runner.load_csv(done[0][0])
    assert len(back) == 5 and bad == [] and back[0]["close"] == 2001
    assert next(csv.reader(open(done[0][0])))[:5] == ["time", "open", "high", "low", "close"]
