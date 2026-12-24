"""One spelling per move.

The data files, the save parsers and the damage calculator disagree on names
("Solarbeam" / "Solar Beam", "Faint Attack" / "Feint Attack"). Everything is
converted to the calculator's spelling when it is loaded, so the rest of the
code can compare move names directly.
"""
import json
import os
import re

_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "data", "shared", "move_names.json")

with open(_PATH, encoding="utf-8") as _f:
    _NAMES = json.load(_f)


def canonical_move(name):
    """Return the shared spelling of *name*; unknown values pass through."""
    if not isinstance(name, str):
        return name
    base, sep, suffix = name.partition(" (")  # keep PP suffix: "Tackle (35pp)"
    known = _NAMES.get(re.sub(r"[^a-z0-9]", "", base.lower()))
    return (known or base) + sep + suffix


def canonical_keys(mapping):
    """Copy a {move_name: value} dict with shared spellings."""
    if not isinstance(mapping, dict):
        return mapping
    return {canonical_move(k): v for k, v in mapping.items()}


def canonical_moves_in(node):
    """Copy nested data, fixing every "move" value and "moves" list in it."""
    if isinstance(node, list):
        return [canonical_moves_in(x) for x in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for key, value in node.items():
        if key == "move":
            out[key] = canonical_move(value)
        elif key in ("moves", "best_moveset") and isinstance(value, list):
            out[key] = [canonical_move(m) if isinstance(m, str)
                        else canonical_moves_in(m) for m in value]
        else:
            out[key] = canonical_moves_in(value)
    return out
