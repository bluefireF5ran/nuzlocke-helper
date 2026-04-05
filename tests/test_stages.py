"""Test route suggestions at multiple boss stages."""
from core.game_logic import (
    BOSSES, ROUTE_PROGRESSION,
    get_available_key_items, get_accessible_encounters,
)
from analysis.encounter_tracker import suggest_route_order

# Minimal tracker data for testing
def make_tracker(boss_name):
    routes = set()
    for boss, rlist in ROUTE_PROGRESSION:
        for r in rlist:
            routes.add(r)
        if boss == boss_name:
            break
    return {"route_status": {r: None for r in routes}}

# Test several stages
for boss_name in ["Brock", "Misty", "Lt. Surge", "Erika", "Koga", "Blaine"]:
    boss_data = BOSSES.get(boss_name, {})
    tracker = make_tracker(boss_name)
    suggestions = suggest_route_order(tracker, None, boss_name, boss_data, [])

    accessible = [s for s in suggestions if s["score"] >= 0]
    locked = [s for s in suggestions if s["score"] == -2]
    with_water = [s for s in accessible if s.get("access_methods")]

    print(f"\n--- {boss_name} (cap {boss_data.get('level_cap', '?')}) ---")
    print(f"  Accessible: {len(accessible)} routes")
    if with_water:
        for s in with_water[:3]:
            methods = sorted(s["access_methods"])
            print(f"    {s['route']:20s} -> {s['best_pokemon']} [{', '.join(methods)}]")
    if locked:
        print(f"  Locked: {len(locked)} routes")
        for s in locked:
            print(f"    {s['route']:20s} - {s['reason']}")
