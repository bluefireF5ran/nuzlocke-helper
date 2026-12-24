"""Quick test for route access filtering."""
from core.game_logic import (
    BOSSES, get_next_boss,
    get_available_key_items, ROUTE_PROGRESSION,
)
from core.save_parser import read_save
from analysis.encounter_tracker import build_encounter_tracker, suggest_route_order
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
max_level = max(m["level"] for m in state["party"])
boss_name, boss_data = get_next_boss(max_level)
if not boss_data:
    boss_data = {}

print(f"Trainer: {state.get('player_name', state.get('name', '?'))}, Badges: {state.get('badges', '?')}, Boss: {boss_name}")
print(f"State keys: {list(state.keys())}")
print(f"Available items: {sorted(get_available_key_items(boss_name))}")

tracker = build_encounter_tracker(state)
all_mons = state["party"] + state.get("pc", [])
owned = [m["species"] for m in all_mons if not m.get("is_egg")]

suggestions = suggest_route_order(tracker, None, boss_name, boss_data, owned)

print(f"\n=== Route Suggestions (vs {boss_name}) ===")
for s in suggestions:
    methods = s.get("access_methods", set())
    method_str = f" [{', '.join(sorted(methods)) if methods else 'walk'}]" if methods else ""
    if s["score"] == -2:
        print(f"  LOCKED  {s['route']:20s} - {s['reason']}")
    elif s["score"] == -1:
        print(f"  DUPED   {s['route']:20s}")
    elif s["score"] == 0:
        pool = ", ".join(s["all_available"][:3])
        print(f"  FILLER  {s['route']:20s} - {pool}{method_str}")
    else:
        print(f"  [{s['score']:2d}]    {s['route']:20s} -> {s['best_pokemon']}{method_str}")
        print(f"           Why: {s['reason']}")
