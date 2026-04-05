"""Node bridge caller and Smogon payload builders."""

import json
import hashlib
import shutil
import subprocess
from pathlib import Path
from typing import Dict, Tuple

from core.game_data import SPECIES_DATA, project_mon_to_cap
from core.game_registry import registry

BRIDGE_SCRIPT = str(Path(__file__).parent / "smogon_bridge.js")

# Resolve the Node.js executable once at import time.
# shutil.which() works on all platforms and respects PATH.
_NODE_BIN = shutil.which("node") or "node"

# ─── In-memory cache for bridge calls ────────────────────────────────────────
_bridge_cache: Dict[str, Tuple[dict, float]] = {}
_CACHE_MAX_SIZE = 500


def _cache_key(input_data: dict) -> str:
    """Deterministic hash key from bridge input (excludes volatile fields)."""
    # Sort keys for determinism
    raw = json.dumps(input_data, sort_keys=True)
    return hashlib.md5(raw.encode()).hexdigest()


def clear_bridge_cache():
    """Clear the bridge call cache (e.g. on game switch)."""
    _bridge_cache.clear()


def call_smogon_bridge(input_data: dict) -> dict:
    """Call the Node.js Smogon bridge with JSON input, return parsed JSON output.

    Results are cached in-memory by input hash. Cache is bounded to _CACHE_MAX_SIZE
    entries with simple eviction (clear all when full). Call clear_bridge_cache()
    to force fresh results (e.g. on game switch).
    """
    # Inject generation from registry if not already set
    if "generation" not in input_data:
        input_data["generation"] = registry.generation

    key = _cache_key(input_data)
    if key in _bridge_cache:
        return _bridge_cache[key]

    json_str = json.dumps(input_data)
    result = subprocess.run(
        [_NODE_BIN, BRIDGE_SCRIPT],
        input=json_str,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Smogon bridge error: {result.stderr}")

    parsed = json.loads(result.stdout)

    # Evict if cache is full
    if len(_bridge_cache) >= _CACHE_MAX_SIZE:
        _bridge_cache.clear()

    _bridge_cache[key] = parsed
    return parsed


def build_smogon_party(party: list, level_cap: int) -> list:
    """Build party data for the Smogon bridge, projected to level cap."""
    smogon_party = []
    for mon in party:
        if mon.get("is_egg"):
            continue
        proj = project_mon_to_cap(mon, level_cap)
        if not proj:
            continue

        raw_moves = mon.get("moves", [])
        moves = []
        for m in raw_moves:
            if isinstance(m, str):
                name = m.split("(")[0].strip()
                if name and name != "(none)" and name != "---":
                    moves.append(name)

        smogon_party.append({
            "species": proj["species"],
            "original": mon["species"],
            "level": proj["level"],
            "nature": mon.get("nature", "Hardy"),
            "ability": mon.get("ability", ""),
            "item": mon.get("item", ""),
            "ivs": mon.get("ivs", {}),
            "evs": mon.get("evs", {}),
            "moves": moves,
            "types": proj["types"],
            "evolved": proj.get("evolved", False),
        })
    return smogon_party


def _get_rival_starter_generic(player_starter: str) -> str:
    """Determine the rival's starter from the player's choice using starter_families.

    The rival picks the starter that beats the player's (Fire > Grass > Water > Fire).
    """
    families = registry.starter_families() or {}
    if player_starter not in families:
        return ""
    starters = list(families.keys())  # e.g. [Grass, Fire, Water]
    if len(starters) != 3:
        return ""
    # Determine types of each starter from species data
    species = registry.species()
    starter_types = {}
    for s in starters:
        sp = species.get(s)
        if sp:
            starter_types[s] = sp["types"][0]  # Primary type
    # The rival picks the one whose type beats the player's
    # Grass < Fire < Water < Grass
    BEATS = {"Fire": "Grass", "Water": "Fire", "Grass": "Water"}
    player_type = starter_types.get(player_starter, "")
    for s, stype in starter_types.items():
        if s != player_starter and BEATS.get(stype) == player_type:
            return s
    return ""


def build_smogon_boss_team(boss_data: dict, player_starter: str = "") -> list:
    """Build boss team data for the Smogon bridge."""
    rival_starter = _get_rival_starter_generic(player_starter) if player_starter else ""
    # Collect all starters for note filtering
    families = registry.starter_families() or {}
    all_starters = set(families.keys())

    boss_team = []
    for bmon in boss_data["pokemon"]:
        note = bmon.get("notes", "")
        if note and all_starters:
            skip = False
            # Format: "If player chose {starter}" or "If you picked {starter}"
            for starter in all_starters:
                if f"If player chose {starter}" in note or f"If you picked {starter}" in note or f"Ace if you picked {starter}" in note:
                    if player_starter and player_starter != starter:
                        skip = True
                    elif not player_starter:
                        skip = True
                    break
            # Format: "Rival starter: {starter}"
            for starter in all_starters:
                if f"Rival starter: {starter}" in note:
                    if rival_starter and rival_starter != starter:
                        skip = True
                    elif not rival_starter:
                        skip = True
                    break
            if skip:
                continue

        sp = SPECIES_DATA.get(bmon["name"])
        ability = bmon.get("ability", "")
        if not ability and sp:
            ability = sp[2][0] if sp[2] else ""

        # Compute IVs from enriched boss data (pret iv/iv_scale 0-255 → Smogon 0-31)
        iv_raw = bmon.get("iv") or bmon.get("iv_scale")
        if iv_raw is not None:
            smogon_iv = iv_raw * 31 // 255
        else:
            smogon_iv = 31  # default assumption
        ivs = {"HP": smogon_iv, "Atk": smogon_iv, "Def": smogon_iv,
               "SpA": smogon_iv, "SpD": smogon_iv, "Spd": smogon_iv}

        boss_team.append({
            "species": bmon["name"],
            "level": bmon["level"],
            "nature": "Hardy",
            "ability": ability,
            "item": bmon.get("item", ""),
            "ivs": ivs,
            "evs": {"HP": 0, "Atk": 0, "Def": 0, "SpA": 0, "SpD": 0, "Spd": 0},
            "moves": bmon.get("moves", []),
            "types": bmon.get("types", []),
        })
    return boss_team
