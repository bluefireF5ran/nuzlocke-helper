"""Greedy battle plan simulation.

Simulates battle plans using greedy lead-first logic with switch
optimization, tag-team fallbacks, and ordered party simulation.
"""

from analysis.battle.matchup import (
    get_matchup, is_immune_to_boss,
    can_handle, can_handle_risky, hp_after_fight,
    voluntary_switch_dmg, get_hp, combat_damage,
)
from analysis.battle.planner.plan_helpers import ai_next_boss as _ai_next_boss
from analysis.battle.planner.tag_team import (
    try_safe_tag_team, try_tag_team, find_pivot,
)


def _greedy_switch(party, matchups, pivot_damage, current, b_species, b_level,
                   hp_remaining, steps):
    """Find and execute the best switch for greedy plan continuation.

    Returns (new_current, deaths, max_risk, hp_lost) or None.
    """
    best_match = None
    best_hp_after = -1
    best_is_immune = False

    for p in party:
        p_species = p["species"]
        p_hp = hp_remaining.get(p_species, 0)
        if p_hp <= 0 or p_species == current:
            continue
        alt_m = get_matchup(matchups, p_species, b_species, b_level)
        vsd = voluntary_switch_dmg(matchups, pivot_damage, current, p_species,
                                   b_species, b_level)
        if alt_m and can_handle(alt_m, p_hp, is_switch=True, vol_switch_dmg=vsd):
            hp_after = hp_after_fight(alt_m, p_hp, is_switch=True,
                                      worst_case=True, vol_switch_dmg=vsd)
            immune = is_immune_to_boss(alt_m)
            if (immune and not best_is_immune) or \
               (immune == best_is_immune and hp_after > best_hp_after):
                best_hp_after = hp_after
                best_match = (p_species, alt_m, vsd)
                best_is_immune = immune

    if not best_match:
        # Try risky handlers
        for p in party:
            p_species = p["species"]
            p_hp = hp_remaining.get(p_species, 0)
            if p_hp <= 0 or p_species == current:
                continue
            alt_m = get_matchup(matchups, p_species, b_species, b_level)
            vsd = voluntary_switch_dmg(matchups, pivot_damage, current, p_species,
                                       b_species, b_level)
            if alt_m and can_handle_risky(alt_m, p_hp, is_switch=True, vol_switch_dmg=vsd):
                hp_after = hp_after_fight(alt_m, p_hp, is_switch=True,
                                          worst_case=False, vol_switch_dmg=vsd)
                if hp_after > best_hp_after:
                    best_hp_after = hp_after
                    best_match = (p_species, alt_m, vsd)

    if not best_match:
        return None

    p_species, alt_m, vsd = best_match
    p_hp = hp_remaining[p_species]
    switch_dmg = vsd if vsd is not None else alt_m.get("switch_in_damage", [0, 0])
    steps.append({
        "player": p_species,
        "boss": f"{b_species} Lv{b_level}",
        "action": "switch",
        "switch_damage": switch_dmg,
    })
    hp_w = hp_after_fight(alt_m, p_hp, is_switch=True, worst_case=True, vol_switch_dmg=vsd)
    hp_b = hp_after_fight(alt_m, p_hp, is_switch=True, worst_case=False, vol_switch_dmg=vsd)
    lost = p_hp - hp_w
    hp_remaining[p_species] = hp_w

    is_safe = can_handle(alt_m, p_hp, is_switch=True, vol_switch_dmg=vsd)
    deaths = 0
    risk = 0
    if not is_safe:
        if hp_w <= 0:
            deaths = 1
            risk = 100
        else:
            risk = 50

    steps.append({
        "player": p_species,
        "boss": f"{b_species} Lv{b_level}",
        "action": "fight" if is_safe else "fight (RISKY)",
        "move": alt_m["best_outgoing"]["move"] if alt_m.get("best_outgoing") else "?",
        "turns": alt_m["turns_to_ko_boss"][1],
        "hp_after": [hp_w, hp_b],
        "safe": is_safe,
        "desc": alt_m["best_outgoing"]["desc"] if alt_m.get("best_outgoing") else "",
        "boss_move_desc": alt_m["worst_incoming"]["desc"] if alt_m.get("worst_incoming") else "",
    })

    return (p_species, deaths, risk, max(0, lost))



# ─── Greedy simulation ───────────────────────────────────────────────────────

def _simulate_plan(party, boss_team, matchups, lead_idx, pivot_damage=None):
    if pivot_damage is None:
        pivot_damage = {}
    hp_remaining = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    current = party[lead_idx]["species"]
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_death_risk = 0

    remaining_bosses = list(boss_team)
    first_boss = True
    while remaining_bosses:
        if first_boss:
            boss = remaining_bosses.pop(0)
            first_boss = False
        else:
            next_idx = _ai_next_boss(remaining_bosses, matchups, current)
            boss = remaining_bosses.pop(next_idx)

        b_species = boss["species"]
        b_level = boss["level"]

        # Guard: no alive mons remain to fight
        if not any(hp_remaining.get(p["species"], 0) > 0 for p in party):
            remaining_bosses.insert(0, boss)
            break

        m = get_matchup(matchups, current, b_species, b_level)
        cur_hp = hp_remaining.get(current, 0)

        if m and can_handle(m, cur_hp, is_switch=False):
            hp_worst = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
            hp_best = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
            lost = cur_hp - hp_worst
            total_hp_lost += max(0, lost)
            hp_remaining[current] = hp_worst
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight",
                "move": m["best_outgoing"]["move"] if m["best_outgoing"] else "?",
                "turns": m["turns_to_ko_boss"][1],
                "hp_after": [hp_worst, hp_best],
                "safe": True,
                "desc": m["best_outgoing"]["desc"] if m["best_outgoing"] else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m["worst_incoming"] else "",
            })
            continue

        best_match = None
        best_hp_after = -1
        best_is_immune = False

        for p in party:
            p_species = p["species"]
            p_hp = hp_remaining.get(p_species, 0)
            if p_hp <= 0:
                continue
            alt_m = get_matchup(matchups, p_species, b_species, b_level)
            is_switch = (p_species != current)
            vsd = voluntary_switch_dmg(matchups, pivot_damage, current, p_species,
                                       b_species, b_level) if is_switch else None
            if alt_m and can_handle(alt_m, p_hp, is_switch=is_switch, vol_switch_dmg=vsd):
                hp_after = hp_after_fight(alt_m, p_hp, is_switch=is_switch, worst_case=True, vol_switch_dmg=vsd)
                immune = is_immune_to_boss(alt_m)
                if (immune and not best_is_immune) or \
                   (immune == best_is_immune and hp_after > best_hp_after):
                    best_hp_after = hp_after
                    best_match = (p_species, alt_m, vsd)
                    best_is_immune = immune

        if best_match:
            p_species, alt_m, vsd = best_match
            is_switch = (p_species != current)
            p_hp = hp_remaining[p_species]

            pivot = find_pivot(matchups, pivot_damage, party, b_species, b_level,
                               current, hp_remaining, p_species) if is_switch else None
            if pivot:
                bait = pivot["bait_mon"]
                steps.append({
                    "player": bait,
                    "boss": f"{b_species} Lv{b_level}",
                    "action": "pivot_bait",
                    "takes_move": pivot["bait_takes_move"],
                    "takes_dmg": pivot["bait_takes_dmg"],
                    "hp_after": pivot["bait_hp_after"],
                })
                total_hp_lost += pivot["bait_hp_before"] - pivot["bait_hp_after"]
                hp_remaining[bait] = pivot["bait_hp_after"]
                steps.append({
                    "player": p_species,
                    "boss": f"{b_species} Lv{b_level}",
                    "action": "pivot_switch",
                    "switch_damage": pivot["pivot_switch_dmg"],
                    "boss_move": pivot["boss_move_vs_bait"],
                    "hp_saved": pivot["hp_saved"],
                })
                combat_hp_w = p_hp - pivot["pivot_switch_dmg"][1]
                combat_hp_b = p_hp - pivot["pivot_switch_dmg"][0]
                combat_worst = combat_damage(alt_m, worst_case=True, combat_hp=max(0, combat_hp_w))
                combat_best = combat_damage(alt_m, worst_case=False, combat_hp=max(0, combat_hp_b))
                hp_worst = max(0, combat_hp_w - combat_worst)
                hp_best = max(0, combat_hp_b - combat_best)
            elif is_switch:
                switch_dmg = vsd if vsd is not None else alt_m.get("switch_in_damage", [0, 0])
                steps.append({
                    "player": p_species,
                    "boss": f"{b_species} Lv{b_level}",
                    "action": "switch",
                    "switch_damage": switch_dmg,
                })
                hp_worst = hp_after_fight(alt_m, p_hp, is_switch=True, worst_case=True, vol_switch_dmg=vsd)
                hp_best = hp_after_fight(alt_m, p_hp, is_switch=True, worst_case=False, vol_switch_dmg=vsd)
            else:
                hp_worst = hp_after_fight(alt_m, p_hp, is_switch=False, worst_case=True)
                hp_best = hp_after_fight(alt_m, p_hp, is_switch=False, worst_case=False)

            lost = p_hp - hp_worst
            total_hp_lost += max(0, lost)
            hp_remaining[p_species] = hp_worst
            current = p_species
            steps.append({
                "player": p_species,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight",
                "move": alt_m["best_outgoing"]["move"] if alt_m["best_outgoing"] else "?",
                "turns": alt_m["turns_to_ko_boss"][1],
                "hp_after": [hp_worst, hp_best],
                "safe": True,
                "desc": alt_m["best_outgoing"]["desc"] if alt_m["best_outgoing"] else "",
                "boss_move_desc": alt_m["worst_incoming"]["desc"] if alt_m["worst_incoming"] else "",
            })
        else:
            risky_match = None
            risky_hp_after = -1
            for p in party:
                p_species = p["species"]
                p_hp = hp_remaining.get(p_species, 0)
                if p_hp <= 0:
                    continue
                alt_m = get_matchup(matchups, p_species, b_species, b_level)
                is_switch = (p_species != current)
                vsd = voluntary_switch_dmg(matchups, pivot_damage, current, p_species,
                                           b_species, b_level) if is_switch else None
                if alt_m and can_handle_risky(alt_m, p_hp, is_switch=is_switch, vol_switch_dmg=vsd):
                    hp_after = hp_after_fight(alt_m, p_hp, is_switch=is_switch, worst_case=False, vol_switch_dmg=vsd)
                    if hp_after > risky_hp_after:
                        risky_hp_after = hp_after
                        risky_match = (p_species, alt_m, vsd)

            if risky_match:
                p_species, alt_m, vsd = risky_match
                is_switch = (p_species != current)
                p_hp = hp_remaining[p_species]

                pivot = find_pivot(matchups, pivot_damage, party, b_species, b_level,
                                   current, hp_remaining, p_species) if is_switch else None
                if pivot:
                    bait = pivot["bait_mon"]
                    steps.append({
                        "player": bait,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "pivot_bait",
                        "takes_move": pivot["bait_takes_move"],
                        "takes_dmg": pivot["bait_takes_dmg"],
                        "hp_after": pivot["bait_hp_after"],
                    })
                    total_hp_lost += pivot["bait_hp_before"] - pivot["bait_hp_after"]
                    hp_remaining[bait] = pivot["bait_hp_after"]
                    steps.append({
                        "player": p_species,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "pivot_switch",
                        "switch_damage": pivot["pivot_switch_dmg"],
                        "boss_move": pivot["boss_move_vs_bait"],
                        "hp_saved": pivot["hp_saved"],
                    })
                    combat_hp_w = p_hp - pivot["pivot_switch_dmg"][1]
                    combat_hp_b = p_hp - pivot["pivot_switch_dmg"][0]
                    combat_worst = combat_damage(alt_m, worst_case=True, combat_hp=combat_hp_w)
                    combat_best = combat_damage(alt_m, worst_case=False, combat_hp=combat_hp_b)
                    hp_worst = max(0, combat_hp_w - combat_worst)
                    hp_best = max(0, combat_hp_b - combat_best)
                elif is_switch:
                    switch_dmg = vsd if vsd is not None else alt_m.get("switch_in_damage", [0, 0])
                    steps.append({
                        "player": p_species,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "switch",
                        "switch_damage": switch_dmg,
                    })
                    hp_worst = hp_after_fight(alt_m, p_hp, is_switch=True, worst_case=True, vol_switch_dmg=vsd)
                    hp_best = hp_after_fight(alt_m, p_hp, is_switch=True, worst_case=False, vol_switch_dmg=vsd)
                else:
                    hp_worst = hp_after_fight(alt_m, p_hp, is_switch=False, worst_case=True)
                    hp_best = hp_after_fight(alt_m, p_hp, is_switch=False, worst_case=False)

                lost = p_hp - hp_worst
                total_hp_lost += max(0, lost)
                hp_remaining[p_species] = hp_worst
                current = p_species
                is_safe = hp_worst > 0
                if not is_safe:
                    deaths += 1
                    max_death_risk = max(max_death_risk, 100)
                else:
                    max_death_risk = max(max_death_risk, 50)
                steps.append({
                    "player": p_species,
                    "boss": f"{b_species} Lv{b_level}",
                    "action": "fight" if (pivot and hp_worst > 0) else "fight (RISKY)",
                    "move": alt_m["best_outgoing"]["move"] if alt_m["best_outgoing"] else "?",
                    "turns": alt_m["turns_to_ko_boss"][1],
                    "hp_after": [hp_worst, hp_best],
                    "safe": pivot and hp_worst > 0,
                    "desc": alt_m["best_outgoing"]["desc"] if alt_m["best_outgoing"] else "",
                    "boss_move_desc": alt_m["worst_incoming"]["desc"] if alt_m["worst_incoming"] else "",
                })
                # Death continuation: mon died without killing boss
                if hp_worst <= 0:
                    remaining_bosses.insert(0, {"species": b_species, "level": b_level})
                    current = next((p["species"] for p in party if hp_remaining.get(p["species"], 0) > 0), current)
            else:
                safe_tag = try_safe_tag_team(matchups, party, b_species, b_level, current, hp_remaining)
                tag = safe_tag or try_tag_team(matchups, party, b_species, b_level, current, hp_remaining)
                if tag:
                    c_mon = tag["chip_mon"]
                    f_mon = tag["finish_mon"]
                    c_hp = hp_remaining[c_mon]
                    f_hp = hp_remaining[f_mon]
                    steps.append({
                        "player": c_mon,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "tag_chip",
                        "chip_hits": tag["chip_hits"],
                        "chip_damage": tag["chip_damage"],
                        "boss_hp": tag["boss_hp"],
                        "boss_remaining": tag["boss_remaining"],
                        "desc": tag["chip_matchup"]["best_outgoing"]["desc"] if tag["chip_matchup"].get("best_outgoing") else "",
                        "boss_move_desc": tag["chip_matchup"]["worst_incoming"]["desc"] if tag["chip_matchup"].get("worst_incoming") else "",
                    })
                    if tag["chip_dies"]:
                        deaths += 1
                        total_hp_lost += c_hp
                        hp_remaining[c_mon] = 0
                    else:
                        chip_hp_after = tag.get("chip_hp_after", 0)
                        hp_remaining[c_mon] = chip_hp_after
                        total_hp_lost += c_hp - chip_hp_after
                    steps.append({
                        "player": f_mon,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "tag_finish",
                        "switch_damage": tag["finish_switch_dmg"],
                        "turns": tag["finish_turns"],
                        "hp_after": tag["finish_hp_after"],
                        "safe": True,
                        "desc": tag["finish_matchup"]["best_outgoing"]["desc"] if tag["finish_matchup"].get("best_outgoing") else "",
                        "boss_move_desc": tag["finish_matchup"]["worst_incoming"]["desc"] if tag["finish_matchup"].get("worst_incoming") else "",
                    })
                    hp_remaining[f_mon] = tag["finish_hp_after"][0]
                    total_hp_lost += f_hp - tag["finish_hp_after"][0]
                    current = f_mon
                else:
                    is_risky = m and can_handle_risky(m, cur_hp, is_switch=False)
                    if not is_risky:
                        deaths += 1
                        max_death_risk = 100
                    else:
                        max_death_risk = max(max_death_risk, 50)

                    if m:
                        hp_worst = hp_after_fight(m, cur_hp, worst_case=True)
                        hp_best = hp_after_fight(m, cur_hp, worst_case=False)
                    else:
                        hp_worst, hp_best = 0, 0

                    steps.append({
                        "player": current,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "fight (RISKY)" if is_risky else "fight (DEATH)",
                        "move": m["best_outgoing"]["move"] if m and m.get("best_outgoing") else "?",
                        "turns": m["turns_to_ko_boss"][1] if m else 999,
                        "hp_after": [hp_worst, hp_best],
                        "safe": False,
                        "desc": m["best_outgoing"]["desc"] if m and m.get("best_outgoing") else "",
                        "boss_move_desc": m["worst_incoming"]["desc"] if m and m.get("worst_incoming") else "",
                    })
                    if m:
                        hp_remaining[current] = hp_worst
                    # Death continuation: mon died without killing boss
                    if hp_worst <= 0:
                        remaining_bosses.insert(0, {"species": b_species, "level": b_level})
                        current = next((p["species"] for p in party if hp_remaining.get(p["species"], 0) > 0), current)

    return {
        "lead": party[lead_idx]["species"],
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_death_risk,
    }



def _simulate_plan_ordered(party, boss_team, matchups, order, pivot_damage=None):
    if pivot_damage is None:
        pivot_damage = {}
    ordered_species = [party[i]["species"] for i in order]
    for p in party:
        if p["species"] not in ordered_species:
            ordered_species.append(p["species"])

    hp_remaining = {p["species"]: get_hp(matchups, p["species"]) for p in party}
    current = ordered_species[0]
    steps = []
    deaths = 0
    total_hp_lost = 0
    max_death_risk = 0

    remaining_bosses = list(boss_team)
    first_boss = True
    while remaining_bosses:
        if first_boss:
            boss = remaining_bosses.pop(0)
            first_boss = False
        else:
            next_idx = _ai_next_boss(remaining_bosses, matchups, current)
            boss = remaining_bosses.pop(next_idx)

        b_species = boss["species"]
        b_level = boss["level"]

        # Guard: no alive mons remain to fight
        if not any(hp_remaining.get(p["species"], 0) > 0 for p in party):
            remaining_bosses.insert(0, boss)
            break

        m = get_matchup(matchups, current, b_species, b_level)
        cur_hp = hp_remaining.get(current, 0)

        if m and can_handle(m, cur_hp, is_switch=False):
            hp_worst = hp_after_fight(m, cur_hp, is_switch=False, worst_case=True)
            hp_best = hp_after_fight(m, cur_hp, is_switch=False, worst_case=False)
            lost = cur_hp - hp_worst
            total_hp_lost += max(0, lost)
            hp_remaining[current] = hp_worst
            steps.append({
                "player": current,
                "boss": f"{b_species} Lv{b_level}",
                "action": "fight",
                "move": m["best_outgoing"]["move"] if m["best_outgoing"] else "?",
                "turns": m["turns_to_ko_boss"][1],
                "hp_after": [hp_worst, hp_best],
                "safe": True,
                "desc": m["best_outgoing"]["desc"] if m["best_outgoing"] else "",
                "boss_move_desc": m["worst_incoming"]["desc"] if m["worst_incoming"] else "",
            })
            continue

        found = False
        for p_species in ordered_species:
            p_hp = hp_remaining.get(p_species, 0)
            if p_hp <= 0:
                continue
            alt_m = get_matchup(matchups, p_species, b_species, b_level)
            is_switch = (p_species != current)
            vsd = voluntary_switch_dmg(matchups, pivot_damage, current, p_species,
                                       b_species, b_level) if is_switch else None
            if alt_m and can_handle(alt_m, p_hp, is_switch=is_switch, vol_switch_dmg=vsd):
                pivot = find_pivot(matchups, pivot_damage, party, b_species,
                                   b_level, current, hp_remaining, p_species) if is_switch else None
                if pivot:
                    bait = pivot["bait_mon"]
                    steps.append({
                        "player": bait,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "pivot_bait",
                        "takes_move": pivot["bait_takes_move"],
                        "takes_dmg": pivot["bait_takes_dmg"],
                        "hp_after": pivot["bait_hp_after"],
                    })
                    total_hp_lost += pivot["bait_hp_before"] - pivot["bait_hp_after"]
                    hp_remaining[bait] = pivot["bait_hp_after"]
                    steps.append({
                        "player": p_species,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "pivot_switch",
                        "switch_damage": pivot["pivot_switch_dmg"],
                        "boss_move": pivot["boss_move_vs_bait"],
                        "hp_saved": pivot["hp_saved"],
                    })
                    combat_hp_w = p_hp - pivot["pivot_switch_dmg"][1]
                    combat_hp_b = p_hp - pivot["pivot_switch_dmg"][0]
                    combat_worst = combat_damage(alt_m, worst_case=True, combat_hp=combat_hp_w)
                    combat_best = combat_damage(alt_m, worst_case=False, combat_hp=combat_hp_b)
                    hp_worst = max(0, combat_hp_w - combat_worst)
                    hp_best = max(0, combat_hp_b - combat_best)
                elif is_switch:
                    switch_dmg = vsd if vsd is not None else alt_m.get("switch_in_damage", [0, 0])
                    steps.append({
                        "player": p_species,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "switch",
                        "switch_damage": switch_dmg,
                    })
                    hp_worst = hp_after_fight(alt_m, p_hp, is_switch=True, worst_case=True, vol_switch_dmg=vsd)
                    hp_best = hp_after_fight(alt_m, p_hp, is_switch=True, worst_case=False, vol_switch_dmg=vsd)
                else:
                    hp_worst = hp_after_fight(alt_m, p_hp, is_switch=False, worst_case=True)
                    hp_best = hp_after_fight(alt_m, p_hp, is_switch=False, worst_case=False)
                lost = p_hp - hp_worst
                total_hp_lost += max(0, lost)
                hp_remaining[p_species] = hp_worst
                current = p_species
                steps.append({
                    "player": p_species,
                    "boss": f"{b_species} Lv{b_level}",
                    "action": "fight",
                    "move": alt_m["best_outgoing"]["move"] if alt_m["best_outgoing"] else "?",
                    "turns": alt_m["turns_to_ko_boss"][1],
                    "hp_after": [hp_worst, hp_best],
                    "safe": True,
                    "desc": alt_m["best_outgoing"]["desc"] if alt_m["best_outgoing"] else "",
                    "boss_move_desc": alt_m["worst_incoming"]["desc"] if alt_m["worst_incoming"] else "",
                })
                found = True
                break

        if not found:
            for p_species in ordered_species:
                p_hp = hp_remaining.get(p_species, 0)
                if p_hp <= 0:
                    continue
                alt_m = get_matchup(matchups, p_species, b_species, b_level)
                is_switch = (p_species != current)
                vsd = voluntary_switch_dmg(matchups, pivot_damage, current, p_species,
                                           b_species, b_level) if is_switch else None
                if alt_m and can_handle_risky(alt_m, p_hp, is_switch=is_switch, vol_switch_dmg=vsd):
                    pivot = find_pivot(matchups, pivot_damage, party, b_species,
                                       b_level, current, hp_remaining, p_species) if is_switch else None
                    if pivot:
                        bait = pivot["bait_mon"]
                        steps.append({
                            "player": bait,
                            "boss": f"{b_species} Lv{b_level}",
                            "action": "pivot_bait",
                            "takes_move": pivot["bait_takes_move"],
                            "takes_dmg": pivot["bait_takes_dmg"],
                            "hp_after": pivot["bait_hp_after"],
                        })
                        total_hp_lost += pivot["bait_hp_before"] - pivot["bait_hp_after"]
                        hp_remaining[bait] = pivot["bait_hp_after"]
                        steps.append({
                            "player": p_species,
                            "boss": f"{b_species} Lv{b_level}",
                            "action": "pivot_switch",
                            "switch_damage": pivot["pivot_switch_dmg"],
                            "boss_move": pivot["boss_move_vs_bait"],
                            "hp_saved": pivot["hp_saved"],
                        })
                        combat_hp_w = p_hp - pivot["pivot_switch_dmg"][1]
                        combat_hp_b = p_hp - pivot["pivot_switch_dmg"][0]
                        combat_worst = combat_damage(alt_m, worst_case=True, combat_hp=max(0, combat_hp_w))
                        combat_best = combat_damage(alt_m, worst_case=False, combat_hp=max(0, combat_hp_b))
                        hp_worst = max(0, combat_hp_w - combat_worst)
                        hp_best = max(0, combat_hp_b - combat_best)
                    elif is_switch:
                        switch_dmg = vsd if vsd is not None else alt_m.get("switch_in_damage", [0, 0])
                        steps.append({
                            "player": p_species,
                            "boss": f"{b_species} Lv{b_level}",
                            "action": "switch",
                            "switch_damage": switch_dmg,
                        })
                        hp_worst = hp_after_fight(alt_m, p_hp, is_switch=True, worst_case=True, vol_switch_dmg=vsd)
                        hp_best = hp_after_fight(alt_m, p_hp, is_switch=True, worst_case=False, vol_switch_dmg=vsd)
                    else:
                        hp_worst = hp_after_fight(alt_m, p_hp, is_switch=False, worst_case=True)
                        hp_best = hp_after_fight(alt_m, p_hp, is_switch=False, worst_case=False)
                    lost = p_hp - hp_worst
                    total_hp_lost += max(0, lost)
                    hp_remaining[p_species] = hp_worst
                    current = p_species
                    is_safe = pivot and hp_worst > 0
                    if not is_safe:
                        max_death_risk = max(max_death_risk, 50)
                    if hp_worst <= 0:
                        deaths += 1
                    steps.append({
                        "player": p_species,
                        "boss": f"{b_species} Lv{b_level}",
                        "action": "fight" if is_safe else "fight (RISKY)",
                        "move": alt_m["best_outgoing"]["move"] if alt_m["best_outgoing"] else "?",
                        "turns": alt_m["turns_to_ko_boss"][1],
                        "hp_after": [hp_worst, hp_best],
                        "safe": is_safe,
                        "desc": alt_m["best_outgoing"]["desc"] if alt_m["best_outgoing"] else "",
                        "boss_move_desc": alt_m["worst_incoming"]["desc"] if alt_m["worst_incoming"] else "",
                    })
                    # Death continuation: mon died without killing boss
                    if hp_worst <= 0:
                        remaining_bosses.insert(0, {"species": b_species, "level": b_level})
                        current = next((ns for ns in ordered_species if hp_remaining.get(ns, 0) > 0), current)
                    found = True
                    break

        if not found:
            safe_tag = try_safe_tag_team(matchups, party, b_species, b_level, current, hp_remaining)
            tag = safe_tag or try_tag_team(matchups, party, b_species, b_level, current, hp_remaining)
            if tag:
                c_mon = tag["chip_mon"]
                f_mon = tag["finish_mon"]
                c_hp = hp_remaining[c_mon]
                f_hp = hp_remaining[f_mon]
                steps.append({
                    "player": c_mon,
                    "boss": f"{b_species} Lv{b_level}",
                    "action": "tag_chip",
                    "chip_hits": tag["chip_hits"],
                    "chip_damage": tag["chip_damage"],
                    "boss_hp": tag["boss_hp"],
                    "boss_remaining": tag["boss_remaining"],
                    "desc": tag["chip_matchup"]["best_outgoing"]["desc"] if tag["chip_matchup"].get("best_outgoing") else "",
                    "boss_move_desc": tag["chip_matchup"]["worst_incoming"]["desc"] if tag["chip_matchup"].get("worst_incoming") else "",
                })
                if tag["chip_dies"]:
                    deaths += 1
                    total_hp_lost += c_hp
                    hp_remaining[c_mon] = 0
                else:
                    chip_hp_after = tag.get("chip_hp_after", 0)
                    hp_remaining[c_mon] = chip_hp_after
                    total_hp_lost += c_hp - chip_hp_after
                steps.append({
                    "player": f_mon,
                    "boss": f"{b_species} Lv{b_level}",
                    "action": "tag_finish",
                    "switch_damage": tag["finish_switch_dmg"],
                    "turns": tag["finish_turns"],
                    "hp_after": tag["finish_hp_after"],
                    "safe": True,
                    "desc": tag["finish_matchup"]["best_outgoing"]["desc"] if tag["finish_matchup"].get("best_outgoing") else "",
                    "boss_move_desc": tag["finish_matchup"]["worst_incoming"]["desc"] if tag["finish_matchup"].get("worst_incoming") else "",
                })
                hp_remaining[f_mon] = tag["finish_hp_after"][0]
                total_hp_lost += f_hp - tag["finish_hp_after"][0]
                current = f_mon
            else:
                is_risky = m and can_handle_risky(m, cur_hp, is_switch=False)
                if not is_risky:
                    deaths += 1
                    max_death_risk = 100
                else:
                    max_death_risk = max(max_death_risk, 50)

                if m:
                    hp_worst = hp_after_fight(m, cur_hp, worst_case=True)
                    hp_best = hp_after_fight(m, cur_hp, worst_case=False)
                else:
                    hp_worst, hp_best = 0, 0

                steps.append({
                    "player": current,
                    "boss": f"{b_species} Lv{b_level}",
                    "action": "fight (RISKY)" if is_risky else "fight (DEATH)",
                    "move": m["best_outgoing"]["move"] if m and m.get("best_outgoing") else "?",
                    "turns": m["turns_to_ko_boss"][1] if m else 999,
                    "hp_after": [hp_worst, hp_best],
                    "safe": False,
                    "desc": m["best_outgoing"]["desc"] if m and m.get("best_outgoing") else "",
                    "boss_move_desc": m["worst_incoming"]["desc"] if m and m.get("worst_incoming") else "",
                })
                if m:
                    hp_remaining[current] = hp_worst
                # Death continuation: mon died without killing boss
                if hp_worst <= 0:
                    remaining_bosses.insert(0, {"species": b_species, "level": b_level})
                    current = next((ns for ns in ordered_species if hp_remaining.get(ns, 0) > 0), current)

    return {
        "lead": ordered_species[0],
        "steps": steps,
        "deaths": deaths,
        "total_hp_lost": total_hp_lost,
        "max_death_risk": max_death_risk,
    }

