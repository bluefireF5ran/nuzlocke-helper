"""Shared 1v1 evaluation on top of Smogon bridge output.

The bridge returns one damage entry per move, so a single batch call that
includes every move a mon *could* know lets callers compare movesets, leads
and switch-ins without spawning Node again.
"""
from __future__ import annotations

import math

from bridge.smogon_bridge_client import (
    build_smogon_boss_team, build_smogon_party, call_smogon_bridge,
)
from analysis.moveset_utils import UNUSABLE_MOVES, _hit_chance
from core.boss_team import mon_key
from core.gen_mechanics import GEN
from core.pokemon_data import MOVE_DATA

NO_MOVE = {"", "(none)", "---"}


def clean_moves(raw) -> list[str]:
    """Move names without PP suffixes or empty slots."""
    names = [m.split("(")[0].strip() for m in (raw or []) if isinstance(m, str)]
    return [n for n in names if n not in NO_MOVE]


def boss_key(boss_mon) -> str:
    return mon_key(boss_mon)


def roster_entries(party, pc=()):
    """Stable, unique handles for every non-egg mon: [{key, mon, in_party}]."""
    entries, seen = [], {}
    for mons, in_party in ((party, True), (pc or (), False)):
        for mon in mons:
            if mon.get("is_egg") or not mon.get("species"):
                continue
            species = mon["species"]
            seen[species] = seen.get(species, 0) + 1
            suffix = f" #{seen[species]}" if seen[species] > 1 else ""
            entries.append({"key": species + suffix, "mon": mon, "in_party": in_party})
    return entries


def build_payload(entry, level, extra_moves=(), evolve=True):
    """Smogon payload for one roster entry at *level*, or None if unknown."""
    mon = entry["mon"]
    built = build_smogon_party([mon], level)
    if not built:
        return None
    payload = built[0]
    payload["key"] = entry["key"]
    if not evolve and payload["species"] != mon["species"]:
        from core.pokemon_data import SPECIES_DATA
        payload["species"] = mon["species"]
        payload["types"] = SPECIES_DATA[mon["species"]][0]
        payload["evolved"] = False
    payload["moves"] = list(dict.fromkeys(clean_moves(mon.get("moves")) + list(extra_moves)))
    return payload


def fetch_matchups(payloads, boss_data, starter):
    """Run one bridge batch. Returns (boss_team, matchups)."""
    boss_team = build_smogon_boss_team(boss_data, starter or "")
    if not payloads or not boss_team:
        return boss_team, {}
    result = call_smogon_bridge({
        "mode": "batch", "party": payloads, "boss_team": boss_team,
        "doubles": bool(boss_data.get("doubles")),
    })
    if "error" in result:
        raise RuntimeError(f"Damage calc failed: {result['error']}")
    return boss_team, result["matchups"]


def move_result(matchup, move_name):
    for entry in matchup.get("outgoing", []):
        if entry.get("move") == move_name and not entry.get("error"):
            return entry
    return None


def worst_hit(matchup) -> int:
    worst = matchup.get("worst_incoming")
    return worst["damage_range"][1] if worst else 0


def duel(matchup, move_name, start_hp=None):
    """Simulate clicking one move until someone faints.

    Returns {status, hp_left, turns}: "safe" wins on worst rolls, "risky" only
    on best rolls or with a random-power move, "loses" otherwise. Critical hits
    are not modelled; accuracy only lowers the value in best_duel().
    """
    hp = matchup["player_hp"] if start_hp is None else start_hp
    out = move_result(matchup, move_name)
    if hp <= 0 or not out or out["damage_range"][1] <= 0 or out.get("self_ko"):
        return {"status": "loses", "hp_left": 0, "turns": None}
    incoming = matchup.get("worst_incoming")
    low, high = incoming["damage_range"] if incoming else (0, 0)
    cost = 2 if out.get("two_turn") else 1

    def remaining(dealt, taken):
        if dealt <= 0:
            return 0, None
        turns = math.ceil(matchup["boss_hp"] / dealt) * cost
        hits = turns - 1 if matchup["player_faster"] else turns
        return hp - hits * taken, turns

    worst_hp, worst_turns = remaining(out["damage_range"][0], high)
    best_hp, best_turns = remaining(out["damage_range"][1], low)
    if worst_hp > 0 and not out.get("variable"):
        return {"status": "safe", "hp_left": worst_hp, "turns": worst_turns}
    if best_hp > 0 or worst_hp > 0:
        return {"status": "risky", "hp_left": max(best_hp, worst_hp), "turns": best_turns}
    return {"status": "loses", "hp_left": 0, "turns": worst_turns}


def duel_value(matchup, result) -> float:
    """Collapse a duel into 0..1 so movesets and mons can be ranked."""
    share = min(1.0, result["hp_left"] / max(1, matchup["player_hp"]))
    if result["status"] == "safe":
        return 0.7 + 0.3 * share
    if result["status"] == "risky":
        return 0.3 + 0.1 * share
    return 0.0


def best_duel(matchup, moves, start_hp=None):
    """Best move for this 1v1: (move_name | None, result, value)."""
    best = (None, {"status": "loses", "hp_left": 0, "turns": None}, 0.0)
    for name in moves:
        if name in UNUSABLE_MOVES:
            continue
        result = duel(matchup, name, start_hp)
        accuracy = (MOVE_DATA.get(name) or (None, 0, 0))[2]
        value = duel_value(matchup, result) * (0.5 + 0.5 * _hit_chance(accuracy))
        if value > best[2]:
            best = (name, result, value)
    return best


def crit_can_ko(matchup, hp=None) -> bool:
    """Would the boss's strongest hit KO from *hp* if it were a critical?"""
    hp = matchup["player_hp"] if hp is None else hp
    return 0 < hp <= worst_hit(matchup) * GEN.crit_damage_mult
