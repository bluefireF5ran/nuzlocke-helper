"""Rewrite the encounter percentages from the pret decompilations.

Changes the *_rates and rates_vary keys, and the surf, rod and rock smash lists
that differ from the source. Grass lists, statics and notes stay as they are;
every difference is printed.

A location that covers several maps, or whose table depends on the time of day,
gets the plain average of its tables and is listed in "rates_vary".

Usage: python scripts/update_encounter_rates.py SOURCE_DIR [--write]
SOURCE_DIR holds, from github.com/pret:
  fr.json, em.json      src/data/wild_encounters.json of pokefirered / pokeemerald
  johto_grass.asm, kanto_grass.asm, johto_water.asm, kanto_water.asm, fish.asm
                        data/wild/ of pokecrystal
  map_attr.asm          data/maps/maps.asm of pokecrystal
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_encounters_from_decompile import map_name_to_route  # noqa: E402

METHODS = ("surf", "old_rod", "good_rod", "super_rod", "rock_smash")
GRASS_GEN2 = (30, 30, 20, 10, 5, 4, 1)
WATER_GEN2 = (60, 30, 10)
# Crystal maps whose name does not start with the location's name
CRYSTAL_MAPS = {
    "darkcavevioletentrance": "Dark Cave", "darkcaveblackthornentrance": "Dark Cave Blackthorn",
    "unioncaveb2f": "Union Cave B2F", "ruinsofalphoutside": "Ruins of Alph Outside",
    "ruinsofalphinnerchamber": "Ruins of Alph", "silvercaveoutside": "Route 28",
}
CRYSTAL_PREFIXES = {
    "mountmortar": "Mt. Mortar", "whirlisland": "Whirl Islands", "silvercave": "Mt. Silver",
    "mountmoon": "Mt. Moon", "vermilioncity": "Vermillion City", "fuchsiacity": "Fuschia City",
}


def norm(name):
    name = name.lower().replace("♂", "m").replace("♀", "f")
    return re.sub(r"[^a-z0-9]", "", name)


def location_of(map_name, keys):
    """The longest location name that starts the map's name (Route 1 is not Route 10)."""
    flat = norm(map_name)
    fits = [k for k in keys if flat.startswith(norm(k))
            and not (norm(k)[-1].isdigit() and flat[len(norm(k)):][:1].isdigit())]
    return max(fits, key=lambda k: len(norm(k)), default=None)


def table(species, weights):
    out = defaultdict(float)
    for sp, w in zip(species, weights):
        out[sp] += w
    return dict(out)


# ─── Sources: [(map name, method, version, {species id: percent})] ───────────

def gen3_tables(path):
    group = json.loads(path.read_text(encoding="utf-8"))["wild_encounter_groups"][0]
    fields = {f["type"]: f for f in group["fields"]}
    out, seen = [], set()
    for entry in group["encounters"]:
        label = entry["base_label"]
        version = "fr" if "FireRed" in label else "lg" if "LeafGreen" in label else ""
        if (entry["map"], version) in seen:
            continue  # Altering Cave: the other tables need a distribution event
        seen.add((entry["map"], version))
        for field, method in (("land_mons", "wild"), ("water_mons", "surf"),
                              ("rock_smash_mons", "rock_smash")):
            if field in entry:
                mons = [m["species"][8:] for m in entry[field]["mons"]]
                out.append((entry["map"], method, version,
                            table(mons, fields[field]["encounter_rates"])))
        if "fishing_mons" in entry:
            mons = [m["species"][8:] for m in entry["fishing_mons"]["mons"]]
            weights = fields["fishing_mons"]["encounter_rates"]
            for rod, slots in fields["fishing_mons"]["groups"].items():
                out.append((entry["map"], rod, version,
                            table([mons[i] for i in slots], [weights[i] for i in slots])))
    return out


def gen2_tables(src):
    out = []
    for region in ("johto", "kanto"):
        for kind, method, weights in (("grass", "wild", GRASS_GEN2), ("water", "surf", WATER_GEN2)):
            text = (src / f"{region}_{kind}.asm").read_text(encoding="utf-8")
            blocks = re.split(rf"def_{kind}_wildmons\s+(\w+)", text)[1:]
            for name, body in zip(blocks[::2], blocks[1::2]):
                mons = re.findall(r"^\s*db\s+\d+,\s*(\w+)", body.split("end_")[0], re.M)
                assert len(mons) % len(weights) == 0, (name, len(mons))
                for i in range(0, len(mons), len(weights)):
                    out.append((name, method, "", table(mons[i:i + len(weights)], weights)))
    fish = (src / "fish.asm").read_text(encoding="utf-8")
    by_time = re.findall(r"^\s*db (\w+),\s*\d+,\s*(\w+),\s*\d+ ; \d+", fish, re.M)
    rods, labels = {}, []
    for line in fish.split("FishGroups:")[1].split("TimeFishGroups:")[0].splitlines():
        if re.match(r"\.\w+:", line):
            if labels and rods.get(labels[-1]):
                labels = []
            labels.append(line.strip()[1:-1])
            for label in labels:
                rods.setdefault(label, [])
        elif m := re.match(r"\s*db\s+(\d+) percent(?: \+ 1)?,\s*(time_group )?(\w+)", line):
            for label in labels:
                rods[label].append((int(m[1]), int(m[3]) if m[2] else m[3]))
    names = {norm(label): label for label in rods}
    wet = {norm(name) for name, method, *_ in out if method == "surf"}
    for m in re.finditer(r"^\s*map (\w+), .*FISHGROUP_(\w+)\s*$",
                         (src / "map_attr.asm").read_text(encoding="utf-8"), re.M):
        name, group = m.groups()
        if group == "NONE" or norm(name) not in wet:
            continue  # every map has a group, also those without water
        for rod in ("old", "good", "super"):
            rows = rods[names[norm(group) + rod]]
            for night in (0, 1):
                last, mons, weights = 0, [], []
                for upto, mon in rows:
                    mons.append(by_time[mon][night] if isinstance(mon, int) else mon)
                    weights.append(upto - last)
                    last = upto
                assert last == 100, (group, rod, rows)
                out.append((name, f"{rod}_rod", "", table(mons, weights)))
    return out


# ─── Update ──────────────────────────────────────────────────────────────────

def listed(entry, method):
    """{list key: species} of one method, version exclusives included."""
    names = (("pokemon", "fr_only", "lg_only") if method == "wild"
             else (method, f"fr_only_{method}", f"lg_only_{method}"))
    return {k: entry[k] for k in names if entry.get(k)}


def water_lists(means, names):
    """Species lists of one water method, likeliest first, split by version."""
    order = {v: sorted(mean, key=lambda s: -mean[s]) for v, mean in means.items()}
    if "" in order:
        return {"": [names[s] for s in order[""]]}
    fr, lg = order.get("fr", []), order.get("lg", [])
    return {"": [names[s] for s in fr if s in lg], "fr_only_": [names[s] for s in fr if s not in lg],
            "lg_only_": [names[s] for s in lg if s not in fr]}


def average(tables):
    out = defaultdict(float)
    for t in tables:
        for sp, w in t.items():
            out[sp] += w / len(tables)
    return out


def update(game, sources, write):
    land = json.loads((ROOT / f"data/{game}/encounters.json").read_text(encoding="utf-8"))
    water = json.loads((ROOT / f"data/{game}/water_encounters.json").read_text(encoding="utf-8"))
    names = {norm(s): s for s in json.loads(
        (ROOT / f"data/{game}/species.json").read_text(encoding="utf-8"))}
    found = defaultdict(lambda: defaultdict(list))
    unmapped = set()
    for map_name, method, version, mons in sources:
        book = land if method == "wild" else water
        if game == "frlg":
            loc = map_name_to_route(map_name)
        elif game == "crystal":
            flat = norm(map_name)
            loc = CRYSTAL_MAPS.get(flat) or next(
                (v for k, v in CRYSTAL_PREFIXES.items() if flat.startswith(k)), None
            )
            if loc not in book and flat != "darkcaveblackthornentrance":
                loc = location_of(map_name, book)
        else:
            plain = map_name.replace("MAP_", "", 1)
            loc = location_of(("TEAM_" if plain.startswith("MAGMA_") else "") + plain, book)
        if loc not in book:
            unmapped.add((map_name, method))
            continue
        found[loc, method][version].append({norm(k): v for k, v in mons.items()})
    changed = 0
    for book, methods in ((land, ("wild",)), (water, METHODS)):
        for loc, entry in book.items():
            vary = []
            for method in methods:
                key = "encounter_rates" if method == "wild" else f"{method}_rates"
                old = entry.pop(key, None)
                lists, versions = listed(entry, method), found.get((loc, method))
                if not lists or not versions:
                    if lists and game == "crystal" and method in METHODS and "rod" in method:
                        print(f"  {game} {loc} [{method}]: nothing bites here, removed")
                        for name in lists:
                            del entry[name]
                    elif lists and set(sum(lists.values(), [])) - set(entry.get("static", [])):
                        print(f"  {game} {loc} [{method}]: not in the source")
                    continue
                means = {v: average(t) for v, t in versions.items()}
                if method != "wild":
                    right = {f"{p}{method}": v for p, v in water_lists(means, names).items() if v}
                    if {k: sorted(v) for k, v in lists.items()} != {k: sorted(v) for k, v in right.items()}:
                        print(f"  {game} {loc}: {lists} -> {right}")
                        for name in lists:
                            del entry[name]
                        entry.update(right)
                        lists = right
                main = means.get("fr") or means.get("") or means["lg"]
                rates, missing = {}, []
                for name, species in lists.items():
                    mean = means.get("lg", main) if name.startswith("lg_only") else main
                    for sp in species:
                        if mean.get(norm(sp)):
                            rates[sp] = round(mean[norm(sp)], 1)
                        elif sp not in entry.get("static", []):
                            missing.append(sp)
                known = {norm(s) for s in sum(lists.values(), [])}
                extra = sorted({s for m in means.values() for s in m} - known)
                if missing or extra:
                    print(f"  {game} {loc} [{method}]: listed but absent {missing}; not listed {extra}")
                if rates:
                    entry[key] = rates
                    if any(t != tables[0] for tables in versions.values() for t in tables):
                        vary.append(method)
                changed += old != rates
            entry.pop("rates_vary", None)
            if vary:
                entry["rates_vary"] = vary
    print(f"{game}: {changed} tables changed; unmapped {sorted(unmapped)}")
    if write:
        for name, book in (("encounters", land), ("water_encounters", water)):
            path = ROOT / f"data/{game}/{name}.json"
            raw = path.read_bytes()
            text = json.dumps(book, indent=2, ensure_ascii=False)
            if raw.endswith(b"\n"):
                text += "\n"
            path.write_bytes((text.replace("\n", "\r\n") if b"\r\n" in raw else text).encode())


def main():
    src, write = Path(sys.argv[1]), "--write" in sys.argv
    update("frlg", gen3_tables(src / "fr.json"), write)
    update("emerald", gen3_tables(src / "em.json"), write)
    update("crystal", gen2_tables(src), write)


if __name__ == "__main__":
    main()
