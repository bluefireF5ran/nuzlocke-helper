from analysis.battle import analyze_boss_fight
from analysis.battle.matchup import has_leech_seed as _has_leech_seed, combat_damage as _combat_damage, can_handle as _can_handle, can_handle_risky as _can_handle_risky, get_matchup as _get_matchup
from analysis.battle.planner import try_safe_tag_team as _try_safe_tag_team
from core.game_logic import BOSSES
from core.save_parser import read_save
import json, os

_R = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
if not os.path.exists(os.path.join(_R, 'Emulator', 'ROMs', 'Pokemon - FireRed Version (USA).sav')):
    import pytest
    pytest.skip(
        "needs a local game save, which is not distributable",
        allow_module_level=True,
    )
state = read_save(os.path.join(_R, 'Emulator', 'ROMs', 'Pokemon - FireRed Version (USA).sav'))
party = state["party"]
pc = state.get("pc", [])
starter = ""
for m in party:
    if m["species"] in ("Bulbasaur","Ivysaur","Venusaur","Charmander","Charmeleon","Charizard","Squirtle","Wartortle","Blastoise"):
        starter = m["species"]
        break

boss_name = "Rival - Route 22"
boss_data = BOSSES[boss_name]
print("Party:", [(m["species"], m["level"], m.get("moves",[])) for m in party])
print("Starter:", starter)
print()

result = analyze_boss_fight(party, boss_name, boss_data, starter, pc=pc)
if "error" in result:
    print("ERROR:", result["error"])
else:
    # Show matchup details
    matchups = result["matchups"]
    boss_team = result["boss_team"]
    print("Boss team:", [b["species"] for b in boss_team])
    print()

    for p in result["roster"]:
        sp = p["species"]
        print(f"=== {sp} moves: {p.get('moves',[])} ===")
        for b in boss_team:
            bkey = f"{b['species']}_Lv{b['level']}"
            m = matchups.get(sp, {}).get(bkey)
            if m:
                has_seed = _has_leech_seed(m)
                best_out = m.get("best_outgoing")
                worst_in = m.get("worst_incoming")
                print(f"  vs {bkey}: faster={m['player_faster']}")
                print(f"    best_out: {best_out['move'] if best_out else 'none'} dmg={best_out['damage_range'] if best_out else 'n/a'}")
                print(f"    worst_in: {worst_in['move'] if worst_in else 'none'} dmg={worst_in['damage_range'] if worst_in else 'n/a'}")
                print(f"    can_solo: safe={m['can_solo_safely']}, risky={m['can_solo_risky']}")
                print(f"    hp_remaining: {m['hp_remaining']}, player_hp: {m['player_hp']}, boss_hp: {m['boss_hp']}")
                print(f"    leech_seed: {has_seed}")
                print(f"    outgoing moves: {[(o['move'], o['damage_range']) for o in m.get('outgoing',[])]}")
                # Direct combat_damage trace for leech seed matchups
                if has_seed:
                    cd_worst = _combat_damage(m, worst_case=True, combat_hp=m['player_hp'])
                    cd_best = _combat_damage(m, worst_case=False, combat_hp=m['player_hp'])
                    print(f"    combat_damage: worst={cd_worst}, best={cd_best}, player_hp={m['player_hp']}")
                    print(f"    _can_handle (safe)={_can_handle(m, m['player_hp'])}")
                    print(f"    _can_handle_risky={_can_handle_risky(m, m['player_hp'])}")
                    print(f"    incoming (boss moves): {[(e['move'], e['damage_range']) for e in m.get('incoming', [])]}")
        print()

    for i, plan in enumerate(result["plan"][:5]):
        print(f"Plan {i+1}: lead={plan['lead']}, deaths={plan['deaths']}, risk={plan['max_death_risk']}, hp_lost={plan['total_hp_lost']}")
        for s in plan["steps"]:
            hp = s.get("hp_after", ["?","?"])
            extra = ""
            if s.get("chip_hits"):
                extra = f" chip_hits={s['chip_hits']} chip_dmg={s.get('chip_damage')}"
            print(f"  {s['action']:20s} {s['player']:12s} vs {s['boss']:20s} hp={hp}{extra}")
        print()

    mc = result.get("monte_carlo")
    if mc:
        print("=== Monte Carlo Results ===")
        print(f"  Win rate: {mc['win_rate']*100:.1f}%")
        print(f"  Expected deaths: {mc['expected_deaths']}")
        print(f"  Avg turns: {mc['avg_turns']}")
        print(f"  Death dist: {mc['death_distribution']}")
        print(f"  Top moves: {list(mc['move_frequency'].items())[:5]}")
    else:
        print("=== Monte Carlo: None ===")
