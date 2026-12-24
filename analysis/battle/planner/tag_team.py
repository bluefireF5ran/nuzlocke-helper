"""Tag-team, pivot, and doubles battle strategies.

Handles chip-then-finish patterns, pivot bait-and-switch, and doubles planning.
"""

import math

from core.boss_team import boss_key as make_boss_key
from analysis.battle.matchup import (
    get_matchup, has_leech_seed, get_hp, chip_info,
)


# ─── Tag-team & pivot strategies ─────────────────────────────────────────────

def try_safe_tag_team(matchups, party, b_species, b_level, current, hp_remaining):
    """Try tag-team where the chipper survives (safe chip turns then switch)."""
    cur_hp = hp_remaining.get(current, 0)
    if cur_hp <= 0:
        return None
    m_a = get_matchup(matchups, current, b_species, b_level)
    if not m_a or not m_a.get("best_outgoing"):
        return None
    out_min = m_a["best_outgoing"]["damage_range"][0]
    out_max = m_a["best_outgoing"]["damage_range"][1]
    if out_min <= 0 and not has_leech_seed(m_a):
        return None
    in_max = m_a["worst_incoming"]["damage_range"][1] if m_a.get("worst_incoming") else 0
    boss_hp = m_a.get("boss_hp", 9999)
    leech_dmg = boss_hp // 8 if has_leech_seed(m_a) else 0

    if in_max > 0:
        safe_chip = max(0, (cur_hp - 1) // in_max)
        if not m_a["player_faster"] and safe_chip > 0:
            safe_chip -= 1
    else:
        safe_chip = 99

    if safe_chip <= 0:
        return None

    best = None
    best_hp_after = -1
    for chip_n in range(1, min(safe_chip, 4) + 1):
        chip_worst = chip_n * out_min + chip_n * leech_dmg
        chip_best = chip_n * out_max + chip_n * leech_dmg
        remaining_worst = boss_hp - chip_worst
        remaining_best = boss_hp - chip_best
        if remaining_worst <= 0:
            break
        chip_dmg_taken = chip_n * in_max
        cur_hp_after = cur_hp - chip_dmg_taken
        if cur_hp_after <= 0:
            break

        for p in party:
            p_sp = p["species"]
            if p_sp == current:
                continue
            p_hp = hp_remaining.get(p_sp, 0)
            if p_hp <= 0:
                continue
            m_b = get_matchup(matchups, p_sp, b_species, b_level)
            if not m_b or not m_b.get("best_outgoing"):
                continue
            b_out_min = m_b["best_outgoing"]["damage_range"][0]
            if b_out_min <= 0:
                continue
            b_out_max = m_b["best_outgoing"]["damage_range"][1]
            b_in_max = m_b["worst_incoming"]["damage_range"][1] if m_b.get("worst_incoming") else 0
            b_in_min = m_b["worst_incoming"]["damage_range"][0] if m_b.get("worst_incoming") else 0
            sw_max = m_b.get("switch_in_damage", [0, 0])[1]
            sw_min = m_b.get("switch_in_damage", [0, 0])[0]
            faster = m_b["player_faster"]
            f_leech = leech_dmg
            eff_out_min = b_out_min + f_leech
            eff_out_max = b_out_max + f_leech
            turns_worst = math.ceil(remaining_worst / max(1, eff_out_min))
            hits = max(0, turns_worst - 1) if faster else turns_worst
            total_dmg_worst = sw_max + hits * b_in_max
            turns_best = math.ceil(max(1, remaining_best) / max(1, eff_out_max))
            hits_b = max(0, turns_best - 1) if faster else turns_best
            total_dmg_best = sw_min + hits_b * b_in_min
            hp_after_worst = p_hp - total_dmg_worst
            hp_after_best = p_hp - total_dmg_best
            if hp_after_worst > 0 and hp_after_worst > best_hp_after:
                best = {
                    "chip_mon": current,
                    "chip_matchup": m_a,
                    "chip_hits": chip_n,
                    "chip_damage": [chip_worst, chip_best],
                    "chip_dies": False,
                    "chip_hp_after": cur_hp_after,
                    "finish_mon": p_sp,
                    "finish_matchup": m_b,
                    "finish_turns": turns_worst,
                    "finish_switch_dmg": m_b.get("switch_in_damage", [0, 0]),
                    "finish_hp_after": [max(0, hp_after_worst), max(0, hp_after_best)],
                    "boss_hp": boss_hp,
                    "boss_remaining": [max(0, remaining_worst), max(0, remaining_best)],
                }
                best_hp_after = hp_after_worst
    return best



def try_tag_team(matchups, party, b_species, b_level, current, hp_remaining):
    m_a = get_matchup(matchups, current, b_species, b_level)
    chip_worst, chip_best, chip_hits, a_dies = chip_info(m_a, hp_remaining.get(current, 0))
    if chip_worst <= 0:
        return None
    boss_hp = m_a.get("boss_hp", 9999) if m_a else 9999
    remaining_worst = boss_hp - chip_worst
    remaining_best = boss_hp - chip_best
    if remaining_worst <= 0:
        return None

    # Compute actual chip-mon HP after chip phase.
    # chip_info's "dies" means "can't solo the boss", NOT "will die during chip".
    # A slower mon chips for (turns_alive-1) hits and switches out before the death
    # turn, so it may survive even though chip_info says dies=True.
    c_hp_start = hp_remaining.get(current, 0)
    in_max_a = m_a["worst_incoming"]["damage_range"][1] if m_a.get("worst_incoming") else 0
    in_min_a = m_a["worst_incoming"]["damage_range"][0] if m_a.get("worst_incoming") else 0
    chip_hp_after_worst = c_hp_start - chip_hits * in_max_a
    chip_hp_after_best = c_hp_start - chip_hits * in_min_a
    actual_chip_dies = chip_hp_after_worst <= 0

    best = None
    best_hp_after = -1
    for p in party:
        p_sp = p["species"]
        if p_sp == current:
            continue
        p_hp = hp_remaining.get(p_sp, 0)
        if p_hp <= 0:
            continue
        m_b = get_matchup(matchups, p_sp, b_species, b_level)
        if not m_b or not m_b.get("best_outgoing"):
            continue
        b_out_min, b_out_max = m_b["best_outgoing"]["damage_range"]
        if b_out_min <= 0:
            continue
        b_in_max = m_b["worst_incoming"]["damage_range"][1] if m_b.get("worst_incoming") else 0
        b_in_min = m_b["worst_incoming"]["damage_range"][0] if m_b.get("worst_incoming") else 0
        sw_max = m_b.get("switch_in_damage", [0, 0])[1]
        sw_min = m_b.get("switch_in_damage", [0, 0])[0]
        faster = m_b["player_faster"]
        turns_worst = math.ceil(remaining_worst / max(1, b_out_min))
        hits_taken = max(0, turns_worst - 1) if faster else turns_worst
        total_dmg_worst = sw_max + hits_taken * b_in_max
        turns_best = math.ceil(max(1, remaining_best) / max(1, b_out_max))
        hits_taken_b = max(0, turns_best - 1) if faster else turns_best
        total_dmg_best = sw_min + hits_taken_b * b_in_min
        hp_after_worst = p_hp - total_dmg_worst
        hp_after_best = p_hp - total_dmg_best
        if hp_after_worst > 0 and hp_after_worst > best_hp_after:
            best = {
                "chip_mon": current,
                "chip_matchup": m_a,
                "chip_hits": chip_hits,
                "chip_damage": [chip_worst, chip_best],
                "chip_dies": actual_chip_dies,
                "chip_hp_after": max(0, chip_hp_after_worst),
                "chip_hp_after_range": [max(0, chip_hp_after_worst), max(0, chip_hp_after_best)],
                "finish_mon": p_sp,
                "finish_matchup": m_b,
                "finish_turns": turns_worst,
                "finish_switch_dmg": m_b.get("switch_in_damage", [0, 0]),
                "finish_hp_after": [max(0, hp_after_worst), max(0, hp_after_best)],
                "boss_hp": boss_hp,
                "boss_remaining": [max(0, remaining_worst), max(0, remaining_best)],
            }
            best_hp_after = hp_after_worst
    return best



def find_pivot(matchups, pivot_damage, party, b_species, b_level, current,
               hp_remaining, fighter_species):
    boss_key = make_boss_key(b_species, b_level)
    pd = pivot_damage.get(boss_key, {})
    if not pd:
        return None

    current_m = get_matchup(matchups, current, b_species, b_level)
    if not current_m or not current_m.get("worst_incoming"):
        return None
    boss_move_vs_current = current_m["worst_incoming"]["move"]

    direct_dmg_on_fighter = pd.get(boss_move_vs_current, {}).get(fighter_species)
    if not direct_dmg_on_fighter:
        return None

    best_pivot = None
    best_saved_hp = 0

    for p in party:
        bait = p["species"]
        if bait == fighter_species or bait == current:
            continue
        bait_hp = hp_remaining.get(bait, 0)
        if bait_hp <= 0:
            continue

        bait_takes = pd.get(boss_move_vs_current, {}).get(bait)
        if not bait_takes:
            continue
        bait_hp_after = bait_hp - bait_takes[1]
        if bait_hp_after <= 0:
            continue

        bait_m = get_matchup(matchups, bait, b_species, b_level)
        if not bait_m or not bait_m.get("worst_incoming"):
            continue
        boss_move_vs_bait = bait_m["worst_incoming"]["move"]

        pivot_dmg_on_fighter = pd.get(boss_move_vs_bait, {}).get(fighter_species)
        if not pivot_dmg_on_fighter:
            continue

        saved = direct_dmg_on_fighter[1] - pivot_dmg_on_fighter[1]
        if saved <= 0:
            continue

        if saved > best_saved_hp:
            best_saved_hp = saved
            best_pivot = {
                "bait_mon": bait,
                "bait_takes_move": boss_move_vs_current,
                "bait_takes_dmg": bait_takes,
                "bait_hp_before": bait_hp,
                "bait_hp_after": max(0, bait_hp_after),
                "boss_move_vs_bait": boss_move_vs_bait,
                "fighter_mon": fighter_species,
                "pivot_switch_dmg": pivot_dmg_on_fighter,
                "direct_switch_dmg": direct_dmg_on_fighter,
                "hp_saved": saved,
            }

    return best_pivot



# ─── Doubles planning ─────────────────────────────────────────────────────────

def _plan_doubles(party, boss_team, matchups, pivot_damage):
    """Plan for double battles: select the best lead pair and simulate.

    In doubles, 2 player mons face 2 boss mons simultaneously.
    Each player mon targets one boss mon per turn.
    """
    if len(party) < 2:
        return []

    plans = []
    # Try all 2-mon lead pairs
    for i in range(len(party)):
        for j in range(i + 1, len(party)):
            plan = _simulate_doubles(party, boss_team, matchups, party[i], party[j])
            if plan:
                plans.append(plan)
            # Also try reversed target assignment
            plan2 = _simulate_doubles(party, boss_team, matchups, party[j], party[i])
            if plan2:
                plans.append(plan2)

    return plans


def _simulate_doubles(party, boss_team, matchups, lead_a, lead_b):
    """Simulate a doubles fight with lead_a targeting boss[0] and lead_b targeting boss[1].

    After KOing a target, the player mon redirects to the remaining boss.
    After a player mon faints, a replacement is sent from the bench.
    """
    hp_pool = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_risk = 0

    # Active player mons and their targets
    active = [
        {"species": lead_a["species"], "target_idx": 0},
        {"species": lead_b["species"], "target_idx": 1},
    ]
    bench = [p["species"] for p in party
             if p["species"] not in (lead_a["species"], lead_b["species"])]
    remaining = list(boss_team)  # bosses still alive

    turn = 0
    while remaining and any(hp_pool.get(a["species"], 0) > 0 for a in active):
        turn += 1
        if turn > 50:
            break

        for slot in active:
            sp = slot["species"]
            p_hp = hp_pool.get(sp, 0)
            if p_hp <= 0:
                continue

            # Clamp target index
            if slot["target_idx"] >= len(remaining):
                slot["target_idx"] = 0
            if not remaining:
                break

            boss = remaining[slot["target_idx"]]
            b_species = boss["species"]
            b_level = boss["level"]
            m = get_matchup(matchups, sp, b_species, b_level)

            if not m or not m.get("best_outgoing"):
                # Can't do anything — record and skip
                continue

            boss_hp = m.get("boss_hp", 9999)

            # Player attacks boss
            out_min = m["best_outgoing"]["damage_range"][0]
            can_ko = out_min >= boss_hp

            # Boss attacks player (worst case)
            in_max = m["worst_incoming"]["damage_range"][1] if m.get("worst_incoming") else 0

            faster = m["player_faster"]

            if faster:
                # Player hits first
                if can_ko:
                    steps.append({
                        "player": sp,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "doubles_ko",
                        "move": m["best_outgoing"]["move"],
                        "turn": turn,
                        "safe": True,
                        "desc": m["best_outgoing"]["desc"],
                    })
                    remaining.pop(slot["target_idx"])
                    # Redirect other active mon's target if needed
                    for other in active:
                        if other is not slot and other["target_idx"] >= len(remaining):
                            other["target_idx"] = max(0, len(remaining) - 1)
                    continue
                else:
                    hp_after = p_hp - in_max
                    hp_pool[sp] = max(0, hp_after)
                    total_hp_lost += max(0, p_hp - hp_after)
                    if hp_after <= 0:
                        deaths += 1
                        max_risk = 100
                        steps.append({
                            "player": sp,
                            "boss": f"{b_species} Lv{b_level}",
                            "action": "doubles_fight (DEATH)",
                            "move": m["best_outgoing"]["move"],
                            "turn": turn,
                            "safe": False,
                            "desc": m["best_outgoing"]["desc"],
                            "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
                        })
                    else:
                        steps.append({
                            "player": sp,
                            "boss": f"{b_species} Lv{b_level}",
                            "action": "doubles_fight",
                            "move": m["best_outgoing"]["move"],
                            "turn": turn,
                            "hp_after": hp_after,
                            "safe": True,
                            "desc": m["best_outgoing"]["desc"],
                            "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
                        })
            else:
                # Boss hits first
                hp_after = p_hp - in_max
                hp_pool[sp] = max(0, hp_after)
                total_hp_lost += max(0, p_hp - hp_after)
                if hp_after <= 0:
                    deaths += 1
                    max_risk = 100
                    steps.append({
                        "player": sp,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "doubles_fight (DEATH)",
                        "move": m["best_outgoing"]["move"],
                        "turn": turn,
                        "safe": False,
                        "desc": m["best_outgoing"]["desc"],
                        "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
                    })
                else:
                    steps.append({
                        "player": sp,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "doubles_fight",
                        "move": m["best_outgoing"]["move"],
                        "turn": turn,
                        "hp_after": hp_after,
                        "safe": True,
                        "desc": m["best_outgoing"]["desc"],
                        "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
                    })

        # Replace fainted active mons from bench
        for slot in active:
            if hp_pool.get(slot["species"], 0) <= 0 and bench:
                replacement = bench.pop(0)
                slot["species"] = replacement
                # Target the first remaining boss
                slot["target_idx"] = 0

        # Check if all player mons are fainted
        all_fainted = all(hp_pool.get(a["species"], 0) <= 0 for a in active) and not bench
        if all_fainted:
            break

    return {
        "lead": f"{lead_a['species']} + {lead_b['species']}",
        "doubles": True,
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_risk,
    }

