"""Extract player_ai sub-modules from the original file.

Usage: cd Nuzlocke_Helper && python scripts/_extract_player_ai.py
"""
import os
import shutil

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OLD = os.path.join(BASE, "analysis", "battle", "player_ai.py")
BACKUP = os.path.join(BASE, "analysis", "battle", "_player_ai_old.py")
OUT = os.path.join(BASE, "analysis", "battle", "player_ai")

print(f"Reading {OLD}...")
with open(OLD, "r", encoding="utf-8") as f:
    lines = f.readlines()
print(f"  {len(lines)} lines read")

# Backup original
shutil.copy2(OLD, BACKUP)
print(f"  Backed up to _player_ai_old.py")

# Create package directory
os.makedirs(OUT, exist_ok=True)


def extract(start, end):
    """Extract lines start..end (1-based, inclusive)."""
    return "".join(lines[start - 1:end])


def write_module(name, content):
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    lc = content.count("\n")
    print(f"  Wrote {name} ({lc} lines, {len(content)} bytes)")


# ═══════════════════════════════════════════════════════════════════════════════════
print("\n[1/5] _constants.py  (effect frozensets, setup categories)")
write_module("_constants.py", (
    '"""Effect classification constants for player AI move selection.\n'
    "\n"
    "Categorises move effects into status, setup, screen, and healing groups\n"
    "for the player AI decision engine.\n"
    '"""\n'
    "\n"
    + extract(23, 115)
    + "\n"
))

# ═══════════════════════════════════════════════════════════════════════════════════
print("[2/5] _helpers.py  (utility functions)")
write_module("_helpers.py", (
    '"""Utility helpers for player AI move and switching logic.\n'
    "\n"
    "Shared across move selection and switching modules.\n"
    '"""\n'
    "\n"
    "from __future__ import annotations\n"
    "\n"
    "from analysis.battle.battle_state import BattleState, FighterState, Status, Weather\n"
    "from analysis.battle.ai_scripts import type_effectiveness, move_category\n"
    "from analysis.battle.player_ai._constants import (\n"
    "    SLEEP_EFFECTS, PARALYSIS_EFFECTS, TOXIC_EFFECTS, BURN_EFFECTS,\n"
    "    PURE_STATUS_EFFECTS, ALL_SETUP, SCREEN_EFFECTS,\n"
    ")\n"
    "\n\n"
    + extract(116, 273)
    + "\n"
))

# ═══════════════════════════════════════════════════════════════════════════════════
print("[3/5] move_selection.py  (select_player_move, _pick_status/setup/screen)")
write_module("move_selection.py", (
    '"""Player move selection: status, setup, screen, and damage optimization.\n'
    "\n"
    "Decision priority: KO > status > setup > screen > damage.\n"
    '"""\n'
    "\n"
    "from __future__ import annotations\n"
    "\n"
    "from analysis.battle.battle_state import BattleState, FighterState, Status, Weather\n"
    "from analysis.battle.ai_scripts import type_effectiveness, move_category\n"
    "from analysis.battle.player_ai._constants import (\n"
    "    SLEEP_EFFECTS, PARALYSIS_EFFECTS, TOXIC_EFFECTS, BURN_EFFECTS,\n"
    "    PURE_STATUS_EFFECTS, ALL_SETUP, SCREEN_EFFECTS,\n"
    ")\n"
    "from analysis.battle.player_ai._helpers import (\n"
    "    _is_physical_attacker, _boss_is_physical, _best_incoming_damage,\n"
    "    _avg_incoming_damage, _can_faint, _turns_to_survive,\n"
    "    _status_blocked, _setup_relevant, _screen_already_active,\n"
    "    _weather_damage_range,\n"
    ")\n"
    "\n\n"
    + extract(275, 421) + "\n\n\n"
    + extract(424, 578) + "\n\n\n"
    + extract(594, 702) + "\n\n\n"
    + extract(707, 780) + "\n"
))

# ═══════════════════════════════════════════════════════════════════════════════════
print("[4/5] switching.py  (should_switch, _find_healthy_switch, _find_better_switch)")
write_module("switching.py", (
    '"""Player switching logic for the AI.\n'
    "\n"
    "Determines when the player should switch to a different mon,\n"
    "and which. Evaluates healthy switches, damage race, and type matchups.\n"
    '"""\n'
    "\n"
    "from __future__ import annotations\n"
    "\n"
    "from analysis.battle.battle_state import BattleState, Status, Weather\n"
    "from analysis.battle.ai_scripts import type_effectiveness\n"
    "from analysis.battle.player_ai._constants import (\n"
    "    SLEEP_EFFECTS, PARALYSIS_EFFECTS, TOXIC_EFFECTS, BURN_EFFECTS,\n"
    ")\n"
    "from analysis.battle.player_ai._helpers import (\n"
    "    _is_player_faster, _worst_incoming_damage, _turns_to_survive,\n"
    "    _can_faint, _status_blocked, _setup_relevant, _screen_already_active,\n"
    ")\n"
    "\n\n"
    + extract(707, 921) + "\n\n\n"
    + extract(924, 978) + "\n\n\n"
    + extract(981, 1101) + "\n"
))

# ═══════════════════════════════════════════════════════════════════════════════════
print("[5/5] __init__.py  (re-exports public API)")
write_module("__init__.py", (
    '"""Nuzlocke-optimized player move selection and switching logic.\n'
    "\n"
    "Safety-first tactical AI that evaluates ALL available player moves\n"
    "(status, setup, screens, priority, damage) instead of always picking\n"
    "the highest-damage attack. Used by the Monte Carlo simulator to produce\n"
    "realistic win rates for Nuzlocke runs.\n"
    "\n"
    "Public API: select_player_move, should_switch\n"
    '"""\n'
    "\n"
    "# Re-export public functions\n"
    "from analysis.battle.player_ai.move_selection import select_player_move  # noqa: F401\n"
    "from analysis.battle.player_ai.switching import should_switch  # noqa: F401\n"
    "\n"
    "# Re-export constants for backward compat (tests, etc.)\n"
    "from analysis.battle.player_ai._constants import (  # noqa: F401\n"
    "    SLEEP_EFFECTS, PARALYSIS_EFFECTS, TOXIC_EFFECTS, BURN_EFFECTS,\n"
    "    PURE_STATUS_EFFECTS, ALL_SETUP, SCREEN_EFFECTS,\n"
    ")\n"
    "\n"
    "# Re-export helpers for backward compat\n"
    "from analysis.battle.player_ai._helpers import (  # noqa: F401\n"
    "    _is_physical_attacker, _boss_is_physical, _best_incoming_damage,\n"
    "    _avg_incoming_damage, _can_faint, _turns_to_survive,\n"
    "    _status_blocked, _setup_relevant, _screen_already_active,\n"
    "    _weather_damage_range,\n"
    ")\n"
))

print("\nDone! player_ai split into 5 files.")
print("  _constants.py      - Effect frozensets, setup categories")
print("  _helpers.py        - Utility functions")
print("  move_selection.py  - select_player_move, _pick_status/setup/screen")
print("  switching.py       - should_switch, _find_healthy/better switch")
print("  __init__.py        - Re-exports public API")
