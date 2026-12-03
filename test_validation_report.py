import json
import time

import unified_engine as ue
import validation_report as vr
from test_master_direction import buy, run, NOW


def test_report_counts_setups_conflicts_confirmations_and_duplicates(tmp_path):
    run(buy())
    assert ue.run_market("XAUUSD", NOW)
    assert ue.run_market("XAUUSD", NOW + 60) is None             # duplicate attempt, counted
    rep = vr.build(hours=10 ** 6, now=NOW + 120)
    assert rep["confirmed_buy"] == 1 and rep["confirmed_sell"] == 0
    assert rep["analyzed_setups"] == 1 and rep["duplicates_blocked"] == 1
    assert "accuracy or profit" in vr.text(rep)


def test_empty_logs_do_not_crash():
    assert "No data" in vr.text(vr.build(hours=1))
