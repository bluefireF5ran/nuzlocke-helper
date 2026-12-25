"""Rebuild the encounters, gifts and story order of Black and White from the ROM.

encounters.json holds the grass and the caves. water_encounters.json holds every other
method, also "dark_grass" and "shaking" (shaking grass, dust clouds, shadows on bridges),
which need no item. A place with several maps, or with a table for each season, gets the
plain average and is listed in "rates_vary".

Usage: python -X utf8 scripts/rebuild_encounters_gen5.py ROM_DIR WHITE_TABLE [--write]
WHITE_TABLE is the file a/1/2/6 of White (white.us/files/a/1/2/6 of github.com/squiddonaut/pokeblack).
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from gen5_maps import Maps
from pret_gen5 import Black
from rebuild_encounters_gen4 import average

FOLDER = Path(__file__).resolve().parent.parent / "data/bw"
LAND = (20, 20, 10, 10, 10, 10, 5, 5, 4, 4, 1, 1)
SURF, ROD = (60, 30, 5, 4, 1), (40, 40, 15, 4, 1)
WEIGHTS = {"wild": LAND, "dark_grass": LAND, "shaking": LAND, "surf": SURF, "rippling": SURF,
           "super_rod": ROD, "rippling_rod": ROD}
ONLY = ("black_only", "white_only")
AFTER = "Bianca - Nuvema Town (postgame)"

STORY = [
    ("Bianca - Nuvema Town", ["Starter"]), ("Cheren - Nuvema Town", []), ("N - Accumula Town", ["Route 1"]),
    ("Bianca - Route 2", ["Route 2"]), ("Cheren - Striaton City", ["Striaton City"]),
    ("Chili, Cress or Cilan", ["Dreamyard"]), ("Cheren - Route 3", ["Route 3"]),
    ("N - Nacrene City", ["Wellspring Cave", "Nacrene City"]), ("Lenora", ["Pinwheel Forest"]),
    ("Burgh", ["Castelia City", "Liberty Garden"]), ("Bianca - Castelia City", []), ("Cheren - Route 4", ["Route 4"]),
    ("N - Nimbasa City", ["Desert Resort", "Relic Castle"]), ("Elesa", ["Nimbasa City", "Route 16", "Lostlorn Forest"]),
    ("Cheren - Route 5", ["Route 5"]), ("Clay", ["Driftveil Drawbridge", "Driftveil City", "Cold Storage"]),
    ("Bianca - Driftveil City", []), ("N - Chargestone Cave", ["Route 6", "Chargestone Cave"]),
    ("Skyla", ["Mistralton City", "Route 7", "Celestial Tower"]), ("Cheren - Twist Mountain", []),
    ("Brycen", ["Twist Mountain", "Icirrus City", "Mistralton Cave", "Guidance Chamber", "Rumination Field",
                "Route 17", "Route 18", "P2 Laboratory"]),
    ("Bianca - Route 8", ["Dragonspiral Tower", "Route 8", "Moor of Icirrus"]),
    ("Drayden or Iris", ["Route 9", "Opelucid City"]), ("Cheren - Route 10", ["Route 10"]),
    ("Shauntal", ["Victory Road", "Trial Chamber"]), ("Grimsley", []), ("Caitlin", []), ("Marshal", []), ("N", ["N's Castle"]),
    ("Ghetsis", []),
    (AFTER, ["Route 11", "Village Bridge", "Route 12", "Route 13", "Giant Chasm", "Undella Town", "Undella Bay",
             "Route 14", "Abundant Shrine", "White Forest", "Route 15", "Marvelous Bridge", "Challenger's Cave"]),
    ("Cheren - Victory Road (postgame)", []), ("Shauntal (rematch)", []), ("Grimsley (rematch)", []),
    ("Caitlin (rematch)", []), ("Marshal (rematch)", []), ("Alder", []), ("Cynthia", []), ("Morimoto", []),
]
LEADERS = ["Chili, Cress or Cilan", "Lenora", "Burgh", "Elesa", "Clay", "Skyla", "Brycen", "Drayden or Iris"]
# First fight that can be reached with each item. The "after" ones are points of the story.
KEY_ITEMS = {"cut": "Cheren - Route 3", "after_lenora": "Burgh", "strength": "Elesa", "fly": "Bianca - Driftveil City",
             "surf": "Brycen", "waterfall": "Brycen", "after_brycen": "Bianca - Route 8", "postgame": AFTER,
             "super_rod": AFTER, "dive": AFTER}
ACCESS = {"Mistralton Cave": ["surf"], "Guidance Chamber": ["surf", "strength"], "Rumination Field": ["surf"],
          "Route 17": ["surf"], "Route 18": ["surf"], "P2 Laboratory": ["surf"]}
SURF_ONLY = ["Route 17", "Undella Bay"]
# Maps that open later than the rest of their place: {zone: item}, and the same for one method
NEEDS = {155: "after_lenora", 153: "postgame", 184: "after_brycen", 185: "after_brycen", 186: "after_brycen",
         187: "after_brycen", 188: "after_brycen", **{zone: "after_brycen" for zone in range(162, 166)},
         **{zone: "postgame" for zone in range(166, 184)}}
METHOD_NEEDS = {(152, "dark_grass"): "postgame", (317, "dark_grass"): "surf"}

GAME = {
    "id": "bw", "name": "Black/White", "generation": 5, "region": "Unova", "save_format": "gen5",
    "e4_sequence": ["Shauntal", "Grimsley", "Caitlin", "Marshal", "N", "Ghetsis"], "move_deleter": "Mistralton City",
    "starter_met": {"location_id": 4, "level": 5}, "gift_location_ids": [4, 7, 8, 31, 32, 68],
    "water_gates": {"surf": "Brycen", "super_rod": AFTER},
    "version_exclusives": {"versions": {"black": ["black_only"], "white": ["white_only"]},
                           "labels": {"black_only": "B", "white_only": "W"}},
}

FOSSILS = {"Helix Fossil": "Omanyte", "Dome Fossil": "Kabuto", "Old Amber": "Aerodactyl", "Root Fossil": "Lileep",
           "Claw Fossil": "Anorith", "Skull Fossil": "Cranidos", "Armor Fossil": "Shieldon"}


def gift(species, place, when, kind="gift", notes="", version=None):
    return {"pokemon": species, "location": place, "when": when, "type": kind, "notes": notes,
            **({"version": version} if version else {})}


def monkey(species, starter):
    return gift(species, "Dreamyard", "Chili, Cress or Cilan", notes=f"Lv.10. Only if you chose {starter}.")


GIFTS = [
    gift("Starter", "Nuvema Town", "Bianca - Nuvema Town", notes="Snivy, Tepig or Oshawott, Lv.5."),
    monkey("Pansage", "Oshawott"), monkey("Pansear", "Snivy"), monkey("Panpour", "Tepig"),
    gift("Tirtouga", "Nacrene City (revive Cover Fossil)", "Elesa",
         notes="Lv.25. Relic Castle gives the Cover Fossil or the Plume Fossil."),
    gift("Archen", "Nacrene City (revive Plume Fossil)", "Elesa",
         notes="Lv.25. Relic Castle gives the Cover Fossil or the Plume Fossil."),
    *(gift(species, f"Nacrene City (revive {fossil})", AFTER, notes="Lv.25. A worker in Twist Mountain gives one fossil a day.")
      for fossil, species in FOSSILS.items()),
    gift("Victini", "Liberty Garden", "Burgh", "static", "Lv.15. Needs the Liberty Pass, given only at an event."),
    gift("Zorua", "Castelia City", "Burgh", notes="Lv.10. Needs an event Celebi."),
    gift("Zoroark", "Lostlorn Forest", "Elesa", "static", "Lv.25. Needs an event Entei, Raikou or Suicune."),
    gift("Darmanitan", "Desert Resort", "Bianca - Route 8", "static",
         "Lv.35. Five, asleep. Professor Juniper gives a RageCandyBar to wake one."),
    gift("Larvesta", "Route 18 (Egg)", "Brycen", "egg", "Hatches from an Egg."),
    gift("Cobalion", "Guidance Chamber", "Brycen", "static", "Lv.42. Needs Surf and Strength."),
    gift("Virizion", "Rumination Field", "Brycen", "static", "Lv.42. After meeting Cobalion."),
    gift("Terrakion", "Trial Chamber", "Shauntal", "static", "Lv.42. After meeting Cobalion."),
    gift("Reshiram", "N's Castle", "N", "static", "Lv.50.", "black"),
    gift("Zekrom", "N's Castle", "N", "static", "Lv.50.", "white"),
    gift("Musharna", "Dreamyard", AFTER, "static", "Lv.50. Only on Fridays."),
    gift("Volcarona", "Relic Castle", AFTER, "static", "Lv.70."),
    gift("Magikarp", "Marvelous Bridge", AFTER, notes="Lv.5. Sold for 500."),
    gift("Kyurem", "Giant Chasm", AFTER, "static", "Lv.75."),
    gift("Landorus", "Abundant Shrine", AFTER, "static", "Lv.70. Needs Tornadus and Thundurus in the party."),
]
# {given species: (place, first fight after it, version)}
TRADES = {"Petilil": ("Nacrene City", "Lenora", "black"), "Cottonee": ("Nacrene City", "Lenora", "white"),
          "Basculin": ("Driftveil City", "Clay", None), "Emolga": ("Route 7", "Skyla", None),
          "Munchlax": ("Undella Town", AFTER, None), "Rotom": ("Route 15", AFTER, None)}


def places(maps):
    return [name.replace("’", "'") for name in maps.places]


def read(name):
    return json.loads((FOLDER / f"{name}.json").read_text(encoding="utf-8"))


def trades(source):
    names, out = source.species_names, {}
    for row in source.rom.pack(165):
        given, level, wanted = (int.from_bytes(row[4 * i:4 * i + 4], "little") for i in (1, 3, 23))
        given, wanted = names[given], names[wanted]
        if given in TRADES:
            place, when, version = TRADES[given]
            out[given] = gift(given, f"{place} (trade for {wanted})", when, "trade", f"Lv.{level}.", version)
    if missing := set(TRADES) - set(out):
        raise SystemExit(f"trades not in the ROM: {missing}")
    return list(out.values())


def tables(maps, white):
    """{(place, method): {version key: [{species: percent}]}} and what opens later."""
    named, names = places(maps), maps.src.species_names
    found, needs = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(set))
    for version, table in zip(ONLY, (None, white)):
        for zone, _season, method, slots in maps.wild(table):
            mix = defaultdict(float)
            for (species, *_), weight in zip(slots, WEIGHTS[method]):
                if species:
                    mix[names[species]] += weight
            found[named[zone], method][version].append(dict(mix))
            for species in mix:
                needs[named[zone], method][species].add(METHOD_NEEDS.get((zone, method), NEEDS.get(zone)))
    return found, needs


def wild_levels(maps, white):
    """{area: {levels, pokemon}} of the grass and caves, one area per range of levels of a place."""
    rows = defaultdict(set)
    for table in (None, white):
        for zone, _season, method, slots in maps.wild(table):
            if method == "wild":
                levels = [level for species, _, *pair in slots if species for level in pair]
                rows[places(maps)[zone], min(levels), max(levels)] |= {maps.src.species_names[s[0]] for s in slots if s[0]}
    ranges = Counter(place for place, *_ in rows)
    return {place if ranges[place] == 1 else f"{place} (Lv.{low}-{high})": {"pokemon": sorted(species), "levels": f"{low}-{high}"}
            for (place, low, high), species in sorted(rows.items())}


def rebuild(rom_dir, white, write):
    source = Black(rom_dir)
    maps = Maps(source)
    known, order = set(read("species")), list(KEY_ITEMS)
    found, needs = tables(maps, white)
    land, water = {"Starter": {"pokemon": ["Snivy", "Tepig", "Oshawott"]}}, {}
    for (place, method), versions in found.items():
        means = [average(versions[v]) for v in ONLY]
        entry = (land if method == "wild" else water).setdefault(place, {})
        ranked = [sorted(m, key=lambda s: -m[s]) for m in means]
        lists = {"": [s for s in ranked[0] if s in means[1]],
                 ONLY[0]: [s for s in ranked[0] if s not in means[1]], ONLY[1]: [s for s in ranked[1] if s not in means[0]]}
        assert {s for v in lists.values() for s in v} <= known, place
        for key, species in lists.items():
            if species:
                entry["pokemon" if (key, method) == ("", "wild") else key if method == "wild"
                      else f"{key}_{method}".strip("_")] = species
        rates = {s: round(means[1].get(s) if s not in means[0] else means[0][s], 1) for v in lists.values() for s in v}
        entry["encounter_rates" if method == "wild" else f"{method}_rates"] = rates
        if any(t != rows[0] for rows in versions.values() for t in rows):
            entry.setdefault("rates_vary", []).append(method)
        later = {s: min(items, key=order.index) for s, items in needs[place, method].items() if None not in items}
        if later:
            entry["needs" if method == "wild" else f"{method}_needs"] = later
    given = GIFTS + trades(source)
    for one in given:
        if one["type"] != "trade" and one["pokemon"] != "Starter":
            place = one["location"].split(" (")[0]
            if "version" in one:
                land.setdefault(place, {}).setdefault(f"{one['version']}_only", []).append(one["pokemon"])
            else:
                land.setdefault(place, {}).setdefault("static", []).append(one["pokemon"])
    for entry in land.values():
        entry.setdefault("pokemon", [])
    listed = {r for _, routes in STORY for r in routes}
    print("not in the story:", sorted((set(land) | set(water)) - listed), "without wild:", sorted(listed - set(land) - set(water)))
    out = {"encounters": land, "water_encounters": water, "gifts": given, "game": GAME, "gym_leaders": LEADERS,
           "route_progression": STORY, "key_item_progression": {k: v for k, v in KEY_ITEMS.items() if k != "postgame"},
           "route_access_requirements": ACCESS, "surf_only_routes": SURF_ONLY,
           "raw/pret_encounters": wild_levels(maps, white)}
    bosses = list(read("bosses"))
    assert [b for b, _ in STORY] == bosses, [(a, b) for (a, _), b in zip(STORY, bosses) if a != b]
    if write:
        (FOLDER / "raw").mkdir(exist_ok=True)
        for name, content in out.items():
            (FOLDER / f"{name}.json").write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n",
                                                 encoding="utf-8", newline="\n")
    print(f"{len(land)} places, {len(water)} with other methods, {len(given)} gifts")
    return out


if __name__ == "__main__":
    rebuild(sys.argv[1], Path(sys.argv[2]).read_bytes(), "--write" in sys.argv)
