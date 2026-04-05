"""
Deep encounter evaluation — bridge-backed scoring for the Best Encounters system.

Builds hypothetical mons with optimized movesets, evaluates them via
the Smogon bridge against ALL remaining bosses, weighted by team gaps.
Factors in route exclusivity for Nuzlocke routing.

This replaces the simplistic type-matching in encounter_tracker._score_pokemon()
with full damage-calc-backed analysis.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from analysis.types import DeepEncounterResult

from core.game_registry import registry
from core.pokemon_data import SPECIES_DATA, MOVE_DATA, get_effectiveness
from core.game_logic import (
    TMS, TM_COMPAT, MOVE_TUTORS,
    ENCOUNTERS, ROUTE_PROGRESSION, EVOLUTION_STONES,
    get_available_routes, get_available_key_items, get_accessible_encounters,
)
from core.mechanics import project_evolution, calc_stat, get_move_category, calc_damage, project_mon_to_cap
from bridge.smogon_bridge_client import call_smogon_bridge, build_smogon_boss_team
from analysis.encounter_tracker import _build_evo_families
from analysis.moveset_utils import optimize_moveset as _mu_optimize_moveset

# Gap difficulty thresholds -> weights (wider spread emphasizes hard/dangerous)
_GAP_WEIGHTS = {
    "easy":      0.1,
    "moderate":  0.3,
    "hard":      2.0,
    "dangerous": 4.0,
}

# Solvability thresholds: (min_ratio, penalty)
# ratio = fraction of TM-compatible species that can learn a SE renewable move
_SOLVABILITY_BANDS = [
    (0.40, 0.3),   # 40%+ can learn a counter → trivially solvable
    (0.25, 0.5),   # 25–40% → mostly solvable
    (0.10, 0.7),   # 10–25% → somewhat solvable
    (0.0,  1.0),   # <10% → not easily solvable
]


def _get_special_evolutions(species, level_cap, badge_count):
    """Find non-level evolution options for *species* at *badge_count*.

    First level-projects the species to *level_cap*, then checks if the
    projected form has stone, trade, or friendship evolution paths.
    Filters out targets outside the regional dex (e.g. non-Kanto in FRLG).

    Returns
    -------
    list[dict]
        Each dict: {target, method, detail, badge_req}.
    """
    projected = project_evolution(species, level_cap)
    evolutions = registry.evolutions()
    evo_data = evolutions.get(projected)
    if not evo_data:
        return []

    # Build regional dex filter (0 = no limit)
    regional_limit = registry.regional_dex_size
    if regional_limit:
        all_species_names = list(SPECIES_DATA.keys())
        regional_species = set(all_species_names[:regional_limit])
    else:
        regional_species = None

    entries = evo_data if isinstance(evo_data, list) else [evo_data]
    results = []

    for entry in entries:
        method = entry.get("method", "")
        target = entry.get("evolves_to", "")
        if not target or not method:
            continue

        # Skip targets outside the regional dex (e.g. Crobat in FRLG)
        if regional_species is not None and target not in regional_species:
            continue

        if method == "item":
            for stone_name, sdata in EVOLUTION_STONES.items():
                evolves = sdata.get("evolves", {})
                if projected in evolves and evolves[projected] == target:
                    min_badge = min(
                        (loc.get("badge_req", 99)
                         for loc in sdata.get("locations", [])),
                        default=99,
                    )
                    if min_badge <= badge_count:
                        results.append({
                            "target": target,
                            "method": "stone",
                            "detail": stone_name,
                            "badge_req": min_badge,
                        })
                    break
        elif method == "trade":
            results.append({
                "target": target,
                "method": "trade",
                "detail": "Trade",
                "badge_req": 0,
            })
        elif method == "friendship":
            results.append({
                "target": target,
                "method": "friendship",
                "detail": "Friendship",
                "badge_req": 0,
            })

    return results


def _quick_coverage_score(sp_types, sp_bst, remaining_bosses, boss_data_map,
                          team_gaps, owned_types):
    """Fast type-coverage score for prefilter ranking."""
    score = 0.0
    for boss_name in remaining_bosses:
        boss_data = boss_data_map.get(boss_name)
        if not boss_data:
            continue
        gap_weight = team_gaps.get(boss_name, {}).get("gap_weight", 0.5)
        for bmon in boss_data.get("pokemon", []):
            btypes = bmon.get("types", [])
            for st in sp_types:
                if get_effectiveness(st, btypes) >= 2.0:
                    score += 5 * gap_weight
                    break
    for st in sp_types:
        if st not in owned_types:
            score += 2
    if sp_bst >= 450:
        score += 1
    return score

# â”€â”€â”€ Phase 1: Hypothetical Mon Constructor + Moveset â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


def build_optimal_moveset(species, level_cap, badge_count, target_bosses):
    """Build the best 4-move set for a species against upcoming bosses.

    Delegates to moveset_utils.optimize_moveset after filtering TMs/tutors
    by badge availability.

    Parameters
    ----------
    species : str
        The (projected) species name.
    level_cap : int
        Max level for level-up move filtering.
    badge_count : int
        Current badge count for TM/tutor availability.
    target_bosses : list[dict]
        Boss data dicts (with ``pokemon`` lists) to optimize coverage against.

    Returns
    -------
    list[str]
        Up to 4 move names.
    """
    # Build renewable / single-use TM dicts filtered by badge_count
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

    return _mu_optimize_moveset(
        species, [], level_cap, target_bosses,
        renewable, single, tutors,
    )


def build_hypothetical_mon(species, level_cap, badge_count, target_bosses,
                           is_static=False, force_species=None):
    """Create a Smogon-bridge-compatible dict for a hypothetical wild catch.

    Parameters
    ----------
    species : str
        Base species name (pre-evolution).
    level_cap : int
        Level to project the mon to.
    badge_count : int
        Current badge count for TM/tutor availability.
    target_bosses : list[dict]
        Boss data dicts to optimize the moveset against.
    is_static : bool
        If True, uses 31 IVs (legendaries/statics); otherwise 15 (wild average).
    force_species : str or None
        If set, use this species instead of level-based projection
        (for evaluating stone/trade/friendship evolutions).

    Returns
    -------
    dict or None
        Smogon-format entry, or None if species unknown.
    """
    projected = force_species or project_evolution(species, level_cap)
    sp_data = SPECIES_DATA.get(projected)
    if not sp_data:
        return None

    types, base_stats, abilities = sp_data
    iv_val = 31 if is_static else 15
    ability = abilities[0] if abilities else ""
    moves = build_optimal_moveset(projected, level_cap, badge_count, target_bosses)

    if not moves:
        return None

    return {
        "species": projected,
        "original": species,
        "level": level_cap,
        "nature": "Hardy",
        "ability": ability,
        "item": "",
        "ivs": {"HP": iv_val, "Atk": iv_val, "Def": iv_val,
                "SpA": iv_val, "SpD": iv_val, "Spd": iv_val},
        "evs": {"HP": 0, "Atk": 0, "Def": 0, "SpA": 0, "SpD": 0, "Spd": 0},
        "moves": moves,
        "types": list(types),
        "evolved": projected != species,
    }


# ─── Phase 1½: Boss Solvability ─────────────────────────────────────────────


def _compute_solvability(boss_data, badge_count):
    """Compute how easily a boss is countered by widely-available TM/HM moves.

    Checks if a *single* widely-available renewable TM or HM can handle
    most of the boss's team.  A boss is solvable when one common move
    (like Dig vs Lt. Surge) answers ≥2/3 of the team AND many species
    can learn it.  Mixed teams requiring multiple different counters are
    NOT flagged as solvable.

    Returns
    -------
    float
        Solvability penalty between 0.3 (trivially solvable) and 1.0 (no easy fix).
    """
    boss_team = boss_data.get("pokemon", [])
    if not boss_team:
        return 1.0

    # Find renewable TMs and HMs available at this badge count (power >= 60)
    renewable_moves = {}  # move_name -> move_type
    for tk, ti in TMS.items():
        if ti.get("badge_req", 0) > badge_count:
            continue
        if not ti.get("renewable") and not tk.startswith("HM"):
            continue
        mv = ti["move"]
        md = MOVE_DATA.get(mv)
        if md and md[1] and md[1] >= 60:
            renewable_moves[mv] = md[0]

    if not renewable_moves:
        return 1.0

    total_mons = len(boss_team)

    # For each renewable move, count how many boss mons it hits SE
    best_move = None
    best_coverage = 0
    for mv, mv_type in renewable_moves.items():
        hits = sum(
            1 for bmon in boss_team
            if get_effectiveness(mv_type, bmon.get("types", [])) >= 2.0
        )
        if hits > best_coverage:
            best_coverage = hits
            best_move = mv

    # Only solvable if a single move covers ≥2/3 of the boss team
    single_coverage = best_coverage / total_mons
    if single_coverage < 0.67:
        return 1.0

    # Count how many species can learn the dominant counter move
    total_species = len(TM_COMPAT)
    if total_species == 0:
        return 1.0

    can_learn = sum(
        1 for sp, learnable in TM_COMPAT.items()
        if best_move in (set(learnable) if not isinstance(learnable, set) else learnable)
    )
    learner_ratio = can_learn / total_species

    # Apply penalty scaled by how completely one move solves the fight
    for min_ratio, base_penalty in _SOLVABILITY_BANDS:
        if learner_ratio >= min_ratio:
            scaled = 1.0 - (1.0 - base_penalty) * single_coverage
            return round(scaled, 2)

    return 1.0


# â”€â”€â”€ Phase 2: Team Gap Analysis â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


def compute_team_gaps(party, pc, remaining_bosses, boss_data_map, starter,
                      badge_count=0):
    """Evaluate current team vs all remaining bosses to find weaknesses.

    Uses fast local damage-calc heuristics instead of full Smogon bridge
    calls to estimate difficulty.  Produces the same output schema as the
    bridge-backed version but runs in milliseconds instead of minutes.

    Parameters
    ----------
    party : list
        Player's active party.
    pc : list
        Boxed Pokemon.
    remaining_bosses : list[str]
        Boss names still to beat.
    boss_data_map : dict
        {boss_name: boss_data_dict}.
    starter : str
        Player's starter species.
    badge_count : int
        Current badge count for TM/HM availability.

    Returns
    -------
    dict
        {boss_name: {difficulty, deaths, gap_weight, solvability, level_cap, unhandled}}.
    """
    gaps = {}

    # Build party + pc list once
    all_mons = list(party) + list(pc or [])
    all_mons = [m for m in all_mons if m.get("species") and not m.get("is_egg")]

    # Pre-compute starter filtering data once
    families = registry.starter_families() or {}
    all_starters = set(families.keys())
    rival_map = {}
    for s in families:
        for s2 in families:
            if s2 != s:
                rival_map[s] = s2
                break
    rival_starter = rival_map.get(starter, "")

    for boss_name in remaining_bosses:
        boss_data = boss_data_map.get(boss_name)
        if not boss_data:
            continue

        level_cap = boss_data.get("level_cap", 50)

        # Project party mons to level_cap — same as build_smogon_party
        team = []
        for m in all_mons:
            proj = project_mon_to_cap(m, level_cap)
            if not proj:
                continue
            st = proj["stats"]
            team.append({
                "species": proj["species"],
                "types": proj["types"],
                "hp": st["HP"], "atk": st["Atk"], "def_": st["Def"],
                "spa": st["SpA"], "spd": st["SpD"],
                "moves": m.get("moves", []),
                "level": proj["level"],
            })

        if not team:
            solv = _compute_solvability(boss_data, badge_count)
            gaps[boss_name] = {
                "difficulty": "hard", "deaths": 1,
                "gap_weight": _GAP_WEIGHTS["hard"] * solv,
                "raw_gap_weight": _GAP_WEIGHTS["hard"],
                "solvability": solv, "level_cap": level_cap, "unhandled": [],
            }
            continue

        # Filter boss mons by starter
        boss_team_raw = boss_data.get("pokemon", [])
        boss_team = []
        for bmon in boss_team_raw:
            note = bmon.get("notes", "")
            if note and all_starters:
                skip = False
                for st in all_starters:
                    if (f"If player chose {st}" in note
                            or f"If you picked {st}" in note
                            or f"Ace if you picked {st}" in note):
                        if starter and starter != st:
                            skip = True
                        elif not starter:
                            skip = True
                        break
                for st in all_starters:
                    if f"Rival starter: {st}" in note:
                        if rival_starter and rival_starter != st:
                            skip = True
                        elif not rival_starter:
                            skip = True
                        break
                if skip:
                    continue

            b_data = SPECIES_DATA.get(bmon["name"])
            if not b_data:
                continue
            b_types, b_stats, _ = b_data
            b_level = bmon["level"]
            iv_raw = bmon.get("iv") or bmon.get("iv_scale")
            iv = (iv_raw * 31 // 255) if iv_raw is not None else 31
            boss_team.append({
                "species": bmon["name"],
                "types": b_types,
                "level": b_level,
                "hp":   calc_stat(b_stats[0], iv, 0, b_level, is_hp=True),
                "atk":  calc_stat(b_stats[1], iv, 0, b_level),
                "def_": calc_stat(b_stats[2], iv, 0, b_level),
                "spa":  calc_stat(b_stats[3], iv, 0, b_level),
                "spd":  calc_stat(b_stats[4], iv, 0, b_level),
                "moves": bmon.get("moves", []),
            })

        if not boss_team:
            solv = _compute_solvability(boss_data, badge_count)
            gaps[boss_name] = {
                "difficulty": "easy", "deaths": 0,
                "gap_weight": _GAP_WEIGHTS["easy"] * solv,
                "raw_gap_weight": _GAP_WEIGHTS["easy"],
                "solvability": solv, "level_cap": level_cap, "unhandled": [],
            }
            continue

        deaths = 0
        risky_count = 0
        unhandled = []

        # Pre-compute matchup matrix: for each (pmon, bmon) pair,
        # store (our_dmg_per_turn, boss_dmg_per_turn)
        n_team = len(team)
        n_boss = len(boss_team)
        dmg_matrix = []  # dmg_matrix[p][b] = (our_dmg, boss_dmg)

        for pmon in team:
            row = []
            for bmon in boss_team:
                # Our best damage per turn
                best_our = 0
                for move_name in pmon["moves"]:
                    md = MOVE_DATA.get(move_name)
                    if not md or md[1] is None or md[1] <= 0:
                        continue
                    mv_type, mv_power = md[0], md[1]
                    eff = get_effectiveness(mv_type, bmon["types"])
                    is_stab = mv_type in pmon["types"]
                    cat = get_move_category(mv_type, move_name)
                    if cat == "Physical":
                        a, d = pmon["atk"], bmon["def_"]
                    else:
                        a, d = pmon["spa"], bmon["spd"]
                    _, dmg = calc_damage(
                        pmon["level"], mv_power, a, d,
                        stab=is_stab, effectiveness=eff,
                    )
                    if dmg > best_our:
                        best_our = dmg

                # Fallback: STAB estimate if no damaging moves
                if best_our == 0:
                    for atk_type in pmon["types"]:
                        eff = get_effectiveness(atk_type, bmon["types"])
                        cat = get_move_category(atk_type)
                        if cat == "Physical":
                            a, d = pmon["atk"], bmon["def_"]
                        else:
                            a, d = pmon["spa"], bmon["spd"]
                        _, dmg = calc_damage(
                            pmon["level"], 50, a, d,
                            stab=True, effectiveness=eff,
                        )
                        if dmg > best_our:
                            best_our = dmg

                # Boss best damage per turn
                best_boss = 0
                for move_name in bmon.get("moves", []):
                    md = MOVE_DATA.get(move_name)
                    if not md or md[1] is None or md[1] <= 0:
                        continue
                    mv_type, mv_power = md[0], md[1]
                    eff = get_effectiveness(mv_type, pmon["types"])
                    is_stab = mv_type in bmon["types"]
                    cat = get_move_category(mv_type, move_name)
                    if cat == "Physical":
                        a, d = bmon["atk"], pmon["def_"]
                    else:
                        a, d = bmon["spa"], pmon["spd"]
                    _, dmg = calc_damage(
                        bmon["level"], mv_power, a, d,
                        stab=is_stab, effectiveness=eff,
                    )
                    if dmg > best_boss:
                        best_boss = dmg

                # Boss STAB fallback if no known moves
                if best_boss == 0:
                    for b_type in bmon["types"]:
                        eff = get_effectiveness(b_type, pmon["types"])
                        cat = get_move_category(b_type)
                        if cat == "Physical":
                            a, d = bmon["atk"], pmon["def_"]
                        else:
                            a, d = bmon["spa"], pmon["spd"]
                        _, dmg = calc_damage(
                            bmon["level"], 80, a, d,
                            stab=True, effectiveness=eff,
                        )
                        if dmg > best_boss:
                            best_boss = dmg

                row.append((best_our, best_boss))
            dmg_matrix.append(row)

        # Greedy sequential fight simulation
        # Track remaining HP for each party mon
        team_hp = [pmon["hp"] for pmon in team]
        alive = [True] * n_team

        for bi, bmon in enumerate(boss_team):
            boss_hp = bmon["hp"]
            handled = False

            while boss_hp > 0:
                # Pick best available handler:
                # Prefer mon that kills fastest while surviving, then fastest kill
                best_pi = -1
                best_ttk = 999
                best_survives = False

                for pi in range(n_team):
                    if not alive[pi]:
                        continue
                    our_dmg, boss_dmg = dmg_matrix[pi][bi]
                    if our_dmg <= 0:
                        continue
                    ttk = max(1, -(-boss_hp // our_dmg))      # ceil div
                    ttd = max(1, -(-team_hp[pi] // boss_dmg)) if boss_dmg > 0 else 99
                    survives = ttk < ttd

                    if best_pi == -1:
                        best_pi = pi
                        best_ttk = ttk
                        best_survives = survives
                    elif survives and not best_survives:
                        # Prefer surviving handler
                        best_pi = pi
                        best_ttk = ttk
                        best_survives = survives
                    elif survives == best_survives and ttk < best_ttk:
                        # Same survival status: prefer faster kill
                        best_pi = pi
                        best_ttk = ttk
                        best_survives = survives

                if best_pi == -1:
                    # No one can deal damage — unhandled
                    unhandled.append(bmon["species"])
                    break

                our_dmg, boss_dmg = dmg_matrix[best_pi][bi]
                ttk = max(1, -(-boss_hp // our_dmg))
                ttd = max(1, -(-team_hp[best_pi] // boss_dmg)) if boss_dmg > 0 else 99

                if ttk < ttd:
                    # We kill it and survive (with remaining HP)
                    dmg_taken = boss_dmg * ttk
                    team_hp[best_pi] -= dmg_taken
                    if team_hp[best_pi] <= 0:
                        team_hp[best_pi] = 1  # survived but barely
                    boss_hp = 0
                    handled = True
                elif ttk == ttd:
                    # Mutual KO — risky
                    alive[best_pi] = False
                    team_hp[best_pi] = 0
                    boss_hp -= our_dmg * ttd
                    risky_count += 1
                    if boss_hp <= 0:
                        handled = True
                else:
                    # We die first — death, boss takes some damage
                    alive[best_pi] = False
                    our_turns = ttd
                    boss_hp -= our_dmg * our_turns
                    team_hp[best_pi] = 0
                    deaths += 1

            if not handled and bmon["species"] not in unhandled:
                unhandled.append(bmon["species"])

        # Classify difficulty
        if deaths >= 2:
            difficulty = "dangerous"
        elif deaths >= 1:
            difficulty = "hard"
        elif risky_count > 0 or unhandled:
            difficulty = "moderate"
        else:
            difficulty = "easy"

        solvability = _compute_solvability(boss_data, badge_count)
        raw_weight = _GAP_WEIGHTS[difficulty]

        gaps[boss_name] = {
            "difficulty": difficulty,
            "deaths": deaths,
            "gap_weight": raw_weight * solvability,
            "raw_gap_weight": raw_weight,
            "solvability": solvability,
            "level_cap": level_cap,
            "unhandled": unhandled,
        }

    return gaps


# â”€â”€â”€ Phase 3: Route Exclusivity & Candidate Pre-filtering â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


def compute_route_exclusivity(tracker_data, family_map, owned_families):
    """Compute how many open routes each non-dupe species appears on.

    Flags route-exclusive species (only 1 open route) and common species (3+).

    Returns
    -------
    dict
        {species: {route_count, routes, is_exclusive, is_static}}.
    """
    route_status = tracker_data.get("route_status", {})
    species_routes = {}  # species -> set of routes

    for route, enc_data in ENCOUNTERS.items():
        # Skip routes already caught
        if route_status.get(route) is not None:
            continue

        # Collect all species from this route
        all_species = set()
        for sp in enc_data.get("pokemon", []):
            all_species.add(sp)
        from config import get_game_version
        from core.game_registry import registry
        for suffix in registry.get_version_include_suffixes(get_game_version()):
            for sp in enc_data.get(suffix, []):
                all_species.add(sp)
        for sp in enc_data.get("static", []):
            all_species.add(sp)
        for pair in enc_data.get("water", []):
            if isinstance(pair, list) and len(pair) >= 1:
                all_species.add(pair[0])
            elif isinstance(pair, str):
                all_species.add(pair)

        for sp in all_species:
            root = family_map.get(sp, sp)
            if root in owned_families:
                continue  # Duped
            if sp not in species_routes:
                species_routes[sp] = {"routes": set(), "is_static": False}
            species_routes[sp]["routes"].add(route)

        # Mark statics
        for sp in enc_data.get("static", []):
            if sp in species_routes:
                species_routes[sp]["is_static"] = True

    result = {}
    for sp, data in species_routes.items():
        route_count = len(data["routes"])
        result[sp] = {
            "route_count": route_count,
            "routes": sorted(data["routes"]),
            "is_exclusive": route_count == 1,
            "is_static": data["is_static"],
        }
    return result


def prefilter_candidates(tracker_data, run_state, remaining_bosses,
                         boss_data_map, team_gaps, owned_species,
                         badge_count, exclusivity_data, max_candidates=15):
    """Quick Python-only scoring to narrow encounters to top candidates.

    Uses type matching weighted by team gap difficulty â€” no bridge calls.

    Returns
    -------
    list[dict]
        [{species, route, quick_score, is_static, is_exclusive, access_methods}, ...]
        Sorted by -quick_score, capped at max_candidates.
    """
    from core.game_data import get_available_key_items

    family_map = _build_evo_families()
    owned_families = set()
    for sp in owned_species:
        owned_families.add(family_map.get(sp, sp))

    owned_types = set()
    for sp in owned_species:
        sd = SPECIES_DATA.get(sp)
        if sd:
            owned_types.update(sd[0])

    claimed = (run_state or {}).get("claimed_encounters", {})
    route_status = tracker_data.get("route_status", {})
    available_items = get_available_key_items(remaining_bosses[0]) if remaining_bosses else set()

    # Get available routes
    available_routes = set()
    for boss, routes in ROUTE_PROGRESSION:
        for r in routes:
            available_routes.add(r)
        if boss == remaining_bosses[0]:
            break

    # Collect open encounters â€” deduplicate by evo family
    candidates = {}  # family_root -> {best entry}

    for route in available_routes:
        if route_status.get(route) is not None:
            continue
        if route in claimed:
            continue

        enc = ENCOUNTERS.get(route)
        if not enc:
            continue

        grass_pool, water_pool, methods = get_accessible_encounters(route, available_items)
        if not grass_pool and not water_pool:
            continue

        pool = list(grass_pool)
        for sp, _m in water_pool:
            if sp not in pool:
                pool.append(sp)

        static_species = set(enc.get("static", []))

        # Deduplicate: only evaluate the base form per family on this route
        seen_families = set()
        for sp in pool:
            root = family_map.get(sp, sp)
            if root in owned_families:
                continue
            if root in seen_families:
                continue
            seen_families.add(root)

            # Quick score: type matching vs gap bosses
            projected = project_evolution(sp, 100)  # max evo
            sp_data = SPECIES_DATA.get(projected)
            if not sp_data:
                continue

            sp_types, sp_stats, _ = sp_data
            sp_bst = sum(sp_stats)

            exc = exclusivity_data.get(sp, {})
            is_exclusive = exc.get("is_exclusive", False)

            score = _quick_coverage_score(
                sp_types, sp_bst, remaining_bosses, boss_data_map,
                team_gaps, owned_types,
            )
            if is_exclusive:
                score += 5

            # Check special evolution options and score best variant
            special_evos = _get_special_evolutions(sp, 100, badge_count)
            for evo in special_evos:
                evo_sp_data = SPECIES_DATA.get(evo["target"])
                if not evo_sp_data:
                    continue
                evo_types, evo_stats, _ = evo_sp_data
                evo_score = _quick_coverage_score(
                    evo_types, sum(evo_stats), remaining_bosses,
                    boss_data_map, team_gaps, owned_types,
                )
                if is_exclusive:
                    evo_score += 5
                if evo_score > score:
                    score = evo_score

            is_static = sp in static_species

            # Track best route for this family (keyed by the catchable base species)
            if root not in candidates or score > candidates[root]["quick_score"]:
                candidates[root] = {
                    "species": sp,
                    "route": route,
                    "quick_score": score,
                    "is_static": is_static or exc.get("is_static", False),
                    "is_exclusive": is_exclusive,
                    "access_methods": sorted(methods),
                    "special_evos": special_evos,
                }

    # Sort and cap
    ranked = sorted(candidates.values(), key=lambda x: -x["quick_score"])
    return ranked[:max_candidates]


# â”€â”€â”€ Phase 4: Full Bridge Evaluation â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


def evaluate_candidates(candidates, remaining_bosses, boss_data_map,
                        team_gaps, starter, progress_cb=None):
    """Evaluate candidates via the Smogon bridge against all remaining bosses.

    For each boss, builds hypothetical mons and runs full bridge matchups.

    Parameters
    ----------
    candidates : list[dict]
        From prefilter_candidates().
    remaining_bosses : list[str]
        Boss names in order.
    boss_data_map : dict
        {boss_name: boss_data_dict}.
    team_gaps : dict
        From compute_team_gaps().
    starter : str
        Player's starter species.
    progress_cb : callable or None
        Called as progress_cb(boss_idx, total_bosses, boss_name) after each boss.

    Returns
    -------
    dict
        {species: {total_score, near_score, per_boss: {boss_name: {score, details}},
                    moveset, projected_species}}.
    """
    total_bosses = len(remaining_bosses)
    near_boss_count = min(3, total_bosses)
    current_badge = team_gaps.get(remaining_bosses[0], {}).get("level_cap", 50) if remaining_bosses else 50

    # Figure out badge count from team gaps data
    # Use the boss index in ROUTE_PROGRESSION to estimate badge count
    boss_order = [b for b, _ in ROUTE_PROGRESSION]
    badge_count = 0
    for i, bn in enumerate(boss_order):
        if bn == remaining_bosses[0]:
            break
        badge_count = i  # Rough estimate: boss index â‰ˆ badge count

    results = {}
    # Track per-variant scores: sp -> {variant_key: {total, near, per_boss, moveset, proj}}
    _vdata = {}

    for sp_data in candidates:
        sp = sp_data["species"]
        special_evos = sp_data.get("special_evos", [])
        results[sp] = {
            "total_score": 0.0,
            "near_score": 0.0,
            "per_boss": {},
            "moveset": [],
            "projected_species": "",
            "route": sp_data["route"],
            "is_static": sp_data.get("is_static", False),
            "is_exclusive": sp_data.get("is_exclusive", False),
            "access_methods": sp_data.get("access_methods", []),
            "special_evos": special_evos,
            "variants": [],
        }
        _vdata[sp] = {
            "base": {"total": 0.0, "near": 0.0, "per_boss": {},
                     "moveset": [], "proj": ""},
        }
        for evo in special_evos:
            _vdata[sp][evo["target"]] = {
                "total": 0.0, "near": 0.0, "per_boss": {},
                "moveset": [], "proj": evo["target"],
            }

    for boss_idx, boss_name in enumerate(remaining_bosses):
        boss_data = boss_data_map.get(boss_name)
        if not boss_data:
            continue

        # Skip bosses with negligible gap weight (easy + solvable)
        gap_info = team_gaps.get(boss_name, {})
        if gap_info.get("gap_weight", 0.5) < 0.15:
            if progress_cb:
                progress_cb(boss_idx + 1, total_bosses, boss_name)
            continue

        level_cap = boss_data.get("level_cap", 50)

        # Build hypothetical mons for this level cap (base + variants)
        hypo_entries = []
        hypo_map = {}  # index -> (original_species, variant_key)

        for sp_data in candidates:
            sp = sp_data["species"]

            # Base form (level-only projection)
            hypo = build_hypothetical_mon(
                sp, level_cap, badge_count,
                [boss_data],
                is_static=sp_data.get("is_static", False),
            )
            if hypo:
                hypo_map[len(hypo_entries)] = (sp, "base")
                hypo_entries.append(hypo)
                vd = _vdata[sp]["base"]
                if not vd["moveset"] or level_cap > current_badge:
                    vd["moveset"] = hypo["moves"]
                    vd["proj"] = hypo["species"]

            # Special evo variants
            for evo in sp_data.get("special_evos", []):
                hypo_evo = build_hypothetical_mon(
                    sp, level_cap, badge_count, [boss_data],
                    is_static=sp_data.get("is_static", False),
                    force_species=evo["target"],
                )
                if hypo_evo:
                    hypo_map[len(hypo_entries)] = (sp, evo["target"])
                    hypo_entries.append(hypo_evo)
                    vd = _vdata[sp][evo["target"]]
                    if not vd["moveset"] or level_cap > current_badge:
                        vd["moveset"] = hypo_evo["moves"]
                        vd["proj"] = hypo_evo["species"]

        if not hypo_entries:
            continue

        # Build boss team
        boss_team = build_smogon_boss_team(boss_data, starter)
        if not boss_team:
            continue

        # Call bridge with all hypothetical mons batched
        bridge_input = {
            "mode": "batch",
            "party": hypo_entries,
            "boss_team": boss_team,
        }

        try:
            bridge_result = call_smogon_bridge(bridge_input)
        except Exception:
            if progress_cb:
                progress_cb(boss_idx + 1, total_bosses, boss_name)
            continue

        matchups = bridge_result.get("matchups", {})
        gap_weight = team_gaps.get(boss_name, {}).get("gap_weight", 0.5)
        is_near = boss_idx < near_boss_count

        # Identify ace (last Pokemon in boss team, usually strongest)
        ace_species = boss_team[-1]["species"] if boss_team else ""

        # Score each entry (base + variants)
        for idx, (sp, variant_key) in hypo_map.items():
            hypo = hypo_entries[idx]
            mon_matchups = matchups.get(hypo["species"], {})

            boss_score = 0.0
            details = {"safe_handles": [], "risky_handles": [], "handles_ace": False}

            for bmon in boss_team:
                bkey = f"{bmon['species']}_Lv{bmon['level']}"
                mu = mon_matchups.get(bkey, {})

                if mu.get("can_solo_safely"):
                    pts = 5 if bmon["species"] == ace_species else 3
                    boss_score += pts
                    details["safe_handles"].append(bmon["species"])
                    if bmon["species"] == ace_species:
                        details["handles_ace"] = True
                elif mu.get("can_solo_risky"):
                    boss_score += 1
                    details["risky_handles"].append(bmon["species"])
                    if bmon["species"] == ace_species:
                        details["handles_ace"] = True

            weighted_score = boss_score * gap_weight
            _vdata[sp][variant_key]["per_boss"][boss_name] = {
                "score": weighted_score,
                "raw_score": boss_score,
                "gap_weight": gap_weight,
                "details": details,
            }
            _vdata[sp][variant_key]["total"] += weighted_score
            if is_near:
                _vdata[sp][variant_key]["near"] += weighted_score

        if progress_cb:
            progress_cb(boss_idx + 1, total_bosses, boss_name)

    # ── Flatten variants into separate result entries ──
    flat_results = {}
    for sp in results:
        special_evos = results[sp].get("special_evos", [])
        base_meta = {
            "route": results[sp]["route"],
            "is_static": results[sp]["is_static"],
            "is_exclusive": results[sp]["is_exclusive"],
            "access_methods": results[sp]["access_methods"],
        }

        if not special_evos:
            # No variants — single entry keyed by base species
            vd = _vdata[sp]["base"]
            results[sp]["total_score"] = vd["total"]
            results[sp]["near_score"] = vd["near"]
            results[sp]["per_boss"] = vd["per_boss"]
            results[sp]["moveset"] = vd["moveset"]
            results[sp]["projected_species"] = vd["proj"]
            results[sp].pop("variants", None)
            results[sp].pop("special_evos", None)
            flat_results[sp] = results[sp]
        else:
            # Emit separate entries for each variant (base + evo targets)
            for vk, vd in _vdata[sp].items():
                if vk == "base":
                    evo_info = None
                    display_sp = vd["proj"] or project_evolution(sp, 100)
                else:
                    evo_info = next(
                        (e for e in special_evos if e["target"] == vk), None
                    )
                    display_sp = vd["proj"] or vk

                entry_key = sp if vk == "base" else f"{sp}|{vk}"
                flat_results[entry_key] = {
                    **base_meta,
                    "total_score": vd["total"],
                    "near_score": vd["near"],
                    "per_boss": vd["per_boss"],
                    "moveset": vd["moveset"],
                    "projected_species": display_sp,
                    "base_species": sp,
                    "evo_method": evo_info["method"] if evo_info else None,
                    "evo_detail": evo_info["detail"] if evo_info else None,
                    "evo_badge_req": evo_info.get("badge_req") if evo_info else None,
                }

    results = flat_results

    # ── Specialist post-processing: concentration + uniqueness bonuses ──
    # For hard/dangerous bosses, reward candidates that are top performers
    # and penalize generalist overlap.
    hard_bosses = [
        bn for bn in remaining_bosses
        if team_gaps.get(bn, {}).get("difficulty") in ("hard", "dangerous")
    ]

    for boss_name in hard_bosses:
        gap_info = team_gaps.get(boss_name, {})
        difficulty = gap_info.get("difficulty", "hard")

        # Collect raw_scores for this boss across all candidates
        boss_scores = []
        for sp, data in results.items():
            pb = data["per_boss"].get(boss_name)
            if pb:
                boss_scores.append((sp, pb["raw_score"]))

        if not boss_scores:
            continue

        # Sort by raw_score descending to find top performers
        boss_scores.sort(key=lambda x: -x[1])
        top_score = boss_scores[0][1]
        if top_score <= 0:
            continue

        # Count how many candidates can "handle" this boss (raw_score >= 50% of top)
        handlers = [sp for sp, s in boss_scores if s >= top_score * 0.5]
        is_rare = len(handlers) <= 3  # Few candidates can handle it

        # Concentration bonus: top 3 performers get a multiplier
        bonus_mult = 1.5 if difficulty == "dangerous" else 1.25
        for rank, (sp, raw) in enumerate(boss_scores[:3]):
            if raw <= 0:
                break
            pb = results[sp]["per_boss"][boss_name]
            concentration_bonus = pb["score"] * (bonus_mult - 1.0)
            # Uniqueness: if this boss has very few handlers, extra bonus
            if is_rare and sp in handlers:
                concentration_bonus *= 1.5
            results[sp]["total_score"] += concentration_bonus
            is_near = remaining_bosses.index(boss_name) < near_boss_count if boss_name in remaining_bosses else False
            if is_near:
                results[sp]["near_score"] += concentration_bonus
            pb["concentration_bonus"] = round(concentration_bonus, 2)

    return results


# â”€â”€â”€ Phase 5: Ranking & Route Recommendations â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


def rank_encounters(evaluated, exclusivity_data, team_gaps):
    """Rank evaluated encounters into strategic, near-term, and long-term groups.

    Parameters
    ----------
    evaluated : dict
        From evaluate_candidates(). {species: {total_score, near_score, ...}}.
    exclusivity_data : dict
        From compute_route_exclusivity().
    team_gaps : dict
        From compute_team_gaps().

    Returns
    -------
    dict
        {strategic_picks, near_term, long_term, team_gaps_summary}.
    """
    # Build pick entries
    picks = []
    for entry_key, data in evaluated.items():
        # For flattened variant entries, use the base species for exclusivity
        base_sp = data.get("base_species", entry_key.split("|")[0])
        exc = exclusivity_data.get(base_sp, {})

        # Route note
        routing_note = ""
        if exc.get("is_exclusive"):
            routing_note = "EXCLUSIVE â€” only available here"
        elif exc.get("route_count", 0) >= 3:
            other_routes = [r for r in exc.get("routes", []) if r != data["route"]]
            if other_routes:
                routing_note = f"Also on {', '.join(other_routes[:2])}"

        # Exclusivity score boost (additive)
        exc_boost = 3.0 if exc.get("is_exclusive") else 0.0

        pick = {
            "species": base_sp,
            "projected_species": data.get("projected_species", base_sp),
            "route": data["route"],
            "moveset": data.get("moveset", []),
            "total_score": data["total_score"] + exc_boost,
            "near_score": data.get("near_score", 0),
            "per_boss": data.get("per_boss", {}),
            "is_static": data.get("is_static", False),
            "is_exclusive": exc.get("is_exclusive", False),
            "route_count": exc.get("route_count", 0),
            "routing_note": routing_note,
            "access_methods": data.get("access_methods", []),
            "evo_method": data.get("evo_method"),
            "evo_detail": data.get("evo_detail"),
            "evo_badge_req": data.get("evo_badge_req"),
        }
        picks.append(pick)

    # Strategic picks: sorted by total_score (all remaining bosses)
    strategic = sorted(picks, key=lambda x: -x["total_score"])[:10]

    # Near-term: sorted by near_score (next 3 bosses)
    near_term = sorted(picks, key=lambda x: -x["near_score"])[:8]

    # Long-term: filter to only E4/Champion bosses scoring
    e4_sequence = registry.e4_sequence()
    e4_tags = [n.lower() for n in e4_sequence] + ["elite", "champion", "e4"]
    e4_bosses = set()
    for boss_name in team_gaps:
        lower = boss_name.lower()
        if any(tag in lower for tag in e4_tags):
            e4_bosses.add(boss_name)

    if e4_bosses:
        for pick in picks:
            pick["_e4_score"] = sum(
                pb.get("score", 0)
                for bn, pb in pick["per_boss"].items()
                if bn in e4_bosses
            )
        long_term = sorted(picks, key=lambda x: -x.get("_e4_score", 0))[:8]
        for pick in long_term:
            pick.pop("_e4_score", None)
    else:
        long_term = []

    # Team gaps summary for the UI
    gaps_summary = []
    for boss_name, gap in team_gaps.items():
        gaps_summary.append({
            "boss_name": boss_name,
            "difficulty": gap["difficulty"],
            "deaths": gap["deaths"],
            "level_cap": gap["level_cap"],
        })

    return {
        "strategic_picks": strategic,
        "near_term": near_term,
        "long_term": long_term,
        "team_gaps": gaps_summary,
    }


# â”€â”€â”€ Orchestrator â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€


def compute_deep_encounters(party, pc, boss_name, boss_data_map,
                            owned_species, starter, tracker_data,
                            run_state, progress_cb=None) -> DeepEncounterResult:
    """Full pipeline: team gaps â†’ pre-filter â†’ bridge eval â†’ ranking.

    This is the main entry point called from the API.

    Parameters
    ----------
    party : list
        Player's active party.
    pc : list
        Boxed Pokemon.
    boss_name : str
        Current (next) boss name.
    boss_data_map : dict
        Full {boss_name: boss_data} for ALL bosses.
    owned_species : list[str]
        All owned species (party + PC).
    starter : str
        Player starter species.
    tracker_data : dict
        From build_encounter_tracker().
    run_state : dict
        Current run state.
    progress_cb : callable or None
        progress_cb(step_name, current, total) for UI progress.

    Returns
    -------
    dict
        {strategic_picks, near_term, long_term, team_gaps, status}.
    """
    from core.game_logic import BOSSES

    # Determine remaining bosses (from current boss to end)
    boss_order = list(BOSSES.keys())
    try:
        start_idx = boss_order.index(boss_name)
    except ValueError:
        return {"error": f"Unknown boss: {boss_name}", "status": "error"}

    remaining_bosses = boss_order[start_idx:]

    # Estimate badge count from boss position in progression
    boss_order_prog = [b for b, _ in ROUTE_PROGRESSION]
    badge_count = 0
    for i, bn in enumerate(boss_order_prog):
        if bn == boss_name:
            badge_count = i
            break

    # Step 1: Team gap analysis (with solvability)
    if progress_cb:
        progress_cb("team_gaps", 0, len(remaining_bosses))

    team_gaps = compute_team_gaps(party, pc, remaining_bosses, boss_data_map,
                                 starter, badge_count=badge_count)

    if progress_cb:
        progress_cb("team_gaps_done", len(remaining_bosses), len(remaining_bosses))

    # Step 2: Route exclusivity
    family_map = _build_evo_families()
    owned_families = set()
    for sp in owned_species:
        owned_families.add(family_map.get(sp, sp))

    exclusivity_data = compute_route_exclusivity(tracker_data, family_map,
                                                 owned_families)

    # Step 3: Pre-filter candidates
    candidates = prefilter_candidates(
        tracker_data, run_state, remaining_bosses, boss_data_map,
        team_gaps, owned_species, badge_count, exclusivity_data,
    )

    if not candidates:
        return {
            "strategic_picks": [],
            "near_term": [],
            "long_term": [],
            "team_gaps": [{"boss_name": bn, "difficulty": g["difficulty"],
                           "deaths": g["deaths"], "level_cap": g["level_cap"]}
                          for bn, g in team_gaps.items()],
            "status": "done",
        }

    # Step 4: Full bridge evaluation
    def _bridge_progress(boss_idx, total, bn):
        if progress_cb:
            progress_cb("evaluating", boss_idx, total)

    evaluated = evaluate_candidates(
        candidates, remaining_bosses, boss_data_map,
        team_gaps, starter, progress_cb=_bridge_progress,
    )

    # Step 5: Ranking
    result = rank_encounters(evaluated, exclusivity_data, team_gaps)
    result["status"] = "done"

    return result
