"""Tolerant readers for the bot's own append-only logs (jsonl) and small state files (json). A damaged file (power loss on the phone, a half-written line,
binary garbage, a row of the wrong shape) is treated as missing data: bad lines are skipped, nothing raises, nothing is rewritten or deleted. Used by the
report / learning / history readers so a corrupt log can never stop the bot or change a trading decision."""
import json


def read_jsonl(path):
    """List of dict rows. Lines that are not valid JSON objects are skipped; an unreadable file gives []."""
    rows = []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    rows.append(r)
    except OSError:
        pass
    return rows


def read_json(path, default=None):
    """The parsed JSON when it is an object (dict), else `default`."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else default
    except (OSError, ValueError):
        return default
