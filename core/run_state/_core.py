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
import tempfile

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


def _backup_path(sav_path):
    """Derive the backup state file path."""
    return _state_path(sav_path) + ".bak"


def _fill_defaults(data):
    """Fill in any missing keys from DEFAULT_STATE (forward-compat)."""
    for key, default in DEFAULT_STATE.items():
        if key not in data:
            data[key] = copy.deepcopy(default)
    return data


def load_state(sav_path):
    """Load run state from disk, or return a fresh default state.

    Recovery chain: main file -> backup file -> defaults.
    Corrupt JSON triggers fallback to backup.
    """
    path = _state_path(sav_path)
    bak = _backup_path(sav_path)

    # Try main file first
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return _fill_defaults(data)
        except (json.JSONDecodeError, OSError):
            pass  # Corrupt or unreadable — try backup

    # Try backup
    if os.path.exists(bak):
        try:
            with open(bak, "r", encoding="utf-8") as f:
                data = json.load(f)
            return _fill_defaults(data)
        except (json.JSONDecodeError, OSError):
            pass  # Both files corrupt — return defaults

    return copy.deepcopy(DEFAULT_STATE)


def save_state(run_state, sav_path):
    """Persist run state to disk atomically.

    1. Rename existing state to .bak (atomic backup)
    2. Write to temp file in same directory
    3. os.replace() temp to final path (atomic on NTFS/ext4)
    """
    path = _state_path(sav_path)
    bak = _backup_path(sav_path)

    # Backup existing state before overwriting
    if os.path.exists(path):
        try:
            os.replace(path, bak)
        except OSError:
            pass  # Non-critical: best-effort backup

    # Write to temp file, then atomically replace
    dir_name = os.path.dirname(path) or "."
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(dir=dir_name, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(run_state, f, indent=2)
        os.replace(tmp_path, path)
    except Exception:
        # Clean up temp file on failure
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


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


# ── Change Detection ─────────────────────────────────────────────────────────

def detect_changes(old_state, new_state, run_state):
    """Compare two save snapshots and detect potential deaths and new encounters.

    Uses PID (personality value) for unique identification in Gen 3+.
    Returns suggestions — never auto-records anything.

    Args:
        old_state: previous save state dict (has 'party' and 'pc' lists)
        new_state: current save state dict
        run_state: current run state dict (for checking existing graveyard)

    Returns dict with:
        - potential_deaths: list of {species, level, met_location, met_level}
        - potential_encounters: list of {species, level, met_location}
    """
    def pid_map(state):
        """Map PID -> mon dict for all pokemon in party + PC."""
        result = {}
        for mon in state.get("party", []) + state.get("pc", []):
            pid = mon.get("pid") or mon.get("pv")
            if pid and not mon.get("is_egg"):
                result[pid] = mon
        return result

    old_map = pid_map(old_state)
    new_map = pid_map(new_state)

    old_pids = set(old_map.keys())
    new_pids = set(new_map.keys())
    missing_pids = old_pids - new_pids
    added_pids = new_pids - old_pids

    # Filter out already-recorded deaths
    graveyard_species = {g["species"] for g in run_state.get("graveyard", [])}

    potential_deaths = []
    for pid in missing_pids:
        mon = old_map[pid]
        species = mon.get("species", "?")
        if species in graveyard_species:
            continue
        potential_deaths.append({
            "species": species,
            "level": mon.get("level", 0),
            "met_location": mon.get("met_location", ""),
            "met_level": mon.get("met_level", 0),
        })

    # New encounters: only suggest if OT matches the player (not traded)
    player_otid = new_state.get("player_otid") or new_state.get("tid", 0)
    player_name = new_state.get("trainer", "")

    potential_encounters = []
    for pid in added_pids:
        mon = new_map[pid]
        if mon.get("is_egg"):
            continue
        ot_id = mon.get("otid") or mon.get("ot_id") or mon.get("player_otid", 0)
        ot_name = mon.get("ot") or mon.get("ot_name", "")
        # Skip traded pokemon
        if ot_id != player_otid and ot_name != player_name:
            continue
        met_loc = mon.get("met_location", "")
        if not met_loc:
            continue
        potential_encounters.append({
            "species": mon.get("species", "?"),
            "level": mon.get("level", 0),
            "met_location": met_loc,
        })

    return {
        "potential_deaths": potential_deaths,
        "potential_encounters": potential_encounters,
    }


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
                "pid": m.get("pid") or m.get("pv"),
                "ot": m.get("ot") or m.get("ot_name", ""),
                "otid": m.get("otid") or m.get("ot_id") or m.get("player_otid"),
            }
            for m in party
            if not m.get("is_egg")
        ],
    }

    # Deduplicate: skip if identical species+level to last snapshot
    if history:
        last = history[-1]
        last_party = last.get("party", [])
        # Compare only species+level for dedup (PID fields may differ)
        last_ids = [(m.get("species"), m.get("level")) for m in last_party]
        snap_ids = [(m.get("species"), m.get("level")) for m in snapshot["party"]]
        if last_ids == snap_ids and last.get("badges") == badges:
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
