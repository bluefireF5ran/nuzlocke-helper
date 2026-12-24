"""Quick end-to-end test of all Nuzlocke Helper features."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from analysis.battle import analyze_boss_fight
from cli.formatting import format_analysis
from core.save_parser import read_save
from core.game_data import BOSSES, detect_player_starter
import os

_R = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
SAVE = os.path.join(_R, 'Emulator', 'ROMs', 'Pokemon - FireRed Version (USA).sav')

if not os.path.exists(SAVE):
    import pytest
    pytest.skip(
        "needs a local game save, which is not distributable",
        allow_module_level=True,
    )
state = read_save(SAVE)
starter = detect_player_starter(state)

print("=== SAVE DATA ===")
print("Party:", [f"{m['species']} Lv{m['level']}" for m in state['party']])
print("PC:", [f"{m['species']} Lv{m['level']}" for m in state.get('pc', [])])
print("Starter:", starter)

print("\n=== BOSS ANALYSIS: Rival - Cerulean City ===")
result = analyze_boss_fight(
    state['party'],
    'Rival - Cerulean City',
    BOSSES['Rival - Cerulean City'],
    starter,
    pc=state.get('pc')
)

if 'error' in result:
    print("ERROR:", result['error'])
else:
    roster = result.get('roster', [])
    bench = result.get('bench', [])
    if isinstance(roster, set):
        print("Roster:", sorted(roster))
    else:
        print("Roster:", sorted([m['species'] if isinstance(m, dict) else m for m in roster]))
    if isinstance(bench, list) and bench and isinstance(bench[0], dict):
        print("Bench:", sorted([m['species'] for m in bench]))
    else:
        print("Bench:", sorted(bench) if bench else [])
    plans = result.get('plans', [])
    print(f"Plans found: {len(plans)}")
    for p in plans[:3]:
        lead = p['steps'][0]['species'] if p['steps'] else '?'
        print(f"  Plan: Lead {lead} FV” {p['deaths']} deaths, {p['total_hp_lost']} HP lost")
    print()
    print(format_analysis(result))
    print("\nâœ… TEST PASSED")


def test_gen2_identity_survives_the_old_swapped_dvs():
    from core.run_state import mon_identity
    now = {"ivs": {"HP": 2, "Atk": 20, "Def": 8, "SpA": 14, "SpD": 14, "Spd": 24}, "otid": 7, "met_level": 5}
    old = {**now, "ivs": {"HP": 4, "Atk": 20, "Def": 8, "SpA": 24, "SpD": 24, "Spd": 14}}
    assert mon_identity(now) == mon_identity(old)
    assert mon_identity(now) != mon_identity({**now, "ivs": {**now["ivs"], "Atk": 22}})
