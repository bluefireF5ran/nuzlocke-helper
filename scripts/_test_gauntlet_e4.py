"""Test: verify gauntlet cache integration in e4_prep pool annotation."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("NUZLOCKE_GAME", "frlg")

from analysis.e4_prep import _load_gauntlet_cache

cache = _load_gauntlet_cache()
print(f"Gauntlet cache entries: {len(cache)}")
assert len(cache) > 0, "Cache is empty!"

# Check a known S-tier species
snorlax = cache.get("Snorlax")
assert snorlax, "Snorlax not in cache"
print(f"\nSnorlax:")
print(f"  Tier: {snorlax['tier']}")
print(f"  Score: {snorlax['score']}")
print(f"  Moveset: {snorlax.get('best_moveset', [])}")
print(f"  Coverage: {snorlax.get('coverage', 0)}")
print(f"  Per-boss:")
for b, d in snorlax.get("per_boss", {}).items():
    print(f"    {b}: {d['tier']} ({d['score']})")

# Verify pool annotation would work for a mock pool entry
mock_entry = {"projected": {"species": "Snorlax"}, "mon": {}, "from_pc": False}
gc = cache.get(mock_entry["projected"]["species"])
if gc:
    mock_entry["gauntlet_tier"] = gc["tier"]
    mock_entry["gauntlet_score"] = gc["score"]
    mock_entry["gauntlet_moveset"] = gc.get("best_moveset", [])
    mock_entry["gauntlet_per_boss"] = gc.get("per_boss", {})
    mock_entry["gauntlet_coverage"] = gc.get("coverage", 0)
print(f"\nAnnotated mock entry:")
print(f"  gauntlet_tier: {mock_entry['gauntlet_tier']}")
print(f"  gauntlet_score: {mock_entry['gauntlet_score']}")
print(f"  gauntlet_coverage: {mock_entry['gauntlet_coverage']}")
print(f"  gauntlet_moveset: {mock_entry['gauntlet_moveset']}")

# Test unknown species
unknown = cache.get("Mewtwo")
print(f"\nMewtwo in cache: {unknown is not None}")
assert unknown is None, "Mewtwo should not be in gauntlet cache (legendary)"

print("\n✓ All gauntlet cache tests passed!")
