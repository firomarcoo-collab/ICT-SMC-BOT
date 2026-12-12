"""Entry points the Android app calls through Chaquopy. The bot itself is the unchanged Python code copied from the repository into the app's files folder
(so every file the bot writes lands in a normal writable directory). Signals only: nothing here places an order."""
import json
import logging
import os
import sys


def _prepare(bot_dir):
    os.makedirs(bot_dir, exist_ok=True)
    os.chdir(bot_dir)
    if bot_dir not in sys.path:
        sys.path.insert(0, bot_dir)


def start(bot_dir, notifier, env_json):
    """Runs the bot loop in the CALLING thread (the service gives it a thread of its own). Every alert goes to notifier.post(json_text)."""
    _prepare(bot_dir)
    os.environ.update({k: str(v) for k, v in json.loads(env_json).items() if str(v) != ""})
    import alert_backend
    alert_backend.register(lambda payload: notifier.post(json.dumps(payload, ensure_ascii=False)))
    logging.basicConfig(level=logging.INFO)
    try:
        from logging.handlers import RotatingFileHandler
        fh = RotatingFileHandler(os.environ.get("BOT_DEBUG_LOG", "bot_debug.log"), maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logging.getLogger().addHandler(fh)
    except OSError:
        pass
    import ict_alerts
    ict_alerts.supervise()


def decide(bot_dir, sid, choice):
    """The ENTER / WAIT / IGNORE buttons: records your choice (the bot never trades) and returns the text to show."""
    _prepare(bot_dir)
    import alert_classes
    import decide as decide_mod
    import decisions
    plan = decide_mod.pending(sid)
    if plan is None:
        return "This alert is older than a day or already answered."
    decisions.record(sid, choice, plan)
    return decisions.answer(choice, plan, plan.get("lang", "en"))
