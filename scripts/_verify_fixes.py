"""Verify all data accuracy fixes for the current iteration."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.precompute_boss_matchups import _obtainable_species_at_boss
from core.game_logic import reload_game
reload_game("frlg")

def check(label, expected, actual):
    ok = "OK" if expected == actual else "FAIL"
    print(f"  [{ok}] {label}: expected={expected}, got={actual}")

print("=== Rival S.S. Anne (Lv 24, 2 badges) ===")
ss_anne = _obtainable_species_at_boss("Rival - S.S. Anne", 2, 24)
check("Farfetch'd available", True, "Farfetch'd" in ss_anne)
check("Diglett available", True, "Diglett" in ss_anne)
check("Dugtrio available (wild encounter)", True, "Dugtrio" in ss_anne)

print("\n=== Lt. Surge (Lv 24, 2 badges) ===")
surge = _obtainable_species_at_boss("Lt. Surge", 2, 24)
check("Diglett available", True, "Diglett" in surge)
check("Dugtrio available", True, "Dugtrio" in surge)

print("\n=== Rival Pokemon Tower (Lv 25, 3 badges) ===")
poke_tower = _obtainable_species_at_boss("Rival - Pokemon Tower", 3, 25)
check("Eevee available", True, "Eevee" in poke_tower)
check("Jolteon available (Thunder Stone)", True, "Jolteon" in poke_tower)
check("Flareon available (Fire Stone)", True, "Flareon" in poke_tower)
check("Vaporeon available (Water Stone)", True, "Vaporeon" in poke_tower)
check("Scyther (Game Corner)", True, "Scyther" in poke_tower)
check("Pinsir (Game Corner LG)", True, "Pinsir" in poke_tower)
check("Dratini (Game Corner)", True, "Dratini" in poke_tower)
check("Porygon (Game Corner)", True, "Porygon" in poke_tower)
check("Doduo (Route 16)", True, "Doduo" in poke_tower)
check("Hitmonlee (Saffron Dojo)", True, "Hitmonlee" in poke_tower)
check("Hitmonchan (Saffron Dojo)", True, "Hitmonchan" in poke_tower)
check("Pokemon Tower encounters NOT yet", False, "Gastly" in poke_tower)

print("\n=== Giovanni - Rocket Hideout (Lv 29, 3 badges) ===")
gio_rh = _obtainable_species_at_boss("Giovanni - Rocket Hideout", 3, 29)
check("Gastly (Pokemon Tower unlocked)", True, "Gastly" in gio_rh)
check("Cubone (Pokemon Tower)", True, "Cubone" in gio_rh)

print("\n=== Species counts ===")
print(f"  S.S. Anne: {len(ss_anne)} species")
print(f"  Lt. Surge: {len(surge)} species")
print(f"  Rival Pokemon Tower: {len(poke_tower)} species")
print(f"  Giovanni RH: {len(gio_rh)} species")
