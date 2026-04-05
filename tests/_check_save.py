"""Check main save state."""
from core.save_parser import read_save
from core.run_state import load_state
from core.game_data import get_next_boss, detect_player_starter

import os
_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
SAV = os.path.join(_ROOT, "Emulator", "ROMs", "Pokemon - FireRed Version (USA).sav")
state = read_save(SAV)
run_state = load_state(SAV)
mx = max((m["level"] for m in state["party"] if not m.get("is_egg")), default=0)
boss_name, boss_data = get_next_boss(mx, "firered")
starter = detect_player_starter(state) or ""

print("Trainer:", state["trainer"], "Badges:", state["badges"])
print("Party:")
for m in state["party"]:
    if not m.get("is_egg"):
        print(f"  {m['species']} Lv{m['level']}")
print("PC:", len(state.get("pc", [])), "mons")
print("Next boss:", boss_name)
print("Starter:", starter)

# Check what route progression says
from core.game_logic import ROUTE_PROGRESSION
for boss, routes in ROUTE_PROGRESSION:
    if "Power Plant" in routes:
        print(f"\nPower Plant unlocks at: {boss}")
        break
else:
    all_routes = set()
    for _, routes in ROUTE_PROGRESSION:
        all_routes.update(routes)
    print("\nPower Plant in progression?", "Power Plant" in all_routes)
    pwr = [r for r in all_routes if "power" in r.lower() or "plant" in r.lower()]
    print("Matches:", pwr)
