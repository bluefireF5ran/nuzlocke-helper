"""Pre-compute boss matchup tier lists.

Evaluates every obtainable species against each boss at 0 IV / 0 EV
worst-case stats with multiple moveset variants.  Results are scored,
ranked, and stored as a JSON cache for instant runtime lookups.

Usage
-----
    python -m scripts.precompute_boss_matchups [--game frlg] [--boss Brock] [--verbose]
    python -m scripts.precompute_boss_matchups --all --verbose
    python -m scripts.precompute_boss_matchups --game emerald --force
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import date

# Ensure project root is on path
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from core.game_logic import (
    BOSSES, ENCOUNTERS, GIFTS, ROUTE_PROGRESSION,
    TMS, TM_COMPAT, MOVE_TUTORS, LEARNSETS, HM_MOVES,
    STARTER_FAMILIES, GYM_LEADERS, get_rival_starter, reload_game,
    WATER_ENCOUNTERS, EVOLUTION_STONES, WATER_GATES,
)
from core.boss_team import applies, mon_ivs, mon_key, number_repeats
from core.pokemon_data import SPECIES_DATA, MOVE_DATA
from core.mechanics import project_evolution, get_effectiveness, get_nature_mod, calc_stat, calc_damage
from analysis.moveset_utils import (
    candidate_moves, optimize_moveset, generate_moveset_candidates,
    moveset_score, stat_match_factor, evo_chain,
    TWO_TURN_MOVES, UNUSABLE_MOVES,
)

# ── Ability immunities (Levitate, Flash Fire, etc.) ──────────────────────────
_ability_fx_path = os.path.join(_ROOT, "data", "shared", "ability_effects.json")
if os.path.exists(_ability_fx_path):
    with open(_ability_fx_path, encoding="utf-8") as _f:
        _ABILITY_IMMUNITIES: dict[str, str] = json.load(_f).get("immunities", {})
else:
    _ABILITY_IMMUNITIES = {}


def _ability_blocks_move(ability: str, move_type: str) -> bool:
    """Return True if *ability* grants immunity to *move_type*."""
    imm = _ABILITY_IMMUNITIES.get(ability)
    if imm is None:
        return False
    if imm == "*":
        return True  # Wonder Guard — handled conservatively
    return imm == move_type


# ── Species availability ─────────────────────────────────────────────────────


# Simple trade evolutions (no held item required)
_TRADE_EVOS: dict[str, str] = {
    "Kadabra": "Alakazam",
    "Machoke": "Machamp",
    "Haunter": "Gengar",
    "Graveler": "Golem",
}


def _stone_evo_map(badge_count: int) -> dict[str, list[str]]:
    """Return {base: [evolved, ...]} for stone evolutions accessible at *badge_count*.

    Uses the evolution_stones.json data — each stone entry has a list of
    locations with badge_req, and an 'evolves' map.
    """
    result: dict[str, list[str]] = {}
    for _stone_name, sdata in EVOLUTION_STONES.items():
        # Earliest badge_req among this stone's locations
        min_badge = min(
            (loc.get("badge_req", 99) for loc in sdata.get("locations", [])),
            default=99,
        )
        if min_badge > badge_count:
            continue
        for base, evolved in sdata.get("evolves", {}).items():
            result.setdefault(base, []).append(evolved)
    return result


def _obtainable_species_at_boss(boss_name: str,
                                badge_count: int = 0,
                                level_cap: int = 100) -> set[str]:
    """Return all species obtainable before (and at) *boss_name*.

    Walks route_progression cumulatively: every boss adds the encounter
    routes listed in its entry.  Also includes gifts/trades whose "when"
    field is at or before the target boss, water encounters gated by
    rod/surf availability, and stone/trade evolution variants.
    """
    boss_order = [name for name, _ in ROUTE_PROGRESSION]
    try:
        target_idx = boss_order.index(boss_name)
    except ValueError:
        return set()

    # Cumulative routes available up to and including this boss
    available_routes: set[str] = set()
    for i in range(target_idx + 1):
        _, routes = ROUTE_PROGRESSION[i]
        available_routes.update(routes)

    species: set[str] = set()

    # Wild encounters (land / grass)
    for route in available_routes:
        enc = ENCOUNTERS.get(route, {})
        for name in enc.get("pokemon", []):
            species.add(name)
        for name in enc.get("fr_only", []):
            species.add(name)
        for name in enc.get("lg_only", []):
            species.add(name)

    # Water encounters — gated by rod / surf progression (from game.json)
    _water_gates = dict(WATER_GATES)  # e.g. {"old_rod": "Misty", ...}
    _rod_keys: dict[str, str] = {}
    from core.game_registry import registry as _reg
    ve_cfg = _reg.version_exclusive_config()
    for method, gate_boss in _water_gates.items():
        _rod_keys[method] = gate_boss
        # Add version-exclusive variants (fr_only/lg_only) when applicable
        if ve_cfg:
            for _ver, suffixes in ve_cfg.get("versions", {}).items():
                for suffix in suffixes:
                    _rod_keys[f"{method}_{suffix}"] = gate_boss

    _gate_indices: dict[str, int] = {}
    for gate_boss in set(_water_gates.values()):
        try:
            _gate_indices[gate_boss] = boss_order.index(gate_boss)
        except ValueError:
            _gate_indices[gate_boss] = 999

    for route in available_routes:
        water = WATER_ENCOUNTERS.get(route, {})
        for key, gate_boss in _rod_keys.items():
            if target_idx >= _gate_indices.get(gate_boss, 999):
                for name in water.get(key, []):
                    species.add(name)

    # Headbutt encounters — gated like water (gate boss from water_gates["headbutt"])
    headbutt_boss = _water_gates.get("headbutt")
    if headbutt_boss:
        hb_idx = _gate_indices.get(headbutt_boss, 999)
        if target_idx >= hb_idx:
            for route in available_routes:
                enc = ENCOUNTERS.get(route, {})
                for name in enc.get("headbutt", []):
                    species.add(name)

    # Gift / trade Pokemon
    bosses_available = set(boss_order[: target_idx + 1])
    for gift in GIFTS:
        when = gift.get("when", "")
        if when in bosses_available:
            species.add(gift["pokemon"])
            alt = gift.get("pokemon_lg")
            if alt:
                species.add(alt)

    # Starters — always available from the start
    for family_base in STARTER_FAMILIES:
        species.add(family_base)

    # ── Stone evolution variants ──
    # Add the evolved forms for obtainable stone-evolution bases
    stone_map = _stone_evo_map(badge_count)
    stone_extras: set[str] = set()
    for sp in species:
        evolved_sp = project_evolution(sp, level_cap)
        for evo_target in stone_map.get(evolved_sp, []):
            stone_extras.add(evo_target)
    species |= stone_extras

    # ── Trade evolution variants ──
    # Add evolved forms for obtainable trade-evolution bases
    trade_extras: set[str] = set()
    for sp in species:
        evolved_sp = project_evolution(sp, level_cap)
        if evolved_sp in _TRADE_EVOS:
            trade_extras.add(_TRADE_EVOS[evolved_sp])
    species |= trade_extras

    return species


def _species_first_route(boss_name: str,
                         badge_count: int = 0,
                         level_cap: int = 100) -> dict[str, str]:
    """Return {species: first_route} for all obtainable species at *boss_name*.

    Walks route_progression in order and records the earliest route where
    each species first becomes available (grass, headbutt, water, gift).
    """
    boss_order = [name for name, _ in ROUTE_PROGRESSION]
    try:
        target_idx = boss_order.index(boss_name)
    except ValueError:
        return {}

    _water_gates = dict(WATER_GATES)
    _gate_indices: dict[str, int] = {}
    for gate_boss in set(_water_gates.values()):
        try:
            _gate_indices[gate_boss] = boss_order.index(gate_boss)
        except ValueError:
            _gate_indices[gate_boss] = 999

    # Build expanded water method keys including version-exclusive variants
    # e.g. surf → surf, surf_fr_only, surf_lg_only  (all same gate)
    from core.game_registry import registry as _reg
    _water_keys: dict[str, str] = {}  # method_key → gate_boss
    ve_cfg = _reg.version_exclusive_config()
    for method, gate_boss in _water_gates.items():
        if method == "headbutt":
            continue
        _water_keys[method] = gate_boss
        if ve_cfg:
            for _ver, suffixes in ve_cfg.get("versions", {}).items():
                for suffix in suffixes:
                    _water_keys[f"{method}_{suffix}"] = gate_boss

    headbutt_boss = _water_gates.get("headbutt")
    hb_idx = _gate_indices.get(headbutt_boss, 999) if headbutt_boss else 999

    first: dict[str, str] = {}

    # Starters — always available from "Starter"
    for family_base in STARTER_FAMILIES:
        first.setdefault(family_base, "Starter")

    # Track which gated methods have already been scanned across
    # accumulated routes so we don't re-scan them every step.
    _scanned_methods: set[str] = set()
    accumulated_routes: list[str] = []  # preserves insertion order

    # Walk route_progression in order
    for i in range(target_idx + 1):
        boss_at_i, routes = ROUTE_PROGRESSION[i]

        # -- Land / grass encounters for NEW routes at this step --
        for route in routes:
            accumulated_routes.append(route)
            enc = ENCOUNTERS.get(route, {})
            for sp in enc.get("pokemon", []):
                first.setdefault(sp, route)
            for sp in enc.get("fr_only", []):
                first.setdefault(sp, route)
            for sp in enc.get("lg_only", []):
                first.setdefault(sp, route)

        # -- Check gated methods that just unlocked at this step --
        # When a gate unlocks, scan ALL accumulated routes for that method.
        # For methods already unlocked, scan only the NEW routes.
        newly_unlocked: list[tuple[str, str]] = []  # (method, source_key)

        # Headbutt
        if i >= hb_idx and "headbutt" not in _scanned_methods:
            newly_unlocked.append(("headbutt", "enc"))
            _scanned_methods.add("headbutt")

        # Water methods
        for method, gate_boss in _water_keys.items():
            if i >= _gate_indices.get(gate_boss, 999) and method not in _scanned_methods:
                newly_unlocked.append((method, "water"))
                _scanned_methods.add(method)

        # For newly unlocked methods, scan ALL accumulated routes
        for method, source in newly_unlocked:
            # Use base method name for display (e.g. surf_fr_only → surf)
            base_method = method if method in _water_gates else next((m for m in _water_gates if method.startswith(m + "_")), method)
            for route in accumulated_routes:
                if source == "enc":
                    enc = ENCOUNTERS.get(route, {})
                    for sp in enc.get("headbutt", []):
                        first.setdefault(sp, f"{route} (headbutt)")
                else:
                    water = WATER_ENCOUNTERS.get(route, {})
                    for sp in water.get(method, []):
                        first.setdefault(sp, f"{route} ({base_method})")

        # For already-unlocked methods, scan only NEW routes from this step
        for route in routes:
            if "headbutt" in _scanned_methods and ("headbutt", "enc") not in newly_unlocked:
                enc = ENCOUNTERS.get(route, {})
                for sp in enc.get("headbutt", []):
                    first.setdefault(sp, f"{route} (headbutt)")
            for method in _scanned_methods:
                if method == "headbutt":
                    continue
                if (method, "water") not in newly_unlocked:
                    base_method = method if method in _water_gates else next((m for m in _water_gates if method.startswith(m + "_")), method)
                    water = WATER_ENCOUNTERS.get(route, {})
                    for sp in water.get(method, []):
                        first.setdefault(sp, f"{route} ({base_method})")

        # Gifts at this boss
        bosses_seen = set(boss_order[:i + 1])
        for gift in GIFTS:
            if gift.get("when") in bosses_seen:
                gname = gift["pokemon"]
                label = gift.get("location", boss_at_i)
                first.setdefault(gname, f"{label} (gift)")
                alt = gift.get("pokemon_lg")
                if alt:
                    first.setdefault(alt, f"{label} (gift)")

    # Stone / trade evos inherit their base form's route
    stone_map = _stone_evo_map(badge_count)
    for sp, route in list(first.items()):
        evolved_sp = project_evolution(sp, level_cap)
        for evo_target in stone_map.get(evolved_sp, []):
            first.setdefault(evo_target, f"{route} (stone)")
        if evolved_sp in _TRADE_EVOS:
            first.setdefault(_TRADE_EVOS[evolved_sp], f"{route} (trade)")

    return first


# ── Mon projection ───────────────────────────────────────────────────────────

_ZERO_STATS = {"HP": 0, "Atk": 0, "Def": 0, "SpA": 0, "SpD": 0, "Spd": 0}


def _build_minimal_mon(species: str, level_cap: int) -> dict | None:
    """Build a worst-case minimal mon dict (0 IV, 0 EV, Hardy, first ability)."""
    evolved = project_evolution(species, level_cap)
    sp_data = SPECIES_DATA.get(evolved)
    if not sp_data:
        return None
    types, _base, abilities = sp_data
    return {
        "species": evolved,
        "original": species,
        "level": level_cap,
        "nature": "Hardy",
        "ability": abilities[0] if abilities else "",
        "item": "",
        "ivs": dict(_ZERO_STATS),
        "evs": dict(_ZERO_STATS),
        "moves": [],
        "types": list(types),
    }


# ── Badge progression ────────────────────────────────────────────────────────


def _boss_badge_counts() -> dict[str, int]:
    """Map each boss to the number of badges the player has BEFORE that fight."""
    gym_set = set(GYM_LEADERS)  # list of boss names that award badges
    badges = 0
    result: dict[str, int] = {}
    for boss_name, _ in ROUTE_PROGRESSION:
        result[boss_name] = badges
        if boss_name in gym_set:
            badges += 1
    return result


# ── TM / tutor pools (badge-gated) ──────────────────────────────────────────


def _build_tm_pools(badge_count: int):
    """Build TM/tutor pools filtered to *badge_count* availability."""
    renewable: dict[str, str] = {}
    single: dict[str, str] = {}
    for tk, ti in TMS.items():
        if ti.get("badge_req", 0) > badge_count:
            continue
        mv = ti["move"]
        if ti.get("renewable"):
            renewable[mv] = tk
        else:
            single[mv] = tk
    tutors: dict[str, dict] = {}
    for t in MOVE_TUTORS:
        if t.get("badge_req", 0) <= badge_count:
            tutors[t["move"]] = t
    # HMs that are available (they're in TMS with HM prefix)
    available_hms: set[str] = set()
    for tk, ti in TMS.items():
        if tk.startswith("HM") and ti.get("badge_req", 0) <= badge_count:
            available_hms.add(ti["move"])
    return renewable, single, tutors, available_hms


# ── Physical / Special split (Gen 3) ─────────────────────────────────────────

_PHYSICAL_TYPES = frozenset({
    "Normal", "Fighting", "Poison", "Ground", "Flying",
    "Bug", "Rock", "Ghost", "Steel",
})


# ── Status-move combat effects ───────────────────────────────────────────────
#
# Keys:  drain   – fraction of boss max-HP drained per turn (heals player too)
#        dot     – average fraction of boss HP as damage-over-time per turn
#        free    – expected turns the boss cannot act (sleep)
#        boss_phys / boss_spec – multiplier on boss physical / special DPT
#        boss_dpt – multiplier on ALL boss DPT (paralyse)
#        plyr_phys / plyr_spec – multiplier on player physical / special DPT
#        immune  – defending types that block the move
#        acc     – accuracy override (default 1.0)

_STATUS_COMBAT: dict[str, dict] = {
    # Drain
    "Leech Seed":    {"drain": 1/8, "immune": frozenset({"Grass"})},
    # DOT
    "Toxic":         {"dot": 3/16, "immune": frozenset({"Poison", "Steel"})},
    "Poisonpowder": {"dot": 1/8, "acc": .75,
                      "immune": frozenset({"Poison", "Steel", "Grass"})},
    "Will-O-Wisp":   {"dot": 1/8, "boss_phys": .5, "acc": .75,
                      "immune": frozenset({"Fire"})},
    # Sleep
    "Spore":         {"free": 2, "acc": 1.0},
    "Sleep Powder":  {"free": 2, "acc": .75},
    "Hypnosis":      {"free": 2, "acc": .60},
    "Sing":          {"free": 2, "acc": .55},
    "Lovely Kiss":   {"free": 2, "acc": .75},
    "Yawn":          {"free": 2, "acc": 1.0},
    # Paralyse
    "Thunder Wave":  {"boss_dpt": .75,
                      "immune": frozenset({"Electric", "Ground"})},
    "Stun Spore":    {"boss_dpt": .75, "acc": .75,
                      "immune": frozenset({"Grass", "Electric"})},
    # Debuffs
    "Growl":         {"boss_phys": 2/3},
    "Charm":         {"boss_phys": .5},
    # Def drops (equivalent to player attack boost)
    "Screech":       {"plyr_phys": 2.0},
    "Tail Whip":     {"plyr_phys": 1.5},
    "Leer":          {"plyr_phys": 1.5},
    # Boosts
    "Swords Dance":  {"plyr_phys": 2.0},
    "Dragon Dance":  {"plyr_phys": 1.5},
    "Calm Mind":     {"plyr_spec": 1.5, "boss_spec": 2/3},
    "Bulk Up":       {"plyr_phys": 1.5, "boss_phys": 2/3},
    # Screens
    "Reflect":       {"boss_phys": .5},
    "Light Screen":  {"boss_spec": .5},
    # Encore — locks boss into a suboptimal move
    "Encore":        {"boss_dpt": .5, "acc": 1.0},
    # Substitute — costs 25% HP but absorbs hits; model as free turns
    "Substitute":    {"free": 1.5},
}


# ── Combat simulation helpers ────────────────────────────────────────────────

def _calc_stats(species: str, level: int, ivs: dict | None = None,
                nature: str = "") -> dict | None:
    """All six stats for *species* at *level* and 0 EV (0 IV by default)."""
    sp = SPECIES_DATA.get(species)
    if not sp:
        return None
    _, base, _ = sp
    return {name: calc_stat(base[i], (ivs or {}).get(key, 0), 0, level, is_hp=i == 0,
                            nature_mod=get_nature_mod(nature, key))
            for i, (name, key) in enumerate(_STAT_KEYS)}


_STAT_KEYS = (("hp", "HP"), ("atk", "Atk"), ("def", "Def"),
              ("spa", "SpA"), ("spd", "SpD"), ("spe", "Spd"))


def _boss_stats(bmon: dict, boss_data: dict) -> dict | None:
    return _calc_stats(bmon["name"], bmon["level"], mon_ivs(bmon, boss_data), bmon.get("nature", ""))


def _teams(boss_data: dict) -> list[list[dict]]:
    """The teams this boss can bring: one per starter if it is the rival."""
    out = []
    for starter in list(STARTER_FAMILIES) or [""]:
        rival = get_rival_starter(starter) if starter else ""
        for data in (boss_data, boss_data.get("if_girl", {})):
            team = [m for m in data.get("pokemon", []) if applies(m, starter, rival)]
            if team and team not in out:
                out.append(team)
    return [number_repeats([dict(m) for m in team], "name") for team in out]


def _move_dpt(atk_types, atk_level: int, atk_stats: dict,
              move_name: str, def_types, def_stats: dict,
              def_ability: str = "") -> float:
    """Expected damage-per-turn for *move_name* (avg roll × accuracy)."""
    md = MOVE_DATA.get(move_name)
    if not md or md[1] == 0:
        return 0.0
    mtype, power, accuracy = md
    if move_name in UNUSABLE_MOVES:
        return 0.0
    if def_ability and _ability_blocks_move(def_ability, mtype):
        return 0.0
    eff = get_effectiveness(mtype, def_types)
    if eff == 0:
        return 0.0
    stab = mtype in set(atk_types)
    is_phys = mtype in _PHYSICAL_TYPES
    a = atk_stats["atk"] if is_phys else atk_stats["spa"]
    d = def_stats["def"] if is_phys else def_stats["spd"]
    lo, hi = calc_damage(atk_level, power, a, d, stab, eff)
    avg = (lo + hi) / 2.0
    avg *= min(accuracy, 100) / 100.0
    if move_name in TWO_TURN_MOVES:
        avg *= 0.5
    return avg


def _boss_total_hp(boss_data: dict) -> float:
    """HP of the boss team (for tier effectiveness), averaged over its teams."""
    teams = _teams(boss_data)
    return sum((_boss_stats(m, boss_data) or {"hp": 0})["hp"] for t in teams for m in t) / len(teams)


# ── Turn-based combat simulation ─────────────────────────────────────────────

def _simulate_combat(player_species: str, player_level: int,
                     player_moves: list[str],
                     boss_data: dict) -> tuple[float, float, dict]:
    """Average of :func:`_simulate_team` over the teams the boss can bring."""
    results = [_simulate_team(player_species, player_level, player_moves, boss_data, team)
               for team in _teams(boss_data)]
    dealt = sum(r[0] for r in results) / len(results)
    boss_hp = sum(r[1] for r in results) / len(results)
    # A mon shared by several teams keeps its result from the first
    breakdown = {k: v for r in reversed(results) for k, v in r[2].items()}
    return dealt, boss_hp, breakdown


def _simulate_team(player_species: str, player_level: int,
                   player_moves: list[str], boss_data: dict,
                   team: list[dict]) -> tuple[float, float, dict]:
    """Deterministic turn-based sequential combat estimation.

    Carries player HP across boss mons to capture sweep potential.
    Status moves (Leech Seed, Toxic, Sleep …) are modelled as turn-economy
    modifiers: they cost a setup turn but provide ongoing DPT, healing,
    or reduced boss damage.

    Returns *(total_damage_dealt, total_boss_hp, per_mon_breakdown)*.
    """
    p_sp = SPECIES_DATA.get(player_species)
    if not p_sp:
        return 0.0, 1.0, {}
    p_types = p_sp[0]
    p_ability = p_sp[2][0] if p_sp[2] else ""
    p_stats = _calc_stats(player_species, player_level)
    if not p_stats:
        return 0.0, 1.0, {}

    max_hp = float(p_stats["hp"])
    current_hp = max_hp
    total_boss_hp = 0.0
    total_dealt = 0.0
    breakdown: dict[str, dict] = {}

    for bmon in team:
        bname = bmon["name"]
        blevel = bmon["level"]
        btypes = bmon.get("types", [])
        bkey = mon_key(bmon)

        # Look up defender ability from species data
        b_sp = SPECIES_DATA.get(bname)
        b_ability = bmon.get("ability") or (b_sp[2][0] if b_sp and b_sp[2] else "")

        b_stats = _boss_stats(bmon, boss_data)
        if not b_stats:
            continue
        boss_hp = float(b_stats["hp"])
        total_boss_hp += boss_hp

        if current_hp <= 0:
            breakdown[bkey] = {"best_move": "", "score": 0.0}
            continue

        # ── Player attack DPT per move ──
        best_atk_name = ""
        best_atk_dpt = 0.0
        for mv in player_moves:
            d = _move_dpt(p_types, player_level, p_stats, mv, btypes, b_stats,
                          def_ability=b_ability)
            if d > best_atk_dpt:
                best_atk_dpt = d
                best_atk_name = mv

        # ── Boss DPT split by physical / special ──
        boss_phys_dpt = 0.0
        boss_spec_dpt = 0.0
        for mv_name in bmon.get("moves", []):
            d = _move_dpt(btypes, blevel, b_stats, mv_name, p_types, p_stats,
                          def_ability=p_ability)
            if d <= 0:
                continue
            bmd = MOVE_DATA.get(mv_name, ("", 0, 0))
            if bmd[0] in _PHYSICAL_TYPES:
                boss_phys_dpt = max(boss_phys_dpt, d)
            elif bmd[1] > 0:
                boss_spec_dpt = max(boss_spec_dpt, d)
        boss_raw_dpt = max(boss_phys_dpt, boss_spec_dpt)

        # ── Analyse status moves in the moveset ──
        drain_hpt = 0.0       # HP drained from boss per turn (heals us)
        dot_dpt = 0.0         # Damage-over-time to boss per turn
        b_phys_m = 1.0        # Boss physical DPT multiplier
        b_spec_m = 1.0        # Boss special DPT multiplier
        b_all_m = 1.0         # Boss general DPT multiplier (para)
        p_phys_m = 1.0        # Player physical boost
        p_spec_m = 1.0        # Player special boost
        free_turns = 0.0      # Turns boss can't act
        n_setup = 0           # Turns spent setting up status

        for mv in player_moves:
            se = _STATUS_COMBAT.get(mv)
            if not se:
                continue
            if any(t in se.get("immune", frozenset()) for t in btypes):
                continue
            acc = se.get("acc", 1.0)
            n_setup += 1
            if "drain" in se:
                drain_hpt += boss_hp * se["drain"] * acc
            if "dot" in se:
                dot_dpt += boss_hp * se["dot"] * acc
            if "free" in se:
                free_turns += se["free"] * acc
            if "boss_phys" in se:
                b_phys_m *= se["boss_phys"]
            if "boss_spec" in se:
                b_spec_m *= se["boss_spec"]
            if "boss_dpt" in se:
                b_all_m *= se["boss_dpt"]
            if "plyr_phys" in se:
                p_phys_m *= se["plyr_phys"]
            if "plyr_spec" in se:
                p_spec_m *= se["plyr_spec"]

        # Apply player boost to the best attack
        best_md = MOVE_DATA.get(best_atk_name, ("", 0, 0))
        is_phys_atk = best_md[0] in _PHYSICAL_TYPES
        boosted_dpt = best_atk_dpt * (p_phys_m if is_phys_atk else p_spec_m)
        status_dpt = dot_dpt + drain_hpt
        eff_dpt = boosted_dpt + status_dpt

        # Boss effective DPT with debuffs applied per-category
        boss_mod_dpt = max(boss_phys_dpt * b_phys_m,
                           boss_spec_dpt * b_spec_m) * b_all_m

        # ── Strategy 1: pure attack (no setup turns) ──
        if best_atk_dpt > 0:
            turns_pure = boss_hp / best_atk_dpt
            hp_lost_pure = boss_raw_dpt * turns_pure
        else:
            turns_pure = 999.0
            hp_lost_pure = 999.0

        # ── Strategy 2: status setup + boosted attack ──
        if n_setup > 0 and eff_dpt > 0:
            dmg_setup = status_dpt * n_setup
            remaining = max(0.0, boss_hp - dmg_setup)
            atk_turns = remaining / eff_dpt
            total_turns = n_setup + atk_turns
            active_boss_turns = max(0.0, total_turns - free_turns)
            hp_lost_st = max(0.0,
                             boss_mod_dpt * active_boss_turns
                             - drain_hpt * total_turns)
        else:
            total_turns = turns_pure
            hp_lost_st = hp_lost_pure

        # Pick better strategy
        if hp_lost_st < hp_lost_pure:
            turns, hp_lost = total_turns, hp_lost_st
        else:
            turns, hp_lost = turns_pure, hp_lost_pure
        best_move = best_atk_name

        # ── Apply combat result ──
        if current_hp > hp_lost:
            # KO the boss mon, carry remaining HP forward
            dealt = boss_hp
            current_hp = min(current_hp - hp_lost, max_hp)
        else:
            # Die — estimate partial damage dealt
            net_boss_dpt = boss_mod_dpt - drain_hpt
            if net_boss_dpt > 0:
                survive = current_hp / net_boss_dpt
            else:
                survive = turns
            dealt = min(eff_dpt * survive, boss_hp)
            current_hp = 0

        total_dealt += dealt
        breakdown[bkey] = {"best_move": best_move, "score": round(dealt, 1)}

    return total_dealt, total_boss_hp, breakdown


# ── Scoring ──────────────────────────────────────────────────────────────────

def _score_species_vs_boss(species: str, level_cap: int, boss_data: dict,
                           renewable, single, tutors, available_hms,
                           max_variants: int = 6) -> dict | None:
    """Score *species* against a boss using turn-based combat simulation."""
    evolved = project_evolution(species, level_cap)
    sp_data = SPECIES_DATA.get(evolved)
    if not sp_data:
        return None

    boss_list = [boss_data]
    variants = generate_moveset_candidates(
        evolved, [], level_cap, boss_list,
        renewable, single, tutors,
        max_candidates=max_variants,
        available_hms=available_hms,
    )

    scored: list[tuple[float, list[str], dict]] = []

    for moves in variants:
        dealt, _thp, bd = _simulate_combat(evolved, level_cap, moves, boss_data)
        if dealt > 0:
            scored.append((dealt, list(moves), bd))

    if not scored:
        return None

    scored.sort(key=lambda x: -x[0])
    best_score, best_moveset, best_breakdown = scored[0]

    # Keep top 3 alternative movesets
    alt_movesets = [
        {"moves": m, "score": round(s, 1)}
        for s, m, _ in scored[1:3]
    ]

    return {
        "species": species,
        "evolved": evolved,
        "score": round(best_score, 1),
        "best_moveset": best_moveset,
        "alt_movesets": alt_movesets,
        "per_boss_mon": best_breakdown,
        "variants_tested": len(variants),
    }


# ── Hybrid tier assignment ───────────────────────────────────────────────────

_TIER_ORDER = {"S": 0, "A": 1, "B": 2, "C": 3, "F": 4}
_TIER_NAMES = {v: k for k, v in _TIER_ORDER.items()}


def _assign_tiers(rankings: list[dict],
                  total_boss_hp: float = 0) -> list[dict]:
    """Hybrid tier assignment: absolute effectiveness + relative ranking.

    * Absolute: fraction of boss HP this mon can KO.
    * Relative: top-percentile floors so the best mons always stand out.
    * Same score → same tier.
    """
    if not rankings:
        return rankings

    n = len(rankings)
    # rankings already sorted descending by score

    for i, entry in enumerate(rankings):
        eff = entry["score"] / max(total_boss_hp, 1)
        pct = i / n

        # Absolute tier from effectiveness ratio
        if eff >= 0.90:
            abs_t = "S"
        elif eff >= 0.65:
            abs_t = "A"
        elif eff >= 0.40:
            abs_t = "B"
        elif eff >= 0.20:
            abs_t = "C"
        else:
            abs_t = "F"

        # Relative tier from percentile
        if pct < 0.12:
            rel_t = "S"
        elif pct < 0.30:
            rel_t = "A"
        elif pct < 0.55:
            rel_t = "B"
        elif pct < 0.80:
            rel_t = "C"
        else:
            rel_t = "F"

        # Take the better (higher) of the two
        entry["tier"] = abs_t if _TIER_ORDER[abs_t] <= _TIER_ORDER[rel_t] else rel_t

    # Same score → same (best) tier
    i = 0
    while i < n:
        j = i + 1
        while j < n and rankings[j]["score"] == rankings[i]["score"]:
            j += 1
        best = min(_TIER_ORDER[rankings[k]["tier"]] for k in range(i, j))
        tier = _TIER_NAMES[best]
        for k in range(i, j):
            rankings[k]["tier"] = tier
        i = j

    return rankings


# ── E4 Gauntlet scoring ─────────────────────────────────────────────────────

_GAUNTLET_KEY = "E4 Gauntlet"
_COVERAGE_THRESHOLD = 0.20   # 20% of a boss's HP = "meaningful contribution"


def _score_species_vs_gauntlet(
    species: str,
    level_cap: int,
    e4_bosses: list[tuple[str, dict]],
    renewable, single, tutors, available_hms,
    max_variants: int = 6,
) -> dict | None:
    """Score *species* against the full E4 gauntlet (all bosses combined).

    Generates movesets optimised across all boss teams simultaneously,
    then simulates combat against each boss individually.  The composite
    score is the sum of per-boss scores.
    """
    evolved = project_evolution(species, level_cap)
    sp_data = SPECIES_DATA.get(evolved)
    if not sp_data:
        return None

    # Generate movesets covering all E4 bosses at once
    boss_list = [bd for _, bd in e4_bosses]
    variants = generate_moveset_candidates(
        evolved, [], level_cap, boss_list,
        renewable, single, tutors,
        max_candidates=max_variants,
        available_hms=available_hms,
    )

    best_total = 0.0
    best_moveset: list[str] = []
    best_per_boss: dict[str, dict] = {}
    scored_variants: list[tuple[float, list[str]]] = []

    for moves in variants:
        per_boss: dict[str, dict] = {}
        total = 0.0
        for boss_name, boss_data in e4_bosses:
            dealt, boss_hp, bd = _simulate_combat(
                evolved, level_cap, moves, boss_data,
            )
            per_boss[boss_name] = {
                "score": round(dealt, 1),
                "boss_hp": round(boss_hp, 1),
                "per_boss_mon": bd,
            }
            total += dealt

        if total > 0:
            scored_variants.append((total, list(moves)))

        if total > best_total:
            best_total = total
            best_moveset = list(moves)
            best_per_boss = per_boss

    if best_total <= 0:
        return None

    # Coverage: how many bosses does this species meaningfully contribute to?
    coverage = sum(
        1 for info in best_per_boss.values()
        if info["boss_hp"] > 0 and info["score"] / info["boss_hp"] >= _COVERAGE_THRESHOLD
    )

    # Flatten per_boss_mon for the summary (keep top-level compact)
    per_boss_summary: dict[str, dict] = {}
    for boss_name, info in best_per_boss.items():
        per_boss_summary[boss_name] = {
            "score": info["score"],
            "per_boss_mon": info["per_boss_mon"],
        }

    # Alt movesets (top 3 alternatives)
    scored_variants.sort(key=lambda x: -x[0])
    alt_movesets = [
        {"moves": m, "score": round(s, 1)}
        for s, m in scored_variants[1:3]
    ]

    return {
        "species": species,
        "evolved": evolved,
        "score": round(best_total, 1),
        "best_moveset": best_moveset,
        "alt_movesets": alt_movesets,
        "per_boss": per_boss_summary,
        "coverage": coverage,
        "variants_tested": len(variants),
    }


def _assign_gauntlet_tiers(
    rankings: list[dict],
    e4_bosses: list[tuple[str, dict]],
) -> list[dict]:
    """Tier assignment for gauntlet rankings.

    Uses the same hybrid system as individual bosses but calibrated for the
    combined HP total.  Also assigns a per-boss tier to each entry.
    """
    gauntlet_hp = sum(_boss_total_hp(bd) for _, bd in e4_bosses)
    _assign_tiers(rankings, gauntlet_hp)

    # Per-boss tiers
    per_boss_hp: dict[str, float] = {
        name: _boss_total_hp(bd) for name, bd in e4_bosses
    }
    for entry in rankings:
        pb = entry.get("per_boss", {})
        for boss_name, info in pb.items():
            bhp = per_boss_hp.get(boss_name, 1)
            eff = info["score"] / max(bhp, 1)
            if eff >= 0.90:
                info["tier"] = "S"
            elif eff >= 0.65:
                info["tier"] = "A"
            elif eff >= 0.40:
                info["tier"] = "B"
            elif eff >= 0.20:
                info["tier"] = "C"
            else:
                info["tier"] = "F"

    return rankings


# ── Team core scoring ────────────────────────────────────────────────────────

_MAX_CORE_SPECIES = 12   # Evaluate cores among top N species per boss
_MAX_CORES_STORED = 10   # Store top N cores per boss


def _compute_team_cores(
    rankings: list[dict],
    boss_data: dict,
    max_species: int = _MAX_CORE_SPECIES,
) -> list[dict]:
    """Find the best 2-mon team cores for a boss.

    Evaluates pairs from the top *max_species* ranked mons using:
    - **Combined coverage**: For each boss mon, take the MAX individual score
      across the pair members and sum.  Beats stacking two mons good at the
      same target.
    - **Switch-in safety**: If one mon's type resists what hits the other SE,
      add a bonus (+2 per safe switch-in direction).
    - **Shared weakness penalty**: Types that hit BOTH core members SE incur
      a penalty (-3 per shared weakness type).

    Returns a list of core dicts sorted descending by core_score.
    """
    top = rankings[:max_species]
    if len(top) < 2:
        return []

    # Pre-compute type info for each ranked species
    sp_info: list[dict] = []
    for entry in top:
        sp = entry["evolved"]
        data = SPECIES_DATA.get(sp)
        if not data:
            continue
        types = data[0]
        # Types this species is weak to / resists
        weak_to: set[str] = set()
        resists: set[str] = set()
        for atk_type in ("Normal", "Fire", "Water", "Electric", "Grass", "Ice",
                         "Fighting", "Poison", "Ground", "Flying", "Psychic",
                         "Bug", "Rock", "Ghost", "Dragon", "Dark", "Steel"):
            eff = get_effectiveness(atk_type, types)
            if eff >= 2.0:
                weak_to.add(atk_type)
            elif eff < 1.0:
                resists.add(atk_type)
        sp_info.append({
            "entry": entry,
            "types": types,
            "weak_to": weak_to,
            "resists": resists,
        })

    boss_mon_keys = list(top[0].get("per_boss_mon", {}).keys()) if top else []

    cores: list[dict] = []
    for i in range(len(sp_info)):
        for j in range(i + 1, len(sp_info)):
            a, b = sp_info[i], sp_info[j]
            ea, eb = a["entry"], b["entry"]

            # Combined coverage: max per-boss-mon score
            combined = 0.0
            for bk in boss_mon_keys:
                sa = ea.get("per_boss_mon", {}).get(bk, {}).get("score", 0)
                sb = eb.get("per_boss_mon", {}).get(bk, {}).get("score", 0)
                combined += max(sa, sb)

            # Switch-in safety: can partner resist your weaknesses?
            switch_bonus = 0
            for wt in a["weak_to"]:
                if wt in b["resists"]:
                    switch_bonus += 2
            for wt in b["weak_to"]:
                if wt in a["resists"]:
                    switch_bonus += 2

            # Shared weakness penalty
            shared = a["weak_to"] & b["weak_to"]
            shared_penalty = len(shared) * 3

            core_score = round(combined + switch_bonus - shared_penalty, 1)
            cores.append({
                "species": [ea["species"], eb["species"]],
                "evolved": [ea["evolved"], eb["evolved"]],
                "core_score": core_score,
                "combined_coverage": round(combined, 1),
                "switch_safety": switch_bonus,
                "shared_weaknesses": sorted(shared),
            })

    cores.sort(key=lambda x: -x["core_score"])
    return cores[:_MAX_CORES_STORED]


# ── Future value precomputation ──────────────────────────────────────────────


def _compute_future_values(
    boss_name: str,
    obtainable_species: set[str],
    level_cap: int,
) -> dict[str, dict]:
    """Compute future value for all obtainable species at a given boss stage.

    For each species, scores type matchups (offensive + defensive) against
    every boss after *boss_name*.  Same algorithm as
    ``pivot_sack.compute_future_value`` but applied to all obtainables,
    not just current party.

    Returns ``{species: {"total": float, "bosses": {boss_name: score}}}``.
    """
    boss_list = list(BOSSES.keys())
    try:
        current_idx = boss_list.index(boss_name)
    except ValueError:
        return {}

    future_names = boss_list[current_idx + 1:]
    if not future_names:
        return {}

    future_bosses = {name: BOSSES[name] for name in future_names}

    results: dict[str, dict] = {}
    for sp in sorted(obtainable_species):
        evolved = project_evolution(sp, level_cap)
        sp_data = SPECIES_DATA.get(evolved) or SPECIES_DATA.get(sp)
        if not sp_data:
            continue

        mon_types = sp_data[0]
        total = 0.0
        boss_scores: dict[str, float] = {}

        for fb_name, fb_data in future_bosses.items():
            boss_score = 0.0
            ace_level = max(b["level"] for b in fb_data["pokemon"])

            for bmon in fb_data["pokemon"]:
                is_ace = bmon["level"] == ace_level
                weight = 1.5 if is_ace else 1.0
                b_types = bmon.get("types", [])

                # Offensive: best STAB effectiveness
                effs = [get_effectiveness(mt, b_types) for mt in mon_types]
                best_eff = max(effs) if effs else 1.0
                if best_eff >= 2.0:
                    off_score = 3.0
                elif best_eff == 0:
                    off_score = -2.0
                elif best_eff < 1.0:
                    off_score = -1.0
                else:
                    off_score = 0.0
                boss_score += off_score * weight

                # Defensive: can we take their STAB hits?
                for bt in b_types:
                    eff = get_effectiveness(bt, mon_types)
                    if eff >= 2.0:
                        boss_score += -2.0 * weight
                    elif eff == 0:
                        boss_score += 3.0 * weight
                    elif eff < 1.0:
                        boss_score += 1.0 * weight

            boss_scores[fb_name] = round(boss_score, 1)
            total += boss_score

        results[sp] = {"total": round(total, 1), "bosses": boss_scores}

    return results


# ── E4 team composition ─────────────────────────────────────────────────────

_E4_TEAM_SIZE = 6
_ALL_TYPES = [
    "Normal", "Fire", "Water", "Electric", "Grass", "Ice",
    "Fighting", "Poison", "Ground", "Flying", "Psychic", "Bug",
    "Rock", "Ghost", "Dragon", "Dark", "Steel",
]


def _compute_e4_team(
    gauntlet_rankings: list[dict],
    e4_bosses: list[tuple[str, dict]],
) -> list[dict]:
    """Pick a precomputed ideal 6-mon E4 team from gauntlet rankings.

    Uses a greedy diversification approach:
    1. Start with the highest-ranked species.
    2. For each subsequent slot, penalise type overlap with already-picked
       species and reward filling uncovered boss matchups.

    This is a save-agnostic "ideal" team — at runtime, e4_prep refines
    using the player's actual party/PC with bridge-backed data.
    """
    if not gauntlet_rankings:
        return []

    # Pre-compute which bosses each species covers well
    boss_names = [n for n, _ in e4_bosses]
    species_bosses: dict[str, set[str]] = {}
    species_types: dict[str, list[str]] = {}
    for entry in gauntlet_rankings:
        sp = entry["evolved"]
        sp_data = SPECIES_DATA.get(sp)
        species_types[sp] = sp_data[0] if sp_data else []
        covered = set()
        for bn in boss_names:
            pb = entry.get("per_boss", {}).get(bn, {})
            boss_hp = 0
            # Get boss HP from per_boss data if available
            for bmon_key, bmon_info in pb.get("per_boss_mon", {}).items():
                boss_hp += bmon_info.get("boss_hp", 0)
            score = pb.get("score", 0)
            if boss_hp > 0 and score / boss_hp >= _COVERAGE_THRESHOLD:
                covered.add(bn)
        species_bosses[sp] = covered

    team: list[dict] = []
    picked_species: set[str] = set()
    covered_bosses: set[str] = set()
    covered_types: set[str] = set()

    for _ in range(_E4_TEAM_SIZE):
        best_idx = -1
        best_val = -999.0

        for i, entry in enumerate(gauntlet_rankings):
            sp = entry["evolved"]
            if sp in picked_species:
                continue

            # Base value: gauntlet score
            val = entry["score"]

            # Bonus for covering uncovered bosses
            sp_cvr = species_bosses.get(sp, set())
            new_bosses = sp_cvr - covered_bosses
            val += len(new_bosses) * 50.0

            # Penalty for type overlap with existing team
            sp_types = species_types.get(sp, [])
            overlap = sum(1 for t in sp_types if t in covered_types)
            val -= overlap * 30.0

            # Bonus for bringing new offensive types
            new_types = [t for t in sp_types if t not in covered_types]
            val += len(new_types) * 15.0

            if val > best_val:
                best_val = val
                best_idx = i

        if best_idx < 0:
            break

        entry = gauntlet_rankings[best_idx]
        sp = entry["evolved"]
        picked_species.add(sp)
        covered_bosses |= species_bosses.get(sp, set())
        covered_types |= set(species_types.get(sp, []))

        team.append({
            "species": entry["species"],
            "evolved": sp,
            "score": entry["score"],
            "tier": entry.get("tier", ""),
            "best_moveset": entry["best_moveset"],
            "coverage": entry.get("coverage", 0),
        })

    return team


# ── Main ─────────────────────────────────────────────────────────────────────


def precompute(game_id: str, boss_filter: str | None = None,
               verbose: bool = False):
    """Run the full pre-computation for a game."""
    reload_game(game_id)

    # Refresh moveset_utils data (SPECIES_DATA, MOVE_DATA, etc. are module-level
    # and already updated by reload_game since they reference registry objects)
    from core.pokemon_data import SPECIES_DATA as _sp  # noqa: reimport to verify
    badge_counts = _boss_badge_counts()

    bosses_to_process = []
    for boss_name, routes in ROUTE_PROGRESSION:
        if boss_name not in BOSSES:
            continue
        if boss_filter and boss_name != boss_filter:
            continue
        bosses_to_process.append(boss_name)

    if not bosses_to_process:
        print(f"No bosses found for game '{game_id}'"
              + (f" matching '{boss_filter}'" if boss_filter else ""))
        return

    result = {
        "meta": {
            "game": game_id,
            "generated": date.today().isoformat(),
            "version": 1,
        },
        "bosses": {},
    }

    total_start = time.time()

    for bi, boss_name in enumerate(bosses_to_process):
        boss_data = BOSSES[boss_name]
        level_cap = boss_data["level_cap"]
        badges = badge_counts.get(boss_name, 0)
        obtainable = _obtainable_species_at_boss(boss_name, badges, level_cap)
        first_routes = _species_first_route(boss_name, badges, level_cap)
        renewable, single, tutors, available_hms = _build_tm_pools(badges)

        if verbose:
            print(f"\n[{bi+1}/{len(bosses_to_process)}] {boss_name} "
                  f"(Lv cap {level_cap}, {badges} badges, "
                  f"{len(obtainable)} species, "
                  f"{len(renewable)+len(single)} TMs, "
                  f"{len(tutors)} tutors)")

        rankings: list[dict] = []
        boss_start = time.time()
        boss_hp_total = _boss_total_hp(boss_data)

        for species in sorted(obtainable):
            entry = _score_species_vs_boss(
                species, level_cap, boss_data,
                renewable, single, tutors, available_hms,
            )
            if entry and entry["score"] > 0:
                rankings.append(entry)

        # Deduplicate evolution lines: keep only the base form when
        # multiple species evolve to the same form at this level cap.
        seen_evolved: dict[str, int] = {}
        deduped: list[dict] = []
        for entry in rankings:
            ev = entry["evolved"]
            if ev in seen_evolved:
                # Keep the entry whose original species is earlier in
                # the evo chain (i.e. the true base form).
                idx = seen_evolved[ev]
                existing = deduped[idx]
                chain = evo_chain(ev, level_cap)
                def _chain_pos(sp):
                    try:
                        return chain.index(sp)
                    except ValueError:
                        return len(chain)
                if _chain_pos(entry["species"]) < _chain_pos(existing["species"]):
                    deduped[idx] = entry
            else:
                seen_evolved[ev] = len(deduped)
                deduped.append(entry)
        rankings = deduped

        # Attach first-available route for each species
        for entry in rankings:
            entry["first_route"] = first_routes.get(entry["species"], "")

        # Sort descending by score
        rankings.sort(key=lambda x: -x["score"])
        _assign_tiers(rankings, boss_hp_total)

        elapsed = time.time() - boss_start
        if verbose:
            top3 = [(r["species"], r["evolved"], r["tier"], r["score"])
                    for r in rankings[:3]]
            bottom2 = [(r["species"], r["tier"], r["score"])
                       for r in rankings[-2:]]
            print(f"  {len(rankings)} ranked in {elapsed:.1f}s")
            print(f"  Top: {top3}")
            print(f"  Bottom: {bottom2}")

        # Team cores: best 2-mon pairs from top-ranked species
        team_cores = _compute_team_cores(rankings, boss_data)
        if verbose and team_cores:
            best = team_cores[0]
            print(f"  Best core: {best['species']} "
                  f"(score {best['core_score']})")

        # Future values: type matchup value across all remaining bosses
        future_values = _compute_future_values(
            boss_name, obtainable, level_cap,
        )
        # Only store top species by future value to keep file small
        fv_ranked = sorted(
            future_values.items(), key=lambda x: -x[1]["total"],
        )
        fv_top = {sp: fv for sp, fv in fv_ranked[:30]}

        result["bosses"][boss_name] = {
            "level_cap": level_cap,
            "species_count": len(rankings),
            "rankings": rankings,
            "team_cores": team_cores,
            "future_values": fv_top,
        }

    # ── E4 Gauntlet composite entry ──────────────────────────────────────
    # After processing individual bosses, score all species against the full
    # E4 gauntlet (all E4 + Champion combined).
    if not boss_filter:
        from core.game_registry import registry as _reg
        e4_seq = _reg.e4_sequence()
        e4_bosses: list[tuple[str, dict]] = []
        for bname in e4_seq:
            if bname in BOSSES:
                e4_bosses.append((bname, BOSSES[bname]))

        if e4_bosses:
            if verbose:
                print(f"\n[Gauntlet] {_GAUNTLET_KEY}: "
                      f"{len(e4_bosses)} bosses ({', '.join(n for n,_ in e4_bosses)})")

            # Use Champion-level cap and badge count (the final boss)
            champ_name = e4_seq[-1] if e4_seq else ""
            g_level_cap = BOSSES.get(champ_name, {}).get("level_cap", 63)
            g_badges = badge_counts.get(champ_name, 8)
            g_obtainable = _obtainable_species_at_boss(
                champ_name, g_badges, g_level_cap,
            )
            g_first_routes = _species_first_route(champ_name, g_badges, g_level_cap)
            g_renewable, g_single, g_tutors, g_hms = _build_tm_pools(g_badges)

            if verbose:
                print(f"  Level cap {g_level_cap}, {g_badges} badges, "
                      f"{len(g_obtainable)} species")

            g_rankings: list[dict] = []
            g_start = time.time()

            for species in sorted(g_obtainable):
                entry = _score_species_vs_gauntlet(
                    species, g_level_cap, e4_bosses,
                    g_renewable, g_single, g_tutors, g_hms,
                )
                if entry and entry["score"] > 0:
                    g_rankings.append(entry)

            # Deduplicate evolution lines
            seen_evolved: dict[str, int] = {}
            deduped: list[dict] = []
            for entry in g_rankings:
                ev = entry["evolved"]
                if ev in seen_evolved:
                    idx = seen_evolved[ev]
                    existing = deduped[idx]
                    chain = evo_chain(ev, g_level_cap)
                    def _chain_pos(sp):
                        try:
                            return chain.index(sp)
                        except ValueError:
                            return len(chain)
                    if _chain_pos(entry["species"]) < _chain_pos(existing["species"]):
                        deduped[idx] = entry
                else:
                    seen_evolved[ev] = len(deduped)
                    deduped.append(entry)
            g_rankings = deduped

            # Attach first-available route for each species
            for entry in g_rankings:
                entry["first_route"] = g_first_routes.get(entry["species"], "")

            g_rankings.sort(key=lambda x: -x["score"])
            _assign_gauntlet_tiers(g_rankings, e4_bosses)

            # Precompute ideal 6-mon team from gauntlet rankings
            e4_team = _compute_e4_team(g_rankings, e4_bosses)

            g_elapsed = time.time() - g_start
            if verbose:
                top3 = [(r["species"], r["evolved"], r["tier"], r["score"],
                         r["coverage"]) for r in g_rankings[:3]]
                print(f"  {len(g_rankings)} ranked in {g_elapsed:.1f}s")
                print(f"  Top: {top3}")
                if e4_team:
                    team_sp = [e["evolved"] for e in e4_team]
                    print(f"  Ideal team: {team_sp}")

            result["bosses"][_GAUNTLET_KEY] = {
                "level_cap": g_level_cap,
                "species_count": len(g_rankings),
                "is_gauntlet": True,
                "e4_sequence": e4_seq,
                "rankings": g_rankings,
                "ideal_team": e4_team,
            }

    total_elapsed = time.time() - total_start

    # Write monolithic output (legacy)
    out_dir = os.path.join(_ROOT, "data", game_id)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "boss_matchup_cache.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    # Write per-boss cache files
    cache_dir = os.path.join(out_dir, "cache")
    os.makedirs(cache_dir, exist_ok=True)
    meta_path = os.path.join(cache_dir, "_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(result.get("meta", {}), f, indent=2)
    for boss_name, boss_data in result.get("bosses", {}).items():
        slug = re.sub(r"[^a-z0-9]+", "_", boss_name.lower().strip()).strip("_")
        boss_out = dict(boss_data)
        boss_out["boss_name"] = boss_name
        bp = os.path.join(cache_dir, f"boss_{slug}.json")
        with open(bp, "w", encoding="utf-8") as f:
            json.dump(boss_out, f, indent=2, ensure_ascii=False)

    n_bosses = len(result["bosses"])
    total_entries = sum(b["species_count"] for b in result["bosses"].values())
    size_kb = os.path.getsize(out_path) / 1024
    print(f"\nDone: {n_bosses} bosses, {total_entries} total rankings "
          f"in {total_elapsed:.1f}s")
    print(f"Written to {out_path} ({size_kb:.0f} KB)")
    print(f"Per-boss files in {cache_dir}/ ({n_bosses} files)")


def _is_cache_fresh(game_id: str) -> bool:
    """Check if per-boss cache exists and was generated today."""
    meta_path = os.path.join(_ROOT, "data", game_id, "cache", "_meta.json")
    if not os.path.exists(meta_path):
        return False
    try:
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        return meta.get("generated") == date.today().isoformat()
    except (json.JSONDecodeError, OSError):
        return False


_ALL_GAMES = ["frlg", "crystal", "emerald"]


def main():
    parser = argparse.ArgumentParser(
        description="Pre-compute boss matchup tier lists")
    parser.add_argument("--game", default="frlg",
                        help="Game ID (default: frlg)")
    parser.add_argument("--boss", default=None,
                        help="Single boss to compute (default: all)")
    parser.add_argument("--all", action="store_true", dest="all_games",
                        help="Compute for all supported games")
    parser.add_argument("--force", action="store_true",
                        help="Recompute even if cache is fresh (generated today)")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Show progress and top/bottom rankings")
    args = parser.parse_args()

    games = _ALL_GAMES if args.all_games else [args.game]

    for game_id in games:
        game_dir = os.path.join(_ROOT, "data", game_id)
        if not os.path.isdir(game_dir):
            print(f"Skipping '{game_id}' — data directory not found")
            continue

        if not args.force and _is_cache_fresh(game_id) and not args.boss:
            print(f"Skipping '{game_id}' — cache already fresh "
                  f"(use --force to recompute)")
            continue

        print(f"\n{'='*60}")
        print(f"  PRECOMPUTING: {game_id}")
        print(f"{'='*60}")
        precompute(game_id, args.boss, args.verbose)


if __name__ == "__main__":
    main()
