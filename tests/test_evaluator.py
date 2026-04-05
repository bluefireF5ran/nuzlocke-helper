"""Quick test for the encounter evaluator (Phase 1 verification)."""
from core.game_logic import BOSSES
from analysis.encounter_evaluator import build_hypothetical_mon, build_optimal_moveset

# Badge 7 = Blaine
target_bosses = [BOSSES["Blaine"]]

# Test 1: Zapdos (legendary, static encounter)
mon = build_hypothetical_mon("Zapdos", 50, 7, target_bosses, is_static=True)
if mon:
    print(f"Zapdos -> {mon['species']}")
    print(f"  Level: {mon['level']}, Types: {mon['types']}")
    print(f"  Ability: {mon['ability']}")
    print(f"  IVs: {mon['ivs']}")
    print(f"  Moves: {mon['moves']}")
else:
    print("FAIL: Zapdos mon is None")

print()

# Test 2: Growlithe -> Arcanine
mon2 = build_hypothetical_mon("Growlithe", 47, 7, target_bosses)
if mon2:
    print(f"Growlithe -> {mon2['species']}")
    print(f"  Evolved: {mon2['evolved']}")
    print(f"  Moves: {mon2['moves']}")
else:
    print("FAIL: Growlithe mon is None")

print()

# Test 3: Articuno
mon3 = build_hypothetical_mon("Articuno", 50, 7, target_bosses, is_static=True)
if mon3:
    print(f"Articuno -> {mon3['species']}")
    print(f"  Moves: {mon3['moves']}")
else:
    print("FAIL: Articuno mon is None")

print()

# Test 4: Krabby (common water encounter)
mon4 = build_hypothetical_mon("Krabby", 47, 7, target_bosses)
if mon4:
    print(f"Krabby -> {mon4['species']}")
    print(f"  Moves: {mon4['moves']}")
else:
    print("FAIL: Krabby mon is None")
