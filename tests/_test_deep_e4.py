"""Test deep encounters on main save (E4 prep)."""
import time
from core.save_parser import read_save
from core.run_state import load_state
from core.game_data import get_next_boss, detect_player_starter, BOSSES
from analysis.encounter_tracker import build_encounter_tracker, _build_evo_families
from analysis.encounter_evaluator import (
    compute_team_gaps, compute_route_exclusivity, prefilter_candidates,
    evaluate_candidates, rank_encounters, compute_deep_encounters,
)
import os

_R = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
SAV = os.path.join(_R, 'Emulator', 'ROMs', 'Pokemon - FireRed Version (USA).sav')

print("Loading save...")
state = read_save(SAV)
run_state = load_state(SAV)
mx = max((m["level"] for m in state["party"] if not m.get("is_egg")), default=0)
boss_name, boss_data = get_next_boss(mx, "firered")
starter = detect_player_starter(state) or ""

print(f"Party: {[(m['species'], m['level']) for m in state['party'] if not m.get('is_egg')]}")
print(f"Next boss: {boss_name}, Badges: {state['badges']}")
print(f"Starter: {starter}")
print()

# Run full pipeline
tracker = build_encounter_tracker(state)
all_mons = state["party"] + state.get("pc", [])
owned = [m["species"] for m in all_mons if not m.get("is_egg")]

def progress(step, curr, total):
    if step == "team_gaps":
        print(f"  Computing team gaps... ({curr}/{total})")
    elif step == "team_gaps_done":
        print(f"  Team gaps complete")
    elif step == "evaluating":
        print(f"  Evaluating candidates vs boss {curr}/{total}")

print("Running deep encounter analysis...")
t0 = time.time()
result = compute_deep_encounters(
    party=state["party"],
    pc=state.get("pc", []),
    boss_name=boss_name,
    boss_data_map=BOSSES,
    owned_species=owned,
    starter=starter,
    tracker_data=tracker,
    run_state=run_state,
    progress_cb=progress,
)
elapsed = time.time() - t0
print(f"\nDone in {elapsed:.1f}s")

if result.get("error"):
    print(f"ERROR: {result['error']}")
    exit(1)

# Team gaps
print("\n=== TEAM GAPS ===")
for g in result.get("team_gaps", []):
    print(f"  {g['boss_name']:30s} {g['difficulty']:12s} deaths={g['deaths']} cap=Lv{g['level_cap']}")

# Strategic picks
print("\n=== STRATEGIC PICKS ===")
for p in result.get("strategic_picks", []):
    name = p.get("pokemon", p["species"])
    exc = " [EXCLUSIVE]" if p.get("is_exclusive") else ""
    moves = ", ".join(p.get("moveset", []))
    print(f"  {name:25s} route={p['route']:20s} total={p['total_score']:6.1f} near={p.get('near_score',0):5.1f}{exc}")
    print(f"    Moves: {moves}")
    if p.get("routing_note"):
        print(f"    Note: {p['routing_note']}")

# Near-term
print("\n=== NEAR-TERM (next 3) ===")
for p in result.get("near_term", []):
    name = p.get("pokemon", p["species"])
    print(f"  {name:25s} route={p['route']:20s} near={p.get('near_score',0):5.1f}")

# Long-term
print("\n=== LONG-TERM (E4+Champion) ===")
for p in result.get("long_term", []):
    name = p.get("pokemon", p["species"])
    print(f"  {name:25s} route={p['route']:20s} total={p['total_score']:6.1f}")
