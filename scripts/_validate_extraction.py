"""Quick validation of extracted data."""
import json
import os

DATA = "data"

def check_game(gid):
    d = os.path.join(DATA, gid)
    if not os.path.isdir(d):
        print(f"  {gid}: MISSING")
        return

    bosses = json.load(open(os.path.join(d, "bosses.json"), encoding="utf-8"))
    encs = json.load(open(os.path.join(d, "encounters.json"), encoding="utf-8"))
    prog = json.load(open(os.path.join(d, "route_progression.json"), encoding="utf-8"))
    rivals = json.load(open(os.path.join(d, "rival_fights.json"), encoding="utf-8"))
    fams = json.load(open(os.path.join(d, "starter_families.json"), encoding="utf-8"))

    print(f"\n=== {gid.upper()} ===")
    print(f"  Bosses: {len(bosses)}")
    print(f"  Encounters: {len(encs)} routes")
    print(f"  Progression: {len(prog)} steps")
    print(f"  Rival fights: {len(rivals)}")
    print(f"  Starter families: {len(fams)}")

    # Show first 3 bosses
    for i, (name, data) in enumerate(bosses.items()):
        if i >= 3:
            break
        mons = ", ".join(f"{m['name']} Lv{m['level']}" for m in data["pokemon"][:3])
        v = f" [{data['version']}]" if "version" in data else ""
        print(f"  Boss {i+1}: {name} (cap={data['level_cap']}){v} → {mons}")

    # Show last boss (champion)
    last_name = list(bosses.keys())[-1]
    last = bosses[last_name]
    mons = ", ".join(f"{m['name']} Lv{m['level']}" for m in last["pokemon"][:3])
    print(f"  Champion: {last_name} (cap={last['level_cap']}) → {mons}...")

    # Show first rival fight teams
    if rivals:
        r = rivals[0]
        teams_str = ", ".join(f"{k}: {len(v['pokemon'])} mons" for k, v in r["teams"].items())
        print(f"  Rival 1: {r['name']} before {r['before_boss']} → {teams_str}")

    # Show families
    for starter, chain in fams.items():
        print(f"  Family: {' → '.join(chain)}")

    # Check for unresolved names (title-cased fallbacks)
    species = json.load(open(os.path.join(d, "species.json"), encoding="utf-8"))
    unresolved = set()
    for bdata in bosses.values():
        for m in bdata["pokemon"]:
            if m["name"] not in species and m["name"]:
                unresolved.add(m["name"])
    if unresolved:
        print(f"  ⚠ Unresolved species in bosses: {sorted(unresolved)[:10]}")

    # Check encounter species
    enc_unresolved = set()
    for rdata in encs.values():
        for p in rdata.get("pokemon", []):
            if p not in species and p:
                enc_unresolved.add(p)
    if enc_unresolved:
        print(f"  ⚠ Unresolved species in encounters: {sorted(enc_unresolved)[:10]}")

    # Check version-exclusive encounters
    version_routes = 0
    for rname, rdata in encs.items():
        for key in rdata:
            if key.endswith("_only"):
                version_routes += 1
                break
    if version_routes:
        print(f"  Version-exclusive routes: {version_routes}")


for gid in ["rs", "emerald", "dp", "platinum", "hgss", "bw", "b2w2"]:
    check_game(gid)
