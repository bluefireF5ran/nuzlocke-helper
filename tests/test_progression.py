"""Test route progression gating per boss stage."""
from core.game_logic import ROUTE_PROGRESSION, get_available_key_items

for boss_name in ['Rival - Route 22', 'Brock', 'Misty', 'Lt. Surge',
                  'Erika', 'Koga', 'Blaine', 'Giovanni - Viridian Gym',
                  'Lorelei']:
    routes = set()
    found = False
    for boss, rlist in ROUTE_PROGRESSION:
        for r in rlist:
            routes.add(r)
        if boss == boss_name:
            found = True
            break
    if not found:
        routes = set()
    items = get_available_key_items(boss_name)
    item_str = ", ".join(sorted(items)) if items else "none"
    print(f"{boss_name:30s} | {len(routes):2d} routes | items: {item_str}")
