"""Nuzlocke run state persistence (moved from run_state.py).

Tracks single-use resources and run progress in .nuzlocke_state.json:
  - Used TMs (single-use in Gen 3)
  - Collected items
  - Claimed route encounters
  - Defeated trainers
  - Graveyard (dead Pokemon)
"""

import json
import os
import copy

from core.game_logic import TMS

DEFAULT_STATE = {
    "used_tms": {},             # {tm_key: pokemon_name}  e.g. {"TM24": "Gyarados"}
    "collected_items": [],      # list of item_key strings
    "claimed_encounters": {},   # {route: species_or_null}
    "defeated_trainers": [],    # list of trainer/boss names
    "graveyard": [],            # [{species, level, cause}]
    "boss_notes": {},           # {boss_name: free-text notes}
    "_undo_stack": [],          # [{action, data}] — last 50 muting actions
    "team_history": [],         # [{timestamp, badges, party: [{species, level}]}]
}

_UNDO_MAX = 50


def _state_path(sav_path):
    """Derive the run state file path from the save file path."""
    base = os.path.splitext(sav_path)[0]
    return base + ".nuzlocke_state.json"


def load_state(sav_path):
    """Load run state from disk, or return a fresh default state."""
    path = _state_path(sav_path)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        # Forward-compat: fill in any missing keys from defaults
        for key, default in DEFAULT_STATE.items():
            if key not in data:
                data[key] = copy.deepcopy(default)
        return data
    return copy.deepcopy(DEFAULT_STATE)


def save_state(run_state, sav_path):
    """Persist run state to disk."""
    path = _state_path(sav_path)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(run_state, f, indent=2)


# â”€â”€â”€ TM Tracking â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def mark_tm_used(run_state, tm_key, pokemon_name, sav_path):
    """Record a TM as used on a Pokemon. tm_key like 'TM24'."""
    run_state["used_tms"][tm_key] = pokemon_name
    save_state(run_state, sav_path)


def get_used_tm_moves(run_state):
    """Return set of move names from used TMs."""
    moves = set()
    for tm_key in run_state.get("used_tms", {}):
        info = TMS.get(tm_key)
        if info:
            moves.add(info["move"])
    return moves


def detect_tm_usage(old_bag_tms, new_bag_tms, new_party):
    """Detect TMs consumed between two bag snapshots.

    Args:
        old_bag_tms: list of (item_name, qty) from previous bag["TM/HM"]
        new_bag_tms: list of (item_name, qty) from current bag["TM/HM"]
        new_party: current party list (to attribute who learned it)

    Returns list of {tm_key, move, pokemon} for each detected usage.
    """
    old_counts = {}
    for name, qty in old_bag_tms:
        if name.startswith("TM"):
            old_counts[name] = qty
    new_counts = {}
    for name, qty in new_bag_tms:
        if name.startswith("TM"):
            new_counts[name] = qty

    usages = []
    for tm_item, old_qty in old_counts.items():
        new_qty = new_counts.get(tm_item, 0)
        if new_qty < old_qty:
            # TM was consumed. Extract TM key and move name.
            # tm_item looks like "TM24 Thunderbolt"
            parts = tm_item.split(" ", 1)
            tm_key = parts[0]  # "TM24"
            move_name = parts[1] if len(parts) > 1 else ""

            # Try to find which party member learned it
            learner = None
            if move_name:
                for mon in new_party:
                    if mon.get("is_egg"):
                        continue
                    mon_moves = [m.split("(")[0].strip() for m in mon.get("moves", []) if m]
                    if move_name in mon_moves:
                        learner = mon["species"]
                        break

            usages.append({
                "tm_key": tm_key,
                "move": move_name,
                "pokemon": learner or "unknown",
            })

    return usages


# â”€â”€â”€ Item Collection â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def _push_undo(run_state, action, data):
    """Push an action onto the undo stack (capped at _UNDO_MAX)."""
    stack = run_state.setdefault("_undo_stack", [])
    stack.append({"action": action, "data": data})
    if len(stack) > _UNDO_MAX:
        del stack[0]


def mark_item_collected(run_state, item_key, sav_path):
    """Mark an item as collected."""
    if item_key not in run_state["collected_items"]:
        _push_undo(run_state, "collect_item", {"item_key": item_key})
        run_state["collected_items"].append(item_key)
    save_state(run_state, sav_path)


# â”€â”€â”€ Encounter Claiming â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def claim_encounter(run_state, route, species, sav_path):
    """Claim a route encounter. species=None means skipped."""
    prev = run_state["claimed_encounters"].get(route)
    if route not in run_state["claimed_encounters"]:
        _push_undo(run_state, "claim_encounter",
                   {"route": route, "prev_species": prev})
    run_state["claimed_encounters"][route] = species
    save_state(run_state, sav_path)


# â”€â”€â”€ Graveyard â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def record_death(run_state, species, level=None, cause=None, sav_path=None,
                 types=None, met_location=None, met_level=None):
    """Record a Pokemon death."""
    entry = {"species": species}
    if level is not None:
        entry["level"] = level
    if cause is not None:
        entry["cause"] = cause
    if types is not None:
        entry["types"] = types
    if met_location is not None:
        entry["met_location"] = met_location
    if met_level is not None:
        entry["met_level"] = met_level
    run_state["graveyard"].append(entry)
    _push_undo(run_state, "death", {"entry": entry})
    if sav_path:
        save_state(run_state, sav_path)


# â”€â”€â”€ Trainer Tracking â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

# ── Boss Notes ───────────────────────────────────────────────────────────────

def set_boss_note(run_state, boss_name, note_text, sav_path):
    """Save or clear a free-text note for a boss fight."""
    if note_text:
        run_state["boss_notes"][boss_name] = note_text
    else:
        run_state["boss_notes"].pop(boss_name, None)
    save_state(run_state, sav_path)


def get_boss_notes(run_state):
    """Return all boss notes dict."""
    return run_state.get("boss_notes", {})


# ── Undo ─────────────────────────────────────────────────────────────────────

def undo_last(run_state, sav_path):
    """Undo the last mutating action. Returns the undone action record or None."""
    stack = run_state.get("_undo_stack", [])
    if not stack:
        return None
    record = stack.pop()
    action = record["action"]
    data = record["data"]

    if action == "death":
        # Remove last matching graveyard entry
        entry = data["entry"]
        grave = run_state["graveyard"]
        for i in range(len(grave) - 1, -1, -1):
            if grave[i] == entry:
                grave.pop(i)
                break
    elif action == "claim_encounter":
        route = data["route"]
        prev = data["prev_species"]
        if prev is None:
            run_state["claimed_encounters"].pop(route, None)
        else:
            run_state["claimed_encounters"][route] = prev
    elif action == "collect_item":
        item_key = data["item_key"]
        if item_key in run_state["collected_items"]:
            run_state["collected_items"].remove(item_key)

    save_state(run_state, sav_path)
    return {"action": action, "data": data}


def get_undo_count(run_state):
    """Return number of undoable actions."""
    return len(run_state.get("_undo_stack", []))


# ── Trainer Tracking ─────────────────────────────────────────────────────────

def mark_trainer_defeated(run_state, trainer_name, sav_path):
    """Mark a trainer as defeated."""
    if trainer_name not in run_state["defeated_trainers"]:
        run_state["defeated_trainers"].append(trainer_name)
    save_state(run_state, sav_path)


# â”€â”€â”€ Display â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def format_run_state(run_state):
    """Format run state for terminal display."""
    lines = []
    lines.append("")
    lines.append(f"{'=' * 55}")
    lines.append("  NUZLOCKE RUN STATE")
    lines.append(f"{'=' * 55}")

    # Used TMs
    used = run_state.get("used_tms", {})
    if used:
        lines.append("")
        lines.append(f"--- USED TMs ({len(used)}) ---")
        for tm_key, poke in sorted(used.items()):
            info = TMS.get(tm_key, {})
            move = info.get("move", "?")
            lines.append(f"  {tm_key} {move} -> {poke}")
    else:
        lines.append("")
        lines.append("  No TMs used yet.")

    # Graveyard
    grave = run_state.get("graveyard", [])
    if grave:
        lines.append("")
        lines.append(f"--- GRAVEYARD ({len(grave)}) ---")
        for g in grave:
            lv_str = f" Lv.{g['level']}" if g.get("level") else ""
            cause_str = f" FV” {g['cause']}" if g.get("cause") else ""
            lines.append(f"  {g['species']}{lv_str}{cause_str}")

    # Collected items
    collected = run_state.get("collected_items", [])
    if collected:
        lines.append("")
        lines.append(f"--- COLLECTED ITEMS ({len(collected)}) ---")
        for item in collected:
            lines.append(f"  {item}")

    # Defeated trainers
    defeated = run_state.get("defeated_trainers", [])
    if defeated:
        lines.append("")
        lines.append(f"--- DEFEATED TRAINERS ({len(defeated)}) ---")
        for t in defeated:
            lines.append(f"  {t}")

    lines.append("")
    lines.append(f"{'=' * 55}")
    return "\n".join(lines)


# ── Team History ─────────────────────────────────────────────────────────────

_TEAM_HISTORY_MAX = 200


def snapshot_team(run_state, party, badges=0, sav_path=None):
    """Record a team composition snapshot.

    Args:
        party: list of party mon dicts (needs species + level at minimum)
        badges: current badge count
        sav_path: save file path for persistence
    """
    from datetime import datetime, timezone

    history = run_state.setdefault("team_history", [])
    snapshot = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "badges": badges,
        "party": [
            {
                "species": m.get("species", "?"),
                "level": m.get("level", 0),
            }
            for m in party
            if not m.get("is_egg")
        ],
    }

    # Deduplicate: skip if identical to last snapshot
    if history:
        last = history[-1]
        last_party = last.get("party", [])
        if (last_party == snapshot["party"]
                and last.get("badges") == badges):
            return  # No change

    history.append(snapshot)
    # Cap history size
    if len(history) > _TEAM_HISTORY_MAX:
        del history[0]

    if sav_path:
        save_state(run_state, sav_path)


def get_team_history(run_state):
    """Return team history snapshots."""
    return run_state.get("team_history", [])
