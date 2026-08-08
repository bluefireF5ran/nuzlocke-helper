"""Compare old (bridge-backed) vs new (local calc) compute_team_gaps results.

First run:  python _compare_gaps.py --generate   (slow, saves old results to JSON)
Later runs: python _compare_gaps.py              (fast, loads old results from JSON)
"""
import json
import os
import sys
import time
import config
config.SAV_PATH = os.path.normpath(os.path.join(config.PROJECT_ROOT, '..', 'Emulator', 'ROMs', 'save_tests', 'fr', '04_fr_squirtle_post_brock_actual_save.sav'))

from web.helpers import load_state_full
from core.game_data import BOSSES, ROUTE_PROGRESSION, STARTER_FAMILIES
from analysis.encounter_evaluator import _compute_solvability, _GAP_WEIGHTS

CACHE_FILE = os.path.join(os.path.dirname(__file__), "_old_gaps_cache.json")

state, run_state, _, boss_name, boss_data, _ = load_state_full()
print(f"Boss: {boss_name}")

starter = ""
for m in state["party"]:
    for s, fam in STARTER_FAMILIES.items():
        if m["species"] in fam:
            starter = s
            break
    if starter:
        break
print(f"Starter: {starter}\n")

boss_order = list(BOSSES.keys())
start_idx = boss_order.index(boss_name)
remaining_bosses = boss_order[start_idx:]
boss_order_prog = [b for b, _ in ROUTE_PROGRESSION]
badge_count = 0
for i, bn in enumerate(boss_order_prog):
    if bn == boss_name:
        badge_count = i
        break

party = state["party"]
pc = state.get("pc", [])

# ──────── NEW (local calc) — always run ────────
from analysis.encounter_evaluator import compute_team_gaps
t0 = time.time()
new_gaps = compute_team_gaps(party, pc, remaining_bosses, BOSSES, starter,
                              badge_count=badge_count)
t1 = time.time()
print(f"NEW (local calc): {t1-t0:.3f}s")

# ──────── OLD (bridge-backed) — cached ────────
if "--generate" in sys.argv:
    from analysis.battle.roster import analyze_boss_fight

    def compute_team_gaps_old(party, pc, remaining_bosses, boss_data_map, starter,
                              badge_count=0):
        gaps = {}
        for bn in remaining_bosses:
            bd = boss_data_map.get(bn)
            if not bd:
                continue
            level_cap = bd.get("level_cap", 50)
            try:
                result = analyze_boss_fight(party, bn, bd, starter, pc)
            except Exception:
                solv = _compute_solvability(bd, badge_count)
                gaps[bn] = {
                    "difficulty": "hard", "deaths": 1,
                    "gap_weight": _GAP_WEIGHTS["hard"] * solv,
                    "raw_gap_weight": _GAP_WEIGHTS["hard"],
                    "solvability": solv, "level_cap": level_cap, "unhandled": [],
                }
                continue
            if "error" in result:
                solv = _compute_solvability(bd, badge_count)
                gaps[bn] = {
                    "difficulty": "hard", "deaths": 1,
                    "gap_weight": _GAP_WEIGHTS["hard"] * solv,
                    "raw_gap_weight": _GAP_WEIGHTS["hard"],
                    "solvability": solv, "level_cap": level_cap, "unhandled": [],
                }
                continue
            plans = result.get("plan", [])
            deaths = 0
            risky_count = 0
            unhandled = []
            if plans:
                best_plan = plans[0]
                deaths = best_plan.get("deaths", 0)
                for step in best_plan.get("steps", []):
                    if step.get("is_risky"):
                        risky_count += 1
                    if step.get("action") == "struggle":
                        unhandled.append(step.get("boss_mon", ""))
            if deaths >= 2:
                difficulty = "dangerous"
            elif deaths >= 1:
                difficulty = "hard"
            elif risky_count > 0 or unhandled:
                difficulty = "moderate"
            else:
                difficulty = "easy"
            solvability = _compute_solvability(bd, badge_count)
            raw_weight = _GAP_WEIGHTS[difficulty]
            gaps[bn] = {
                "difficulty": difficulty, "deaths": deaths,
                "gap_weight": raw_weight * solvability,
                "raw_gap_weight": raw_weight, "solvability": solvability,
                "level_cap": level_cap, "unhandled": unhandled,
            }
        return gaps

    t2 = time.time()
    old_gaps = compute_team_gaps_old(party, pc, remaining_bosses, BOSSES, starter,
                                      badge_count=badge_count)
    t3 = time.time()
    print(f"OLD (bridge):     {t3-t2:.3f}s")

    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump({"remaining_bosses": remaining_bosses, "gaps": old_gaps}, f, indent=2)
    print(f"Saved old gaps to {CACHE_FILE}")

else:
    if not os.path.isfile(CACHE_FILE):
        print(f"ERROR: No cached old results. Run with --generate first.")
        sys.exit(1)
    with open(CACHE_FILE, "r", encoding="utf-8") as f:
        cache = json.load(f)
    old_gaps = cache["gaps"]
    remaining_bosses = cache["remaining_bosses"]
    print(f"OLD (bridge):     loaded from cache")

# ──────── Compare ────────
print(f"\n{'Boss':<35} {'OLD diff':<12} {'NEW diff':<12} {'OLD deaths':<12} {'NEW deaths':<12} {'OLD gw':<10} {'NEW gw':<10} {'Match?'}")
print("─" * 120)
matches = 0
mismatches = 0
for bn in remaining_bosses:
    og = old_gaps.get(bn, {})
    ng = new_gaps.get(bn, {})
    od = og.get("difficulty", "?")
    nd = ng.get("difficulty", "?")
    ode = og.get("deaths", "?")
    nde = ng.get("deaths", "?")
    ogw = og.get("gap_weight", 0)
    ngw = ng.get("gap_weight", 0)
    match = "✓" if od == nd else "✗"
    if od == nd:
        matches += 1
    else:
        mismatches += 1
    print(f"{bn:<35} {od:<12} {nd:<12} {str(ode):<12} {str(nde):<12} {ogw:<10.2f} {ngw:<10.2f} {match}")

print(f"\nMatches: {matches}/{matches+mismatches}  Mismatches: {mismatches}")
