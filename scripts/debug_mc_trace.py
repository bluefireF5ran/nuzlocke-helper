#!/usr/bin/env python3
"""Debug trace: run individual MC trials and print turn-by-turn for death trials."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json, random
from pathlib import Path

from bridge.smogon_bridge_client import build_smogon_party, build_smogon_boss_team, call_smogon_bridge
from analysis.battle.monte_carlo import _simulate_one_battle
from analysis.battle.planner import find_best_plan

# Reuse harness helpers
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
from run_battle_test import build_player_party, build_boss_team_for_sim


def _get_hp_from_matchups(matchups, species, boss_team, is_player=True, boss_key=None):
    """Get HP from matchup data (same as harness)."""
    if is_player:
        for bk in matchups.get(species, {}):
            mu = matchups[species][bk]
            hp = mu.get("player_hp") or mu.get("hp")
            if hp:
                return hp
    else:
        for sp in matchups:
            if boss_key in matchups[sp]:
                mu = matchups[sp][boss_key]
                hp = mu.get("boss_hp") or mu.get("hp")
                if hp:
                    return hp
    return 0


def main():
    team_name = sys.argv[1] if len(sys.argv) > 1 else "team1_lucky"
    boss_dir = Path(f"tests/battle_test_data/frlg/squirtle/02_rival_route_22/{team_name}")
    with open(boss_dir / "team_info.json") as f:
        team_info = json.load(f)

    level_cap = team_info["level_cap"]

    # Use harness functions
    party = build_player_party(team_info)
    smogon_party = build_smogon_party(party, level_cap)
    smogon_boss = build_boss_team_for_sim(team_info)

    bridge_result = call_smogon_bridge({
        "mode": "batch",
        "party": smogon_party,
        "boss_team": smogon_boss,
        "doubles": False,
    })
    matchups = bridge_result["matchups"]

    # Build mons for MC (same as harness)
    player_mons = []
    for pm in smogon_party:
        hp = _get_hp_from_matchups(matchups, pm["species"], smogon_boss, is_player=True)
        player_mons.append({
            "species": pm["species"],
            "types": pm.get("types", []),
            "hp": hp,
            "level": pm["level"],
            "ability": pm.get("ability", ""),
            "item": pm.get("item", ""),
        })

    boss_mons = []
    for bm in smogon_boss:
        bk = f"{bm['species']}_Lv{bm['level']}"
        hp = _get_hp_from_matchups(matchups, bm["species"], smogon_boss, is_player=False, boss_key=bk)
        boss_mons.append({
            "species": bm["species"],
            "types": bm.get("types", []),
            "hp": hp,
            "level": bm["level"],
            "ability": bm.get("ability", ""),
            "item": bm.get("item", ""),
            "moves": bm.get("moves", []),
        })

    print("Player mons:")
    for m in player_mons:
        print(f"  {m['species']} Lv{m['level']} HP={m['hp']} types={m['types']}")
    print("Boss mons:")
    for m in boss_mons:
        print(f"  {m['species']} Lv{m['level']} HP={m['hp']} types={m['types']} moves={m.get('moves',[])}")

    # Get plan
    plan_order = None
    try:
        plans = find_best_plan(smogon_party, smogon_boss, bridge_result)
        if plans:
            for step in plans[0].get("steps", []):
                sp = step.get("player")
                if sp and (plan_order is None or sp not in plan_order):
                    if plan_order is None:
                        plan_order = []
                    plan_order.append(sp)
    except Exception as e:
        print(f"Planner error: {e}")

    print(f"\nPlan order: {plan_order}")
    print()

    # Run individual trials using _simulate_one_battle directly
    ai_flags = team_info.get("ai_flags", 7)
    trainer_items = team_info.get("trainer_items", [])

    death_trials = 0
    for trial_idx in range(200):
        result = _simulate_one_battle(
            player_mons, boss_mons, matchups,
            ai_flags=ai_flags,
            trainer_items=trainer_items,
            plan_order=plan_order,
        )
        if result["deaths"] > 0:
            death_trials += 1
            if death_trials <= 5:
                print(f"=== DEATH TRIAL #{death_trials} (trial {trial_idx}) ===")
                print(f"Deaths: {result['deaths']}, Won: {result['won']}, Turns: {result['turns']}")
                print(f"Boss moves: {result.get('boss_move_log', {})}")
                for td in result.get("turn_data", []):
                    p_species = td.get("player_species", "?")
                    b_species = td.get("boss_species", "?")
                    boss_move = td.get("boss_move", "?")
                    player_move = td.get("player_move", "?")
                    p_hp = td.get("player_hp", "?")
                    b_hp = td.get("boss_hp", "?")
                    p_max = td.get("player_max_hp", "?")
                    b_max = td.get("boss_max_hp", "?")
                    print(f"  T{td['turn']:3d}: {p_species} HP={p_hp:>3}/{p_max}  "
                          f"{b_species} HP={b_hp:>3}/{b_max}  "
                          f"player={player_move}  boss={boss_move}")
                print()

    print(f"Total death trials: {death_trials}/200")


if __name__ == "__main__":
    main()
