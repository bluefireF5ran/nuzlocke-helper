"""Quick check of boss_matchup_cache.json for verification."""
import json, os, sys

game = sys.argv[1] if len(sys.argv) > 1 else "crystal"
path = f"data/{game}/boss_matchup_cache.json"
d = json.load(open(path))
bosses = d["bosses"]
print(f"Game: {game}")
print(f"Bosses: {len(bosses)}")
total = sum(len(v["rankings"]) for v in bosses.values())
print(f"Rankings: {total}")
print(f"Size: {os.path.getsize(path)} bytes")

has_fr = 0
missing_fr = 0
for boss, bdata in bosses.items():
    for e in bdata["rankings"]:
        if e.get("first_route"):
            has_fr += 1
        else:
            missing_fr += 1
print(f"\nfirst_route present: {has_fr}, missing/empty: {missing_fr}")

for boss in list(bosses.keys())[:3]:
    entries = bosses[boss]["rankings"]
    print(f"\n--- {boss} ({len(entries)} entries) ---")
    for e in entries[:5]:
        print(f"  {e['species']:15s} tier={e['tier']} first_route={e.get('first_route','MISSING')}")
