"""Show which FRLG Pokemon are unavailable by a given boss fight."""
import json, pathlib

TARGET_BOSS = "Giovanni - Viridian Gym"

enc = json.loads(pathlib.Path('data/frlg/encounters.json').read_text(encoding='utf-8'))
gifts = json.loads(pathlib.Path('data/frlg/gifts.json').read_text(encoding='utf-8'))
species = json.loads(pathlib.Path('data/fr_scraped/species.json').read_text(encoding='utf-8'))
evos = json.loads(pathlib.Path('data/fr_scraped/evolutions.json').read_text(encoding='utf-8'))
water = json.loads(pathlib.Path('data/fr_scraped/pret_water_encounters.json').read_text(encoding='utf-8'))
routes = json.loads(pathlib.Path('data/frlg/route_progression.json').read_text(encoding='utf-8'))

# --- Determine which routes are accessible up to TARGET_BOSS ---
boss_order = [boss for boss, _ in routes]
target_idx = boss_order.index(TARGET_BOSS)

accessible_routes = set()
for i, (boss, rts) in enumerate(routes):
    if i > target_idx:
        break
    accessible_routes.update(rts)

# --- Boss order for gift timing ---
gift_bosses_available = set(boss_order[:target_idx + 1])

# --- Collect Pokemon from accessible land encounters ---
land_pokemon = set()
for loc in accessible_routes:
    if loc in enc:
        data = enc[loc]
        for key in ('pokemon', 'fr_only', 'lg_only'):
            if key in data:
                land_pokemon.update(data[key])

# --- Collect gifts available by this boss ---
gift_pokemon = set()
for g in gifts:
    if g.get('when', '') in gift_bosses_available:
        gift_pokemon.add(g['pokemon'])
        if 'pokemon_lg' in g:
            gift_pokemon.add(g['pokemon_lg'])

# --- Fishing rod gates (which boss unlocks each rod) ---
OLD_ROD_BOSS = "Misty"
GOOD_ROD_BOSS = "Erika"
SUPER_ROD_BOSS = "Erika"  # same gate as good rod
SURF_BOSS = "Sabrina"

old_rod_ok = OLD_ROD_BOSS in gift_bosses_available
good_rod_ok = GOOD_ROD_BOSS in gift_bosses_available
super_rod_ok = SUPER_ROD_BOSS in gift_bosses_available
surf_ok = SURF_BOSS in gift_bosses_available

# --- Collect water Pokemon from accessible routes ---
water_pokemon = set()
for loc in accessible_routes:
    if loc in water:
        wdata = water[loc]
        if surf_ok and 'surf' in wdata:
            water_pokemon.update(wdata['surf'])
        if old_rod_ok and 'old_rod' in wdata:
            water_pokemon.update(wdata['old_rod'])
        if good_rod_ok and 'good_rod' in wdata:
            water_pokemon.update(wdata['good_rod'])
        if super_rod_ok and 'super_rod' in wdata:
            water_pokemon.update(wdata['super_rod'])

# --- Build evolution chains ---
evo_sources = {}  # child -> parent
evo_children = {}  # parent -> [children]
for src, data in evos.items():
    entries = [data] if isinstance(data, dict) else data
    for entry in entries:
        tgt = entry.get('evolves_to', '')
        if tgt:
            evo_sources[tgt] = src
            evo_children.setdefault(src, []).append(tgt)

all_catchable = land_pokemon | gift_pokemon | water_pokemon

def is_obtainable(name, visited=None):
    if visited is None:
        visited = set()
    if name in visited:
        return False
    visited.add(name)
    if name in all_catchable:
        return True
    if name in evo_sources:
        return is_obtainable(evo_sources[name], visited)
    return False

def get_full_line(name):
    """Get the full evolutionary line for a Pokemon."""
    # Find the base
    base = name
    while base in evo_sources:
        base = evo_sources[base]
    # Build chain forward
    chain = [base]
    current = base
    while current in evo_children:
        kids = evo_children[current]
        # For branching evos, just show the relevant one
        relevant = [k for k in kids if k == name or not is_obtainable(k)]
        if relevant:
            current = relevant[0]
        else:
            current = kids[0]
        chain.append(current)
        if current == name:
            break
    return " -> ".join(chain)

# --- All FRLG Pokemon (species.json is in dex order, 1-indexed) ---
dex_number = {name: i+1 for i, name in enumerate(species)}
all_pokemon = sorted(species.keys(), key=lambda s: dex_number[s])

# --- Global pool: everything obtainable across ALL locations (not just accessible) ---
global_catchable = set()
for loc, data in enc.items():
    for key in ('pokemon', 'fr_only', 'lg_only'):
        if key in data:
            global_catchable.update(data[key])
for g in gifts:
    global_catchable.add(g['pokemon'])
    if 'pokemon_lg' in g:
        global_catchable.add(g['pokemon_lg'])
for loc, wdata in water.items():
    for key in ('surf', 'old_rod', 'good_rod', 'super_rod'):
        if key in wdata:
            global_catchable.update(wdata[key])

def is_globally_obtainable(name, visited=None):
    """Can this Pokemon ever be obtained in FRLG (any location)?"""
    if visited is None:
        visited = set()
    if name in visited:
        return False
    visited.add(name)
    if name in global_catchable:
        return True
    if name in evo_sources:
        return is_globally_obtainable(evo_sources[name], visited)
    return False

print(f"=== POKEMON UNAVAILABLE BY {TARGET_BOSS} ===")
print(f"(accessible routes: {len(accessible_routes)}, gifts: {len(gift_pokemon)}, water: {len(water_pokemon)})")
print(f"(fishing: Old={'Y' if old_rod_ok else 'N'} Good={'Y' if good_rod_ok else 'N'} Super={'Y' if super_rod_ok else 'N'} Surf={'Y' if surf_ok else 'N'})")
print()

unavailable = []
for name in all_pokemon:
    if not is_obtainable(name) and is_globally_obtainable(name):
        unavailable.append(name)

# Find WHERE each unavailable Pokemon actually lives
def find_locations(name):
    """Find all locations where this Pokemon can be caught."""
    locs = []
    for loc, data in enc.items():
        for key in ('pokemon', 'fr_only', 'lg_only'):
            if key in data and name in data[key]:
                tag = "" if key == 'pokemon' else f" [{key}]"
                in_prog = "✓" if loc in accessible_routes else "✗"
                locs.append(f"{loc}{tag} ({in_prog})")
    for loc, wdata in water.items():
        for key in ('surf', 'old_rod', 'good_rod', 'super_rod'):
            if key in wdata and name in wdata[key]:
                in_prog = "✓" if loc in accessible_routes else "✗"
                rod_ok = (key == 'surf' and surf_ok) or (key == 'old_rod' and old_rod_ok) or \
                         (key == 'good_rod' and good_rod_ok) or (key == 'super_rod' and super_rod_ok)
                rod_tag = "rod locked" if not rod_ok else ""
                locs.append(f"{loc} [{key}]{' '+rod_tag if rod_tag else ''} ({in_prog})")
    for g in gifts:
        if g['pokemon'] == name or g.get('pokemon_lg', '') == name:
            boss = g.get('when', '?')
            avail = "✓" if boss in gift_bosses_available else "✗"
            locs.append(f"Gift: {g['location']} @{boss} ({avail})")
    return locs

print("(✓=route accessible, ✗=route not yet accessible)")
print()

for name in unavailable:
    dex = dex_number[name]
    types = species[name].get('types', [])
    t = "/".join(types)
    locs = find_locations(name)
    # Check if it's only obtainable via evolution from something also unavailable
    if not locs:
        base = name
        while base in evo_sources:
            base = evo_sources[base]
        if base != name:
            locs = [f"(evolves from {base})"]
    print(f"  #{dex:03d} {name:20s} ({t:20s})  ->  {'; '.join(locs)}")

print(f"\n=== TOTAL UNAVAILABLE (FRLG-obtainable): {len(unavailable)} ===")
