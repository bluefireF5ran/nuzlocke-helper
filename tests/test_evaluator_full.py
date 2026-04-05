"""Test the full deep encounters pipeline with the test save."""
import os
import pytest

_R = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
SAV = os.path.join(_R, 'Emulator', 'ROMs', 'Pokemon_fire_red_test_save.sav')

# Skip entire module if the test save file is not present
if not os.path.exists(SAV):
    pytest.skip(
        f"Test save not found: {SAV}",
        allow_module_level=True,
    )

import time
from core.save_parser import read_save
from core.run_state import load_state
from core.game_data import get_next_boss, detect_player_starter, BOSSES
from analysis.encounter_tracker import build_encounter_tracker
from analysis.encounter_evaluator import (
    compute_team_gaps, compute_route_exclusivity, prefilter_candidates,
    _build_evo_families,
)

print("Loading save...")
state = read_save(SAV)
run_state = load_state(SAV)
max_level = max((m["level"] for m in state["party"] if not m.get("is_egg")), default=0)
boss_name, boss_data = get_next_boss(max_level, "firered")
starter = detect_player_starter(state) or ""

print(f"Trainer: {state['trainer']}, Badges: {state['badges']}")
print(f"Party: {[m['species'] for m in state['party'] if not m.get('is_egg')]}")
print(f"PC count: {len(state.get('pc', []))}")
print(f"Next boss: {boss_name}")
print(f"Starter: {starter}")
print()

# Build tracker
tracker = build_encounter_tracker(state)
all_mons = state["party"] + state.get("pc", [])
owned = [m["species"] for m in all_mons if not m.get("is_egg")]

# Test route exclusivity
family_map = _build_evo_families()
owned_families = set(family_map.get(sp, sp) for sp in owned)
exclusivity = compute_route_exclusivity(tracker, family_map, owned_families)

exclusive_species = [sp for sp, data in exclusivity.items() if data["is_exclusive"]]
print(f"Exclusive species ({len(exclusive_species)}):")
for sp in sorted(exclusive_species)[:10]:
    routes = exclusivity[sp]["routes"]
    static = " [STATIC]" if exclusivity[sp]["is_static"] else ""
    print(f"  {sp}: {routes}{static}")
print()

# Test team gap analysis (just first 3 bosses to be quick)
boss_order = list(BOSSES.keys())
try:
    start = boss_order.index(boss_name)
except ValueError:
    print(f"Boss {boss_name} not found!")
    exit(1)

remaining = boss_order[start:]
test_bosses = remaining[:3]  # Just first 3 for speed
print(f"Testing team gaps for: {test_bosses}")
t0 = time.time()
gaps = compute_team_gaps(state["party"], state.get("pc", []),
                         test_bosses, BOSSES, starter)
t1 = time.time()
print(f"Gap analysis took {t1-t0:.1f}s")
for bn, g in gaps.items():
    print(f"  {bn}: {g['difficulty']} ({g['deaths']} deaths, weight={g['gap_weight']})")
print()

# Test pre-filter
print("Pre-filtering candidates...")
candidates = prefilter_candidates(
    tracker, run_state, remaining, BOSSES,
    gaps, owned, state["badges"], exclusivity,
)
print(f"Top {len(candidates)} candidates:")
for c in candidates:
    exc = " [EXCLUSIVE]" if c["is_exclusive"] else ""
    static = " [STATIC]" if c["is_static"] else ""
    print(f"  {c['species']:15s} route={c['route']:20s} score={c['quick_score']:6.1f}{exc}{static}")
