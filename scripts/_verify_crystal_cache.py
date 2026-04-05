"""Quick verification of Crystal boss_matchup_cache.json."""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

d = json.load(open("data/crystal/boss_matchup_cache.json", encoding="utf-8"))
print(f"Bosses: {len(d['bosses'])}")
print(f"Rankings: {sum(b['species_count'] for b in d['bosses'].values())}")
print()

# Water species check at key progression points
water_sp = {"Magikarp", "Tentacool", "Poliwag", "Corsola", "Staryu", "Goldeen"}
bosses_to_check = [
    "Silver - Cherrygrove city", "Falkner", "Bugsy", "Whitney",
    "Morty", "Eusine", "Chuck", "Clair", "Will", "Lance", "Brock", "Red",
]
print("=== Water species availability ===")
for bn in bosses_to_check:
    b = d["bosses"].get(bn, {})
    species = {r["species"] for r in b.get("rankings", [])}
    found = sorted(water_sp & species)
    print(f"  {bn:35s}: {b.get('species_count', 0):3d} sp, water={found}")

print()
# Gauntlet
g = d["bosses"].get("E4 Gauntlet", {})
print(f"=== E4 Gauntlet: {g.get('species_count')} species ===")
print(f"  Sequence: {g.get('e4_sequence')}")
for r in g.get("rankings", [])[:8]:
    print(f"  {r['tier']:1s} {r['species']:20s} -> {r['evolved']:20s}  score={r['score']:>8.1f}  cov={r['coverage']}")

print()
# Verify no abilities used (Gen 2)
print("=== Gen 2 checks ===")
# Check a boss mon's breakdown - abilities should not affect scoring
will = d["bosses"].get("Will", {})
will_top = will.get("rankings", [])[:3] if will else []
for r in will_top:
    print(f"  Will top: {r['evolved']} tier={r['tier']} score={r['score']}")
