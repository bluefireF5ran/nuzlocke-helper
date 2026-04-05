"""Quick standalone test of E4 prep module."""
import sys, os, time
sys.path.insert(0, os.path.dirname(__file__))
from core.save_parser import read_save
from core.run_state import load_state
from core.game_data import detect_player_starter
import config

sav = config.SAVE_PATHS.get("frlg", "")
state = read_save(sav)
run_state = load_state(sav)
starter = detect_player_starter(state)

print(f"Party: {[(m['species'], m['level']) for m in state['party']]}")
print(f"PC: {len(state.get('pc', []))} mons")
print(f"Starter: {starter}")

from analysis.e4_prep import compute_e4_prep

t0 = time.time()
result = compute_e4_prep(
    party=state["party"],
    pc=state.get("pc", []),
    starter=starter or "",
    run_state=run_state,
    progress_cb=lambda msg: print(f"  {msg}"),
)
elapsed = time.time() - t0
print(f"\nDone in {elapsed:.1f}s\n")

if "error" in result:
    print("ERROR:", result["error"])
    sys.exit(1)

print("=== TEAM ===")
for m in result["team"]:
    item = m["item"] if m["item"] and m["item"] != "(none)" else "No Item"
    pc = " [FROM PC]" if m["from_pc"] else ""
    print(f"  {m['species']} @ {item} (Lv{m['level']}, {m['nature']}){pc}")
    print(f"    Ability: {m['ability']}")
    print(f"    Moves: {', '.join(m['moves'])}")
    if m["move_changes"]:
        for mc in m["move_changes"]:
            print(f"    TEACH: {mc['source']} -> {mc['new']}")
    print()

print("=== FIGHTS ===")
for f in result["fights"]:
    plan = f["plans"][0] if f["plans"] else None
    lead = plan["lead"] if plan else "?"
    print(f"  {f['boss_name']:20s} {f['verdict']:12s} deaths={f['deaths']}  lead={lead}")

print(f"\n=== SUMMARY ===")
s = result["summary"]
print(f"  Total deaths: {s['total_deaths']}")
print(f"  Hardest: {s['hardest_fight']}")
print(f"  Team changes: {s['team_changes']}")
print(f"  Move changes: {s['move_changes']}")
print(f"  Item changes: {s['item_changes']}")

print(f"\n=== CHECKLIST ===")
for section, items in result["checklist"].items():
    if items:
        print(f"  {section}:")
        for it in items:
            print(f"    - {it}")
