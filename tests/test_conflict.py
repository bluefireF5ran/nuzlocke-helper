"""Debug script: verify conflict resolution and move scoring fixes."""
from analysis.e4_prep import (
    _optimize_moveset, _classify_source, _clean_moves, _moveset_score,
    _resolve_conflicts, _UNUSABLE_MOVES,
)
from core.game_logic import TMS, MOVE_TUTORS, BOSSES, HM_MOVES
from core.pokemon_data import MOVE_DATA

E4 = ["Lorelei", "Bruno", "Agatha", "Lance", "Champion"]
renewable, single = {}, {}
for tk, ti in TMS.items():
    if ti.get("badge_req", 0) <= 8:
        if ti.get("renewable"):
            renewable[ti["move"]] = tk
        else:
            single[ti["move"]] = tk
tutors = {}
for t in MOVE_TUTORS:
    if t.get("badge_req", 0) <= 8:
        tutors[t["move"]] = t
bosses = [BOSSES[n] for n in E4 if n in BOSSES]

shared = set(single.keys()) | {
    t["move"] for t in MOVE_TUTORS if t.get("one_time")
}
shared -= set(renewable.keys())

pool = [
    {"mon": {"species": "Gyarados", "moves": ["Surf", "Dragon Dance", "Thrash", "Bite"]},
     "projected": {"species": "Gyarados", "level": 63, "types": ["Water", "Flying"]}},
    {"mon": {"species": "Golduck", "moves": ["Confusion", "Fury Swipes", "Screech", "Psych Up"]},
     "projected": {"species": "Golduck", "level": 63, "types": ["Water"]}},
    {"mon": {"species": "Tentacruel", "moves": ["Surf", "Acid", "Barrier", "Screech"]},
     "projected": {"species": "Tentacruel", "level": 63, "types": ["Water", "Poison"]}},
    {"mon": {"species": "Lapras", "moves": ["Ice Beam", "Body Slam", "Confuse Ray", "Perish Song"]},
     "projected": {"species": "Lapras", "level": 63, "types": ["Water", "Ice"]}},
    {"mon": {"species": "Aerodactyl", "moves": ["Bite", "Wing Attack", "Ancient Power", "Scary Face"]},
     "projected": {"species": "Aerodactyl", "level": 63, "types": ["Rock", "Flying"]}},
    {"mon": {"species": "Snorlax", "moves": ["Body Slam", "Rest", "Sleep Talk", "Snore"]},
     "projected": {"species": "Snorlax", "level": 63, "types": ["Normal"]}},
]

for entry in pool:
    species = entry["projected"]["species"]
    cur = _clean_moves(entry["mon"].get("moves", []))
    entry["optimized_moves"] = _optimize_moveset(
        species, cur, 63, bosses, renewable, single, tutors
    )
    print(f"{species:15s} initial: {entry['optimized_moves']}")

print("\n=== RUNNING _resolve_conflicts() ===")
_resolve_conflicts(pool, bosses, renewable, single, tutors, 63)

print("\n=== FINAL MOVESETS ===")
all_ok = True
shared_users: dict[str, list[str]] = {}
for entry in pool:
    species = entry["projected"]["species"]
    print(f"{species:15s}: {entry['optimized_moves']}")
    for mv in entry["optimized_moves"]:
        if mv in shared:
            src = _classify_source(
                mv, species,
                set(_clean_moves(entry["mon"].get("moves", []))),
                63, renewable, single, tutors,
            )
            if src == "shared":
                shared_users.setdefault(mv, []).append(species)

# Verify no shared resource duplicates
print("\n=== CONFLICT CHECK ===")
for mv, users in shared_users.items():
    if len(users) > 1:
        print(f"  FAIL: {mv} shared by {users}")
        all_ok = False
if all_ok:
    print("  PASS: No shared resource conflicts!")

# Verify key fixes
print("\n=== MOVE DATA CHECKS ===")
mk = MOVE_DATA.get("Mega Kick")
print(f"Mega Kick type: {mk[0]} (should be Normal) {'PASS' if mk[0] == 'Normal' else 'FAIL'}")
print(f"Dream Eater blacklisted: {'PASS' if 'Dream Eater' in _UNUSABLE_MOVES else 'FAIL'}")
print(f"Surf in HM moves: {'PASS' if 'Surf' in HM_MOVES else 'FAIL'}")

# Check Golduck moveset FV” should have Brick Break, not Mega Kick
golduck = [e for e in pool if e["projected"]["species"] == "Golduck"][0]
gm = golduck["optimized_moves"]
print(f"\nGolduck moves: {gm}")
print(f"  Has Brick Break: {'Brick Break' in gm}")
print(f"  Has Mega Kick: {'Mega Kick' in gm} (should be False)")
print(f"  Has Surf: {'Surf' in gm or 'Waterfall' in gm}")
