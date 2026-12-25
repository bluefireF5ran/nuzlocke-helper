"""Rebuild the encounters of Diamond/Pearl, Platinum and HeartGold/SoulSilver from the pret decompilations.

"pokemon" holds what appears with no special means, at any time of day. Species that
need a swarm, the Poke Radar, a GBA cartridge or the radio are kept apart ("swarm",
"radar", "dual_slot", "radio"), as are the trees ("headbutt", "honey") and the Bug-Catching
Contest. STATIC lists gifts, prizes and fixed battles, from the scripts. Notes stay.

A location that covers several maps, or whose table depends on the time of day, gets
the plain average of its tables and is listed in "rates_vary".

Usage: python scripts/rebuild_encounters_gen4.py SOURCE_DIR dp|platinum|hgss [--write]
SOURCE_DIR holds pokediamond, pokeplatinum and pokeheartgold.
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from pret_dp import Maps

ROOT = Path(__file__).resolve().parent.parent
LAND = (20, 20, 10, 10, 10, 10, 5, 5, 4, 4, 1, 1)
SURF = (60, 30, 5, 4, 1)
RODS = {"platinum": {"old_rod": SURF, "good_rod": (40, 40, 15, 4, 1), "super_rod": (40, 40, 15, 4, 1)},
        "hgss": dict.fromkeys(("old_rod", "good_rod", "super_rod"), (40, 30, 15, 10, 5))}
RODS["dp"] = RODS["platinum"]
ROCK_SMASH = (80, 20)
HEADBUTT = (50, 15, 15, 10, 5, 5)
WATER_METHODS = ("surf", "old_rod", "good_rod", "super_rod", "rock_smash")
SPECIAL = ("headbutt", "honey", "bug_contest", "swarm", "radar", "dual_slot", "radio")
VERSIONS = {"platinum": ("",), "dp": ("DIAMOND", "PEARL"), "hgss": ("HEARTGOLD", "SOULSILVER")}
ONLY = {"HEARTGOLD": "hg_only", "SOULSILVER": "ss_only", "DIAMOND": "d_only", "PEARL": "p_only"}
# Spellings the app already uses for some locations
ALIASES = {
    "platinum": {"Route 219": "Routes 219", "Old Chateau": "The Old Chateau", "Lost Tower": "The Lost Tower",
                 "Ruin Maniac Cave": "Ruin Maniac's Cave", "Maniac Tunnel": "Ruin Maniac's Tunnel"},
    "hgss": {"Vermilion City": "Vermillion City", "Fuchsia City": "Fuschia City", "DIGLETT’s Cave": "Diglett's Cave",
             "Dragon’s Den": "Dragon's Den", "Team Rocket HQ": "Rocket Hideout",
             "SLOWPOKE Well": "Slowpoke Well", "Mt. Silver Cave": "Mt. Silver"},
}
ALIASES["dp"] = ALIASES["platinum"]
# Gifts, prizes and fixed battles (GivePokemon, StartWildBattle... in the scripts of the maps)
STATIC = {
    "platinum": {
        "Oreburgh City": ["Omanyte", "Kabuto", "Aerodactyl", "Lileep", "Anorith", "Cranidos", "Shieldon"],
        "Valley Windworks": ["Drifloon"], "The Old Chateau": ["Rotom"], "Eterna City": ["Togepi"],
        "Hearthome City": ["Eevee"], "Route 209": ["Spiritomb"], "Veilstone City": ["Porygon"],
        "Iron Island": ["Riolu"], "Snowpoint Temple": ["Regigigas"], "Lake Acuity": ["Uxie"],
        "Lake Valor": ["Azelf"], "Mt. Coronet": ["Feebas"], "Stark Mountain": ["Heatran"],
        "Turnback Cave": ["Giratina"]},
    "hgss": {
        "Violet City": ["Togepi"], "Union Cave": ["Lapras"], "Goldenrod City": ["Eevee", "Abra", "Dratini"],
        "Route 35": ["Spearow"], "Route 36": ["Sudowoodo"], "Cianwood City": ["Shuckle"], "Bell Tower": ["Ho-Oh"],
        "Whirl Islands": ["Lugia"], "Mt. Mortar": ["Tyrogue"], "Rocket Hideout": ["Electrode"],
        "Lake of Rage": ["Gyarados"], "Dragon's Den": ["Dratini"], "Celadon City": ["Mr. Mime", "Eevee", "Porygon"],
        "Route 10": ["Zapdos"], "Route 11": ["Snorlax"], "Route 25": ["Suicune"], "Seafoam Islands": ["Articuno"],
        "Mt. Silver": ["Moltres"], "Cerulean Cave": ["Mewtwo"], "Pewter City": ["Latias", "Latios"],
        "Pallet Town": ["Bulbasaur", "Charmander", "Squirtle"],
        "Saffron City": ["Treecko", "Torchic", "Mudkip"]},
}
STATIC["dp"] = {
    **{place: STATIC["platinum"][place] for place in (
        "Oreburgh City", "Valley Windworks", "The Old Chateau", "Route 209", "Iron Island", "Snowpoint Temple",
        "Lake Acuity", "Lake Valor", "Mt. Coronet", "Stark Mountain", "Turnback Cave")},
    "Hearthome City": ["Happiny", "Eevee"]}
STATIC_ONLY = {"dp": {"Mt. Coronet": {"d_only": ["Dialga"], "p_only": ["Palkia"]}},
               "hgss": {"Goldenrod City": {"hg_only": ["Ekans"], "ss_only": ["Sandshrew"]}}}
HONEY = ["Combee", "Wurmple", "Burmy", "Cherubi", "Aipom", "Heracross", "Munchlax"]
HONEY_PLACES = ("Floaroma Meadow", "Valley Windworks", "Eterna Forest", "Fuego Ironworks", *(
    f"Route {n}" for n in (205, 206, 207, 208, 209, 210, 211, 212, 213, 214, 215, 218, 221, 222)))


# Maps of a location that need a key item the rest of it does not: the species found only there
# go to "needs". The item stands for the moment they open (Route 210 and 211 with Celestic Town).
NEEDS = {
    "platinum": {
        "oreburgh_gate_b1f": "rock_smash", "route_210_north": "surf", "route_211_east": "surf",
        "mt_coronet_1f_north_room_2": "strength", "mt_coronet_b1f": "strength",
        **dict.fromkeys(("mt_coronet_1f_tunnel_room", "mt_coronet_2f", "mt_coronet_3f", "mt_coronet_4f_rooms_1_and_2",
                         "mt_coronet_4f_room_3", "mt_coronet_5f", "mt_coronet_6f", "mt_coronet_outside_north",
                         "mt_coronet_outside_south"), "rock_climb"),
        "victory_road_1f_room_2": "postgame"},
    "hgss": {  # Union Cave B2F, Slowpoke Well B2F, Mt. Mortar 2F, Dark Cave from Route 45
        "D25R0103": "surf", "D26R0103": "surf", "D38R0103": "waterfall", "D42R0101": "whirlpool"},
}

NEEDS["dp"] = {
    "oreburgh_gate_b1f": "rock_smash", "route_210_north": "surf", "route_211_east": "surf",
    "mount_coronet_north_1f_room_2": "strength", "mount_coronet_b1f": "strength",
    **{f"mount_coronet_{part}": "rock_climb" for part in (
        "tunnel_room", "south_2f", "south_3f", "4f_room_1", "4f_room_3", "5f", "6f", "north_mountainside",
        "south_mountainside")},
    **{f"victory_road_1f_back_{n}": "postgame" for n in (1, 2, 3)}}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def norm(name):
    return re.sub(r"[^a-z0-9]", "", name.lower().replace("♂", "m").replace("♀", "f"))


def table(mons, weights):
    out = defaultdict(float)
    for mon, weight in zip(mons, weights):
        if mon and mon != "SPECIES_NONE":
            out[mon] += weight
    return dict(out)


# ─── Sources: [(location, method, version, {species id: percent}, map)] ───────────

def sinnoh_table(place, version, data, area):
    """The rows of one map; its encounters come as lists of species."""
    if data["land_rate"]:
        base = data["land_encounters"]
        for time in (base[2:4], data["day"], data["night"]):
            yield place, "wild", version, table(base[:2] + time + base[4:], LAND), area
        yield place, "swarm", version, table(data["swarms"], (1, 1))
        yield place, "radar", version, table(data["radar"], (1, 1, 1, 1))
        for cartridge in ("ruby", "sapphire", "emerald", "firered", "leafgreen"):
            yield place, "dual_slot", version, table(data[cartridge], (1, 1))
    for method, weights in {"surf": SURF, **RODS["platinum"]}.items():
        if data[f"{method}_rate"]:
            yield place, method, version, table(data[f"{method}_encounters"], weights)


ENCOUNTERS = {f"{method}_encounters" for method in ("land", "surf", *RODS["platinum"])}


def platinum_tables(src):
    names = {m["id"]: m["en_US"] for m in read(src / "res/text/location_names.json")["messages"]}
    for path in sorted((src / "res/field/maps").glob("*/encounters.json")):
        data = {k: [m["species"] for m in v] if k in ENCOUNTERS else v for k, v in read(path).items()}
        yield from sinnoh_table(names[read(path.parent / "header.json")["locationName"]], "", data, path.parent.name)


def dp_tables(src):
    maps = Maps(src.parent)
    for area, (place, _, _, number) in maps.maps.items():
        for version in VERSIONS["dp"] if number is not None else ():
            yield from sinnoh_table(place, version, maps.wild(version[0].lower(), number), area)


def hgss_places(src):
    """{map code: location name}"""
    names = [m["en_US"] for m in read(src / "files/msgdata/msg/msg_0279.json")["messages"]]
    ids = dict(re.findall(r"#define (MAPSEC_\w+)\s+(\d+)",
                          (src / "include/constants/map_sections.h").read_text(encoding="utf-8")))
    out = {}
    for header in re.split(r"\n\s*\[MAP_", (src / "src/data/map_headers.h").read_text(encoding="utf-8"))[1:]:
        code = re.search(r"NARC_zone_event_\d+_(\w+?)_bin", header)
        section = re.search(r"\.mapsec = (MAPSEC_\w+)", header)
        if code and section:
            out[code[1]] = names[int(ids[section[1]])]
    return out


def safari_species(src):
    """Species in the grass of any area, whatever the time and the blocks."""
    areas = read(src / "files/arc/safari_enc.json")["encounters"]
    return set(re.findall(r"SPECIES_\w+", json.dumps([a["land"] for a in areas])))


def hgss_tables(src):
    places = hgss_places(src)

    def pick(value, version, time="day"):
        while isinstance(value, dict):
            value = value.get(version) or value.get({"HEARTGOLD": "gold", "SOULSILVER": "silver"}[version]) \
                or value[time]
        return value

    for data in read(src / "files/fielddata/encountdata/gs_enc_data.json")["encounters"]:
        place = places.get(data["map"])
        if place == "Safari Zone":
            continue  # a placeholder: its real tables depend on the blocks the player sets
        if not place:
            print("  no location for the map", data["map"])
            continue
        for version in VERSIONS["hgss"]:
            if data["land"]["rate"]:
                for time in ("morn", "day", "nite"):
                    yield place, "wild", version, table(
                        [pick(m["species"], version, time) for m in data["land"]["mons"]], LAND), data["map"]
                yield place, "swarm", version, table([pick(data.get("landSwarm"), version)], (1,))
                for sound in ("hoenn", "sinnoh"):
                    yield place, "radio", version, table([pick(s, version) for s in data.get(sound, [])], (1, 1))
            for method, weights, block in (("surf", SURF, data["surf"]), ("rock_smash", ROCK_SMASH, data["rock_smash"]),
                                           *((rod, w, data["fishing"][rod]) for rod, w in RODS["hgss"].items())):
                if block["rate"]:
                    yield place, method, version, table([pick(m["species"], version) for m in block["mons"]], weights)
    for data in read(src / "files/arc/headbutt.json")["tables"]:
        for version in VERSIONS["hgss"]:
            for kind, trees in (("CommonMons", "Trees"), ("RareMons", "Trees"), ("SecretMons", "SecretTrees")):
                if data[trees] and data["Map"] in places:
                    yield places[data["Map"]], "headbutt", version, table(
                        [pick(m["species"], version) for m in data[kind]], HEADBUTT)


# ─── Rebuild ─────────────────────────────────────────────────────────────────

def average(tables):
    out = defaultdict(float)
    for t in tables:
        for mon, weight in t.items():
            out[mon] += weight / len(tables)
    return out


def split(versions, means, known):
    """{"": shared species, "hg_only": ..., "ss_only": ... or the keys of the other pair}, likeliest first."""
    order = {v: sorted(means[v], key=lambda s: -means[v][s]) for v in versions if v in means}
    if len(order) < 2:
        only = next(iter(order), "")
        return {ONLY.get(only, "") if len(versions) > 1 else "": [known[norm(s[8:])] for s in order.get(only, [])]}
    first, second = order.values()
    out = {"": [s for s in first if s in second]}
    for version, (mine, theirs) in zip(order, ((first, second), (second, first))):
        out[ONLY[version]] = [s for s in mine if s not in theirs]
    return {k: [known[norm(s[8:])] for s in v] for k, v in out.items()}


def rebuild(game, src, write):
    folder = ROOT / "data" / game
    known = {norm(s): s for s in read(folder / "species.json")}
    found = defaultdict(lambda: defaultdict(list))
    needs, order = defaultdict(lambda: defaultdict(set)), [*read(folder / "key_item_progression.json"), "postgame"]
    for place, method, version, mons, *area in {"dp": dp_tables, "platinum": platinum_tables, "hgss": hgss_tables}[game](src):
        if mons:
            place = ALIASES[game].get(place, place)
            found[place, method][version].append(mons)
            for mon in mons if method == "wild" else ():
                needs[place][known[norm(mon[8:])]].add(NEEDS[game].get(area[0]))
    before = read(folder / "encounters.json")
    land = {place: {k: v for k, v in entry.items() if k in ("static", "notes")} for place, entry in before.items()}
    for place, species in STATIC[game].items():
        land.setdefault(place, {})["static"] = species
    for place, lists in STATIC_ONLY.get(game, {}).items():
        land[place].update(lists)
    if game in ("platinum", "dp"):
        for place in HONEY_PLACES:
            land.setdefault(place, {})["honey"] = HONEY
            if game == "dp":
                land[place].update(d_only_honey=["Silcoon"], p_only_honey=["Cascoon"])
    else:
        rows = (src / "files/data/mushi/mushi_encount.csv").read_text(encoding="utf-8").split()[1:]
        land["National Park"]["bug_contest"] = list(dict.fromkeys(known[norm(r.split(",")[0][8:])] for r in rows))
        safari = land["Safari Zone"]
        safari["pokemon"] = [s for s in known.values() if "SPECIES_" + re.sub(r"\W", "", s).upper() in safari_species(src)]
    water = {}
    for (place, method), versions in found.items():
        means = {v: average(t) for v, t in versions.items()}
        lists = split(VERSIONS[game], means, known)
        entry = (water if method in WATER_METHODS else land).setdefault(place, {})
        for suffix, species in lists.items():
            if species:
                name = {"wild": "pokemon"}.get(method, method)
                key = name if not suffix else suffix if method == "wild" else f"{suffix}_{method}"
                entry[key] = species
        if method in SPECIAL:
            continue
        rates = {}
        for mean in reversed(means.values()):  # HeartGold's for the species in both
            rates.update({known[norm(s[8:])]: round(w, 1) for s, w in mean.items()})
        entry["encounter_rates" if method == "wild" else f"{method}_rates"] = {
            s: rates[s] for species in lists.values() for s in species}
        if any(t != tables[0] for tables in versions.values() for t in tables):
            entry.setdefault("rates_vary", []).append(method)
    for place, entry in land.items():
        old = before.get(place)
        if old is None:
            print("  new:", place, entry.get("pokemon", []) or "(only water or special)")
        elif not entry.get("pokemon"):
            entry["pokemon"] = old.get("pokemon", []) if place == "Starter" else []
        entry.setdefault("pokemon", [])
        if later := {s: min(items, key=order.index) for s, items in needs[place].items() if None not in items}:
            entry["needs"] = later
        plain = {s for k in ("pokemon", *ONLY.values()) for s in entry.get(k, [])}
        for key in ("swarm", "radar", "dual_slot", "radio"):
            for name in [k for k in entry if k.endswith(key)]:
                entry[name] = [s for s in entry[name] if s not in plain]
                if not entry[name]:
                    del entry[name]
        every = {s for book in (entry, water.get(place, {})) for k, v in book.items()
                 if isinstance(v, list) for s in v}
        if lost := sorted(set((old or {}).get("pokemon", [])) - every):
            print("  no longer listed:", place, lost)
    if write:
        order = ["pokemon", *ONLY.values(), "static", *SPECIAL]
        for name, book in (("encounters", land), ("water_encounters", water)):
            if name == "encounters":
                book = {p: dict(sorted(e.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 99))
                        for p, e in book.items()}
            (folder / f"{name}.json").write_bytes(
                (json.dumps(book, indent=2, ensure_ascii=False) + "\n").encode())
    print(f"{game}: {len(land)} locations, {len(water)} with water")


if __name__ == "__main__":
    game_id = sys.argv[2]
    rebuild(game_id, Path(sys.argv[1]) / {"dp": "pokediamond", "platinum": "pokeplatinum", "hgss": "pokeheartgold"}[game_id],
            "--write" in sys.argv)
