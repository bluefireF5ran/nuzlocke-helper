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
    can_already_ohko as _can_already_ohko,
    status_damage_discount as _status_damage_discount,
    confusion_damage_discount as _confusion_damage_discount,
    berry_available_at_badge as _berry_available_at_badge,
    get_move_confuse_chance as _get_move_confuse_chance,
    debuff_damage_discount as _debuff_damage_discount,
    calc_secondary_effect_value as _calc_secondary_effect_value,
    ai_next_boss as _ai_next_boss,
    SLEEP_MOVE_ACCURACY as _SLEEP_MOVE_ACCURACY,
    has_useful_encore as _has_useful_encore,
    boss_has_recovery as _boss_has_recovery,
    recovery_vulnerability as _recovery_vulnerability,
    boss_confusion_risk as _boss_confusion_risk,
    mon_has_berry as _mon_has_berry,
    effective_confusion_hp_cost as _effective_confusion_hp_cost,
    predict_free_turn as _predict_free_turn,
)
from analysis.battle.planner.greedy_planner import _greedy_switch


# ── Strategic plan generation ────────────────────────────────────────────────

def _generate_strategic_plans(party, boss_team, matchups, pivot_damage,
                             badge_count=99):
    """Generate status-lead, screen-lead, and setup-sweep plan variants.

    These plans try non-damage strategies before the main fight to reduce
    deaths and total HP lost.
    badge_count: current badge count for gating item availability.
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

    # ── Encore-lock plans ──────────────────────────────────────────────
    # Pattern: solo_mon KOs bosses before target → encore_mon switches in
    # vs target boss (who has dangerous status + safe damage moves) →
    # Encore locks safe damaging move → sweep while locked (no status risk).
    if len(boss_team) >= 2:
        for target_boss_idx in range(1, len(boss_team)):
            target_boss = boss_team[target_boss_idx]
            tb_species = target_boss["species"]
            tb_level = target_boss["level"]

            for e_idx, e in enumerate(party):
                sp = e["species"]
                m_enc = get_matchup(matchups, sp, tb_species, tb_level)
                if not m_enc:
                    continue
                encore_move = _has_useful_encore(move_cache[sp], m_enc)
                if not encore_move:
                    continue
                # Encore mon must survive at least 1 turn vs target boss
                e_hp = get_hp(matchups, sp)
                if e_hp <= 0:
                    continue
                worst_in = m_enc.get("worst_incoming")
                boss_dmg = worst_in["damage_range"][1] if worst_in else 0
                if boss_dmg >= e_hp:
                    continue  # OHKO'd, can't use Encore

                # Find solo candidates for boss #1 (first boss)
                for s_idx, s in enumerate(party):
                    s_sp = s["species"]
                    m_vs_b1 = get_matchup(matchups, s_sp, fb_species, fb_level)
                    if not m_vs_b1 or not m_vs_b1.get("best_outgoing"):
                        continue
                    s_hp = get_hp(matchups, s_sp)
                    if s_hp <= 0:
                        continue
                    if not can_handle(m_vs_b1, s_hp, is_switch=False):
                        continue

                    # If solo == encore mon, check HP after boss1
                    if s_idx == e_idx:
                        hp_after_b1 = hp_after_fight(m_vs_b1, s_hp,
                                                      is_switch=False, worst_case=True)
                        if hp_after_b1 <= 0:
                            continue
                        if hp_after_b1 <= boss_dmg:
                            continue  # Won't survive Encore turn

                    plan = _simulate_encore_lock_plan(
                        party, boss_team, matchups, pivot_damage,
                        s_idx, e_idx, encore_move,
                        target_boss_idx=target_boss_idx)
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

                # Skip if existing moves already OHKO the next boss
                nb_sp = next_boss["species"]
                nb_lv = next_boss["level"]
                if _can_already_ohko(matchups, sp, nb_sp, nb_lv):
                    continue  # Direct attack is faster and safer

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

    # ── Para-fishing plans ────────────────────────────────────────────
    # Pattern: mon with a damage move that has paralysis secondary
    # (e.g. Secret Power 30%, Body Slam 30%) fishes for para on boss,
    # then switches to fighter who benefits from para (25% skip + speed drop).
    # Only valuable when normal plans have deaths and para can prevent them.
    _PARALYSIS_SECONDARY_EFFECTS = {
        "EFFECT_SECRET_POWER", "EFFECT_PARALYZE_HIT", "EFFECT_PARALYZE",
        "EFFECT_SPARK",
    }
    for p_idx, p_mon in enumerate(party):
        sp = p_mon["species"]
        m_vs_boss = get_matchup(matchups, sp, fb_species, fb_level)
        if not m_vs_boss or not m_vs_boss.get("best_outgoing"):
            continue
        para_hp = get_hp(matchups, sp)
        if para_hp <= 0:
            continue

        # Check if best outgoing move has paralysis secondary
        best_out = m_vs_boss["best_outgoing"]
        move_name = best_out["move"]
        move_info = MOVE_EFFECTS.get(move_name, {})
        effect = move_info.get("effect", "")
        sec_chance = move_info.get("secondary_chance", 0)
        if effect not in _PARALYSIS_SECONDARY_EFFECTS or sec_chance < 20:
            continue

        # Para-fisher must survive at least 2 turns vs boss
        worst_in = m_vs_boss.get("worst_incoming")
        boss_dmg = worst_in["damage_range"][1] if worst_in else 0
        if boss_dmg <= 0:
            continue  # Immune
        turns_alive = max(0, (para_hp - 1) // max(1, boss_dmg))
        if turns_alive < 2:
            continue

        # Cumulative para chance over N hits
        chance_pct = sec_chance / 100.0
        cum_prob = 1.0 - (1.0 - chance_pct) ** turns_alive
        if cum_prob < 0.35:
            continue  # Not reliable enough

        # Find fighter that benefits from para on boss1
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
            # Fighter must be able to handle boss risky (para makes it safer)
            if not (can_handle(f_m, f_hp, is_switch=True)
                    or can_handle_risky(f_m, f_hp, is_switch=True)):
                continue

            plan = _simulate_para_fish_plan(
                party, boss_team, matchups, pivot_damage,
                p_idx, f_idx, turns_alive, cum_prob)
            if plan:
                plans.append(plan)

    # ── Berry-aware plans ─────────────────────────────────────────────
    # Mon with Persim/Lum Berry can safely fight confusion-inducing bosses.
    # Pattern: berry mon leads or is brought in specifically because boss
    # has Water Pulse / Confusion / etc., and the berry negates the risk.
    # Gated by berry availability: only generate if the berry has been
    # found at the player's current progression (badge count).
    # Also suggests equipping available berries (preparation step).
    for b_idx, b_mon in enumerate(party):
        sp = b_mon["species"]
        item = b_mon.get("item", "")
        berry_name = None
        berry_needs_equip = False

        if item in ("Persim Berry", "Lum Berry"):
            # Already equipped — check availability gate
            if _berry_available_at_badge(item, badge_count):
                berry_name = item
        else:
            # Check if a confusion-cure berry is available at current progression
            for b in ("Persim Berry", "Lum Berry"):
                if _berry_available_at_badge(b, badge_count):
                    berry_name = b
                    berry_needs_equip = True
                    break

        if not berry_name:
            continue

        # Check which bosses have confusion-inducing moves
        for boss_idx, boss in enumerate(boss_team):
            b_species = boss["species"]
            b_level = boss["level"]
            m = get_matchup(matchups, sp, b_species, b_level)
            if not m or not m.get("best_outgoing"):
                continue

            # Check if this boss actually has confusion moves
            conf_risk = _boss_confusion_risk(m, m.get("turns_to_ko_boss", [1, 2])[1])
            if conf_risk["risk_level"] == "none":
                continue

            # Only worth a berry plan if confusion risk is medium/high
            # and the mon can actually fight this boss (even risky).
            # Also allow close fights: mon survives 2+ turns on average
            # (confusion protection can tip the balance).
            b_hp = get_hp(matchups, sp)
            if b_hp <= 0:
                continue
            can_fight = (can_handle(m, b_hp, is_switch=False)
                         or can_handle_risky(m, b_hp, is_switch=False))
            if not can_fight:
                # Check if it's a close fight: mon survives 2+ turns
                worst_in = m.get("worst_incoming")
                boss_dmg = worst_in["damage_range"][1] if worst_in else 0
                if boss_dmg <= 0:
                    continue  # Immune — use normal plan
                turns_alive = max(0, (b_hp - 1) // boss_dmg)
                if turns_alive < 2:
                    continue  # OHKO'd or 1 turn — berry won't help

            plan = _simulate_berry_plan(
                party, boss_team, matchups, pivot_damage,
                b_idx, boss_idx, berry_name, conf_risk)
            if plan:
                # Add preparation if berry needs equipping
                if berry_needs_equip:
                    plan.setdefault("preparations", []).append({
                        "type": "equip_berry",
                        "species": sp,
                        "berry": berry_name,
                    })
                plans.append(plan)

    # ── Rampage-aware berry plans ─────────────────────────────────────────
    # Pattern: mon with Thrash/Outrage/Petal Dance as best move sweeps bosses,
    # but rampage confusion makes it risky. Persim/Lum Berry cures the
    # post-rampage confusion, making the sweep safe.
    _RAMPAGE_MOVES = {"Thrash", "Outrage", "Petal Dance"}
    for b_idx, b_mon in enumerate(party):
        sp = b_mon["species"]
        # Check each boss to see if this mon's best move is a rampage move
        for boss_i, boss in enumerate(boss_team):
            b_species = boss["species"]
            b_level = boss["level"]
            m = get_matchup(matchups, sp, b_species, b_level)
            if not m or not m.get("best_outgoing"):
                continue
            best_move = m["best_outgoing"].get("move", "")
            if best_move not in _RAMPAGE_MOVES:
                continue
            # Check if this mon can solo (even risky) with the rampage move
            b_hp = get_hp(matchups, sp)
            if b_hp <= 0:
                continue
            if not (can_handle(m, b_hp, is_switch=False)
                    or can_handle_risky(m, b_hp, is_switch=False)):
                continue
            # Check if berry is available
            berry_name = None
            berry_needs_equip = False
            item = b_mon.get("item", "")
            if item in ("Persim Berry", "Lum Berry"):
                if _berry_available_at_badge(item, badge_count):
                    berry_name = item
            else:
                for b in ("Persim Berry", "Lum Berry"):
                    if _berry_available_at_badge(b, badge_count):
                        berry_name = b
                        berry_needs_equip = True
                        break
            if not berry_name:
                continue
            # Check that the rampage confusion actually matters
            # (boss must deal meaningful damage for confusion to be risky)
            worst_in = m.get("worst_incoming")
            boss_dmg = worst_in["damage_range"][1] if worst_in else 0
            if boss_dmg <= 0:
                continue  # Boss can't hurt us, confusion doesn't matter
            # The berry cures post-rampage confusion, saving ~50% of
            # confusion turns worth of damage. Generate the plan.
            plan = _simulate_rampage_berry_plan(
                party, boss_team, matchups, pivot_damage,
                b_idx, boss_i, berry_name, best_move)
            if plan:
                if berry_needs_equip:
                    plan.setdefault("preparations", []).append({
                        "type": "equip_berry",
                        "species": sp,
                        "berry": berry_name,
                    })
                plans.append(plan)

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



def _simulate_encore_lock_plan(party, boss_team, matchups, pivot_damage,
                               solo_idx, encore_idx, encore_move,
                               target_boss_idx=1):
    """Simulate: solo_mon KOs boss1, encore_mon switches in vs target boss,
    uses Encore to lock safe damaging move, then sweeps while locked.

    Pattern: e.g. Geodude KOs Pidgeotto → Clefable switches in →
    Encore locks Vine Whip (avoiding Sleep Powder) → Secret Power sweep.
    """
    if len(boss_team) < 2 or target_boss_idx >= len(boss_team):
        return None

    hp_remaining = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_death_risk = 0

    solo_mon = party[solo_idx]["species"]
    encore_mon = party[encore_idx]["species"]
    remaining_bosses = list(boss_team)

    # ── Phase 1: solo_mon fights bosses before the target ──────────────
    for _ in range(target_boss_idx):
        if not remaining_bosses:
            return None
        boss = remaining_bosses.pop(0)
        b_species = boss["species"]
        b_level = boss["level"]

        m = get_matchup(matchups, solo_mon, b_species, b_level)
        cur_hp = hp_remaining.get(solo_mon, 0)

        if not m or not m.get("best_outgoing") or cur_hp <= 0:
            return None
        if not can_handle(m, cur_hp, is_switch=False):
            return None

        hp_w = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
        hp_b = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
        lost = cur_hp - hp_w
        total_hp_lost += max(0, lost)
        hp_remaining[solo_mon] = hp_w

        steps.append({
            "player": solo_mon,
            "boss": f"{b_species} Lv{b_level}",
            "action": "fight",
            "move": m["best_outgoing"]["move"],
            "turns": m["turns_to_ko_boss"][1],
            "hp_after": [hp_w, hp_b],
            "safe": True,
            "desc": m["best_outgoing"]["desc"],
            "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
        })

    # ── Phase 2: Switch to encore mon vs target boss ──────────────────
    if not remaining_bosses:
        return None

    target_boss = remaining_bosses.pop(0)
    tb_species = target_boss["species"]
    tb_level = target_boss["level"]

    # If encore_mon == solo_mon, no switch needed — already in
    if encore_mon != solo_mon:
        m_enc = get_matchup(matchups, encore_mon, tb_species, tb_level)
        if not m_enc:
            return None
        switch_dmg = m_enc.get("switch_in_damage", [0, 0])
        steps.append({
            "player": encore_mon,
            "boss": f"{tb_species} Lv{tb_level}",
            "action": "switch",
            "switch_damage": switch_dmg,
        })
        e_hp = hp_remaining[encore_mon]
        e_hp = max(0, e_hp - switch_dmg[1])
        hp_remaining[encore_mon] = e_hp
        if e_hp <= 0:
            return None

    # ── Phase 3: Use Encore (take 1 hit) ──────────────────────────────
    m_enc = get_matchup(matchups, encore_mon, tb_species, tb_level)
    if not m_enc:
        return None

    worst_in = m_enc.get("worst_incoming")
    boss_dmg = worst_in["damage_range"][1] if worst_in else 0
    e_hp = hp_remaining[encore_mon]
    hp_after_encore = e_hp - boss_dmg
    if hp_after_encore <= 0:
        return None  # Dies before Encore resolves

    hp_remaining[encore_mon] = hp_after_encore
    total_hp_lost += boss_dmg

    steps.append({
        "player": encore_mon,
        "boss": f"{tb_species} Lv{tb_level}",
        "action": f"encore_lock ({encore_move['name']})",
        "move": encore_move["name"],
        "turns": 1,
        "hp_after": [hp_after_encore, hp_after_encore],
        "safe": True,
        "desc": f"Lock boss into safe damaging move with {encore_move['name']}",
        "boss_move_desc": worst_in["desc"] if worst_in else "",
    })

    # ── Phase 4: Sweep target boss (locked into damaging move only) ───
    # Boss is locked into its safe damaging move — no status threat.
    # We only take damage from the locked move, not the worst-case.
    # Find the safe damaging move's damage from incoming list.
    locked_dmg = 0
    for inc in m_enc.get("incoming", []):
        if inc.get("error"):
            continue
        dmg = inc.get("damage_range", [0, 0])
        if dmg[1] > 0:
            # Use the lowest-damage move the boss could be locked into
            if locked_dmg == 0 or dmg[1] < locked_dmg:
                locked_dmg = dmg[1]

    # If no damaging move found (shouldn't happen — has_useful_encore checks),
    # fall back to worst incoming
    if locked_dmg == 0:
        locked_dmg = boss_dmg

    best_out = m_enc.get("best_outgoing")
    if not best_out:
        return None

    boss_hp = m_enc.get("boss_hp", 9999)
    player_dmg_avg = sum(best_out["damage_range"]) / 2
    if player_dmg_avg <= 0:
        return None

    turns_to_kill = max(1, math.ceil(boss_hp / player_dmg_avg))
    # Encore lasts 3-6 turns in Gen 3 (avg ~4.5) — enough for most fights
    # Damage taken = (turns_to_kill - 1) * locked_dmg (last turn kills boss)
    sweep_damage = locked_dmg * max(0, turns_to_kill - 1)
    hp_after_sweep = max(0, hp_after_encore - sweep_damage)

    lost = hp_after_encore - hp_after_sweep
    total_hp_lost += max(0, lost)
    hp_remaining[encore_mon] = hp_after_sweep

    is_safe = hp_after_sweep > 0
    if not is_safe:
        if not can_handle_risky(m_enc, hp_after_encore, is_switch=False):
            deaths += 1
            max_death_risk = 100
        else:
            max_death_risk = max(max_death_risk, 40)

    steps.append({
        "player": encore_mon,
        "boss": f"{tb_species} Lv{tb_level}",
        "action": "fight (encore-locked)",
        "move": best_out["move"],
        "turns": turns_to_kill,
        "hp_after": [hp_after_sweep, hp_after_encore],
        "safe": is_safe,
        "desc": f"Sweep while locked into safe move (~{turns_to_kill} turns)",
        "boss_move_desc": f"Locked into damaging move by {encore_move['name']}",
    })

    # ── Phase 5: Greedy cleanup of remaining bosses ───────────────────
    current = encore_mon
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
        "lead": party[solo_idx]["species"],
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_death_risk,
        "strategy": f"encore_lock:{encore_move['name']}",
    }



def _simulate_para_fish_plan(party, boss_team, matchups, pivot_damage,
                              fisher_idx, fighter_idx, fish_turns,
                              para_probability):
    """Simulate: fisher mon uses para-secondary move N times to fish for
    paralysis on boss1, then switches to fighter who fights with para benefit.

    Models the expert pattern: e.g. Wigglytuff Secret Powers Starmie 2-3x
    (fishing for 30% para each hit) → para procs → switch to cleanup mon
    who fights with 25% skip advantage.
    """
    if not boss_team:
        return None

    hp_remaining = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_death_risk = 0

    fisher_mon = party[fisher_idx]["species"]
    fighter_mon = party[fighter_idx]["species"]
    remaining_bosses = list(boss_team)

    # ── Phase 1: Fisher uses para-secondary move N times ─────────────
    boss1 = remaining_bosses.pop(0)
    b1_species = boss1["species"]
    b1_level = boss1["level"]

    m_fish = get_matchup(matchups, fisher_mon, b1_species, b1_level)
    if not m_fish or not m_fish.get("best_outgoing"):
        return None

    fish_hp = hp_remaining[fisher_mon]
    if fish_hp <= 0:
        return None

    worst_in = m_fish.get("worst_incoming")
    boss_dmg = worst_in["damage_range"][1] if worst_in else 0
    if boss_dmg <= 0:
        return None

    actual_turns = min(fish_turns, max(0, (fish_hp - 1) // max(1, boss_dmg)))
    if actual_turns < 1:
        return None

    # Fisher deals damage + fishes for para
    out_avg = sum(m_fish["best_outgoing"]["damage_range"]) / 2
    fish_damage = int(out_avg * actual_turns)
    fish_damage_taken = boss_dmg * actual_turns

    # Account for para skip during fishing turns (if para procs mid-fight)
    # Expected: first few turns no para, later turns might have para
    avg_para_turn = max(1, int(actual_turns * (1 - para_probability / 2)))
    para_skip_turns = max(0, actual_turns - avg_para_turn)
    fish_damage_taken = int(fish_damage_taken * (1 - 0.25 * (para_skip_turns / max(1, actual_turns))))

    fish_hp_after = max(0, fish_hp - fish_damage_taken)
    total_hp_lost += fish_hp - fish_hp_after
    hp_remaining[fisher_mon] = fish_hp_after

    fish_move = m_fish["best_outgoing"]["move"]

    steps.append({
        "player": fisher_mon,
        "boss": f"{b1_species} Lv{b1_level}",
        "action": f"chip_lead ({fish_move} — para fish)",
        "move": fish_move,
        "turns": actual_turns,
        "hp_after": [fish_hp_after, fish_hp_after],
        "safe": fish_hp_after > 0,
        "desc": (f"Fish for paralysis: {fish_move} {actual_turns}x "
                 f"({para_probability:.0%} para chance, ~{fish_damage} dmg)"),
        "boss_move_desc": worst_in["desc"] if worst_in else "",
    })

    # ── Phase 2: Switch to fighter with para benefit ─────────────────
    m_fight = get_matchup(matchups, fighter_mon, b1_species, b1_level)
    if not m_fight or not m_fight.get("best_outgoing"):
        return None

    switch_dmg = m_fight.get("switch_in_damage", [0, 0])
    steps.append({
        "player": fighter_mon,
        "boss": f"{b1_species} Lv{b1_level}",
        "action": "switch",
        "switch_damage": switch_dmg,
    })

    fight_hp = hp_remaining[fighter_mon]
    fight_hp_after_switch = max(0, fight_hp - switch_dmg[1])
    if fight_hp_after_switch <= 0:
        return None

    # Calculate fight outcome with paralysis:
    # Para: 25% skip chance + speed halved
    # Scale boss damage by (1 - para_probability * 0.25)
    hp_worst = hp_after_fight(m_fight, fight_hp, is_switch=True, worst_case=True)

    # Simpler model: para discount = probability * 0.25 damage reduction
    para_discount = 1.0 - para_probability * 0.25
    normal_loss = fight_hp - hp_worst
    adjusted_loss = max(0, int(normal_loss * para_discount))
    hp_worst_adj = max(0, fight_hp_after_switch - adjusted_loss)

    # Boss HP already reduced by chip damage
    boss_hp = m_fight.get("boss_hp", 9999)
    boss_hp_after_chip = max(0, boss_hp - fish_damage)

    # Fewer turns needed = less damage taken
    out_avg_fighter = sum(m_fight["best_outgoing"]["damage_range"]) / 2
    if out_avg_fighter <= 0:
        return None

    full_turns = max(1, math.ceil(boss_hp / out_avg_fighter))
    reduced_turns = max(1, math.ceil(boss_hp_after_chip / out_avg_fighter))
    turn_scale = reduced_turns / full_turns if full_turns > 0 else 1.0

    hp_worst_adj = max(0, int(fight_hp_after_switch - adjusted_loss * turn_scale))

    lost = fight_hp_after_switch - hp_worst_adj
    total_hp_lost += max(0, lost)
    hp_remaining[fighter_mon] = hp_worst_adj

    is_safe = hp_worst_adj > 0
    if not is_safe:
        if not can_handle_risky(m_fight, fight_hp_after_switch, is_switch=False):
            deaths += 1
            max_death_risk = 100
        else:
            max_death_risk = max(max_death_risk, 40)

    steps.append({
        "player": fighter_mon,
        "boss": f"{b1_species} Lv{b1_level}",
        "action": f"fight (para fish: {para_probability:.0%} para)",
        "move": m_fight["best_outgoing"]["move"],
        "turns": reduced_turns,
        "hp_after": [hp_worst_adj, fight_hp_after_switch],
        "safe": is_safe,
        "desc": f"Fight with para advantage (~{reduced_turns}t, boss has {para_probability:.0%} para chance)",
        "boss_move_desc": m_fight["worst_incoming"]["desc"] if m_fight.get("worst_incoming") else "",
    })

    # ── Phase 3: Greedy cleanup of remaining bosses ──────────────────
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
        "lead": party[fisher_idx]["species"],
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_death_risk,
        "strategy": f"para_fish:{fish_move}",
    }


def _simulate_berry_plan(party, boss_team, matchups, pivot_damage,
                          berry_idx, target_boss_idx, berry_name, conf_risk):
    """Simulate a plan where berry mon leads/fights using berry to negate confusion.

    Pattern: mon with Persim/Lum Berry fights a confusion-inducing boss.
    The berry auto-cures the first confusion, making the fight much safer.
    After berry is consumed, remaining bosses are handled via greedy cleanup.
    """
    if not boss_team or target_boss_idx >= len(boss_team):
        return None

    hp_remaining = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_death_risk = 0

    berry_mon = party[berry_idx]["species"]
    remaining_bosses = list(boss_team)

    # ── Phase 1: Handle bosses before the target (if any) ──────────────
    # If berry mon isn't leading vs the target boss, it needs to get there.
    # Simplest: fight earlier bosses normally (no confusion moves from them usually).
    for _ in range(target_boss_idx):
        if not remaining_bosses:
            return None
        boss = remaining_bosses.pop(0)
        b_species = boss["species"]
        b_level = boss["level"]

        m = get_matchup(matchups, berry_mon, b_species, b_level)
        cur_hp = hp_remaining.get(berry_mon, 0)

        if not m or not m.get("best_outgoing") or cur_hp <= 0:
            return None

        if not can_handle(m, cur_hp, is_switch=False):
            return None

        hp_w = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
        hp_b = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
        lost = cur_hp - hp_w
        total_hp_lost += max(0, lost)
        hp_remaining[berry_mon] = hp_w

        steps.append({
            "player": berry_mon,
            "boss": f"{b_species} Lv{b_level}",
            "action": "fight",
            "move": m["best_outgoing"]["move"],
            "turns": m["turns_to_ko_boss"][1],
            "hp_after": [hp_w, hp_b],
            "safe": True,
            "desc": m["best_outgoing"]["desc"],
            "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
        })

    # ── Phase 2: Fight the target boss with berry protection ───────────
    if not remaining_bosses:
        return None

    target_boss = remaining_bosses.pop(0)
    tb_species = target_boss["species"]
    tb_level = target_boss["level"]

    m = get_matchup(matchups, berry_mon, tb_species, tb_level)
    if not m or not m.get("best_outgoing"):
        return None

    cur_hp = hp_remaining.get(berry_mon, 0)
    if cur_hp <= 0:
        return None

    # Calculate fight outcome with berry protection
    hp_worst = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
    hp_best = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)

    # Berry negates confusion self-damage — remove the confusion HP penalty
    # The base hp_after_fight doesn't model confusion, so we calculate the
    # confusion HP cost separately and adjust
    turns = m.get("turns_to_ko_boss", [1, 2])[1]
    # Build mon dict with berry equipped (may be a preparation step)
    berry_mon_dict = dict(party[berry_idx])
    if berry_mon_dict.get("item", "") not in ("Persim Berry", "Lum Berry"):
        berry_mon_dict["item"] = berry_name
    conf_hp_cost, berry_consumed = _effective_confusion_hp_cost(
        conf_risk, berry_mon_dict, turns, cur_hp)

    if not berry_consumed:
        return None  # No berry benefit — not a berry plan

    # Berry removes confusion cost: add back the HP that would be lost
    hp_worst_adj = min(cur_hp, hp_worst + conf_hp_cost)
    hp_best_adj = min(cur_hp, hp_best + conf_hp_cost)

    lost = cur_hp - hp_worst_adj
    total_hp_lost += max(0, lost)
    hp_remaining[berry_mon] = hp_worst_adj

    is_safe = hp_worst_adj > 0
    if not is_safe:
        if not can_handle_risky(m, cur_hp, is_switch=False):
            deaths += 1
            max_death_risk = 100
        else:
            max_death_risk = max(max_death_risk, 30)

    steps.append({
        "player": berry_mon,
        "boss": f"{tb_species} Lv{tb_level}",
        "action": f"fight ({berry_name} protects)",
        "move": m["best_outgoing"]["move"],
        "turns": turns,
        "hp_after": [hp_worst_adj, hp_best_adj],
        "safe": is_safe,
        "desc": (f"{m['best_outgoing']['desc']} — {berry_name} cures "
                 f"confusion from {', '.join(conf_risk.get('confuse_moves', []))}"),
        "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
        "berry_protection": berry_name,
    })

    # ── Phase 3: Greedy cleanup of remaining bosses ────────────────────
    current = berry_mon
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
        "lead": party[berry_idx]["species"],
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_death_risk,
        "strategy": f"berry_aware:{berry_name}",
    }


def _simulate_rampage_berry_plan(party, boss_team, matchups, pivot_damage,
                                  rampage_idx, target_boss_idx, berry_name,
                                  rampage_move_name):
    """Simulate a plan where rampage mon sweeps bosses with berry curing
    post-rampage confusion.

    Pattern: mon uses Thrash/Outrage/Petal Dance, gets locked for 2-3 turns,
    then gets confused. Persim/Lum Berry auto-cures the confusion.
    """
    if not boss_team or target_boss_idx >= len(boss_team):
        return None

    hp_remaining = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_death_risk = 0

    rampage_mon = party[rampage_idx]["species"]
    remaining_bosses = list(boss_team)

    # Handle bosses before the target
    for _ in range(target_boss_idx):
        if not remaining_bosses:
            return None
        boss = remaining_bosses.pop(0)
        b_species = boss["species"]
        b_level = boss["level"]

        m = get_matchup(matchups, rampage_mon, b_species, b_level)
        cur_hp = hp_remaining.get(rampage_mon, 0)

        if not m or not m.get("best_outgoing") or cur_hp <= 0:
            return None
        if not can_handle(m, cur_hp, is_switch=False):
            return None

        hp_w = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
        hp_b = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
        lost = cur_hp - hp_w
        total_hp_lost += max(0, lost)
        hp_remaining[rampage_mon] = hp_w

        steps.append({
            "player": rampage_mon,
            "boss": f"{b_species} Lv{b_level}",
            "action": "fight",
            "move": m["best_outgoing"]["move"],
            "turns": m["turns_to_ko_boss"][1],
            "hp_after": [hp_w, hp_b],
            "safe": True,
            "desc": m["best_outgoing"]["desc"],
            "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
        })

    # Fight the target boss with rampage move + berry protection
    if not remaining_bosses:
        return None

    target_boss = remaining_bosses.pop(0)
    tb_species = target_boss["species"]
    tb_level = target_boss["level"]

    m = get_matchup(matchups, rampage_mon, tb_species, tb_level)
    if not m or not m.get("best_outgoing"):
        return None

    cur_hp = hp_remaining.get(rampage_mon, 0)
    if cur_hp <= 0:
        return None

    # Calculate fight outcome WITHOUT rampage confusion (berry cures it)
    hp_worst = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
    hp_best = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)

    # Berry removes the rampage confusion cost that combat_damage() would add
    # Calculate what the rampage confusion cost would be and add it back
    worst_in = m.get("worst_incoming")
    boss_dmg_max = worst_in["damage_range"][1] if worst_in else 0
    if boss_dmg_max > 0:
        confusion_cost = int(boss_dmg_max * 3.5 * 0.5)
        hp_worst = min(cur_hp, hp_worst + confusion_cost)
        hp_best = min(cur_hp, hp_best + confusion_cost)

    lost = cur_hp - hp_worst
    total_hp_lost += max(0, lost)
    hp_remaining[rampage_mon] = hp_worst

    is_safe = hp_worst > 0
    if not is_safe:
        if not can_handle_risky(m, cur_hp, is_switch=False):
            deaths += 1
            max_death_risk = 100
        else:
            max_death_risk = max(max_death_risk, 30)

    steps.append({
        "player": rampage_mon,
        "boss": f"{tb_species} Lv{tb_level}",
        "action": f"fight ({rampage_move_name} + {berry_name})",
        "move": rampage_move_name,
        "turns": m.get("turns_to_ko_boss", [1, 2])[1],
        "hp_after": [hp_worst, hp_best],
        "safe": is_safe,
        "desc": (f"{rampage_move_name} sweep — {berry_name} cures "
                 f"post-rampage confusion"),
        "boss_move_desc": worst_in["desc"] if worst_in else "",
        "berry_protection": berry_name,
    })

    # Greedy cleanup of remaining bosses
    current = rampage_mon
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
        "lead": party[rampage_idx]["species"],
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_death_risk,
        "strategy": f"rampage_berry:{rampage_move_name}",
    }


def _annotate_plans(plans, matchups):
    """Post-process plans to add crit survival data, immunity pivot flags,
    recovery/confusion warnings, and strategy labels."""
    for plan in plans:
        has_crit_risk = False
        has_recovery_risk = False
        has_confusion_risk = False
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

                # Recovery vulnerability check
                if m:
                    best_out = m.get("best_outgoing")
                    if best_out:
                        player_dmg_avg = sum(best_out["damage_range"]) / 2
                        boss_hp = m.get("boss_hp", 0)
                        rv = _recovery_vulnerability(m, player_dmg_avg, boss_hp)
                        step["recovery_vulnerable"] = rv["vulnerable"]
                        if rv["vulnerable"]:
                            step["recovery_warning"] = (
                                f"Boss can Recover (~{rv['heal_amount']} HP). "
                                f"Need >{rv['dmg_threshold']} dmg/hit to prevent stalling."
                            )
                            has_recovery_risk = True

                    # Confusion risk check from boss moves
                    turns = step.get("turns", 2)
                    conf = _boss_confusion_risk(m, turns)
                    step["confusion_risk"] = conf
                    # Skip confusion warning if step has berry protection
                    if step.get("berry_protection"):
                        step["confusion_risk"]["risk_level"] = "none"
                    elif conf["risk_level"] in ("medium", "high"):
                        has_confusion_risk = True
                        step["confusion_warning"] = (
                            f"{conf['cumulative_risk']:.0%} confusion risk "
                            f"from {', '.join(conf['confuse_moves'])} over {turns} turns"
                        )

                    # Free-turn prediction from AI behavior
                    # Check if the first fight step vs a boss might be a free turn
                    # (boss uses non-damaging setup move on turn 1)
                    if m:
                        # Determine turn number: count previous fight steps vs same boss
                        boss_str = step.get("boss", "")
                        prev_vs_boss = sum(1 for s in plan["steps"][:plan["steps"].index(step)]
                                           if s.get("boss") == boss_str
                                           and ("fight" in s.get("action", "") or "tag" in s.get("action", "")))
                        free = _predict_free_turn(m, turn=prev_vs_boss + 1)
                        if free["free_turn_prob"] >= 0.25:
                            step["free_turn_prediction"] = free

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
        plan["has_recovery_risk"] = has_recovery_risk
        plan["has_confusion_risk"] = has_confusion_risk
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

