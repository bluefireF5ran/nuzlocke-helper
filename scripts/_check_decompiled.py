"""Quick check to inspect decompiled encounter data for a specific map."""
import json, os, sys

src = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                   "repos", "pret", "pokefirered", "src", "data", "wild_encounters.json")
d = json.load(open(src))
encounters = d["wild_encounter_groups"][0]["encounters"]
fishing_groups = None
for f in d["wild_encounter_groups"][0]["fields"]:
    if f["type"] == "fishing_mons":
        fishing_groups = f["groups"]

target = sys.argv[1] if len(sys.argv) > 1 else "MAP_ROUTE19"

for e in encounters:
    if e["map"] == target:
        print(f"=== {e['base_label']} ===")
        for enc_type in ["land_mons", "water_mons", "fishing_mons", "rock_smash_mons"]:
            if enc_type not in e:
                continue
            print(f"  {enc_type}:")
            for i, m in enumerate(e[enc_type]["mons"]):
                rod_label = ""
                if enc_type == "fishing_mons" and fishing_groups:
                    for rod, indices in fishing_groups.items():
                        if i in indices:
                            rod_label = f" ({rod})"
                sp = m["species"].replace("SPECIES_", "")
                print(f"    [{i:2d}]{rod_label} {sp} L{m['min_level']}-{m['max_level']}")
        print()
