import os, sys
os.environ['NUZLOCKE_GAME'] = 'crystal'
sys.path.insert(0, '.')
from core.game_logic import reload_game
reload_game('crystal')
from core.game_logic import ROUTE_PROGRESSION

all_routes = set()
for _, r in ROUTE_PROGRESSION:
    all_routes.update(r)
print('Slowpoke Well in routes:', 'Slowpoke Well' in all_routes)

for b, routes in ROUTE_PROGRESSION:
    for r in routes:
        if 'slow' in r.lower():
            print(f'  {b}: {r}')
