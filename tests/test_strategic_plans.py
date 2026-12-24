"""Quick test for strategic plan generation (status/screen leads)."""
from analysis.battle.planner import _get_non_damage_moves, _has_useful_status, _estimate_setup_benefit
from analysis.battle import analyze_boss_fight
from core.game_logic import BOSSES
from core.save_parser import read_save
import os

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

print("Party:", [(m["species"], m.get("moves", [])) for m in party])
print()


def run_boss(boss_name):
    boss_data = BOSSES[boss_name]
    result = analyze_boss_fight(party, boss_name, boss_data, "", pc=pc)

    if "error" in result:
        print(f"--- {boss_name}: ERROR: {result['error']}")
        return

    matchups = result["matchups"]
    print(f"=== {boss_name} ===")
    print("Boss team:", [(b["species"], b["level"]) for b in result["boss_team"]])

    # Check non-damage moves
    for p in result["roster"]:
        sp = p["species"]
        nd = _get_non_damage_moves(matchups, sp)
        status_names = [m["name"] for m in nd["status"]]
        setup_names = [m["name"] for m in nd["setup"]]
        screen_names = [m["name"] for m in nd["screen"]]
        if status_names or setup_names or screen_names:
            print(f"  {sp}: status={status_names}, setup={setup_names}, screen={screen_names}")

    print()
    for i, plan in enumerate(result["plan"][:5]):
        strat = plan.get("strategy", "")
        strat_str = f" [{strat}]" if strat else ""
        print(f"Plan {i+1}: lead={plan['lead']}, deaths={plan['deaths']}, risk={plan['max_death_risk']}, hp_lost={plan['total_hp_lost']}{strat_str}")
        for s in plan["steps"]:
            hp = s.get("hp_after", ["?", "?"])
            print(f"  {s['action']:35s} {s['player']:12s} vs {s['boss']:20s} hp={hp}")
        print()

    mc = result.get("monte_carlo")
    if mc:
        print(f"MC: win={mc['win_rate']*100:.1f}%, deaths={mc['expected_deaths']:.2f}, turns={mc['avg_turns']:.1f}")
        moves = list(mc["move_frequency"].items())[:8]
        print(f"Top moves: {moves}")
    else:
        print("MC: None")
    print()


# Test multiple boss fights
for boss in ["Misty", "Lt. Surge", "Erika"]:
    run_boss(boss)
