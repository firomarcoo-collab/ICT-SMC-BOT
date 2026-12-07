"""Shows what each module says per market and the unified decision, then the adaptive learning summary. Run: python unified_board.py"""
import unified_engine

if __name__ == "__main__":
    print(unified_engine.board())
    print()
    for _m in sorted(unified_engine._load().get("votes", {})):
        print(unified_engine.diagnostic_text(unified_engine.diagnostic_report(_m)))
    try:
        import adaptive_learning_engine
        print()
        print(adaptive_learning_engine.summary_text())
    except Exception as e:                                         # noqa: BLE001
        print(f"(adaptive summary not available: {e})")
