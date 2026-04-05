"""Quick test: verify E4 Gauntlet data is served correctly."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("NUZLOCKE_GAME", "frlg")

from core.game_logic import BOSS_MATCHUP_CACHE

gauntlet = BOSS_MATCHUP_CACHE.get("bosses", {}).get("E4 Gauntlet")
assert gauntlet, "E4 Gauntlet not in cache!"

print("=== Gauntlet cache entry ===")
print(f"Level cap: {gauntlet['level_cap']}")
print(f"Species: {gauntlet['species_count']}")
print(f"Rankings: {len(gauntlet['rankings'])}")
print(f"is_gauntlet: {gauntlet.get('is_gauntlet')}")
print(f"e4_sequence: {gauntlet.get('e4_sequence')}")

# Tier distribution
tiers = {}
for e in gauntlet["rankings"]:
    t = e["tier"]
    tiers[t] = tiers.get(t, 0) + 1
print("\nTier distribution:")
for t in ["S", "A", "B", "C", "F"]:
    print(f"  {t}: {tiers.get(t, 0)}")

# Top 5
print("\nTop 5:")
for e in gauntlet["rankings"][:5]:
    bosses = ", ".join(f"{b}:{d['tier']}" for b, d in e["per_boss"].items())
    print(f"  {e['evolved']:15s} {e['tier']} {e['score']:7.1f}  cov={e['coverage']}  [{bosses}]")

print("\nAll checks passed!")
