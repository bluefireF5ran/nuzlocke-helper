"""Debug Parasect/Spore scoring."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.precompute_boss_matchups import (
    _simulate_combat, _calc_stats, _score_species_vs_boss, _build_tm_pools,
    _STATUS_COMBAT, _boss_total_hp,
)
from core.game_logic import BOSSES, reload_game, TMS, TM_COMPAT, MOVE_TUTORS, LEARNSETS, HM_MOVES
from core.pokemon_data import SPECIES_DATA, MOVE_DATA
from core.mechanics import project_evolution
from analysis.moveset_utils import candidate_moves

reload_game("frlg")

boss_name = "Rival - Pokemon Tower"
boss_data = BOSSES[boss_name]
level_cap = boss_data["level_cap"]
print(f"Boss: {boss_name}, cap: {level_cap}")
print(f"Boss team: {[(m['name'], m['level']) for m in boss_data['pokemon']]}")
print(f"Total boss HP: {_boss_total_hp(boss_data):.0f}")

evolved = project_evolution("Paras", level_cap)
print(f"\nParas evolves to: {evolved}")
sp = SPECIES_DATA.get(evolved)
print(f"Types: {sp[0]}, Base: {sp[1]}")
stats = _calc_stats(evolved, level_cap)
print(f"Stats at Lv{level_cap}: {stats}")

renewable, single, tutors, available_hms = _build_tm_pools(3)
pool = candidate_moves(evolved, [], level_cap, renewable, single, tutors, available_hms=available_hms)
print("\nMove pool:")
for mv in sorted(pool):
    md = MOVE_DATA.get(mv)
    if not md:
        continue
    se = _STATUS_COMBAT.get(mv)
    if md[1] == 0:
        tag = f"  [STATUS] combat_model={se}" if se else "  [STATUS] no model"
    else:
        tag = f"  type={md[0]} pow={md[1]} acc={md[2]}"
    print(f"  {mv}{tag}")

entry = _score_species_vs_boss("Paras", level_cap, boss_data,
                               renewable, single, tutors, available_hms, max_variants=6)
if entry:
    print(f"\nScore: {entry['score']}")
    print(f"Moveset: {entry['best_moveset']}")
    print(f"Breakdown: {entry['per_boss_mon']}")

    # Also try manual sim with Spore + best attack
    print("\n--- Manual sim: Spore + Leech Seed + Slash ---")
    dealt, bhp, bd = _simulate_combat(evolved, level_cap, ["Spore", "Leech Seed", "Slash"], boss_data)
    print(f"Dealt: {dealt:.1f} / {bhp:.0f}")
    for k, v in bd.items():
        print(f"  {k}: {v}")
