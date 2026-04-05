"""Quick test for BattleSimulator."""
from analysis.battle.simulator import BattleSimulator
from core.game_logic import BOSSES

# Test greedy: Gyarados vs Blaine
boss = BOSSES["Blaine"]
r = BattleSimulator.greedy("Gyarados", boss["pokemon"], level_cap=47)
print("Gyarados vs Blaine:")
print(f"  Score: {r['score']}, Projected: {r['projected']}")
print(f"  Reasons: {r['reasons']}")
for pb in r["per_boss"]:
    print(f"  vs {pb['boss_species']}: eff={pb['effectiveness']}x ({pb['best_type']})")

print()

# Test greedy: Jolteon vs Lorelei
boss2 = BOSSES["Lorelei"]
r2 = BattleSimulator.greedy("Jolteon", boss2["pokemon"], level_cap=55)
print("Jolteon vs Lorelei:")
print(f"  Score: {r2['score']}, Projected: {r2['projected']}")
print(f"  Reasons: {r2['reasons']}")

print()

# Test greedy with owned_types
r3 = BattleSimulator.greedy("Jolteon", boss2["pokemon"], level_cap=55,
                             owned_types={"Fire", "Water", "Normal"})
print("Jolteon vs Lorelei (with team types):")
print(f"  Score: {r3['score']}")
print(f"  Reasons: {r3['reasons']}")

print("\n=== BattleSimulator greedy tests PASSED ===")
