"""Boss analysis routes — fight analysis, tier lists, boss listing (moved from boss.py)."""

from flask import Blueprint, jsonify, request

from config import ACTIVE_GAME
from core.game_data import BOSSES, SPECIES_DATA, ENCOUNTERS
from core.pokemon_data import get_effectiveness
from core.run_state import get_used_tm_moves
from analysis.battle import analyze_boss_fight
from analysis.coverage import get_coverage_warnings
from analysis.recommender import (
    recommend_tms_strategic, compute_tm_future_value,
)
from analysis.pivot_sack import compute_future_value, analyze_resource_tradeoffs
from web.helpers import (
    load_state_full, species_to_sprite, filter_boss_team, api_error,
)

bp = Blueprint("boss", __name__)


# ── Helper: compute key factors explaining the verdict ──────────────────────

def _compute_key_factors(analysis, plans, speed_tiers, threats, roster, boss_team):
    """Generate 2-4 bullet points explaining why the verdict is what it is."""
    factors = []
    matchups = analysis.get("matchups", {})

    # Check for dominant roster mon (outspeeds + 2HKOs everything)
    if plans:
        best = plans[0]
        lead = best.get("lead", "")
        if lead:
            # Check if lead can solo safely
            lead_matchups = matchups.get(lead, {})
            safe_count = sum(1 for m in lead_matchups.values()
                            if m.get("can_solo_safely"))
            if safe_count >= len(boss_team):
                factors.append({
                    "type": "positive",
                    "text": f"Your {lead} outspeeds and safely solos the entire boss team",
                })
            elif safe_count >= len(boss_team) // 2 + 1:
                factors.append({
                    "type": "positive",
                    "text": f"Your {lead} handles most of the boss team safely",
                })

    # Check for speed threats (boss mons that outspeed entire team)
    if speed_tiers:
        player_speeds = [t for t in speed_tiers if t.get("side") == "player"]
        boss_speeds = [t for t in speed_tiers if t.get("side") == "boss"]
        if player_speeds and boss_speeds:
            max_player_speed = max(t["speed"] for t in player_speeds)
            fast_bosses = [t for t in boss_speeds if t["speed"] > max_player_speed]
            if fast_bosses:
                names = ", ".join(t["name"] for t in fast_bosses[:2])
                factors.append({
                    "type": "warning",
                    "text": f"⚠️ {names} outspeeds your entire team",
                })

    # Check for coverage gaps (no safe switch-in)
    if roster and boss_team:
        roster_species = {r.get("species") for r in roster}
        for bm in boss_team:
            bm_types = bm.get("types", [])
            bm_name = bm.get("species", bm.get("name", "?"))
            # Check if any roster mon resists all boss mon's types
            has_safe_switch = False
            for rs in roster_species:
                sp_data = SPECIES_DATA.get(rs)
                if not sp_data:
                    continue
                pm_types = sp_data[0]
                max_eff = max((get_effectiveness(t, pm_types) for t in bm_types), default=1.0)
                if max_eff <= 0.5:
                    has_safe_switch = True
                    break
            if not has_safe_switch and bm_types:
                factors.append({
                    "type": "warning",
                    "text": f"No safe switch into {bm_name}'s {bm_types[0]} moves",
                })

    # Check for dangerous status threats
    high_threats = [t for t in threats if isinstance(t, dict) and t.get("priority") == "HIGH"]
    if high_threats:
        for t in high_threats[:2]:
            factors.append({
                "type": "critical",
                "text": f"❌ {t.get('boss', '?')} has {t.get('move', '?')} — {t.get('desc', '')}",
            })

    # Positive: deathless plan available
    if plans:
        best = plans[0]
        deaths = best.get("deaths", best.get("max_death_risk", 0))
        if deaths == 0 and not best.get("has_crit_risk"):
            factors.append({
                "type": "positive",
                "text": "A deathless plan is available",
            })

    return factors[:5]  # Cap at 5 factors


# ── Helper: compute counter-pick suggestions ────────────────────────────────

def _compute_counter_picks(boss_name, boss_team, pre_computed_tiers, party_species):
    """Find obtainable species that counter this boss well."""
    counter_picks = []
    party_set = set(party_species)

    for species, info in pre_computed_tiers.items():
        tier = info.get("tier", "F")
        if tier not in ("S", "A", "B"):
            continue
        evolved = info.get("evolved", species)
        if evolved in party_set or species in party_set:
            continue

        # Find encounter route
        route = info.get("first_route", "")
        best_moveset = info.get("best_moveset", [])

        counter_picks.append({
            "species": species,
            "evolved": evolved,
            "tier": tier,
            "score": info.get("score", 0),
            "route": route,
            "best_moveset": best_moveset,
        })

    # Sort by tier (S first) then score descending
    tier_order = {"S": 0, "A": 1, "B": 2}
    counter_picks.sort(key=lambda x: (tier_order.get(x["tier"], 9), -x["score"]))
    return counter_picks[:8]


# ── Helper: compute party-aware tier rankings ───────────────────────────────

def _compute_party_tiers(roster, analysis, pre_computed_tiers):
    """Build party-aware tier rankings using actual matchup data."""
    party_tiers = {}
    matchups = analysis.get("matchups", {})

    for r in roster:
        sp = r.get("species", "")
        if not sp:
            continue

        # Compute actual score from matchup data
        sp_matchups = matchups.get(sp, {})
        score = 0
        safe_count = 0
        risky_count = 0
        for bk, mu in sp_matchups.items():
            if mu.get("can_solo_safely"):
                score += 3
                safe_count += 1
            elif mu.get("can_solo_risky"):
                score += 1
                risky_count += 1

        # Compare against pre-computed baseline
        baseline = pre_computed_tiers.get(sp, {})
        baseline_score = baseline.get("score", 0)
        delta = round(score - baseline_score, 1) if baseline_score else 0

        # Assign party-aware tier
        if score >= 10:
            tier = "S"
        elif score >= 6:
            tier = "A"
        elif score >= 3:
            tier = "B"
        elif score >= 1:
            tier = "C"
        else:
            tier = "F"

        party_tiers[sp] = {
            "tier": tier,
            "score": score,
            "safe_count": safe_count,
            "risky_count": risky_count,
            "delta": delta,
            "baseline_tier": baseline.get("tier", "?"),
            "baseline_score": baseline_score,
        }

    return party_tiers


# ── Helper: analyze boss team synergy ───────────────────────────────────────

def _analyze_boss_synergy(boss_team):
    """Identify shared weaknesses, collective coverage, and doubles combos."""
    if not boss_team or len(boss_team) < 2:
        return {"shared_weaknesses": [], "uncovered_types": [], "doubles_combos": []}

    all_types = [
        "Normal", "Fire", "Water", "Electric", "Grass", "Ice",
        "Fighting", "Poison", "Ground", "Flying", "Psychic", "Bug",
        "Rock", "Ghost", "Dragon", "Dark", "Steel",
    ]

    # Shared weaknesses: types that are SE against ALL boss mons
    shared_weaknesses = []
    for atype in all_types:
        all_weak = True
        for bm in boss_team:
            bm_types = bm.get("types", [])
            if not bm_types:
                all_weak = False
                break
            eff = max((get_effectiveness(atype, bm_types) for t in [atype]), default=1.0)
            if eff < 2.0:
                all_weak = False
                break
        if all_weak:
            shared_weaknesses.append(atype)

    # Collective coverage: types that NO party member resists
    # (types where at least one boss move is SE against any type)
    boss_offensive_types = set()
    for bm in boss_team:
        for move in bm.get("moves", []):
            # Try to determine move type from move name
            boss_offensive_types.add(move)

    # Types the boss team collectively hits for SE damage
    uncovered_types = []
    for atype in all_types:
        for bm in boss_team:
            bm_types = bm.get("types", [])
            for bt in bm_types:
                eff = get_effectiveness(bt, [atype])
                if eff >= 2.0:
                    if atype not in uncovered_types:
                        uncovered_types.append(atype)
                    break

    # Doubles combos
    doubles_combos = []
    if len(boss_team) >= 2:
        for i, bm1 in enumerate(boss_team):
            for bm2 in boss_team[i+1:]:
                t1 = set(bm1.get("types", []))
                t2 = set(bm2.get("types", []))
                # Earthquake + Flying/Levitate partner
                has_ground = "Ground" in t1 or "Ground" in t2
                has_flying = "Flying" in t1 or "Flying" in t2
                if has_ground and has_flying:
                    sp1 = bm1.get("species", "?")
                    sp2 = bm2.get("species", "?")
                    doubles_combos.append({
                        "type": "ground_flying",
                        "desc": f"{sp1} + {sp2}: Ground + Flying synergy (Earthquake immune)",
                    })
                # Shared type weakness coverage
                shared = t1 & t2
                if shared:
                    sp1 = bm1.get("species", "?")
                    sp2 = bm2.get("species", "?")
                    doubles_combos.append({
                        "type": "shared_type",
                        "desc": f"{sp1} + {sp2}: Shared {', '.join(shared)} typing",
                    })

    return {
        "shared_weaknesses": shared_weaknesses,
        "uncovered_types": uncovered_types[:6],
        "doubles_combos": doubles_combos[:4],
    }


def _gauntlet_analysis():
    """Return a tier-list-only response for the virtual E4 Gauntlet boss."""
    from core.game_logic import BOSS_MATCHUP_CACHE
    gauntlet = BOSS_MATCHUP_CACHE.get("bosses", {}).get("E4 Gauntlet", {})
    if not gauntlet:
        return api_error("No E4 Gauntlet data in cache", 404)

    tier_lookup = {}
    for entry in gauntlet.get("rankings", []):
        tier_lookup[entry["species"]] = {
            "tier": entry["tier"],
            "score": entry["score"],
            "evolved": entry["evolved"],
            "best_moveset": entry["best_moveset"],
            "per_boss": entry.get("per_boss", {}),
            "coverage": entry.get("coverage", 0),
        }

    return jsonify({
        "boss_name": "E4 Gauntlet",
        "level_cap": gauntlet.get("level_cap", 0),
        "doubles": False,
        "is_gauntlet": True,
        "e4_sequence": gauntlet.get("e4_sequence", []),
        "boss_team": [],
        "roster": [],
        "plans": [],
        "threats": [],
        "coverage_warnings": [],
        "tm_recommendations": {},
        "tm_future_values": {},
        "resource_tradeoffs": [],
        "monte_carlo": None,
        "heatmap": [],
        "pre_computed_tiers": tier_lookup,
    })


@bp.route("/api/boss_analysis")
def api_boss_analysis():
    """Full boss analysis with plans, matchups, threats."""
    state, run_state, max_level, boss_name, boss_data, starter = load_state_full()

    target = request.args.get("boss", boss_name)

    # E4 Gauntlet is a virtual boss — return only the tier list
    if target == "E4 Gauntlet":
        return _gauntlet_analysis()

    if target and target in BOSSES:
        boss_data = BOSSES[target]
        boss_name = target
    elif target:
        for bn in BOSSES:
            if target.lower() in bn.lower():
                boss_name = bn
                boss_data = BOSSES[bn]
                break

    if not boss_name or not boss_data or not state["party"]:
        return api_error("No boss or no party", 404)

    analysis = analyze_boss_fight(
        state["party"], boss_name, boss_data, starter, pc=state.get("pc"),
        badge_count=state.get("badges", 0),
    )

    if "error" in analysis:
        return api_error(analysis["error"], 422)

    # Enrich plan steps with sprite data
    plans = analysis.get("plan", [])
    for plan in plans:
        prev_player = plan.get("lead", "")
        for step in plan.get("steps", []):
            step["player_sprite"] = species_to_sprite(step.get("player", "")) + ".png"
            boss_str = step.get("boss", "")
            boss_sp = boss_str.rsplit(" Lv", 1)[0] if " Lv" in boss_str else boss_str
            step["boss_sprite"] = species_to_sprite(boss_sp) + ".png"
            action = step.get("action", "")
            is_switch = "switch" in action.lower() or "pivot" in action.lower()
            if is_switch and prev_player != step.get("player", ""):
                step["prev_player_sprite"] = species_to_sprite(prev_player) + ".png"
                step["prev_player"] = prev_player
            prev_player = step.get("player", "")

    # Boss team sprites + base stats (Feature 1.2)
    boss_team = analysis.get("boss_team", [])
    for bm in boss_team:
        bm["sprite"] = species_to_sprite(bm.get("species", bm.get("name", ""))) + ".png"
        # Add base stats from SPECIES_DATA
        sp_key = bm.get("species", bm.get("name", ""))
        sp_data = SPECIES_DATA.get(sp_key)
        if sp_data:
            stats = sp_data[1]  # (hp, atk, def, spa, spd, spe)
            stat_names = ["hp", "atk", "def", "spa", "spd", "spe"]
            bm["base_stats"] = {n: v for n, v in zip(stat_names, stats)}
            # Find top stat
            top_idx = max(range(len(stats)), key=lambda i: stats[i])
            bm["top_stat"] = stat_names[top_idx]
        else:
            bm["base_stats"] = None
            bm["top_stat"] = None

    # Roster sprites
    roster = analysis.get("roster", [])
    for r in roster:
        r["sprite"] = species_to_sprite(r.get("species", "")) + ".png"

    # Party data for verdict display
    party_summary = []
    for pm in state["party"]:
        if pm.get("is_egg"):
            continue
        party_summary.append({
            "species": pm["species"],
            "level": pm.get("level", 0),
            "sprite": species_to_sprite(pm["species"]) + ".png",
        })

    # Status threats
    threats = analysis.get("status_threats", [])

    # Coverage warnings
    cov_warns = get_coverage_warnings(state["party"])

    # TM suggestions (with resource economics)
    badge_count = state.get("badges", 0)
    used_tm_moves = get_used_tm_moves(run_state)
    all_mons = state["party"] + state.get("pc", [])
    tm_recs = {"hm_renewable": [], "single_use": [], "tutors": []}
    tm_future = {}
    resource_tradeoffs = []
    try:
        if "matchups" in analysis:
            tm_recs = recommend_tms_strategic(
                analysis["party"], analysis["boss_team"],
                analysis["matchups"], badge_count,
                current_boss=boss_name, all_mons=all_mons,
                used_tms=used_tm_moves,
            )
            tm_future = compute_tm_future_value(
                boss_name, all_mons, used_tms=used_tm_moves,
                badge_count=badge_count,
            )

        if any(p.get("deaths", 0) > 0 for p in plans):
            fv = compute_future_value(all_mons, boss_name)
            flat_recs = (tm_recs.get("hm_renewable", [])
                         + tm_recs.get("single_use", [])
                         + tm_recs.get("tutors", []))
            resource_tradeoffs = analyze_resource_tradeoffs(
                plans, fv, flat_recs, boss_name, all_mons,
                used_tms=used_tm_moves, badge_count=badge_count,
            )
    except Exception:
        pass

    # Matchup heatmap: party × boss mons type effectiveness grid
    # Enriched with best move and speed comparison (Feature 1.4)
    speed_tiers = analysis.get("speed_tiers", [])
    heatmap = []
    matchups = analysis.get("matchups", {})
    for pm in state["party"]:
        if pm.get("is_egg"):
            continue
        sp_data = SPECIES_DATA.get(pm["species"])
        if not sp_data:
            continue
        pm_types = sp_data[0]
        row = {"species": pm["species"], "cells": []}
        # Get player speed from speed tiers
        pm_speed = None
        for st in speed_tiers:
            if st.get("name") == pm["species"] and st.get("side") == "player":
                pm_speed = st.get("speed")
                break

        for bm in boss_team:
            bm_types = bm.get("types", [])
            bm_species = bm.get("species", bm.get("name", "?"))
            off = max((get_effectiveness(t, bm_types) for t in pm_types), default=1.0)
            defe = max((get_effectiveness(t, pm_types) for t in bm_types), default=1.0)

            # Enrichment: best move from matchup data
            best_move = None
            worst_incoming = None
            bm_key = f"{bm_species}_Lv{bm.get('level', '')}"
            pm_matchup = matchups.get(pm["species"], {})
            mu = pm_matchup.get(bm_key)
            if mu:
                # Extract best move info if available
                if mu.get("best_move"):
                    best_move = {
                        "name": mu["best_move"],
                        "damage": mu.get("best_move_damage", ""),
                    }
                if mu.get("worst_incoming"):
                    worst_incoming = {
                        "name": mu["worst_incoming"],
                        "damage": mu.get("worst_incoming_damage", ""),
                    }

            # Speed comparison
            bm_speed = None
            for st in speed_tiers:
                if st.get("name") == bm_species and st.get("side") == "boss":
                    bm_speed = st.get("speed")
                    break
            speed_cmp = None
            if pm_speed and bm_speed:
                if pm_speed > bm_speed:
                    speed_cmp = "outspeed"
                elif pm_speed < bm_speed:
                    speed_cmp = "outspeeded"
                else:
                    speed_cmp = "tie"

            row["cells"].append({
                "boss": bm_species,
                "off": off, "def": defe,
                "best_move": best_move,
                "worst_incoming": worst_incoming,
                "speed_comparison": speed_cmp,
            })
        heatmap.append(row)

    # Pre-computed tier data from boss matchup cache
    pre_computed_tiers = {}
    boss_cache = {}
    try:
        from core.game_logic import BOSS_MATCHUP_CACHE
        boss_cache = BOSS_MATCHUP_CACHE.get("bosses", {}).get(boss_name, {})
        if boss_cache:
            tier_lookup = {}
            for entry in boss_cache.get("rankings", []):
                tier_lookup[entry["species"]] = {
                    "tier": entry["tier"],
                    "score": entry["score"],
                    "evolved": entry["evolved"],
                    "best_moveset": entry["best_moveset"],
                    "first_route": entry.get("first_route", ""),
                }
            for r in roster:
                sp = r.get("species", "")
                info = tier_lookup.get(sp)
                if info:
                    r["tier"] = info["tier"]
                    r["tier_score"] = info["score"]
            pre_computed_tiers = tier_lookup
    except Exception:
        pass

    # Team cores and future values from cache
    team_cores = boss_cache.get("team_cores", []) if boss_cache else []
    cached_future_values = boss_cache.get("future_values", {}) if boss_cache else {}

    # ── Feature 1.1: Key Factors ────────────────────────────────────────
    key_factors = _compute_key_factors(
        analysis, plans, speed_tiers, threats, roster, boss_team
    )

    # ── Feature 2.2: Counter-Pick Suggestions ───────────────────────────
    party_species = [pm["species"] for pm in state["party"] if not pm.get("is_egg")]
    counter_picks = _compute_counter_picks(
        boss_name, boss_team, pre_computed_tiers, party_species
    )

    # ── Feature 2.3: Party-Aware Tier Rankings ──────────────────────────
    party_tiers = _compute_party_tiers(roster, analysis, pre_computed_tiers)

    # ── Feature 2.4: Boss Team Synergy Analysis ─────────────────────────
    boss_synergy = _analyze_boss_synergy(boss_team)

    # ── Stone Evolution Suggestions ────────────────────────────────────
    stone_evos = []
    try:
        from analysis.battle.planner.plan_helpers import get_available_stone_evolutions
        badge_count = state.get("badges", 0)
        stone_evos = get_available_stone_evolutions(
            state.get("party", []), badge_count=badge_count)
    except Exception:
        pass

    return jsonify({
        "boss_name": boss_name,
        "game_id": ACTIVE_GAME,
        "level_cap": boss_data["level_cap"],
        "doubles": boss_data.get("doubles", False),
        "party": party_summary,
        "boss_team": boss_team,
        "roster": roster,
        "plans": plans,
        "threats": threats,
        "coverage_warnings": cov_warns,
        "tm_recommendations": tm_recs,
        "tm_future_values": tm_future,
        "resource_tradeoffs": resource_tradeoffs,
        "monte_carlo": analysis.get("monte_carlo"),
        "heatmap": heatmap,
        "pre_computed_tiers": pre_computed_tiers,
        "team_cores": team_cores,
        "cached_future_values": cached_future_values,
        "speed_tiers": speed_tiers,
        # New fields
        "key_factors": key_factors,
        "counter_picks": counter_picks,
        "party_tiers": party_tiers,
        "boss_synergy": boss_synergy,
        "stone_evos": stone_evos,
    })


@bp.route("/api/bosses")
def api_bosses():
    """List all bosses with their teams."""
    bosses = []
    state, run_state, max_level, boss_name, boss_data, starter = load_state_full()
    badge_count = state.get("badges", 0)

    # Build boss ordering to determine which are defeated
    boss_list = list(BOSSES.items())
    defeated_bosses = set()
    try:
        from core.run_state import load_state as _load_state
        sav_path = state.get("sav_path", "")
        if sav_path:
            rs = _load_state(sav_path)
            defeated_bosses = set(rs.get("defeated_trainers", []))
    except Exception:
        pass

    for name, data in boss_list:
        team = []
        for p in filter_boss_team(data.get("pokemon", []), starter):
            team.append({
                "species": p.get("name", p.get("species", "?")),
                "level": p["level"],
                "types": p.get("types", []),
                "moves": p.get("moves", []),
                "sprite": species_to_sprite(
                    p.get("name", p.get("species", ""))
                ) + ".png",
            })
        bosses.append({
            "name": name,
            "level_cap": data["level_cap"],
            "doubles": data.get("doubles", False),
            "team": team,
            "defeated": name in defeated_bosses,
        })
    # Append E4 Gauntlet if present in the matchup cache
    try:
        from core.game_logic import BOSS_MATCHUP_CACHE
        gauntlet = BOSS_MATCHUP_CACHE.get("bosses", {}).get("E4 Gauntlet")
        if gauntlet:
            bosses.append({
                "name": "E4 Gauntlet",
                "level_cap": gauntlet.get("level_cap", 0),
                "doubles": False,
                "team": [],
                "is_gauntlet": True,
                "defeated": False,
            })
    except Exception:
        pass
    return jsonify(bosses)


@bp.route("/api/boss_tiers")
def api_boss_tiers():
    """Pre-computed tier list for a boss (no save file needed)."""
    boss_name = request.args.get("boss", "")
    if not boss_name:
        return api_error("Missing ?boss= parameter")
    from core.game_logic import BOSS_MATCHUP_CACHE
    boss_cache = BOSS_MATCHUP_CACHE.get("bosses", {}).get(boss_name, {})
    if not boss_cache:
        for bn, bd in BOSS_MATCHUP_CACHE.get("bosses", {}).items():
            if boss_name.lower() in bn.lower():
                boss_cache = bd
                boss_name = bn
                break
    if not boss_cache:
        return api_error(f"No cached tiers for '{boss_name}'", 404)
    rankings = boss_cache.get("rankings", [])
    for entry in rankings:
        entry["sprite"] = species_to_sprite(entry.get("evolved", entry.get("species", ""))) + ".png"
    result = {
        "boss_name": boss_name,
        "level_cap": boss_cache.get("level_cap"),
        "species_count": boss_cache.get("species_count", len(rankings)),
        "rankings": rankings,
        "team_cores": boss_cache.get("team_cores", []),
        "future_values": boss_cache.get("future_values", {}),
    }
    if boss_cache.get("is_gauntlet"):
        result["is_gauntlet"] = True
        result["e4_sequence"] = boss_cache.get("e4_sequence", [])
    return jsonify(result)
