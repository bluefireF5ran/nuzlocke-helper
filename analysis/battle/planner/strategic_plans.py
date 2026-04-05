"""Strategic plan generation and simulation.

Generates status-lead, screen-lead, debuff-pivot, chip-lead,
status-loop, and levelup-edge plan variants with full simulation.
"""

import math

from analysis.battle.matchup import (
    get_matchup, can_handle, can_handle_risky, hp_after_fight, get_hp,
)
from core.game_data import MOVE_EFFECTS
from core.gen_mechanics import GEN
from analysis.battle.planner.plan_helpers import (
    get_non_damage_moves as _get_non_damage_moves,
    has_useful_status as _has_useful_status,
    has_useful_screen as _has_useful_screen,
    has_useful_debuff as _has_useful_debuff,
    xp_from_defeat as _xp_from_defeat,
    would_level_up as _would_level_up,
    status_damage_discount as _status_damage_discount,
    confusion_damage_discount as _confusion_damage_discount,
    get_move_confuse_chance as _get_move_confuse_chance,
    debuff_damage_discount as _debuff_damage_discount,
    calc_secondary_effect_value as _calc_secondary_effect_value,
    ai_next_boss as _ai_next_boss,
    SLEEP_MOVE_ACCURACY as _SLEEP_MOVE_ACCURACY,
)
from analysis.battle.planner.greedy_planner import _greedy_switch


# ── Strategic plan generation ────────────────────────────────────────────────

def _generate_strategic_plans(party, boss_team, matchups, pivot_damage):
    """Generate status-lead, screen-lead, and setup-sweep plan variants.

    These plans try non-damage strategies before the main fight to reduce
    deaths and total HP lost.
    """
    if len(party) < 2:
        return []

    plans = []
    # Pre-compute non-damage moves for each party member
    move_cache = {}
    for p in party:
        sp = p["species"]
        move_cache[sp] = _get_non_damage_moves(matchups, sp)

    # Identify the first boss (ace) — the most dangerous opponent
    first_boss = boss_team[0] if boss_team else None
    if not first_boss:
        return plans

    fb_species = first_boss["species"]
    fb_level = first_boss["level"]
    fb_types = first_boss.get("types", [])

    # ── Status lead plans ────────────────────────────────────────────
    for p_idx, p in enumerate(party):
        sp = p["species"]
        status_move = _has_useful_status(move_cache[sp], fb_types)
        if not status_move:
            continue
        # Check if status user survives at least 1 turn vs the first boss
        m_vs_boss = get_matchup(matchups, sp, fb_species, fb_level)
        if not m_vs_boss:
            continue
        status_hp = get_hp(matchups, sp)
        if status_hp <= 0:
            continue
        worst_in = m_vs_boss.get("worst_incoming")
        boss_dmg = worst_in["damage_range"][1] if worst_in else 0
        if boss_dmg >= status_hp:
            continue  # OHKO'd, can't use status

        # Now find the best fighter to switch to after status
        for f_idx, f in enumerate(party):
            if f_idx == p_idx:
                continue
            fp = f["species"]
            f_m = get_matchup(matchups, fp, fb_species, fb_level)
            if not f_m or not f_m.get("best_outgoing"):
                continue
            f_hp = get_hp(matchups, fp)
            if f_hp <= 0:
                continue
            # Fighter must be able to handle boss (even risky)
            switch_dmg = f_m.get("switch_in_damage", [0, 0])
            f_hp_after_switch = f_hp - switch_dmg[1]
            if f_hp_after_switch <= 0:
                continue
            if not (can_handle(f_m, f_hp, is_switch=True)
                    or can_handle_risky(f_m, f_hp, is_switch=True)):
                continue

            plan = _simulate_status_lead_plan(
                party, boss_team, matchups, pivot_damage,
                p_idx, f_idx, status_move
            )
            if plan:
                plans.append(plan)

    # ── Screen lead plans ────────────────────────────────────────────
    for p_idx, p in enumerate(party):
        sp = p["species"]
        m_vs_boss = get_matchup(matchups, sp, fb_species, fb_level)
        if not m_vs_boss:
            continue
        screen_move = _has_useful_screen(move_cache[sp], m_vs_boss)
        if not screen_move:
            continue
        # Screen user must survive 1 turn
        screen_hp = get_hp(matchups, sp)
        if screen_hp <= 0:
            continue
        worst_in = m_vs_boss.get("worst_incoming")
        boss_dmg = worst_in["damage_range"][1] if worst_in else 0
        if boss_dmg >= screen_hp:
            continue

        for f_idx, f in enumerate(party):
            if f_idx == p_idx:
                continue
            fp = f["species"]
            f_m = get_matchup(matchups, fp, fb_species, fb_level)
            if not f_m or not f_m.get("best_outgoing"):
                continue
            f_hp = get_hp(matchups, fp)
            if f_hp <= 0:
                continue
            if not (can_handle(f_m, f_hp, is_switch=True)
                    or can_handle_risky(f_m, f_hp, is_switch=True)):
                continue

            plan = _simulate_screen_lead_plan(
                party, boss_team, matchups, pivot_damage,
                p_idx, f_idx, screen_move
            )
            if plan:
                plans.append(plan)

    # ── Debuff-pivot plans ────────────────────────────────────────────
    # Pattern: solo_mon handles boss1 → stays in to debuff boss2 → pivot to fighter
    if len(boss_team) >= 2:
        second_boss = boss_team[1]
        sb_species = second_boss["species"]
        sb_level = second_boss["level"]

        for d_idx, d in enumerate(party):
            sp = d["species"]
            m_vs_boss2 = get_matchup(matchups, sp, sb_species, sb_level)
            if not m_vs_boss2:
                continue
            debuff_move = _has_useful_debuff(move_cache[sp], m_vs_boss2)
            if not debuff_move:
                continue
            # Debuff mon must survive 1 turn vs boss2
            d_hp = get_hp(matchups, sp)
            if d_hp <= 0:
                continue
            worst_in = m_vs_boss2.get("worst_incoming")
            boss2_dmg = worst_in["damage_range"][1] if worst_in else 0
            if boss2_dmg >= d_hp:
                continue  # OHKO'd, can't use debuff

            # Check debuff discount is meaningful
            discount = _debuff_damage_discount(debuff_move, m_vs_boss2)
            if discount >= 0.80:
                continue  # Debuff isn't impactful enough

            # Find solo candidates for boss1
            for s_idx, s in enumerate(party):
                s_sp = s["species"]
                m_vs_boss1 = get_matchup(matchups, s_sp, fb_species, fb_level)
                if not m_vs_boss1 or not m_vs_boss1.get("best_outgoing"):
                    continue
                s_hp = get_hp(matchups, s_sp)
                if s_hp <= 0:
                    continue
                if not can_handle(m_vs_boss1, s_hp, is_switch=False):
                    continue

                # If solo and debuff are the same mon, check HP left after boss1
                if s_idx == d_idx:
                    hp_after_b1 = hp_after_fight(m_vs_boss1, s_hp,
                                                  is_switch=False, worst_case=True)
                    if hp_after_b1 <= 0:
                        continue  # Won't survive to debuff
                    if hp_after_b1 <= boss2_dmg:
                        continue  # Won't survive debuff turn vs boss2

                # Find fighter candidates for boss2
                for f_idx, f in enumerate(party):
                    if f_idx == s_idx and f_idx == d_idx:
                        continue  # All three can't be the same
                    fp = f["species"]
                    f_m = get_matchup(matchups, fp, sb_species, sb_level)
                    if not f_m or not f_m.get("best_outgoing"):
                        continue
                    f_hp = get_hp(matchups, fp)
                    if f_hp <= 0:
                        continue
                    # Fighter must handle boss2 (even risky) with debuff
                    switch_dmg = f_m.get("switch_in_damage", [0, 0])
                    f_hp_after_switch = f_hp - switch_dmg[1]
                    if f_hp_after_switch <= 0:
                        continue
                    if not (can_handle(f_m, f_hp, is_switch=True)
                            or can_handle_risky(f_m, f_hp, is_switch=True)):
                        continue

                    plan = _simulate_debuff_pivot_plan(
                        party, boss_team, matchups, pivot_damage,
                        s_idx, d_idx, f_idx, debuff_move
                    )
                    if plan:
                        plans.append(plan)

    # ── Chip-lead plans ──────────────────────────────────────────────
    # Pattern: weak mon chips boss1 over N turns (with secondary effects
    # like poison), then pivots to sweeper who finishes weakened boss1
    # and solos remaining bosses.
    for c_idx, c in enumerate(party):
        sp = c["species"]
        m_vs_boss = get_matchup(matchups, sp, fb_species, fb_level)
        if not m_vs_boss or not m_vs_boss.get("best_outgoing"):
            continue
        chip_hp = get_hp(matchups, sp)
        if chip_hp <= 0:
            continue

        # Chip mon must NOT be able to solo safely (normal plans handle that)
        if can_handle(m_vs_boss, chip_hp, is_switch=False):
            continue

        # Must survive at least 2 turns vs boss
        worst_in = m_vs_boss.get("worst_incoming")
        boss_dmg = worst_in["damage_range"][1] if worst_in else 0
        if boss_dmg <= 0:
            continue  # Immune — use normal plan
        turns_alive = max(0, (chip_hp - 1) // boss_dmg)
        if turns_alive < 2:
            continue

        # Must deal some damage
        out_avg = sum(m_vs_boss["best_outgoing"]["damage_range"]) / 2
        if out_avg <= 0:
            continue

        # Check for secondary effect on best outgoing move
        chip_move_name = m_vs_boss["best_outgoing"]["move"]
        boss_hp_est = m_vs_boss.get("boss_hp", 9999)
        sec_dmg, sec_prob = _calc_secondary_effect_value(
            chip_move_name, turns_alive, boss_hp_est)

        # Total expected chip damage (raw hits + secondary effects)
        total_chip = out_avg * turns_alive + sec_dmg
        if boss_hp_est <= 0:
            continue

        # Chip must deal at least 20% of boss HP to be worth the pivot
        if total_chip / boss_hp_est < 0.20:
            continue

        # For each potential sweeper that can handle boss1 from full
        for s_idx, s in enumerate(party):
            if s_idx == c_idx:
                continue
            sweep_sp = s["species"]
            s_m = get_matchup(matchups, sweep_sp, fb_species, fb_level)
            if not s_m or not s_m.get("best_outgoing"):
                continue
            s_hp = get_hp(matchups, sweep_sp)
            if s_hp <= 0:
                continue
            # Sweeper must be able to handle boss (even risky) from full HP
            if not (can_handle(s_m, s_hp, is_switch=True)
                    or can_handle_risky(s_m, s_hp, is_switch=True)):
                continue

            plan = _simulate_chip_lead_plan(
                party, boss_team, matchups, pivot_damage,
                c_idx, s_idx, turns_alive, sec_dmg, sec_prob,
            )
            if plan:
                plans.append(plan)

    # ── Status-loop plans ──────────────────────────────────────────────
    # Pattern: Mon with sleep move stays in and loops sleep/attack vs boss
    for s_idx, s in enumerate(party):
        sp = s["species"]
        status_move = _has_useful_status(move_cache[sp], fb_types)
        if not status_move or status_move.get("effect") != "sleep":
            continue

        # Check if this mon has a damaging move too
        m_vs_boss = get_matchup(matchups, sp, fb_species, fb_level)
        if not m_vs_boss or not m_vs_boss.get("best_outgoing"):
            continue
        if m_vs_boss["best_outgoing"]["damage_range"][1] <= 0:
            continue

        # Status mon must survive at least 1 turn vs first boss
        s_hp = get_hp(matchups, sp)
        if s_hp <= 0:
            continue
        worst_in = m_vs_boss.get("worst_incoming")
        boss_dmg = worst_in["damage_range"][1] if worst_in else 0
        if boss_dmg >= s_hp:
            continue  # OHKO'd, can't start loop

        # Generate status loop plan for each boss position
        for bi in range(len(boss_team)):
            plan = _simulate_status_loop_plan(
                party, boss_team, matchups, pivot_damage,
                s_idx, status_move, target_boss_idx=bi)
            if plan:
                plans.append(plan)

    # ── Level-up edge plans ──────────────────────────────────────────
    # Pattern: Mon defeats boss N, levels up (edged to 1 XP below cap),
    # learns useful move, uses it on boss N+1
    if len(boss_team) >= 2:
        for e_idx, e in enumerate(party):
            sp = e["species"]
            e_level = e.get("level", 50)

            for boss_n in range(len(boss_team) - 1):  # Can't level from last boss
                boss = boss_team[boss_n]
                next_boss = boss_team[boss_n + 1]

                # Calculate XP from defeating this boss
                xp = _xp_from_defeat(boss["species"], boss["level"])
                if xp <= 0:
                    continue

                # Check if it causes a level-up with new moves (edging assumption)
                did_level, new_level, new_moves = _would_level_up(sp, e_level, xp)
                if not did_level or not new_moves:
                    continue

                # Check if any new move is a useful status move vs next boss
                nb_types = next_boss.get("types", [])
                for _, move_name in new_moves:
                    move_info = MOVE_EFFECTS.get(move_name)
                    if not move_info:
                        continue
                    cat = move_info.get("category", "")
                    if cat != "status":
                        continue
                    # Build a minimal status dict for _has_useful_status
                    fake_moves = {"status": [{"name": move_name, **move_info}],
                                  "setup": [], "screen": [], "debuff": []}
                    status_move = _has_useful_status(fake_moves, nb_types)
                    if status_move:
                        plan = _simulate_levelup_edge_plan(
                            party, boss_team, matchups, pivot_damage,
                            e_idx, boss_n, new_level, status_move, new_moves)
                        if plan:
                            plans.append(plan)
                        break  # Only need one useful move per boss_n

    return plans



def _simulate_status_lead_plan(party, boss_team, matchups, pivot_damage,
                               status_idx, fighter_idx, status_move):
    """Simulate a plan where status_idx leads with a status move, then
    fighter_idx switches in to fight the boss."""
    if not boss_team:
        return None
    hp_remaining = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_death_risk = 0

    status_mon = party[status_idx]["species"]
    fighter_mon = party[fighter_idx]["species"]

    remaining_bosses = list(boss_team)
    boss = remaining_bosses.pop(0)
    b_species = boss["species"]
    b_level = boss["level"]

    # Status mon leads: takes 1 hit while applying status
    m_status = get_matchup(matchups, status_mon, b_species, b_level)
    if not m_status:
        return None
    worst_in = m_status.get("worst_incoming")
    status_dmg_taken = worst_in["damage_range"][1] if worst_in else 0
    status_hp = hp_remaining[status_mon]
    hp_after_status = status_hp - status_dmg_taken
    if hp_after_status <= 0:
        return None  # Status mon dies before applying

    hp_remaining[status_mon] = hp_after_status
    total_hp_lost += status_dmg_taken

    status_effect = status_move.get("effect", "status")
    steps.append({
        "player": status_mon,
        "boss": f"{b_species} Lv{b_level}",
        "action": f"status_lead ({status_move['name']})",
        "move": status_move["name"],
        "turns": 1,
        "hp_after": [hp_after_status, hp_after_status],
        "safe": True,
        "desc": f"Apply {status_effect} with {status_move['name']}",
        "boss_move_desc": worst_in["desc"] if worst_in else "",
    })

    # Switch to fighter
    f_m = get_matchup(matchups, fighter_mon, b_species, b_level)
    if not f_m or not f_m.get("best_outgoing"):
        return None

    switch_dmg = f_m.get("switch_in_damage", [0, 0])
    steps.append({
        "player": fighter_mon,
        "boss": f"{b_species} Lv{b_level}",
        "action": "switch",
        "switch_damage": switch_dmg,
    })

    f_hp = hp_remaining[fighter_mon]
    # Estimate fight outcome with status applied
    # Sleep: boss loses ~2 turns on average, paralysis: ~25% skip + slower
    turns_est = f_m.get("turns_to_ko_boss", [1, 2])[1] if f_m.get("turns_to_ko_boss") else None
    discount = _status_damage_discount(status_effect, f_m, turns_est)
    hp_worst = hp_after_fight(f_m, f_hp, is_switch=True, worst_case=True)
    hp_best = hp_after_fight(f_m, f_hp, is_switch=True, worst_case=False)

    # With status, boss deals less total damage
    normal_loss = f_hp - hp_worst
    adjusted_loss = int(normal_loss * discount)
    hp_worst_adj = max(0, f_hp - switch_dmg[1] - adjusted_loss)
    hp_best_adj = max(0, f_hp - switch_dmg[0] - int((f_hp - hp_best) * discount))

    lost = f_hp - hp_worst_adj
    total_hp_lost += max(0, lost)
    hp_remaining[fighter_mon] = hp_worst_adj

    is_safe = hp_worst_adj > 0 or can_handle(f_m, f_hp, is_switch=True)
    if not is_safe and not can_handle_risky(f_m, f_hp, is_switch=True):
        deaths += 1
        max_death_risk = 100
    elif not is_safe:
        max_death_risk = max(max_death_risk, 30)  # Lower risk with status

    steps.append({
        "player": fighter_mon,
        "boss": f"{b_species} Lv{b_level}",
        "action": f"fight (after {status_effect})",
        "move": f_m["best_outgoing"]["move"],
        "turns": f_m["turns_to_ko_boss"][1],
        "hp_after": [hp_worst_adj, hp_best_adj],
        "safe": is_safe,
        "desc": f_m["best_outgoing"]["desc"],
        "boss_move_desc": f_m["worst_incoming"]["desc"] if f_m.get("worst_incoming") else "",
    })

    current = fighter_mon
    # Continue with remaining bosses using normal greedy logic
    first_boss = False
    while remaining_bosses:
        next_idx = _ai_next_boss(remaining_bosses, matchups, current)
        boss = remaining_bosses.pop(next_idx)
        b_species = boss["species"]
        b_level = boss["level"]

        m = get_matchup(matchups, current, b_species, b_level)
        cur_hp = hp_remaining.get(current, 0)

        if m and cur_hp > 0 and can_handle(m, cur_hp, is_switch=False):
            hp_w = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
            hp_b = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
            lost = cur_hp - hp_w
            total_hp_lost += max(0, lost)
            hp_remaining[current] = hp_w
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight",
                "move": m["best_outgoing"]["move"] if m.get("best_outgoing") else "?",
                "turns": m["turns_to_ko_boss"][1],
                "hp_after": [hp_w, hp_b],
                "safe": True,
                "desc": m["best_outgoing"]["desc"] if m.get("best_outgoing") else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
            })
            continue

        # Try switching to best available handler
        switched = _greedy_switch(party, matchups, pivot_damage, current,
                                  b_species, b_level, hp_remaining, steps)
        if switched:
            current, switch_deaths, switch_risk, switch_lost = switched
            deaths += switch_deaths
            max_death_risk = max(max_death_risk, switch_risk)
            total_hp_lost += switch_lost
        else:
            # Forced fight — likely death
            if m:
                hp_w = hp_after_fight(m, cur_hp, worst_case=True)
                hp_b = hp_after_fight(m, cur_hp, worst_case=False)
            else:
                hp_w, hp_b = 0, 0
            deaths += 1
            max_death_risk = 100
            total_hp_lost += max(0, cur_hp)
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight (DEATH)",
                "move": m["best_outgoing"]["move"] if m and m.get("best_outgoing") else "?",
                "turns": m["turns_to_ko_boss"][1] if m else 999,
                "hp_after": [hp_w, hp_b],
                "safe": False,
                "desc": m["best_outgoing"]["desc"] if m and m.get("best_outgoing") else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m and m.get("worst_incoming") else "",
            })
            if m:
                hp_remaining[current] = hp_w

    return {
        "lead": party[status_idx]["species"],
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_death_risk,
        "strategy": f"status_lead:{status_move['name']}",
    }



def _simulate_screen_lead_plan(party, boss_team, matchups, pivot_damage,
                                screen_idx, fighter_idx, screen_move):
    """Simulate a plan where screen_idx sets a screen, then fighter_idx
    switches in to fight with reduced incoming damage."""
    if not boss_team:
        return None
    hp_remaining = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_death_risk = 0

    screen_mon = party[screen_idx]["species"]
    fighter_mon = party[fighter_idx]["species"]

    remaining_bosses = list(boss_team)
    boss = remaining_bosses.pop(0)
    b_species = boss["species"]
    b_level = boss["level"]

    # Screen mon leads: takes 1 hit while setting screen
    m_screen = get_matchup(matchups, screen_mon, b_species, b_level)
    if not m_screen:
        return None
    worst_in = m_screen.get("worst_incoming")
    screen_dmg_taken = worst_in["damage_range"][1] if worst_in else 0
    screen_hp = hp_remaining[screen_mon]
    hp_after_screen = screen_hp - screen_dmg_taken
    if hp_after_screen <= 0:
        return None

    hp_remaining[screen_mon] = hp_after_screen
    total_hp_lost += screen_dmg_taken

    halves = screen_move.get("halves", "physical")
    steps.append({
        "player": screen_mon,
        "boss": f"{b_species} Lv{b_level}",
        "action": f"screen_lead ({screen_move['name']})",
        "move": screen_move["name"],
        "turns": 1,
        "hp_after": [hp_after_screen, hp_after_screen],
        "safe": True,
        "desc": f"Set {screen_move['name']} (halves {halves} damage)",
        "boss_move_desc": worst_in["desc"] if worst_in else "",
    })

    # Switch to fighter
    f_m = get_matchup(matchups, fighter_mon, b_species, b_level)
    if not f_m or not f_m.get("best_outgoing"):
        return None

    switch_dmg = f_m.get("switch_in_damage", [0, 0])
    steps.append({
        "player": fighter_mon,
        "boss": f"{b_species} Lv{b_level}",
        "action": "switch",
        "switch_damage": switch_dmg,
    })

    f_hp = hp_remaining[fighter_mon]
    # Screen halves the matching damage type for 5 turns
    hp_worst = hp_after_fight(f_m, f_hp, is_switch=True, worst_case=True)
    hp_best = hp_after_fight(f_m, f_hp, is_switch=True, worst_case=False)

    # Approximate: screen halves the damage → fighter takes ~50% less
    normal_loss = f_hp - hp_worst
    screened_loss = max(0, int(normal_loss * 0.55))  # ~55% (not full halving due to mixed moves)
    hp_worst_adj = max(0, f_hp - switch_dmg[1] - screened_loss)
    hp_best_adj = max(0, f_hp - switch_dmg[0] - int((f_hp - hp_best) * 0.55))

    lost = f_hp - hp_worst_adj
    total_hp_lost += max(0, lost)
    hp_remaining[fighter_mon] = hp_worst_adj

    is_safe = hp_worst_adj > 0 or can_handle(f_m, f_hp, is_switch=True)
    if not is_safe and not can_handle_risky(f_m, f_hp, is_switch=True):
        deaths += 1
        max_death_risk = 100
    elif not is_safe:
        max_death_risk = max(max_death_risk, 35)

    steps.append({
        "player": fighter_mon,
        "boss": f"{b_species} Lv{b_level}",
        "action": f"fight (with {screen_move['name']})",
        "move": f_m["best_outgoing"]["move"],
        "turns": f_m["turns_to_ko_boss"][1],
        "hp_after": [hp_worst_adj, hp_best_adj],
        "safe": is_safe,
        "desc": f_m["best_outgoing"]["desc"],
        "boss_move_desc": f_m["worst_incoming"]["desc"] if f_m.get("worst_incoming") else "",
    })

    current = fighter_mon
    # Continue with remaining bosses using normal greedy logic
    while remaining_bosses:
        next_idx = _ai_next_boss(remaining_bosses, matchups, current)
        boss = remaining_bosses.pop(next_idx)
        b_species = boss["species"]
        b_level = boss["level"]

        m = get_matchup(matchups, current, b_species, b_level)
        cur_hp = hp_remaining.get(current, 0)

        if m and cur_hp > 0 and can_handle(m, cur_hp, is_switch=False):
            hp_w = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
            hp_b = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
            lost = cur_hp - hp_w
            total_hp_lost += max(0, lost)
            hp_remaining[current] = hp_w
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight",
                "move": m["best_outgoing"]["move"] if m.get("best_outgoing") else "?",
                "turns": m["turns_to_ko_boss"][1],
                "hp_after": [hp_w, hp_b],
                "safe": True,
                "desc": m["best_outgoing"]["desc"] if m.get("best_outgoing") else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
            })
            continue

        switched = _greedy_switch(party, matchups, pivot_damage, current,
                                  b_species, b_level, hp_remaining, steps)
        if switched:
            current, switch_deaths, switch_risk, switch_lost = switched
            deaths += switch_deaths
            max_death_risk = max(max_death_risk, switch_risk)
            total_hp_lost += switch_lost
        else:
            if m:
                hp_w = hp_after_fight(m, cur_hp, worst_case=True)
                hp_b = hp_after_fight(m, cur_hp, worst_case=False)
            else:
                hp_w, hp_b = 0, 0
            deaths += 1
            max_death_risk = 100
            total_hp_lost += max(0, cur_hp)
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight (DEATH)",
                "move": m["best_outgoing"]["move"] if m and m.get("best_outgoing") else "?",
                "turns": m["turns_to_ko_boss"][1] if m else 999,
                "hp_after": [hp_w, hp_b],
                "safe": False,
                "desc": m["best_outgoing"]["desc"] if m and m.get("best_outgoing") else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m and m.get("worst_incoming") else "",
            })
            if m:
                hp_remaining[current] = hp_w

    return {
        "lead": party[screen_idx]["species"],
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_death_risk,
        "strategy": f"screen_lead:{screen_move['name']}",
    }



def _simulate_debuff_pivot_plan(party, boss_team, matchups, pivot_damage,
                                 solo_idx, debuff_idx, fighter_idx, debuff_move):
    """Simulate a plan: solo_mon handles boss1, stays in to debuff boss2,
    then switches to fighter who solos boss2 with reduced incoming damage.

    This models the expert pattern: e.g. Pikachu solos Pidgey → Charm Bulbasaur
    → pivot to Charmander who finishes Bulbasaur with less damage taken.
    """
    if len(boss_team) < 2:
        return None
    hp_remaining = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_death_risk = 0

    solo_mon = party[solo_idx]["species"]
    debuff_mon = party[debuff_idx]["species"]
    fighter_mon = party[fighter_idx]["species"]

    remaining_bosses = list(boss_team)

    # ── Phase 1: solo_mon fights boss #1 ──────────────────────────────
    boss1 = remaining_bosses.pop(0)
    b1_species = boss1["species"]
    b1_level = boss1["level"]

    m_solo = get_matchup(matchups, solo_mon, b1_species, b1_level)
    if not m_solo or not m_solo.get("best_outgoing"):
        return None
    solo_hp = hp_remaining[solo_mon]
    if solo_hp <= 0:
        return None
    if not can_handle(m_solo, solo_hp, is_switch=False):
        return None

    hp_w = hp_after_fight(m_solo, solo_hp, is_switch=False, worst_case=True)
    hp_b = hp_after_fight(m_solo, solo_hp, is_switch=False, worst_case=False)
    lost = solo_hp - hp_w
    total_hp_lost += max(0, lost)
    hp_remaining[solo_mon] = hp_w

    steps.append({
        "player": solo_mon,
        "boss": f"{b1_species} Lv{b1_level}",
        "action": "fight",
        "move": m_solo["best_outgoing"]["move"],
        "turns": m_solo["turns_to_ko_boss"][1],
        "hp_after": [hp_w, hp_b],
        "safe": hp_w > 0,
        "desc": m_solo["best_outgoing"]["desc"],
        "boss_move_desc": m_solo["worst_incoming"]["desc"] if m_solo.get("worst_incoming") else "",
    })

    # ── Phase 2: debuff_mon uses debuff on boss #2 ────────────────────
    boss2 = remaining_bosses.pop(0)
    b2_species = boss2["species"]
    b2_level = boss2["level"]

    # If solo_mon == debuff_mon, it stays in after boss1.
    # Otherwise, we need a switch to debuff_mon first.
    if solo_mon != debuff_mon:
        # Switch to debuff_mon
        dm_vs_b2 = get_matchup(matchups, debuff_mon, b2_species, b2_level)
        if not dm_vs_b2:
            return None
        switch_dmg = dm_vs_b2.get("switch_in_damage", [0, 0])
        steps.append({
            "player": debuff_mon,
            "boss": f"{b2_species} Lv{b2_level}",
            "action": "switch",
            "switch_damage": switch_dmg,
        })
        # Apply switch damage to debuff_mon
        d_hp = hp_remaining[debuff_mon]
        d_hp = max(0, d_hp - switch_dmg[1])
        hp_remaining[debuff_mon] = d_hp
        if d_hp <= 0:
            return None  # Dies on switch-in

    # Debuff mon takes 1 hit while using debuff move
    m_debuff = get_matchup(matchups, debuff_mon, b2_species, b2_level)
    if not m_debuff:
        return None
    worst_in = m_debuff.get("worst_incoming")
    debuff_dmg_taken = worst_in["damage_range"][1] if worst_in else 0
    debuff_hp = hp_remaining[debuff_mon]
    hp_after_debuff = debuff_hp - debuff_dmg_taken
    if hp_after_debuff < 0:
        hp_after_debuff = 0
    if hp_after_debuff <= 0:
        return None  # Can't survive the debuff turn

    hp_remaining[debuff_mon] = hp_after_debuff
    total_hp_lost += debuff_dmg_taken

    debuff_name = debuff_move["name"]
    boosts = debuff_move.get("target_boosts", {})
    boost_desc = ", ".join(f"{k} {v}" for k, v in boosts.items())
    steps.append({
        "player": debuff_mon,
        "boss": f"{b2_species} Lv{b2_level}",
        "action": f"debuff_pivot ({debuff_name})",
        "move": debuff_name,
        "turns": 1,
        "hp_after": [hp_after_debuff, hp_after_debuff],
        "safe": True,
        "desc": f"Debuff boss ({boost_desc}) with {debuff_name}",
        "boss_move_desc": worst_in["desc"] if worst_in else "",
    })

    # ── Phase 3: switch to fighter ─────────────────────────────────────
    f_m = get_matchup(matchups, fighter_mon, b2_species, b2_level)
    if not f_m or not f_m.get("best_outgoing"):
        return None

    switch_dmg = f_m.get("switch_in_damage", [0, 0])
    steps.append({
        "player": fighter_mon,
        "boss": f"{b2_species} Lv{b2_level}",
        "action": "switch",
        "switch_damage": switch_dmg,
    })

    # ── Phase 4: fighter solos boss #2 with debuff discount ────────────
    f_hp = hp_remaining[fighter_mon]
    if f_hp <= 0:
        return None

    discount = _debuff_damage_discount(debuff_move, f_m)
    hp_worst = hp_after_fight(f_m, f_hp, is_switch=True, worst_case=True)
    hp_best = hp_after_fight(f_m, f_hp, is_switch=True, worst_case=False)

    # Apply debuff discount to damage taken
    normal_loss = f_hp - hp_worst
    adjusted_loss = max(0, int(normal_loss * discount))
    hp_worst_adj = max(0, f_hp - switch_dmg[1] - adjusted_loss)
    hp_best_adj = max(0, f_hp - switch_dmg[0] - int((f_hp - hp_best) * discount))

    lost = f_hp - hp_worst_adj
    total_hp_lost += max(0, lost)
    hp_remaining[fighter_mon] = hp_worst_adj

    is_safe = hp_worst_adj > 0 or can_handle(f_m, f_hp, is_switch=True)
    if not is_safe and not can_handle_risky(f_m, f_hp, is_switch=True):
        deaths += 1
        max_death_risk = 100
    elif not is_safe:
        max_death_risk = max(max_death_risk, 30)

    steps.append({
        "player": fighter_mon,
        "boss": f"{b2_species} Lv{b2_level}",
        "action": f"fight (after {debuff_name})",
        "move": f_m["best_outgoing"]["move"],
        "turns": f_m["turns_to_ko_boss"][1],
        "hp_after": [hp_worst_adj, hp_best_adj],
        "safe": is_safe,
        "desc": f_m["best_outgoing"]["desc"],
        "boss_move_desc": f_m["worst_incoming"]["desc"] if f_m.get("worst_incoming") else "",
    })

    # ── Phase 5: greedy cleanup remaining bosses ───────────────────────
    current = fighter_mon
    while remaining_bosses:
        next_idx = _ai_next_boss(remaining_bosses, matchups, current)
        boss = remaining_bosses.pop(next_idx)
        b_species = boss["species"]
        b_level = boss["level"]

        m = get_matchup(matchups, current, b_species, b_level)
        cur_hp = hp_remaining.get(current, 0)

        if m and cur_hp > 0 and can_handle(m, cur_hp, is_switch=False):
            hp_w = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
            hp_b = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
            lost = cur_hp - hp_w
            total_hp_lost += max(0, lost)
            hp_remaining[current] = hp_w
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight",
                "move": m["best_outgoing"]["move"] if m.get("best_outgoing") else "?",
                "turns": m["turns_to_ko_boss"][1],
                "hp_after": [hp_w, hp_b],
                "safe": True,
                "desc": m["best_outgoing"]["desc"] if m.get("best_outgoing") else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
            })
            continue

        # Try switching to best available handler
        switched = _greedy_switch(party, matchups, pivot_damage, current,
                                  b_species, b_level, hp_remaining, steps)
        if switched:
            current, switch_deaths, switch_risk, switch_lost = switched
            deaths += switch_deaths
            max_death_risk = max(max_death_risk, switch_risk)
            total_hp_lost += switch_lost
        else:
            # Forced fight — likely death
            if m:
                hp_w = hp_after_fight(m, cur_hp, worst_case=True)
                hp_b = hp_after_fight(m, cur_hp, worst_case=False)
            else:
                hp_w, hp_b = 0, 0
            deaths += 1
            max_death_risk = 100
            total_hp_lost += max(0, cur_hp)
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight (DEATH)",
                "move": m["best_outgoing"]["move"] if m and m.get("best_outgoing") else "?",
                "turns": m["turns_to_ko_boss"][1] if m else 999,
                "hp_after": [hp_w, hp_b],
                "safe": False,
                "desc": m["best_outgoing"]["desc"] if m and m.get("best_outgoing") else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m and m.get("worst_incoming") else "",
            })
            if m:
                hp_remaining[current] = hp_w

    return {
        "lead": party[solo_idx]["species"],
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_death_risk,
        "strategy": f"debuff_pivot:{debuff_move['name']}",
    }



def _simulate_chip_lead_plan(party, boss_team, matchups, pivot_damage,
                              chip_idx, sweep_idx, chip_turns,
                              sec_effect_dmg, sec_effect_prob):
    """Simulate: chip mon weakens boss1 over N turns, sweeper finishes and
    solos remaining bosses.

    Models the expert pattern: Kakuna leads → Poison Stings Pidgey 3-4 times
    → pivot to Charmander → finishes weakened Pidgey → sweeps Bulbasaur.
    """
    if not boss_team:
        return None

    hp_remaining = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_death_risk = 0

    chip_mon = party[chip_idx]["species"]
    sweep_mon = party[sweep_idx]["species"]

    remaining_bosses = list(boss_team)

    # ── Phase 1: chip mon fights boss1 for N turns ──────────────────
    boss1 = remaining_bosses.pop(0)
    b1_species = boss1["species"]
    b1_level = boss1["level"]

    m_chip = get_matchup(matchups, chip_mon, b1_species, b1_level)
    if not m_chip or not m_chip.get("best_outgoing"):
        return None

    chip_hp = hp_remaining[chip_mon]
    if chip_hp <= 0:
        return None

    worst_in = m_chip.get("worst_incoming")
    boss_dmg = worst_in["damage_range"][1] if worst_in else 0
    if boss_dmg <= 0:
        return None

    # Calculate actual chip damage
    out_avg = sum(m_chip["best_outgoing"]["damage_range"]) / 2
    actual_chip_turns = min(chip_turns, max(0, (chip_hp - 1) // boss_dmg))
    if actual_chip_turns < 1:
        return None

    raw_chip_dmg = int(out_avg * actual_chip_turns)

    # Chip mon takes damage for N turns
    chip_damage_taken = boss_dmg * actual_chip_turns
    chip_hp_after = max(0, chip_hp - chip_damage_taken)

    total_hp_lost += chip_hp - chip_hp_after
    hp_remaining[chip_mon] = chip_hp_after

    # Boss HP after chip phase (raw + secondary effects)
    boss_hp = m_chip.get("boss_hp", 9999)
    boss_hp_after_chip = max(0, boss_hp - raw_chip_dmg - int(sec_effect_dmg))

    chip_move = m_chip["best_outgoing"]["move"]
    poison_desc = ""
    if sec_effect_prob > 0:
        poison_desc = f" ({sec_effect_prob:.0%} status chance, ~{int(sec_effect_dmg)} extra dmg)"

    steps.append({
        "player": chip_mon,
        "boss": f"{b1_species} Lv{b1_level}",
        "action": f"chip_lead ({chip_move})",
        "move": chip_move,
        "turns": actual_chip_turns,
        "hp_after": [chip_hp_after, chip_hp_after],
        "safe": chip_hp_after > 0,
        "desc": f"Chip {actual_chip_turns}x {chip_move}: ~{raw_chip_dmg} dmg{poison_desc}",
        "boss_move_desc": worst_in["desc"] if worst_in else "",
    })

    # ── Phase 2: switch to sweeper ──────────────────────────────────
    m_sweep = get_matchup(matchups, sweep_mon, b1_species, b1_level)
    if not m_sweep or not m_sweep.get("best_outgoing"):
        return None

    switch_dmg = m_sweep.get("switch_in_damage", [0, 0])
    steps.append({
        "player": sweep_mon,
        "boss": f"{b1_species} Lv{b1_level}",
        "action": "switch",
        "switch_damage": switch_dmg,
    })

    sweep_hp = hp_remaining[sweep_mon]
    sweep_hp_after_switch = max(0, sweep_hp - switch_dmg[1])
    if sweep_hp_after_switch <= 0:
        return None
    hp_remaining[sweep_mon] = sweep_hp_after_switch
    total_hp_lost += switch_dmg[1]

    # ── Phase 3: sweeper finishes weakened boss1 ────────────────────
    # Scale the sweeper's fight cost proportionally to remaining boss HP
    sweep_out_avg = sum(m_sweep["best_outgoing"]["damage_range"]) / 2
    if sweep_out_avg <= 0:
        return None

    hits_to_finish = max(1, math.ceil(boss_hp_after_chip / sweep_out_avg))

    # Damage sweeper takes during finish turns
    sweep_worst_in = m_sweep.get("worst_incoming")
    sweep_boss_dmg = sweep_worst_in["damage_range"][1] if sweep_worst_in else 0

    # Account for poison ticking during finish turns
    adjusted_hits = hits_to_finish
    if sec_effect_prob > 0.3 and boss_hp > 0:
        poison_dpt = max(1, boss_hp // 8)
        poison_help = poison_dpt * hits_to_finish
        adjusted_hits = max(1, hits_to_finish - int(poison_help / sweep_out_avg))

    # Conservative: sweeper takes (adjusted_hits - 1) hits
    # (last hit kills boss, no retaliation if sweeper outspeeds)
    finish_damage_taken = sweep_boss_dmg * max(0, adjusted_hits - 1)

    sweep_hp_after_finish = max(0, sweep_hp_after_switch - finish_damage_taken)
    lost = sweep_hp_after_switch - sweep_hp_after_finish
    total_hp_lost += max(0, lost)
    hp_remaining[sweep_mon] = sweep_hp_after_finish

    is_safe = sweep_hp_after_finish > 0
    if not is_safe:
        if not can_handle_risky(m_sweep, sweep_hp_after_switch, is_switch=False):
            deaths += 1
            max_death_risk = 100
        else:
            max_death_risk = max(max_death_risk, 50)

    steps.append({
        "player": sweep_mon,
        "boss": f"{b1_species} Lv{b1_level}",
        "action": "fight (after chip)",
        "move": m_sweep["best_outgoing"]["move"],
        "turns": adjusted_hits,
        "hp_after": [sweep_hp_after_finish, sweep_hp_after_switch],
        "safe": is_safe,
        "desc": f"Finish {b1_species} (~{boss_hp_after_chip} HP after chip)",
        "boss_move_desc": sweep_worst_in["desc"] if sweep_worst_in else "",
    })

    # ── Phase 4: sweeper handles remaining bosses (greedy cleanup) ──
    current = sweep_mon
    while remaining_bosses:
        next_idx = _ai_next_boss(remaining_bosses, matchups, current)
        boss = remaining_bosses.pop(next_idx)
        b_species = boss["species"]
        b_level = boss["level"]

        m = get_matchup(matchups, current, b_species, b_level)
        cur_hp = hp_remaining.get(current, 0)

        if m and cur_hp > 0 and can_handle(m, cur_hp, is_switch=False):
            hp_w = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
            hp_b = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
            lost = cur_hp - hp_w
            total_hp_lost += max(0, lost)
            hp_remaining[current] = hp_w
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight",
                "move": m["best_outgoing"]["move"] if m.get("best_outgoing") else "?",
                "turns": m["turns_to_ko_boss"][1],
                "hp_after": [hp_w, hp_b],
                "safe": True,
                "desc": m["best_outgoing"]["desc"] if m.get("best_outgoing") else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
            })
            continue

        # Try switching to best available handler
        switched = _greedy_switch(party, matchups, pivot_damage, current,
                                  b_species, b_level, hp_remaining, steps)
        if switched:
            current, switch_deaths, switch_risk, switch_lost = switched
            deaths += switch_deaths
            max_death_risk = max(max_death_risk, switch_risk)
            total_hp_lost += switch_lost
        else:
            # Forced fight — likely death
            if m:
                hp_w = hp_after_fight(m, cur_hp, worst_case=True)
                hp_b = hp_after_fight(m, cur_hp, worst_case=False)
            else:
                hp_w, hp_b = 0, 0
            deaths += 1
            max_death_risk = 100
            total_hp_lost += max(0, cur_hp)
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight (DEATH)",
                "move": m["best_outgoing"]["move"] if m and m.get("best_outgoing") else "?",
                "turns": m["turns_to_ko_boss"][1] if m else 999,
                "hp_after": [hp_w, hp_b],
                "safe": False,
                "desc": m["best_outgoing"]["desc"] if m and m.get("best_outgoing") else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m and m.get("worst_incoming") else "",
            })
            if m:
                hp_remaining[current] = hp_w

    return {
        "lead": party[chip_idx]["species"],
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_death_risk,
        "strategy": f"chip_lead:{chip_move}",
    }



def _simulate_status_loop_plan(party, boss_team, matchups, pivot_damage,
                                status_idx, status_move, target_boss_idx=0):
    """Simulate a plan where status_mon loops sleep/attack vs a specific boss.

    Pattern: status_mon defeats bosses before target, then enters status loop
    vs target boss. Each loop iteration:
    1. If boss is awake: use sleep move (accuracy check)
    2. If boss is asleep: use best damage move (free turns)
    3. When boss wakes: reapply sleep
    4. Continue until boss dies or mon dies

    After target boss dies, greedy cleanup of remaining bosses.
    """
    if not boss_team or target_boss_idx >= len(boss_team):
        return None

    hp_remaining = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_death_risk = 0

    status_mon = party[status_idx]["species"]
    remaining_bosses = list(boss_team)

    # ── Phase 1: Handle bosses before the target ──────────────────────
    for _ in range(target_boss_idx):
        if not remaining_bosses:
            return None
        boss = remaining_bosses.pop(0)
        b_species = boss["species"]
        b_level = boss["level"]

        m = get_matchup(matchups, status_mon, b_species, b_level)
        cur_hp = hp_remaining.get(status_mon, 0)

        if not m or not m.get("best_outgoing") or cur_hp <= 0:
            return None

        if not can_handle(m, cur_hp, is_switch=False):
            return None

        hp_w = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
        hp_b = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
        lost = cur_hp - hp_w
        total_hp_lost += max(0, lost)
        hp_remaining[status_mon] = hp_w

        steps.append({
            "player": status_mon,
            "boss": f"{b_species} Lv{b_level}",
            "action": "fight",
            "move": m["best_outgoing"]["move"],
            "turns": m["turns_to_ko_boss"][1],
            "hp_after": [hp_w, hp_b],
            "safe": True,
            "desc": m["best_outgoing"]["desc"],
            "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
        })

    # ── Phase 2: Status loop vs target boss ───────────────────────────
    if not remaining_bosses:
        return None

    target_boss = remaining_bosses.pop(0)
    tb_species = target_boss["species"]
    tb_level = target_boss["level"]

    m_vs_target = get_matchup(matchups, status_mon, tb_species, tb_level)
    if not m_vs_target or not m_vs_target.get("best_outgoing"):
        return None

    cur_hp = hp_remaining.get(status_mon, 0)
    if cur_hp <= 0:
        return None

    best_out = m_vs_target["best_outgoing"]
    player_dmg_per_turn = sum(best_out["damage_range"]) / 2
    if player_dmg_per_turn <= 0:
        return None

    worst_in = m_vs_target.get("worst_incoming")
    boss_dmg_per_turn = worst_in["damage_range"][1] if worst_in else 0
    if boss_dmg_per_turn <= 0:
        return None  # Boss can't damage us — use normal plan

    boss_hp = m_vs_target.get("boss_hp", 9999)

    # Sleep move accuracy
    move_name = status_move["name"]
    base_accuracy = _SLEEP_MOVE_ACCURACY.get(move_name, 75) / 100.0

    # Compound Eyes bonus
    ability = party[status_idx].get("ability", "")
    if ability in ("Compoundeyes", "Compound Eyes"):
        base_accuracy = min(1.0, base_accuracy * 1.3)

    accuracy = base_accuracy

    # Sleep loop math
    avg_sleep_turns = sum(GEN.sleep_turns) / 2

    turns_to_kill = max(1, math.ceil(boss_hp / player_dmg_per_turn))
    sleep_cycles = max(1, math.ceil(turns_to_kill / avg_sleep_turns))

    # HP cost: expected hits = sleep_cycles / accuracy
    expected_hits = sleep_cycles / accuracy
    hp_cost = int(expected_hits * boss_dmg_per_turn)

    # Confusion secondary on damage move
    damage_move_name = best_out["move"]
    confuse_chance = _get_move_confuse_chance(damage_move_name)
    if confuse_chance > 0:
        confuse_discount = _confusion_damage_discount(confuse_chance, turns_to_kill)
        hp_cost = int(hp_cost * confuse_discount)

    hp_after_loop = cur_hp - hp_cost
    is_safe = hp_after_loop > 0

    if not is_safe:
        if abs(hp_after_loop) > cur_hp:
            return None
        deaths += 1
        max_death_risk = 100

    hp_after_loop = max(0, hp_after_loop)
    total_hp_lost += cur_hp - hp_after_loop
    hp_remaining[status_mon] = hp_after_loop

    steps.append({
        "player": status_mon,
        "boss": f"{tb_species} Lv{tb_level}",
        "action": f"status_loop ({move_name} + {damage_move_name})",
        "move": damage_move_name,
        "turns": turns_to_kill,
        "hp_after": [hp_after_loop, cur_hp],
        "safe": is_safe,
        "desc": (f"Sleep loop: {move_name} ({accuracy:.0%}) + {damage_move_name} "
                 f"(~{turns_to_kill} turns, {sleep_cycles} sleep cycles)"),
        "boss_move_desc": worst_in["desc"] if worst_in else "",
    })

    # ── Phase 3: Greedy cleanup of remaining bosses ───────────────────
    current = status_mon
    while remaining_bosses:
        next_idx = _ai_next_boss(remaining_bosses, matchups, current)
        boss = remaining_bosses.pop(next_idx)
        b_species = boss["species"]
        b_level = boss["level"]

        m = get_matchup(matchups, current, b_species, b_level)
        cur_hp = hp_remaining.get(current, 0)

        if m and cur_hp > 0 and can_handle(m, cur_hp, is_switch=False):
            hp_w = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
            hp_b = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
            lost = cur_hp - hp_w
            total_hp_lost += max(0, lost)
            hp_remaining[current] = hp_w
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight",
                "move": m["best_outgoing"]["move"] if m.get("best_outgoing") else "?",
                "turns": m["turns_to_ko_boss"][1],
                "hp_after": [hp_w, hp_b],
                "safe": True,
                "desc": m["best_outgoing"]["desc"] if m.get("best_outgoing") else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
            })
            continue

        switched = _greedy_switch(party, matchups, pivot_damage, current,
                                  b_species, b_level, hp_remaining, steps)
        if switched:
            current, switch_deaths, switch_risk, switch_lost = switched
            deaths += switch_deaths
            max_death_risk = max(max_death_risk, switch_risk)
            total_hp_lost += switch_lost
        else:
            if m:
                hp_w = hp_after_fight(m, cur_hp, worst_case=True)
                hp_b = hp_after_fight(m, cur_hp, worst_case=False)
            else:
                hp_w, hp_b = 0, 0
            deaths += 1
            max_death_risk = 100
            total_hp_lost += max(0, cur_hp)
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight (DEATH)",
                "move": m["best_outgoing"]["move"] if m and m.get("best_outgoing") else "?",
                "turns": m["turns_to_ko_boss"][1] if m else 999,
                "hp_after": [hp_w, hp_b],
                "safe": False,
                "desc": m["best_outgoing"]["desc"] if m and m.get("best_outgoing") else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m and m.get("worst_incoming") else "",
            })
            if m:
                hp_remaining[current] = hp_w

    return {
        "lead": party[status_idx]["species"],
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_death_risk,
        "strategy": f"status_loop:{move_name}",
    }



def _simulate_levelup_edge_plan(party, boss_team, matchups, pivot_damage,
                                 edge_idx, levelup_boss_idx, new_level,
                                 status_move, all_new_moves):
    """Simulate: edge mon defeats bosses 0..N, levels up, uses new move on boss N+1.

    Phases:
      1. Edge mon fights bosses 0..levelup_boss_idx (existing matchups)
      2. Level-up step (marker)
      3. Status-loop vs boss levelup_boss_idx+1 using new status move
      4. Greedy cleanup of remaining bosses
    """
    if not boss_team or levelup_boss_idx >= len(boss_team) - 1:
        return None

    hp_remaining = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_death_risk = 0

    edge_mon = party[edge_idx]["species"]
    old_level = party[edge_idx].get("level", 50)
    remaining_bosses = list(boss_team)

    # ── Phase 1: Fight bosses 0..levelup_boss_idx ────────────────────
    for i in range(levelup_boss_idx + 1):
        if not remaining_bosses:
            return None
        boss = remaining_bosses.pop(0)
        b_species = boss["species"]
        b_level = boss["level"]

        m = get_matchup(matchups, edge_mon, b_species, b_level)
        cur_hp = hp_remaining.get(edge_mon, 0)

        if not m or not m.get("best_outgoing") or cur_hp <= 0:
            return None

        if not can_handle(m, cur_hp, is_switch=False):
            return None

        hp_w = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
        hp_b = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
        lost = cur_hp - hp_w
        total_hp_lost += max(0, lost)
        hp_remaining[edge_mon] = hp_w

        steps.append({
            "player": edge_mon,
            "boss": f"{b_species} Lv{b_level}",
            "action": "fight",
            "move": m["best_outgoing"]["move"],
            "turns": m["turns_to_ko_boss"][1],
            "hp_after": [hp_w, hp_b],
            "safe": True,
            "desc": m["best_outgoing"]["desc"],
            "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
        })

    # ── Phase 2: Level-up marker ─────────────────────────────────────
    steps.append({
        "player": edge_mon,
        "action": "level_up",
        "new_level": new_level,
        "new_moves": [mv for _, mv in all_new_moves],
        "boss": steps[-1]["boss"] if steps else "",
    })

    # ── Phase 3: Status-loop vs next boss with new move ──────────────
    if not remaining_bosses:
        return None

    target_boss = remaining_bosses.pop(0)
    tb_species = target_boss["species"]
    tb_level = target_boss["level"]

    m_vs_target = get_matchup(matchups, edge_mon, tb_species, tb_level)
    if not m_vs_target or not m_vs_target.get("best_outgoing"):
        return None

    cur_hp = hp_remaining.get(edge_mon, 0)
    if cur_hp <= 0:
        return None

    # Scale damage by level ratio (approximation for leveled-up mon)
    level_ratio = new_level / max(1, old_level)

    best_out = m_vs_target["best_outgoing"]
    raw_dmg = best_out["damage_range"]
    player_dmg_per_turn = sum(raw_dmg) / 2 * level_ratio
    if player_dmg_per_turn <= 0:
        return None

    worst_in = m_vs_target.get("worst_incoming")
    raw_boss_dmg = worst_in["damage_range"] if worst_in else [0, 0]
    # Boss damage scales inversely with our level (more bulk)
    boss_dmg_per_turn = sum(raw_boss_dmg) / 2 / level_ratio
    if boss_dmg_per_turn <= 0:
        return None  # Boss can't damage us — use normal plan

    boss_hp = m_vs_target.get("boss_hp", 9999)

    # Sleep move accuracy
    move_name = status_move["name"]
    base_accuracy = _SLEEP_MOVE_ACCURACY.get(move_name, 75) / 100.0

    # Compound Eyes bonus
    ability = party[edge_idx].get("ability", "")
    if ability in ("Compoundeyes", "Compound Eyes"):
        base_accuracy = min(1.0, base_accuracy * 1.3)

    accuracy = base_accuracy

    # Sleep loop math
    avg_sleep_turns = sum(GEN.sleep_turns) / 2

    turns_to_kill = max(1, math.ceil(boss_hp / player_dmg_per_turn))
    sleep_cycles = max(1, math.ceil(turns_to_kill / avg_sleep_turns))

    # HP cost: expected hits = sleep_cycles / accuracy
    expected_hits = sleep_cycles / accuracy
    hp_cost = int(expected_hits * boss_dmg_per_turn)

    # Confusion secondary on damage move
    damage_move_name = best_out["move"]
    confuse_chance = _get_move_confuse_chance(damage_move_name)
    if confuse_chance > 0:
        confuse_discount = _confusion_damage_discount(confuse_chance, turns_to_kill)
        hp_cost = int(hp_cost * confuse_discount)

    hp_after_loop = cur_hp - hp_cost
    is_safe = hp_after_loop > 0

    if not is_safe:
        if abs(hp_after_loop) > cur_hp:
            return None
        deaths += 1
        max_death_risk = 100

    hp_after_loop = max(0, hp_after_loop)
    total_hp_lost += cur_hp - hp_after_loop
    hp_remaining[edge_mon] = hp_after_loop

    new_move_names = [mv for _, mv in all_new_moves]
    steps.append({
        "player": edge_mon,
        "boss": f"{tb_species} Lv{tb_level}",
        "action": f"status_loop ({move_name} + {damage_move_name})",
        "move": damage_move_name,
        "turns": turns_to_kill,
        "hp_after": [hp_after_loop, cur_hp],
        "safe": is_safe,
        "desc": (f"Sleep loop (Lv{new_level}): {move_name} ({accuracy:.0%}) + {damage_move_name} "
                 f"(~{turns_to_kill} turns, {sleep_cycles} sleep cycles)"),
        "boss_move_desc": worst_in["desc"] if worst_in else "",
    })

    # ── Phase 4: Greedy cleanup of remaining bosses ──────────────────
    current = edge_mon
    while remaining_bosses:
        next_idx = _ai_next_boss(remaining_bosses, matchups, current)
        boss = remaining_bosses.pop(next_idx)
        b_species = boss["species"]
        b_level = boss["level"]

        m = get_matchup(matchups, current, b_species, b_level)
        cur_hp = hp_remaining.get(current, 0)

        if m and cur_hp > 0 and can_handle(m, cur_hp, is_switch=False):
            hp_w = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
            hp_b = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
            lost = cur_hp - hp_w
            total_hp_lost += max(0, lost)
            hp_remaining[current] = hp_w
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight",
                "move": m["best_outgoing"]["move"] if m.get("best_outgoing") else "?",
                "turns": m["turns_to_ko_boss"][1],
                "hp_after": [hp_w, hp_b],
                "safe": True,
                "desc": m["best_outgoing"]["desc"] if m.get("best_outgoing") else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
            })
            continue

        switched = _greedy_switch(party, matchups, pivot_damage, current,
                                  b_species, b_level, hp_remaining, steps)
        if switched:
            current, switch_deaths, switch_risk, switch_lost = switched
            deaths += switch_deaths
            max_death_risk = max(max_death_risk, switch_risk)
            total_hp_lost += switch_lost
        else:
            if m:
                hp_w = hp_after_fight(m, cur_hp, worst_case=True)
                hp_b = hp_after_fight(m, cur_hp, worst_case=False)
            else:
                hp_w, hp_b = 0, 0
            deaths += 1
            max_death_risk = 100
            total_hp_lost += max(0, cur_hp)
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight (DEATH)",
                "move": m["best_outgoing"]["move"] if m and m.get("best_outgoing") else "?",
                "turns": m["turns_to_ko_boss"][1] if m else 999,
                "hp_after": [hp_w, hp_b],
                "safe": False,
                "desc": m["best_outgoing"]["desc"] if m and m.get("best_outgoing") else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m and m.get("worst_incoming") else "",
            })
            if m:
                hp_remaining[current] = hp_w

    return {
        "lead": party[edge_idx]["species"],
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_death_risk,
        "strategy": f"levelup_edge:{move_name}",
    }



def _annotate_plans(plans, matchups):
    """Post-process plans to add crit survival data, immunity pivot flags,
    and strategy labels."""
    for plan in plans:
        has_crit_risk = False
        for step in plan["steps"]:
            action = step.get("action", "")

            if "fight" in action or action in ("tag_chip", "tag_finish"):
                boss_str = step.get("boss", "")
                player = step.get("player", "")
                m = _matchup_from_step(matchups, player, boss_str)
                if m and m.get("worst_incoming"):
                    worst_max = m["worst_incoming"]["damage_range"][1]
                    crit_dmg = int(worst_max * GEN.crit_damage_mult)
                    player_hp = m.get("player_hp", 9999)
                    step["crit_kills"] = (crit_dmg >= player_hp
                                          and worst_max < player_hp)
                    if step["crit_kills"] and step.get("safe", True):
                        has_crit_risk = True
                else:
                    step["crit_kills"] = False

            elif action == "switch":
                boss_str = step.get("boss", "")
                player = step.get("player", "")
                m = _matchup_from_step(matchups, player, boss_str)
                if m:
                    incoming = m.get("incoming", [])
                    all_zero = True
                    has_moves = False
                    for inc in incoming:
                        if inc.get("error"):
                            continue
                        has_moves = True
                        if inc["damage_range"][1] > 0:
                            all_zero = False
                            break
                    step["immune_pivot"] = all_zero and has_moves
                else:
                    step["immune_pivot"] = False

            # Status/screen lead steps don't need crit_kills annotation
            elif "status_lead" in action or "screen_lead" in action:
                step["crit_kills"] = False

        plan["has_crit_risk"] = has_crit_risk
        # Carry strategy label forward if set
        if "strategy" not in plan:
            plan["strategy"] = ""


def _matchup_from_step(matchups, player, boss_str):
    """Parse 'Species LvNN' from step boss string and look up matchup."""
    parts = boss_str.rsplit(" Lv", 1)
    if len(parts) == 2:
        b_species = parts[0]
        b_level = parts[1]
        return get_matchup(matchups, player, b_species, int(b_level))
    return None

