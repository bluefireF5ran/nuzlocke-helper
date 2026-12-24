"""Moveset generation utilities — shared between e4_prep and precompute scripts.

Extracts the reusable moveset-scoring and candidate-generation logic
so it can be used both for E4 team building and for offline boss matchup
pre-computation.
"""
from __future__ import annotations

import json
import os
from itertools import combinations

from core.game_logic import (
    TM_COMPAT, MOVE_TUTORS, LEARNSETS, HM_MOVES,
)
from core.pokemon_data import SPECIES_DATA, MOVE_DATA
from core.game_registry import registry
from core.mechanics import get_effectiveness
from core.gen_mechanics import GEN

# ── constants ────────────────────────────────────────────────────────────────

STATUS_WHITELIST = {
    "Toxic", "Thunder Wave", "Spore", "Sleep Powder", "Stun Spore",
    "Swords Dance", "Dragon Dance", "Calm Mind", "Bulk Up",
    "Will-O-Wisp", "Hypnosis", "Sing", "Lovely Kiss", "Yawn",
    "Reflect", "Light Screen",
    "Leech Seed", "Poison Powder", "Growl", "Screech",
    "Tail Whip", "Leer", "Charm",
    "Encore", "Substitute",
    "Confuse Ray", "Supersonic",
    "Sand Attack", "Smokescreen", "Flash", "Kinesis",
    "Double Team",
    "Attract",
    "Rain Dance", "Sunny Day",
    "Focus Energy",
    "Scary Face", "Feather Dance",
}

# Pivot/damage-switching moves get bonus for safe switching utility
_PIVOT_MOVES = {"U-turn", "Volt Switch", "Flip Turn", "Parting Shot"}

# Tactical moves that break AI or lock opponents (bonus in scoring)
_TACTICAL_BONUSES = {
    "Substitute": 12,   # Breaks AI targeting, shields from crits
    "Encore": 10,       # Locks AI into bad move, free turns
    "Protect": 8,       # Scouts moves, stalls weather, Leftovers recovery
    "Taunt": 8,         # Shuts down setup/status/stall
    "Fake Out": 8,      # Free flinch turn 1 (doubles especially)
    "Roost": 8,         # Reliable recovery, temporary type change
    "Recover": 7,
    "Soft-Boiled": 7,
    "Slack Off": 7,
    "Rest": 5,          # Full heal but 2-turn sleep
    "Endure": 6,        # Enables Flail/Reversal/salac berry
    "Baton Pass": 8,    # Passes stat boosts
}

STATUS_SCORES: dict[str, int] = {
    "Swords Dance": 95, "Dragon Dance": 95, "Calm Mind": 90, "Bulk Up": 85,
    "Thunder Wave": 90, "Yawn": 85,
    "Spore": 90, "Sleep Powder": 75, "Hypnosis": 70,
    "Sing": 60, "Lovely Kiss": 70,
    "Toxic": 75, "Will-O-Wisp": 75,
    "Reflect": 80, "Light Screen": 80,
    "Stun Spore": 65,
    "Leech Seed": 80, "Poison Powder": 60,
    "Growl": 45, "Screech": 65, "Charm": 60,
    "Tail Whip": 40, "Leer": 40,
    "Encore": 85, "Substitute": 70,
    "Confuse Ray": 45, "Supersonic": 25,
    "Sand Attack": 40, "Smokescreen": 35, "Flash": 35, "Kinesis": 30,
    "Double Team": 50,
    "Attract": 35,
    "Rain Dance": 40, "Sunny Day": 40,
    "Focus Energy": 35,
    "Scary Face": 45, "Feather Dance": 60,
}

TWO_TURN_MOVES = {
    "Solar Beam", "Razor Wind", "Skull Bash", "Sky Attack",
    "Fly", "Dig", "Dive", "Bounce",
    "Hyper Beam", "Blast Burn", "Frenzy Plant", "Hydro Cannon",
}

UNUSABLE_MOVES = {
    "Focus Punch",
    "Self-Destruct", "Explosion",
    "Dream Eater",
}

RECOIL_MOVES = {
    "Double-Edge", "Take Down", "Submission", "Brave Bird",
    "Flare Blitz", "Volt Tackle", "Wood Hammer", "Head Smash",
}

# Two-turn move sub-categories (different DPS penalties)
SEMI_INVULN_MOVES = {"Fly", "Dig", "Dive", "Bounce"}
CHARGING_MOVES = {"Solar Beam", "Razor Wind", "Skull Bash", "Sky Attack"}
RECHARGE_MOVES = {"Hyper Beam", "Blast Burn", "Frenzy Plant", "Hydro Cannon"}

# Secondary effect value by effect type (used by _secondary_effect_bonus)
# Maps effect constant → (base_value, category)
# category: "status", "stat_down", "stat_up", "flinch", "heal", "drain"
_SECONDARY_EFFECT_VALUES: dict[str, tuple[float, str]] = {
    # Status-inflicting hits
    "EFFECT_BURN_HIT": (0.12, "status"),
    "EFFECT_PARALYZE_HIT": (0.10, "status"),
    "EFFECT_POISON_HIT": (0.06, "status"),
    "EFFECT_FREEZE_HIT": (0.12, "status"),
    "EFFECT_POISON_FANG": (0.08, "status"),
    "EFFECT_BLAZE_KICK": (0.08, "status"),
    "EFFECT_POISON_TAIL": (0.06, "status"),
    # Stat-lowering hits
    "EFFECT_SPEED_DOWN_HIT": (0.05, "stat_down"),
    "EFFECT_ATTACK_DOWN_HIT": (0.06, "stat_down"),
    "EFFECT_DEFENSE_DOWN_HIT": (0.06, "stat_down"),
    "EFFECT_SPECIAL_ATTACK_DOWN_HIT": (0.06, "stat_down"),
    "EFFECT_SPECIAL_DEFENSE_DOWN_HIT": (0.06, "stat_down"),
    "EFFECT_SPECIAL_DEFENSE_DOWN_HIT_2": (0.08, "stat_down"),
    "EFFECT_ACCURACY_DOWN_HIT": (0.04, "stat_down"),
    "EFFECT_EVASION_DOWN_HIT": (0.03, "stat_down"),
    # Self-boosting hits
    "EFFECT_ATTACK_UP_HIT": (0.08, "stat_up"),
    "EFFECT_DEFENSE_UP_HIT": (0.06, "stat_up"),
    "EFFECT_ALL_STATS_UP_HIT": (0.15, "stat_up"),
    # Flinch
    "EFFECT_FLINCH_HIT": (0.08, "flinch"),
    "EFFECT_FLINCH_MINIMIZE_HIT": (0.08, "flinch"),
    # Drain
    "EFFECT_ABSORB": (0.10, "drain"),
    # Tri Attack (random status)
    "EFFECT_TRI_ATTACK": (0.08, "status"),
}

# Lazy-loaded move effects DB (from data/move_effects.json)
_MOVE_EFFECTS_DB: dict | None = None


def _get_move_effect_data(move_name: str) -> dict:
    """Look up effect data for a move from move_effects.json."""
    global _MOVE_EFFECTS_DB
    if _MOVE_EFFECTS_DB is None:
        _MOVE_EFFECTS_DB = {}
        path = os.path.join(os.path.dirname(__file__), "..", "data", "move_effects.json")
        path = os.path.normpath(path)
        if os.path.exists(path):
            with open(path) as f:
                data = json.load(f)
                _MOVE_EFFECTS_DB = data.get("moves", {})
    entry = _MOVE_EFFECTS_DB.get(move_name)
    if entry:
        return entry
    # Title-case normalization
    norm = move_name.replace("-", " ").title()
    return _MOVE_EFFECTS_DB.get(norm, {})


def _secondary_effect_bonus(move_name: str) -> float:
    """Compute bonus multiplier (0.0–0.3) for a move's secondary effect.

    Factors in:
      - Proc chance from move_effects.json (secondary_chance)
      - Intrinsic value of the effect type
      - Diminishing returns for low-impact effects

    Returns an additive bonus (e.g., 0.05 means +5% value over raw power).
    """
    mdata = _get_move_effect_data(move_name)
    if not mdata:
        return 0.0

    effect = mdata.get("effect", "")
    chance = mdata.get("secondary_chance", 0)

    if chance <= 0 or effect == "EFFECT_HIT":
        return 0.0

    # Guaranteed effects (chance=100) get full value, no proc roll needed
    proc_factor = 1.0 if chance >= 100 else chance / 100.0

    info = _SECONDARY_EFFECT_VALUES.get(effect)
    if info:
        base_value, _category = info
        return base_value * proc_factor

    # Unknown effect with a secondary_chance — small generic bonus
    return 0.02 * proc_factor


def _two_turn_penalty(move_name: str) -> float:
    """DPS penalty for two-turn moves. Semi-invulnerable moves get a lighter
    penalty because they also provide defensive value (dodge one hit)."""
    if move_name in SEMI_INVULN_MOVES:
        return 0.65   # Defensive dodge partially offsets the lost turn
    if move_name in CHARGING_MOVES:
        return 0.50   # Vulnerable during charge
    if move_name in RECHARGE_MOVES:
        return 0.40   # Vulnerable AND lose a turn after
    return 1.0

ALL_TYPES = [
    "Normal", "Fire", "Water", "Electric", "Grass", "Ice",
    "Fighting", "Poison", "Ground", "Flying", "Psychic",
    "Bug", "Rock", "Ghost", "Dragon", "Dark", "Steel",
]

# ── helpers ──────────────────────────────────────────────────────────────────


def _hit_chance(accuracy):
    """0..1 hit chance. Moves that never miss are stored with accuracy 0."""
    return min(accuracy, 100) / 100.0 if accuracy and accuracy > 0 else 1.0


def stat_match_factor(species, move_type, move_name=None):
    """Multiplier [0.5, 1.0] based on how well the move's category matches the mon's stats."""
    sp = SPECIES_DATA.get(species)
    if not sp:
        return 1.0
    base_atk = sp[1][1]
    base_spa = sp[1][3]
    cat = GEN.get_move_category(move_type, MOVE_DATA.get(move_name) if move_name else None)
    if cat == "Physical":
        return base_atk / max(base_atk, base_spa)
    return base_spa / max(base_atk, base_spa)


def evo_chain(species, level_cap):
    """Return [base, ..., species] along the level-based evolution chain."""
    evolutions = registry.evolutions()
    pre = {}
    for base, evo_data in evolutions.items():
        for entry in (evo_data if isinstance(evo_data, list) else [evo_data]):
            t = entry.get("evolves_to", "")
            if t:
                pre[t] = base
    cur, seen = species, {species}
    while cur in pre:
        cur = pre[cur]
        if cur in seen:
            break
        seen.add(cur)
    base = cur
    chain, cur = [], base
    while True:
        chain.append(cur)
        if cur == species:
            break
        evo = evolutions.get(cur)
        if not evo:
            break
        found = False
        for entry in (evo if isinstance(evo, list) else [evo]):
            if entry.get("level", 999) <= level_cap:
                cur = entry["evolves_to"]
                found = True
                break
        if not found:
            break
    return chain


def boss_weakness_map(boss_data_list):
    """Count boss mons weak to each attack type across all bosses."""
    counts: dict[str, int] = {}
    for bd in boss_data_list:
        for bmon in bd.get("pokemon", []):
            bt = bmon.get("types", [])
            for atype in ALL_TYPES:
                if get_effectiveness(atype, bt) >= 2.0:
                    counts[atype] = counts.get(atype, 0) + 1
    return counts


# ── moveset generation ───────────────────────────────────────────────────────


def candidate_moves(species, current_moves, level_cap,
                    renewable, single, tutors, excluded=None,
                    available_hms=None):
    """Gather every move *species* could know at *level_cap*.

    *available_hms*: if given, only these HM moves are considered.
    If None (default), all HM_MOVES are available (backward-compat).
    """
    excl = excluded or set()
    pool = set(current_moves) - excl

    for sp in evo_chain(species, level_cap):
        for lvl, mv in LEARNSETS.get(sp, []):
            if lvl <= level_cap and mv not in excl:
                pool.add(mv)

    hm_set = HM_MOVES if available_hms is None else available_hms
    compat = set(TM_COMPAT.get(species, []))
    for mv in compat:
        if mv in excl:
            continue
        if mv in renewable or mv in single or mv in tutors or mv in hm_set:
            pool.add(mv)
    return pool


def optimize_moveset(species, current_moves, level_cap, boss_list,
                     renewable, single, tutors, excluded=None,
                     available_hms=None):
    """Greedy 4-move selection maximising cross-boss coverage."""
    sp_data = SPECIES_DATA.get(species)
    if not sp_data:
        return current_moves[:4]
    stab = set(sp_data[0])
    weakness = boss_weakness_map(boss_list)

    one_time_moves = set(single.keys()) | {
        t["move"] for t in MOVE_TUTORS if t.get("one_time")
    }

    pool = candidate_moves(species, current_moves, level_cap,
                           renewable, single, tutors, excluded,
                           available_hms=available_hms)
    scored = []
    for mv in pool:
        md = MOVE_DATA.get(mv)
        if not md:
            continue
        mtype, pwr, acc = md
        if pwr == 0:
            if mv in STATUS_WHITELIST:
                scored.append((mv, "Status", STATUS_SCORES.get(mv, 50), True))
            continue
        if mv in UNUSABLE_MOVES:
            continue
        s = pwr * (1.5 if mtype in stab else 1.0)
        s *= stat_match_factor(species, mtype, mv)
        s *= _hit_chance(acc) ** 1.5
        s *= _two_turn_penalty(mv)
        if mv in RECOIL_MOVES:
            s *= 0.7
        if mv in one_time_moves:
            s *= 0.9
        # Secondary effect bonus (burn/para/flinch/etc.)
        s *= (1.0 + _secondary_effect_bonus(mv))
        # Tactical move bonus (Substitute, Encore, pivot moves)
        if mv in _TACTICAL_BONUSES:
            s += _TACTICAL_BONUSES[mv]
        if mv in _PIVOT_MOVES:
            s *= 1.08  # Safe switching value
        scored.append((mv, mtype, s * (1 + weakness.get(mtype, 0) * 0.5), False))

    scored.sort(key=lambda x: -x[2])
    sel: list[str] = []
    types_covered: set[str] = set()
    for mv, mtype, _sc, is_st in scored:
        if len(sel) >= 4:
            break
        if not is_st and mtype in types_covered:
            continue
        sel.append(mv)
        if not is_st:
            types_covered.add(mtype)
    for mv, *_ in scored:
        if len(sel) >= 4:
            break
        if mv not in sel:
            sel.append(mv)
    return sel


def moveset_score(moves, species, boss_list):
    """Quick damage-estimate score for a moveset against a boss list."""
    sp_data = SPECIES_DATA.get(species)
    if not sp_data:
        return 0
    stab = set(sp_data[0])
    total = 0.0
    for bd in boss_list:
        for bmon in bd.get("pokemon", []):
            bt = bmon.get("types", [])
            best = 0.0
            for mv in moves:
                md = MOVE_DATA.get(mv)
                if not md or md[1] == 0:
                    continue
                est = md[1] * (1.5 if md[0] in stab else 1.0) * get_effectiveness(md[0], bt)
                est *= stat_match_factor(species, md[0], mv)
                est *= (md[2] / 100.0) ** 1.5
                est *= _two_turn_penalty(mv)
                if mv in RECOIL_MOVES:
                    est *= 0.7
                # Secondary effect bonus
                est *= (1.0 + _secondary_effect_bonus(mv))
                if mv in UNUSABLE_MOVES:
                    est = 0
                if est > best:
                    best = est
            total += best
    return total


def generate_moveset_candidates(species, current_moves, level_cap, boss_list,
                                renewable, single, tutors, excluded=None,
                                max_candidates=4, available_hms=None):
    """Generate diverse candidate 4-move sets for evaluation.

    Takes the top N moves by heuristic score, produces C(N,4) combos,
    ranks them, and returns the top *max_candidates* unique move sets.
    The greedy solution is always included as candidate 0.
    One candidate slot is reserved for a status-move variant (if available).
    """
    sp_data = SPECIES_DATA.get(species)
    if not sp_data:
        return [current_moves[:4]]
    stab = set(sp_data[0])
    weakness = boss_weakness_map(boss_list)

    one_time_moves = set(single.keys()) | {
        t["move"] for t in MOVE_TUTORS if t.get("one_time")
    }

    pool = candidate_moves(species, current_moves, level_cap,
                           renewable, single, tutors, excluded,
                           available_hms=available_hms)
    scored: list[tuple[str, str, float]] = []
    status_moves: list[tuple[str, float]] = []
    for mv in pool:
        md = MOVE_DATA.get(mv)
        if not md:
            continue
        mtype, pwr, acc = md
        if pwr == 0:
            if mv in STATUS_WHITELIST:
                sc = STATUS_SCORES.get(mv, 50)
                scored.append((mv, "Status", sc))
                status_moves.append((mv, sc))
            continue
        if mv in UNUSABLE_MOVES:
            continue
        s = pwr * (1.5 if mtype in stab else 1.0)
        s *= stat_match_factor(species, mtype, mv)
        s *= _hit_chance(acc) ** 1.5
        s *= _two_turn_penalty(mv)
        if mv in RECOIL_MOVES:
            s *= 0.7
        if mv in one_time_moves:
            s *= 0.9
        # Secondary effect bonus (burn/para/flinch/etc.)
        s *= (1.0 + _secondary_effect_bonus(mv))
        scored.append((mv, mtype, s * (1 + weakness.get(mtype, 0) * 0.5)))

    scored.sort(key=lambda x: -x[2])
    status_moves.sort(key=lambda x: -x[1])

    top_n = min(10, len(scored))
    top_moves = scored[:top_n]

    if top_n <= 4:
        return [[m[0] for m in top_moves]]

    def _is_outclassed(mv_a, mv_b):
        da, db = MOVE_DATA.get(mv_a), MOVE_DATA.get(mv_b)
        if not da or not db or da[1] == 0 or db[1] == 0:
            return False
        if da[0] != db[0]:
            return False
        pa, aa = da[1], min(da[2], 100)
        pb, ab = db[1], min(db[2], 100)
        return pb >= pa and ab >= aa and (pb > pa or ab > aa)

    combos: list[tuple[list[str], float]] = []
    for combo in combinations(range(top_n), 4):
        type_counts: dict[str, int] = {}
        combo_moves = [top_moves[i][0] for i in combo]
        for i in combo:
            t = top_moves[i][1]
            type_counts[t] = type_counts.get(t, 0) + 1
        if max(type_counts.values()) >= 3:
            continue
        skip = False
        for a in range(4):
            for b in range(4):
                if a != b and _is_outclassed(combo_moves[a], combo_moves[b]):
                    skip = True
                    break
            if skip:
                break
        if skip:
            continue
        total = sum(top_moves[i][2] for i in combo)
        types = {t for t in type_counts if t != "Status"}
        n_types = len(types) + (1 if "Status" in type_counts else 0)
        total *= (1 + n_types * 0.1)
        combos.append((combo_moves, total))

    combos.sort(key=lambda x: -x[1])

    greedy = optimize_moveset(species, current_moves, level_cap, boss_list,
                              renewable, single, tutors, excluded,
                              available_hms=available_hms)
    result: list[list[str]] = [greedy]
    seen: set[tuple[str, ...]] = {tuple(sorted(greedy))}

    offensive_cap = max_candidates - 1 if status_moves else max_candidates
    for moves, _ in combos:
        key = tuple(sorted(moves))
        if key not in seen:
            result.append(moves)
            seen.add(key)
            if len(result) >= offensive_cap:
                break

    if status_moves and len(result) < max_candidates:
        best_status = status_moves[0][0]
        base = list(greedy)
        worst_idx, worst_sc = -1, 999999
        for idx, mv in enumerate(base):
            md = MOVE_DATA.get(mv)
            if not md or md[1] == 0:
                continue
            sc = md[1] * (1.5 if md[0] in stab else 1.0)
            if sc < worst_sc:
                worst_idx, worst_sc = idx, sc
        if worst_idx >= 0 and best_status not in base:
            base[worst_idx] = best_status
            key = tuple(sorted(base))
            if key not in seen:
                result.append(base)
                seen.add(key)

    return result
