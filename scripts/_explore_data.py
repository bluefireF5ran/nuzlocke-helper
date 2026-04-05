"""Quick data exploration — delete after use."""
from core.game_logic import ROUTE_PROGRESSION, ENCOUNTERS, GIFTS, BOSSES
import json

print("--- ROUTE PROGRESSION (first 5) ---")
for boss, routes in ROUTE_PROGRESSION[:5]:
    print(f"  {boss}: {routes}")
print(f"Total: {len(ROUTE_PROGRESSION)}")
print()

print("--- ENCOUNTERS sample ---")
keys = list(ENCOUNTERS.keys())[:3]
for k in keys:
    enc = ENCOUNTERS[k]
    pokemon = enc.get("pokemon", [])
    print(f"  {k}: {pokemon[:5]}")
print()

print("--- GIFTS sample ---")
for g in GIFTS[:3]:
    print(f"  {g}")
print()

print("--- BOSSES[Brock] ---")
brock = BOSSES["Brock"]
cap = brock["level_cap"]
print(f"  level_cap={cap}")
for p in brock["pokemon"]:
    name, lv, types = p["name"], p["level"], p["types"]
    print(f"  {name} Lv{lv} {types}")
print()

# Check boss key = "name" vs "species" field
print("--- Boss mon keys ---")
brock_mons = brock["pokemon"]
print(f"  Keys: {list(brock_mons[0].keys())}")
