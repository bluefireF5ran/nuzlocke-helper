"""Finished runs of a game, kept next to its save so they can be compared."""
import json
import os
import tempfile

OUTCOMES = ("won", "lost", "abandoned")


def _path(sav_path):
    return os.path.splitext(sav_path)[0] + ".nuzlocke_runs.json"


def load_runs(sav_path):
    try:
        with open(_path(sav_path), encoding="utf-8") as f:
            runs = json.load(f)
    except FileNotFoundError:
        return []
    if not isinstance(runs, list):
        raise ValueError("The run archive is not a list")
    return runs


def archive_run(sav_path, summary):
    """Append one summary. A damaged archive raises instead of being replaced."""
    runs = load_runs(sav_path) + [summary]
    path = _path(sav_path)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(runs, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return runs
