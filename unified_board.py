"""Shows what each module says per market and the unified decision, then the adaptive learning summary. Run: python unified_board.py"""
import time

import confirmation_diagnostics
import unified_engine

if __name__ == "__main__":
    print(unified_engine.board())
    print()
    _d = unified_engine._load()
    for _m in sorted(set(_d.get("votes", {})) | set(_d.get("main_status", {})) | set(_d.get("main", {}))):      # also markets that only have a main-chain status
        print(unified_engine.diagnostic_text(unified_engine.diagnostic_report(_m)))
        print(confirmation_diagnostics.text(confirmation_diagnostics.build(_m, int(time.time()), _d), _m))
    try:
        import adaptive_learning_engine
        print()
        print(adaptive_learning_engine.summary_text())
    except Exception as e:                                         # noqa: BLE001
        print(f"(adaptive summary not available: {e})")
