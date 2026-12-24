"""Item, TM/tutor recommendation engine with resource economics for Nuzlocke planning."""

from analysis.types import ItemRecommendation
from core.boss_team import mon_key
from core.pokemon_data import SPECIES_DATA, MOVE_DATA, LEVEL_EVOLUTIONS, get_effectiveness
from core.game_logic import (
    TMS, HELD_ITEMS, EVOLUTION_STONES, MOVE_TUTORS,
    TM_COMPAT, BOSSES, LEARNSETS,
)


# â”€â”€â”€ Item Recommendations â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def recommend_items(state, run_state=None) -> ItemRecommendation:
    """Recommend useful uncollected items available at current badge count.

    Returns dict with:
        - held_items: list of {name, effect, location, reason}
        - evolution_stones: list of {stone, location, evolves, reason}
        - badge_count: current badges
    """
    badge_count = state.get("badges", 0)
    party = state.get("party", [])
    pc = state.get("pc", [])
    all_mons = party + pc
    collected = set(run_state.get("collected_items", [])) if run_state else set()

    # Build set of items currently in the bag (any pocket)
    bag_items = set()
    for pocket_items in state.get("bag", {}).values():
        for entry in pocket_items:
            if isinstance(entry, (list, tuple)) and len(entry) >= 1:
                bag_items.add(entry[0])
            elif isinstance(entry, str):
                bag_items.add(entry)

    # Also check held items on party/PC mons
    for mon in all_mons:
        held = mon.get("held_item") or mon.get("item")
        if held and held != "None" and held != "(None)":
            bag_items.add(held)

    # Collect team types and species for relevance scoring
    team_types = set()
    team_species = set()
    for mon in all_mons:
        if mon.get("is_egg"):
            continue
        sp = SPECIES_DATA.get(mon["species"])
        if sp:
            team_types.update(sp[0])
        team_species.add(mon["species"])

    # Held items the player can access
    held_recs = []
    for item_name, info in HELD_ITEMS.items():
        if info["badge_req"] > badge_count:
            continue
        if item_name in collected or item_name in bag_items:
            continue
        reason = _held_item_reason(item_name, info, team_types, team_species)
        if reason:
            loc = info["location"]
            if isinstance(loc, list):
                loc = loc[0]  # show primary location
            held_recs.append({
                "name": item_name,
                "effect": info["effect"],
                "location": loc,
                "reason": reason,
            })

    # Evolution stones with team-relevant evolutions + learnset-aware advice
    stone_recs = []
    for stone_name, info in EVOLUTION_STONES.items():
        if stone_name in collected or stone_name in bag_items:
            continue
        available = [loc for loc in info["locations"] if loc["badge_req"] <= badge_count]
        if not available:
            continue
        relevant = {}
        for pre, evo in info["evolves"].items():
            if pre in team_species:
                relevant[pre] = evo
        if not relevant:
            continue

        # Learnset analysis for each pre -> evo pair
        evo_advice = []
        for pre, evo in relevant.items():
            # Find current level of this mon
            mon_level = 1
            for mon in all_mons:
                if mon.get("species") == pre:
                    mon_level = mon.get("level", 1)
                    break
            advice = _evo_stone_learnset_advice(pre, evo, badge_count, mon_level)
            evo_advice.append(advice)

        combined_reason = "; ".join(a["summary"] for a in evo_advice)
        stone_recs.append({
            "stone": stone_name,
            "location": available[0]["source"],
            "evolves": relevant,
            "reason": combined_reason,
            "evo_advice": evo_advice,
        })

    return {
        "held_items": held_recs,
        "evolution_stones": stone_recs,
        "badge_count": badge_count,
    }


def _held_item_reason(item_name, info, team_types, team_species):
    """Return a reason string if the item is relevant to the team, else None."""
    hold = info.get("hold_effect", {})
    cat = hold.get("category", "")

    # Type boosters: relevant if team has that type
    if cat == "type_boost":
        bt = hold["boost_type"]
        if bt in team_types:
            return f"Boosts {bt} moves for your {bt}-type"
        return None

    # Species-specific boosts
    if cat == "species_boost":
        for sp in hold.get("species", []):
            if sp in team_species:
                stat = hold.get("stat", "attack").replace("_", " ")
                return f"{hold['boost_value']:.0f}x {sp}'s {stat}"
        return None

    # Universally useful items
    UNIVERSAL = {
        "Leftovers": "Universally useful",
        "Quick Claw": "Universally useful",
        "Amulet Coin": "Universally useful",
        "Focus Band": "10% survive chance \u2014 great for risky fights",
        "Scope Lens": "Boosts crit rate \u2014 universally useful",
        "Shell Bell": "HP recovery from damage dealt",
        "King's Rock": "Flinch chance on contact moves",
        "Lucky Egg": "1.5x EXP \u2014 speeds up leveling",
    }
    if item_name in UNIVERSAL:
        return UNIVERSAL[item_name]

    # Fallback: text matching for items without hold_effect
    effect = info.get("effect", "")
    if "1.1x" in effect:
        for t in team_types:
            if t in effect:
                return f"Boosts {t} moves for your {t}-type"

    return None
def _evo_stone_learnset_advice(pre_species, evo_species, badge_count, current_level=1):
    """Analyze learnset implications of evolving pre_species -> evo_species.

    Returns dict with:
        pre, evo, verdict ("evolve_now" | "wait" | "safe"),
        summary (human-readable advice),
        missed_moves (list of important moves missed by evolving now),
        tm_alternatives (dict move -> TM source if available)
    """
    pre_learnset = LEARNSETS.get(pre_species, [])
    evo_learnset = LEARNSETS.get(evo_species, [])

    pre_moves = {mv: lvl for lvl, mv in pre_learnset}
    evo_moves = {mv: lvl for lvl, mv in evo_learnset}

    # Only flag moves the pre-evo hasn't learned yet (above current level)
    # that the evo can't learn by level-up
    missed = []
    for move, level in sorted(pre_moves.items(), key=lambda x: x[1]):
        if level <= current_level:
            continue  # already learned or available
        if move in evo_moves:
            continue  # evo also learns it
        md = MOVE_DATA.get(move)
        if not md:
            continue
        bp = md[1] if md[1] else 0
        if bp >= 60 or move in ("Swords Dance", "Dragon Dance", "Agility",
                                 "Nasty Plot", "Calm Mind", "Bulk Up"):
            missed.append({"move": move, "level": level, "power": bp, "type": md[0]})

    # Check if missed moves are available via TM/tutor
    tm_alternatives = {}
    for m in missed:
        move_name = m["move"]
        # Check TMs
        for tm_key, tm_info in TMS.items():
            if tm_info["move"] == move_name and tm_info["badge_req"] <= badge_count:
                renewable = tm_info.get("renewable", False)
                evo_can_learn = move_name in TM_COMPAT.get(evo_species, set())
                if evo_can_learn:
                    tag = "renewable TM" if renewable else "one-time TM"
                    tm_alternatives[move_name] = f"{tm_key} ({tag})"
                break
        # Check tutors
        if move_name not in tm_alternatives:
            for tutor in MOVE_TUTORS:
                if tutor["move"] == move_name and tutor["badge_req"] <= badge_count:
                    evo_can_learn = move_name in TM_COMPAT.get(evo_species, set())
                    if evo_can_learn:
                        tm_alternatives[move_name] = f"Tutor ({tutor['location']})"
                    break

    # Build verdict
    critical_missed = [m for m in missed if m["move"] not in tm_alternatives]

    if not missed:
        summary = f"{pre_species} -> {evo_species}: Safe to evolve FV” no important moves missed"
        verdict = "safe"
    elif not critical_missed:
        alt_list = ", ".join(f"{m['move']} via {tm_alternatives[m['move']]}" for m in missed
                             if m["move"] in tm_alternatives)
        summary = f"{pre_species} -> {evo_species}: Evolve now FV” {alt_list}"
        verdict = "evolve_now"
    else:
        wait_list = ", ".join(f"{m['move']} at Lv{m['level']}" for m in critical_missed[:3])
        summary = f"{pre_species} -> {evo_species}: Wait for {wait_list}"
        verdict = "wait"

    return {
        "pre": pre_species,
        "evo": evo_species,
        "verdict": verdict,
        "summary": summary,
        "missed_moves": missed,
        "tm_alternatives": tm_alternatives,
    }


def format_item_recommendations(recs):
    """Format item recommendations for terminal display."""
    lines = []
    lines.append("")
    lines.append(f"{'=' * 64}")
    lines.append(f"  ITEM RECOMMENDATIONS (Badges: {recs['badge_count']}/8)")
    lines.append(f"{'=' * 64}")

    held = recs["held_items"]
    stones = recs["evolution_stones"]

    if not held and not stones:
        lines.append("")
        lines.append("  No new item recommendations at this point.")
        lines.append(f"{'=' * 64}")
        return "\n".join(lines)

    if stones:
        lines.append("")
        lines.append("--- EVOLUTION STONES (team-relevant) ---")
        for s in stones:
            lines.append(f"  {s['stone']} FV” {s['location']}")
            lines.append(f"    -> {s['reason']}")

    if held:
        lines.append("")
        lines.append("--- HELD ITEMS (accessible now) ---")
        for h in held:
            lines.append(f"  {h['name']} FV” {h['effect']}")
            lines.append(f"    Location: {h['location']}")
            lines.append(f"    Why: {h['reason']}")

    lines.append("")
    lines.append(f"{'=' * 64}")
    return "\n".join(lines)


# â”€â”€â”€ TM & Move Tutor Recommendations â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def recommend_tms_for_boss(party, boss_team, matchups, badge_count, used_tms=None):
    """Recommend TMs/tutors that could flip a risky matchup to safe.

    Args:
        party: list of projected player mons (from smogon_party format)
        boss_team: list of boss mons
        matchups: matchup dict from Smogon calc
        badge_count: current badge count
        used_tms: set of move names already consumed (single-use)

    Returns list of {mon, tm, move, target_boss, reason}
    """
    recs = []
    if used_tms is None:
        used_tms = set()

    # Build available TMs/tutors
    available_moves = {}  # move_name -> source description
    for tm_name, info in TMS.items():
        if info["badge_req"] <= badge_count:
            if info["move"] not in used_tms:
                available_moves[info["move"]] = tm_name
    for tutor in MOVE_TUTORS:
        if tutor["badge_req"] <= badge_count:
            available_moves[tutor["move"]] = f"Tutor: {tutor['location']}"

    if not available_moves:
        return recs

    # For each risky or losing matchup, check if a TM move would help
    for p in party:
        p_species = p["species"]
        p_types = p.get("types", [])
        sp_data = SPECIES_DATA.get(p_species)
        if not sp_data:
            continue

        # Moves this mon already knows (strip pp suffixes like " (15pp)")
        known_moves = set()
        for m in p.get("moves", []):
            clean = m.split(" (")[0] if " (" in m else m
            known_moves.add(clean)

        for b in boss_team:
            b_key = mon_key(b)
            m = matchups.get(p_species, {}).get(b_key)
            if not m:
                continue

            # Only suggest for risky or losing matchups
            if m.get("can_solo_safely"):
                continue

            b_types = b.get("types", [])
            if not b_types:
                continue

            # Check if any available TM move would be super-effective
            for move_name, source in available_moves.items():
                # Skip moves this mon already knows
                if move_name in known_moves:
                    continue
                # Skip moves this species can't learn
                if move_name not in TM_COMPAT.get(p_species, set()):
                    continue
                md = MOVE_DATA.get(move_name)
                if not md or not md[1] or md[1] <= 0:
                    continue  # skip non-damaging
                move_type = md[0]
                eff = get_effectiveness(move_type, b_types)
                if eff <= 1:
                    continue  # not helpful

                # Check that this mon's types would actually use this
                # (don't suggest special moves to physical attackers, etc.)
                reason = f"{move_name} ({move_type}) is {eff:.0f}x vs {b['species']} [{'/'.join(b_types)}]"
                if m.get("can_solo_risky"):
                    reason = f"RISKY->SAFE? {reason}"
                else:
                    reason = f"Coverage: {reason}"

                recs.append({
                    "mon": p_species,
                    "source": source,
                    "move": move_name,
                    "target_boss": b["species"],
                    "effectiveness": eff,
                    "was_risky": bool(m.get("can_solo_risky")),
                    "reason": reason,
                })

    # Deduplicate: keep best per (mon, move) pair
    seen = {}
    for r in recs:
        key = (r["mon"], r["move"])
        if key not in seen or r["effectiveness"] > seen[key]["effectiveness"]:
            seen[key] = r
    deduped = sorted(seen.values(), key=lambda x: (-x["effectiveness"], not x["was_risky"]))

    # Limit to most impactful
    return deduped[:10]


def format_tm_recommendations(recs):
    """Format TM/tutor suggestions as lines to insert into boss analysis."""
    if not recs:
        return []
    lines = ["", "--- TM / MOVE TUTOR SUGGESTIONS ---"]
    for r in recs:
        tag = "RISKY->SAFE?" if r["was_risky"] else "COVERAGE"
        lines.append(f"  [{tag}] Teach {r['mon']} {r['move']} ({r['source']})")
        lines.append(f"    -> {r['reason']}")
    return lines


# â”€â”€â”€ TM Future Value & Resource Economics â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def compute_tm_future_value(current_boss, all_mons, used_tms=None, badge_count=0):
    """Score each available TM's strategic value across ALL remaining bosses.

    For each TM, computes how many future bosses it would create super-effective
    coverage for, weighted by how many mons on the team can learn it and how many
    boss mons it would hit.

    Renewable TMs (Game Corner, Dept Store) get value 0 for scarcity FV”
    their only cost is money, so we recommend them freely.

    Single-use TMs are scored by total future impact:
      For each future boss Ã— each boss mon Ã— each team mon that can learn the TM:
        +3 if the move is 4x SE
        +2 if 2x SE
        +0.5 bonus if the mon's current moveset has no SE coverage for that boss mon

    Returns: dict of {
        tm_key: {
            "move": str,
            "source": str,
            "renewable": bool,
            "future_value": float,      # total future impact score
            "boss_breakdown": {boss_name: float},  # per-boss score
            "best_users": [{species, score}],  # top 3 mons who benefit most
            "peak_boss": str or None,    # boss where this TM is most valuable
            "recommendation": str,       # "USE_NOW" | "SAVE" | "LOW_VALUE" | "RENEWABLE"
        }
    }
    """
    if used_tms is None:
        used_tms = set()

    boss_list = list(BOSSES.keys())
    try:
        current_idx = boss_list.index(current_boss)
    except ValueError:
        current_idx = -1
    future_names = boss_list[current_idx:]  # include current boss

    # Collect all available mons (species â†’ types + current moves)
    mon_info = {}  # species â†’ {types, moves}
    for mon in all_mons:
        if mon.get("is_egg"):
            continue
        sp = mon["species"]
        sp_data = SPECIES_DATA.get(sp)
        if not sp_data:
            continue
        moves = []
        for m in mon.get("moves", []):
            # Strip "(Xpp)" suffix if present
            clean = m.split(" (")[0] if " (" in m else m
            moves.append(clean)
        mon_info[sp] = {"types": sp_data[0], "moves": moves}

    results = {}

    for tm_key, tm_data in TMS.items():
        if tm_data["badge_req"] > badge_count:
            continue
        move_name = tm_data["move"]
        if move_name in used_tms:
            continue
        renewable = tm_data.get("renewable", False)

        md = MOVE_DATA.get(move_name)
        if not md:
            continue
        move_type = md[0]
        move_bp = md[1] if md[1] else 0

        # Skip status moves FV” they don't deal SE damage
        if move_bp == 0:
            continue

        # For renewable TMs, still compute value for recommendations but flag as free
        boss_breakdown = {}  # boss_name â†’ best single-user score for that boss
        user_scores = {}  # species â†’ {boss_name: score}

        for boss_name in future_names:
            boss_data = BOSSES[boss_name]
            ace_level = max(b["level"] for b in boss_data["pokemon"])

            # For each boss, track best score PER USER (mon), not sum of all
            per_user = {}  # species â†’ score at this boss

            for bmon in boss_data["pokemon"]:
                b_types = bmon.get("types", [])
                if not b_types:
                    continue
                is_ace = bmon["level"] == ace_level
                weight = 1.5 if is_ace else 1.0

                eff = get_effectiveness(move_type, b_types)
                if eff <= 1.0:
                    continue  # not SE, no value

                se_score = 3.0 if eff >= 4.0 else 2.0

                for sp, info in mon_info.items():
                    if move_name not in TM_COMPAT.get(sp, set()):
                        continue

                    mon_score = se_score * weight

                    has_coverage = False
                    for existing_move in info["moves"]:
                        emd = MOVE_DATA.get(existing_move)
                        if emd and emd[1] and emd[1] > 0:
                            if get_effectiveness(emd[0], b_types) >= 2.0:
                                has_coverage = True
                                break
                    if not has_coverage:
                        mon_score += 0.5

                    per_user[sp] = per_user.get(sp, 0) + mon_score

            # Best single user's score at this boss
            if per_user:
                best_at_boss = max(per_user.values())
                boss_breakdown[boss_name] = round(best_at_boss, 1)
                for sp, sc in per_user.items():
                    if sp not in user_scores:
                        user_scores[sp] = {}
                    user_scores[sp][boss_name] = sc

        # For single-use TMs: value = best single user's total across all bosses
        # For renewable: value = sum of best-user-per-boss (could teach different mons)
        if renewable:
            total_fv = sum(boss_breakdown.values())
        else:
            # Best user: the one mon whose total across all bosses is highest
            user_totals = {sp: sum(bscores.values()) for sp, bscores in user_scores.items()}
            total_fv = max(user_totals.values()) if user_totals else 0

        # Build best users list
        user_totals = {sp: sum(bscores.values()) for sp, bscores in user_scores.items()}
        best_users = sorted(user_totals.items(), key=lambda x: -x[1])[:3]
        best_users = [{"species": sp, "score": round(sc, 1)} for sp, sc in best_users]

        # Peak boss (where this TM is most valuable)
        peak_boss = max(boss_breakdown, key=boss_breakdown.get) if boss_breakdown else None

        # Recommendation logic
        if renewable:
            recommendation = "RENEWABLE"
        elif total_fv <= 2.0:
            recommendation = "LOW_VALUE"
        else:
            # Is most of the value in the current boss or distributed?
            current_boss_value = boss_breakdown.get(current_boss, 0)
            future_only_value = total_fv - current_boss_value
            if future_only_value > current_boss_value * 1.5 and future_only_value > 4.0:
                recommendation = "SAVE"
            else:
                recommendation = "USE_NOW"

        results[tm_key] = {
            "move": move_name,
            "source": tm_key,
            "location": tm_data["location"],
            "renewable": renewable,
            "future_value": round(total_fv, 1),
            "boss_breakdown": boss_breakdown,
            "best_users": best_users,
            "peak_boss": peak_boss,
            "recommendation": recommendation,
        }

    return results


def recommend_tms_strategic(party, boss_team, matchups, badge_count,
                            current_boss, all_mons, used_tms=None):
    """Enhanced TM recommendations split into HM/Renewable, Single-use, and Tutors.

    Returns dict with:
        hm_renewable: list FV” HMs and renewable TMs helpful for current boss
        single_use: list FV” one-time TMs with best-use analysis
        tutors: list FV” one-time tutors with best-use analysis
    Each entry has: mon, source, move, target_boss, effectiveness, was_risky,
    reason, renewable, future_value, recommendation, peak_boss, category
    """
    # Get immediate boss recommendations (existing logic)
    immediate = recommend_tms_for_boss(party, boss_team, matchups, badge_count, used_tms)

    # Get future value data for all available TMs
    tm_fv = compute_tm_future_value(current_boss, all_mons, used_tms, badge_count)

    # Also compute future value for tutors
    tutor_fv = _compute_tutor_future_value(current_boss, all_mons, badge_count)

    # Enrich each immediate rec with future value context and categorize
    for rec in immediate:
        source = rec["source"]
        is_tutor = source.startswith("Tutor:")

        if is_tutor:
            fv_data = tutor_fv.get(rec["move"])
            rec["renewable"] = False
            rec["category"] = "tutor"
            if fv_data:
                rec["future_value"] = fv_data["future_value"]
                rec["peak_boss"] = fv_data["peak_boss"]
                rec["best_users"] = fv_data.get("best_users", [])
                # Is this boss the best time to use this tutor?
                current_val = fv_data.get("boss_breakdown", {}).get(current_boss, 0)
                peak_val = max(fv_data.get("boss_breakdown", {}).values()) if fv_data.get("boss_breakdown") else 0
                if peak_val > 0 and current_val >= peak_val * 0.8:
                    rec["recommendation"] = "USE_NOW"
                elif peak_val > current_val * 1.5 and peak_val > 3.0:
                    rec["recommendation"] = "SAVE"
                else:
                    rec["recommendation"] = "USE_NOW"
                rec["boss_breakdown"] = fv_data.get("boss_breakdown", {})
            else:
                rec["future_value"] = 0
                rec["recommendation"] = "USE_NOW"
                rec["peak_boss"] = None
                rec["boss_breakdown"] = {}
        else:
            fv_data = tm_fv.get(source)
            if fv_data:
                rec["renewable"] = fv_data["renewable"]
                rec["future_value"] = fv_data["future_value"]
                rec["recommendation"] = fv_data["recommendation"]
                rec["peak_boss"] = fv_data["peak_boss"]
                rec["boss_breakdown"] = fv_data["boss_breakdown"]
            else:
                rec["renewable"] = False
                rec["future_value"] = 0
                rec["recommendation"] = "USE_NOW"
                rec["peak_boss"] = None
                rec["boss_breakdown"] = {}

            # Categorize TMs
            if rec["renewable"]:
                rec["category"] = "hm_renewable"
            else:
                rec["category"] = "single_use"
                # For single-use: is this the best moment?
                current_val = rec["boss_breakdown"].get(current_boss, 0)
                peak_val = max(rec["boss_breakdown"].values()) if rec["boss_breakdown"] else 0
                if peak_val > 0 and current_val >= peak_val * 0.8:
                    rec["recommendation"] = "USE_NOW"
                elif peak_val > current_val * 1.5 and peak_val > 3.0:
                    rec["recommendation"] = "SAVE"

    # Split into categories
    hm_renewable = [r for r in immediate if r.get("category") == "hm_renewable"]
    single_use = [r for r in immediate if r.get("category") == "single_use"]
    tutors = [r for r in immediate if r.get("category") == "tutor"]

    # HM/Renewable: sort by effectiveness (these are just "use if helpful" recs)
    hm_renewable.sort(key=lambda r: (-r["effectiveness"], not r["was_risky"]))

    # Single-use: sort by recommendation priority, then effectiveness
    def sort_single(r):
        rec_order = {"USE_NOW": 0, "LOW_VALUE": 1, "SAVE": 2}
        return (rec_order.get(r.get("recommendation", "USE_NOW"), 9),
                -r["effectiveness"], not r["was_risky"])
    single_use.sort(key=sort_single)

    # Tutors: same sorting as single-use
    tutors.sort(key=sort_single)

    return {
        "hm_renewable": hm_renewable[:10],
        "single_use": single_use[:10],
        "tutors": tutors[:10],
    }


def _compute_tutor_future_value(current_boss, all_mons, badge_count):
    """Compute future value for move tutors across remaining bosses.

    Returns: {move_name: {future_value, peak_boss, boss_breakdown, best_users}}
    """
    boss_list = list(BOSSES.keys())
    try:
        current_idx = boss_list.index(current_boss)
    except ValueError:
        current_idx = -1
    future_names = boss_list[current_idx:]

    mon_info = {}
    for mon in all_mons:
        if mon.get("is_egg"):
            continue
        sp = mon["species"]
        sp_data = SPECIES_DATA.get(sp)
        if not sp_data:
            continue
        moves = [m.split(" (")[0] if " (" in m else m for m in mon.get("moves", [])]
        mon_info[sp] = {"types": sp_data[0], "moves": moves}

    results = {}
    for tutor in MOVE_TUTORS:
        if tutor["badge_req"] > badge_count:
            continue
        move_name = tutor["move"]
        md = MOVE_DATA.get(move_name)
        if not md:
            continue
        move_type = md[0]
        move_bp = md[1] if md[1] else 0
        if move_bp == 0:
            continue

        boss_breakdown = {}
        user_scores = {}
        for boss_name in future_names:
            boss_data = BOSSES[boss_name]
            ace_level = max(b["level"] for b in boss_data["pokemon"])
            per_user = {}
            for bmon in boss_data["pokemon"]:
                b_types = bmon.get("types", [])
                if not b_types:
                    continue
                weight = 1.5 if bmon["level"] == ace_level else 1.0
                eff = get_effectiveness(move_type, b_types)
                if eff <= 1.0:
                    continue
                se_score = 3.0 if eff >= 4.0 else 2.0
                for sp, info in mon_info.items():
                    if move_name not in TM_COMPAT.get(sp, set()):
                        continue
                    mon_score = se_score * weight
                    has_coverage = any(
                        get_effectiveness(MOVE_DATA.get(em, ("", 0))[0], b_types) >= 2.0
                        for em in info["moves"] if MOVE_DATA.get(em) and MOVE_DATA[em][1]
                    )
                    if not has_coverage:
                        mon_score += 0.5
                    per_user[sp] = per_user.get(sp, 0) + mon_score
            if per_user:
                boss_breakdown[boss_name] = round(max(per_user.values()), 1)
                for sp, sc in per_user.items():
                    user_scores.setdefault(sp, {})[boss_name] = sc

        user_totals = {sp: sum(bscores.values()) for sp, bscores in user_scores.items()}
        total_fv = max(user_totals.values()) if user_totals else 0
        best_users = sorted(user_totals.items(), key=lambda x: -x[1])[:3]
        peak_boss = max(boss_breakdown, key=boss_breakdown.get) if boss_breakdown else None

        results[move_name] = {
            "future_value": round(total_fv, 1),
            "peak_boss": peak_boss,
            "boss_breakdown": boss_breakdown,
            "best_users": [{"species": sp, "score": round(sc, 1)} for sp, sc in best_users],
        }
    return results


def evaluate_tm_vs_sack(tm_key, tm_move, tm_target_mon, sack_species,
                        current_boss, all_mons, future_values, used_tms=None,
                        badge_count=0):
    """Compare the value of using a single-use TM vs accepting a sack.

    The core Nuzlocke resource trade-off: is it worth burning a TM to save
    a mon, or is the TM more valuable saved for later?

    Returns dict with:
        tm_value: float  FV” TM's total future value score
        sack_value: float FV” sacked mon's future value score
        verdict: "USE_TM" | "ACCEPT_SACK" | "CLOSE_CALL"
        reasoning: str
    """
    tm_fv_data = compute_tm_future_value(current_boss, all_mons, used_tms, badge_count)
    tm_info = tm_fv_data.get(tm_key, {})
    tm_total_fv = tm_info.get("future_value", 0)

    sack_fv = future_values.get(sack_species, {}).get("total", 0)

    # The TM's value if used NOW = future_value minus the value it provides for THIS boss only
    # Because we're using it for this boss, we "consume" its current-boss value
    current_boss_tm_value = tm_info.get("boss_breakdown", {}).get(current_boss, 0)
    tm_remaining_fv = tm_total_fv - current_boss_tm_value

    # Decision: if the sacked mon's future value > TM's remaining future value,
    # it's better to use the TM and keep the mon alive
    margin = sack_fv - tm_remaining_fv

    if margin > 3.0:
        verdict = "USE_TM"
        reasoning = (f"{sack_species} (FV {sack_fv:.0f}) is worth more than saving "
                     f"{tm_key} (remaining FV {tm_remaining_fv:.0f}). Use the TM.")
    elif margin < -3.0:
        verdict = "ACCEPT_SACK"
        reasoning = (f"{tm_key} (remaining FV {tm_remaining_fv:.0f}) is worth more than "
                     f"{sack_species} (FV {sack_fv:.0f}). Save the TM, accept the sack.")
    else:
        verdict = "CLOSE_CALL"
        reasoning = (f"Close trade-off: {sack_species} FV={sack_fv:.0f} vs "
                     f"{tm_key} remaining FV={tm_remaining_fv:.0f}. "
                     f"Consider other factors (team comp, upcoming catches).")

    return {
        "tm_key": tm_key,
        "tm_move": tm_move,
        "tm_future_value": round(tm_total_fv, 1),
        "tm_remaining_value": round(tm_remaining_fv, 1),
        "tm_current_boss_value": round(current_boss_tm_value, 1),
        "sack_species": sack_species,
        "sack_future_value": round(sack_fv, 1),
        "verdict": verdict,
        "reasoning": reasoning,
        "renewable": tm_info.get("renewable", False),
        "peak_boss": tm_info.get("peak_boss"),
    }


# â”€â”€â”€ Evolution Tracker â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def check_pending_evolutions(party, badge_count):
    """Check party for pending evolutions (level, stone).

    Returns list of {species, method, target, detail}.
    """
    pending = []

    for mon in party:
        if mon.get("is_egg"):
            continue
        sp = mon["species"]
        level = mon.get("level", 0)

        # Level evolutions
        if sp in LEVEL_EVOLUTIONS:
            evo_name, evo_lvl = LEVEL_EVOLUTIONS[sp]
            if evo_lvl != 999 and level >= evo_lvl:
                pending.append({
                    "species": sp,
                    "method": "level",
                    "target": evo_name,
                    "detail": f"Already at Lv.{level} (needs {evo_lvl})",
                })
            elif evo_lvl != 999:
                gap = evo_lvl - level
                if gap <= 5:
                    pending.append({
                        "species": sp,
                        "method": "level_soon",
                        "target": evo_name,
                        "detail": f"Lv.{level} -> evolves at Lv.{evo_lvl} ({gap} levels away)",
                    })

        # Stone evolutions
        for stone_name, stone_info in EVOLUTION_STONES.items():
            if sp in stone_info["evolves"]:
                evo_name = stone_info["evolves"][sp]
                available = any(
                    loc["badge_req"] <= badge_count
                    for loc in stone_info["locations"]
                )
                if available:
                    pending.append({
                        "species": sp,
                        "method": "stone",
                        "target": evo_name,
                        "detail": f"Use {stone_name} (available now)",
                    })
                else:
                    min_badge = min(loc["badge_req"] for loc in stone_info["locations"])
                    pending.append({
                        "species": sp,
                        "method": "stone_later",
                        "target": evo_name,
                        "detail": f"Needs {stone_name} ({min_badge} badges)",
                    })

    return pending
