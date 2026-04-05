"""DFS exhaustive search for optimal battle plans.

Searches all possible handler assignments across boss mons to find
the plan with fewest deaths and lowest HP cost.
"""

import math

from analysis.battle.matchup import (
    get_matchup, is_immune_to_boss, has_leech_seed,
    can_handle, can_handle_risky, hp_after_fight,
    voluntary_switch_dmg, get_hp,
)
from analysis.battle.planner.plan_helpers import ai_next_boss as _ai_next_boss


def _search_optimal_plan(party, boss_team, matchups, pivot_damage):
    """DFS search for optimal handler assignments across all boss mons."""
    hp_pool = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    best = [None]
    results = []

    relevant = []
    for p in party:
        sp = p["species"]
        if hp_pool.get(sp, 0) <= 0:
            continue
        has_data = False
        for b in boss_team:
            m = get_matchup(matchups, sp, b["species"], b["level"])
            if m and m.get("best_outgoing"):
                has_data = True
                break
        if has_data:
            relevant.append(p)

    for lead_idx in range(len(relevant)):
        lead = relevant[lead_idx]["species"]
        _dfs_search(
            relevant, list(boss_team), matchups, pivot_damage,
            dict(hp_pool), lead, [], 0, 0, 0, True,
            results, best, lead, frozenset([lead])
        )
        if len(results) >= 200:
            break

    return results



def _dfs_search(party, remaining_bosses, matchups, pivot_damage,
                hp_remaining, current, steps, deaths, max_risk, total_hp_lost,
                first_boss, results, best, lead_name, used_mons):
    """Recursive DFS to find optimal battle plan."""
    if not remaining_bosses:
        plan = {
            "lead": lead_name,
            "steps": list(steps),
            "deaths": deaths,
            "max_death_risk": max_risk,
            "total_hp_lost": total_hp_lost,
        }
        results.append(plan)
        score = (deaths, max_risk, total_hp_lost)
        if best[0] is None or score < best[0]:
            best[0] = score
        return

    if len(results) >= 200:
        return

    if best[0] is not None:
        if deaths > best[0][0] + 1:
            return

    if first_boss:
        boss = remaining_bosses[0]
        rest = remaining_bosses[1:]
    else:
        next_idx = _ai_next_boss(remaining_bosses, matchups, current)
        boss = remaining_bosses[next_idx]
        rest = remaining_bosses[:next_idx] + remaining_bosses[next_idx + 1:]

    b_species = boss["species"]
    b_level = boss["level"]

    candidates = []
    for p in party:
        handler = p["species"]
        p_hp = hp_remaining.get(handler, 0)
        if p_hp <= 0:
            continue
        if handler not in used_mons and len(used_mons) >= 6:
            continue
        m = get_matchup(matchups, handler, b_species, b_level)
        if not m or not m.get("best_outgoing"):
            continue

        is_switch = (handler != current)
        vsd = (voluntary_switch_dmg(matchups, pivot_damage, current, handler,
                                    b_species, b_level) if is_switch else None)

        if can_handle(m, p_hp, is_switch=is_switch, vol_switch_dmg=vsd):
            hp_w = hp_after_fight(m, p_hp, is_switch=is_switch, worst_case=True, vol_switch_dmg=vsd)
            hp_b = hp_after_fight(m, p_hp, is_switch=is_switch, worst_case=False, vol_switch_dmg=vsd)
            immune = is_immune_to_boss(m)
            candidates.append((0, 0 if immune else 1, hp_w, handler, m, is_switch, vsd, hp_w, hp_b))
        elif can_handle_risky(m, p_hp, is_switch=is_switch, vol_switch_dmg=vsd):
            hp_w = hp_after_fight(m, p_hp, is_switch=is_switch, worst_case=True, vol_switch_dmg=vsd)
            hp_b = hp_after_fight(m, p_hp, is_switch=is_switch, worst_case=False, vol_switch_dmg=vsd)
            candidates.append((1, 1, hp_w, handler, m, is_switch, vsd, hp_w, hp_b))

    candidates.sort(key=lambda c: (c[0], c[1], -c[2]))

    explored_any = False
    for priority, _, _, handler, m, is_switch, vsd, hp_worst, hp_best in candidates:
        explored_any = True
        new_steps = list(steps)
        new_hp = dict(hp_remaining)
        new_deaths = deaths
        new_risk = max_risk
        new_hp_lost = total_hp_lost

        if is_switch:
            switch_dmg = vsd if vsd is not None else m.get("switch_in_damage", [0, 0])
            new_steps.append({
                "player": handler,
                "boss": f"{b_species} Lv{b_level}",
                "action": "switch",
                "switch_damage": switch_dmg,
            })

        p_hp = hp_remaining[handler]
        lost = p_hp - hp_worst
        new_hp_lost += max(0, lost)
        new_hp[handler] = hp_worst

        if priority == 0:
            new_steps.append({
                "player": handler,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight",
                "move": m["best_outgoing"]["move"],
                "turns": m["turns_to_ko_boss"][1],
                "hp_after": [hp_worst, hp_best],
                "safe": True,
                "desc": m["best_outgoing"]["desc"],
                "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
            })
        else:
            is_death = hp_worst <= 0
            new_deaths += (1 if is_death else 0)
            new_risk = max(new_risk, 100 if is_death else 50)
            new_steps.append({
                "player": handler,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight (DEATH)" if is_death else "fight (RISKY)",
                "move": m["best_outgoing"]["move"],
                "turns": m["turns_to_ko_boss"][1],
                "hp_after": [hp_worst, hp_best],
                "safe": False,
                "desc": m["best_outgoing"]["desc"],
                "boss_move_desc": m["worst_incoming"]["desc"] if m.get("worst_incoming") else "",
            })

        _dfs_search(party, rest, matchups, pivot_damage,
                     new_hp, handler, new_steps, new_deaths, new_risk, new_hp_lost,
                     False, results, best, lead_name,
                     used_mons | frozenset([handler]))

    # Chip-first: current mon chips, then finisher switches in
    cur_hp = hp_remaining.get(current, 0)
    m_cur = get_matchup(matchups, current, b_species, b_level) if cur_hp > 0 else None
    has_seed = has_leech_seed(m_cur) if m_cur else False
    if m_cur and m_cur.get("best_outgoing") and (
            m_cur["best_outgoing"]["damage_range"][0] > 0 or has_seed):
        out_min = m_cur["best_outgoing"]["damage_range"][0]
        out_max = m_cur["best_outgoing"]["damage_range"][1]
        in_max = (m_cur["worst_incoming"]["damage_range"][1]
                  if m_cur.get("worst_incoming") else 0)
        boss_hp_total = m_cur.get("boss_hp", 9999)
        seed_dmg = boss_hp_total // 8 if has_seed else 0

        if in_max > 0:
            if m_cur["player_faster"]:
                safe_chip = max(0, (cur_hp - 1) // in_max)
            else:
                safe_chip = max(0, (cur_hp - 1) // in_max)
                if safe_chip > 0:
                    safe_chip -= 1
        else:
            safe_chip = 99

        for chip_n in range(1, min(safe_chip, 3) + 1):
            chip_worst = chip_n * out_min + chip_n * seed_dmg
            boss_rem_worst = boss_hp_total - chip_worst
            if boss_rem_worst <= 0:
                break

            chip_dmg_taken = chip_n * in_max
            cur_hp_after = cur_hp - chip_dmg_taken
            if cur_hp_after <= 0:
                break

            for p2 in party:
                finisher = p2["species"]
                if finisher == current:
                    continue
                if finisher not in used_mons and len(used_mons) >= 6:
                    continue
                f_hp = hp_remaining.get(finisher, 0)
                if f_hp <= 0:
                    continue
                f_m = get_matchup(matchups, finisher, b_species, b_level)
                if not f_m or not f_m.get("best_outgoing"):
                    continue
                f_out_min = f_m["best_outgoing"]["damage_range"][0]
                if f_out_min <= 0:
                    continue

                f_switch = f_m.get("switch_in_damage", [0, 0])
                f_in_max = (f_m["worst_incoming"]["damage_range"][1]
                            if f_m.get("worst_incoming") else 0)

                eff_f_out_min = f_out_min + seed_dmg
                finish_turns = math.ceil(boss_rem_worst / max(1, eff_f_out_min))
                finish_hits = (max(0, finish_turns - 1)
                               if f_m["player_faster"] else finish_turns)
                finish_total_dmg = f_switch[1] + finish_hits * f_in_max
                f_hp_after = f_hp - finish_total_dmg

                if f_hp_after > 0:
                    explored_any = True
                    new_steps = list(steps)
                    new_hp = dict(hp_remaining)

                    chip_best = chip_n * out_max + chip_n * seed_dmg
                    boss_rem_best = max(0, boss_hp_total - chip_best)

                    new_steps.append({
                        "player": current,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "tag_chip",
                        "chip_hits": chip_n,
                        "chip_damage": [chip_worst, chip_best],
                        "boss_hp": boss_hp_total,
                        "boss_remaining": [max(0, boss_rem_worst), boss_rem_best],
                        "desc": m_cur["best_outgoing"]["desc"],
                        "boss_move_desc": (m_cur["worst_incoming"]["desc"]
                                           if m_cur.get("worst_incoming") else ""),
                    })
                    new_hp[current] = cur_hp_after

                    f_out_max = f_m["best_outgoing"]["damage_range"][1]
                    eff_f_out_max = f_out_max + seed_dmg
                    ft_best = math.ceil(max(1, boss_rem_best) / max(1, eff_f_out_max))
                    fh_best = (max(0, ft_best - 1)
                               if f_m["player_faster"] else ft_best)
                    f_in_min = (f_m["worst_incoming"]["damage_range"][0]
                                if f_m.get("worst_incoming") else 0)
                    f_hp_best = f_hp - f_switch[0] - fh_best * f_in_min

                    new_steps.append({
                        "player": finisher,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "tag_finish",
                        "switch_damage": f_switch,
                        "turns": finish_turns,
                        "hp_after": [max(0, f_hp_after), max(0, f_hp_best)],
                        "safe": True,
                        "desc": f_m["best_outgoing"]["desc"],
                        "boss_move_desc": (f_m["worst_incoming"]["desc"]
                                           if f_m.get("worst_incoming") else ""),
                    })
                    new_hp[finisher] = max(0, f_hp_after)

                    new_hp_lost = (total_hp_lost
                                   + (cur_hp - cur_hp_after)
                                   + (f_hp - max(0, f_hp_after)))
                    _dfs_search(
                        party, rest, matchups, pivot_damage,
                        new_hp, finisher, new_steps, deaths, max_risk,
                        new_hp_lost, False, results, best, lead_name,
                        used_mons | frozenset([finisher])
                    )

    if not explored_any:
        m = get_matchup(matchups, current, b_species, b_level)
        if m:
            hp_w = hp_after_fight(m, cur_hp, worst_case=True)
            hp_b = hp_after_fight(m, cur_hp, worst_case=False)
        else:
            hp_w, hp_b = 0, 0

        new_steps = list(steps)
        new_hp = dict(hp_remaining)
        new_steps.append({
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
        new_hp[current] = hp_w
        _dfs_search(
            party, rest, matchups, pivot_damage,
            new_hp, current, new_steps, deaths + 1, max(max_risk, 100),
            total_hp_lost + max(0, cur_hp),
            False, results, best, lead_name, used_mons
        )

