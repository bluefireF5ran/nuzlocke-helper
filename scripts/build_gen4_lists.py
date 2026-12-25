"""Fill Diamond/Pearl, Platinum and HeartGold/SoulSilver's item, shop, stone, met location and trainer lists from pret.

Writes items, shops, evolution_stones, gauntlets, met_locations and encounter_met_ids, and
the machines of Diamond/Pearl. The
badge of each place comes from route_progression.json; PLACE_BADGE and MAP_BADGE hold the
places it does not list and the maps that need a later field move (post-game places are 9 in
Sinnoh, whose league has 8 badges; Kanto counts to 16 in HeartGold/SoulSilver).

Usage: python -X utf8 scripts/build_gen4_lists.py SOURCE_DIR dp|platinum|hgss [--write]
SOURCE_DIR holds pokediamond, pokeplatinum and pokeheartgold.
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from item_sources_gen4 import sources
from pret_dp import Maps
from pret_gen4 import load
from rebuild_encounters_gen4 import ALIASES, hgss_places, norm, read

DATA = Path(__file__).resolve().parent.parent / "data"
NEVER = 99
TIERS = {1: 0, 2: 1, 3: 3, 4: 5, 5: 7, 6: 8}  # mart tier -> badges

# ── Held items ───────────────────────────────────────────────────────────────

TYPE_ITEMS = {
    "Fire": ["Charcoal", "Flame Plate"], "Water": ["Mystic Water", "Splash Plate", "Sea Incense", "Wave Incense"],
    "Grass": ["Miracle Seed", "Meadow Plate", "Rose Incense"], "Dark": ["Black Glasses", "Dread Plate"],
    "Ice": ["Never-Melt Ice", "Icicle Plate"], "Steel": ["Metal Coat", "Iron Plate"], "Normal": ["Silk Scarf"],
    "Electric": ["Magnet", "Zap Plate"], "Flying": ["Sharp Beak", "Sky Plate"],
    "Poison": ["Poison Barb", "Toxic Plate"], "Ground": ["Soft Sand", "Earth Plate"],
    "Psychic": ["Twisted Spoon", "Mind Plate", "Odd Incense"], "Rock": ["Hard Stone", "Stone Plate", "Rock Incense"],
    "Dragon": ["Dragon Fang", "Draco Plate"], "Ghost": ["Spell Tag", "Spooky Plate"],
    "Fighting": ["Black Belt", "Fist Plate"], "Bug": ["Silver Powder", "Insect Plate"],
}


def boost(stat, value, effect, **more):
    return effect, {"category": "stat_boost", "stat": stat, "boost_value": value, **more}


OTHER_ITEMS = {
    "Leftovers": ("Recover 1/16 max HP each turn", {"category": "battle_recovery", "recovery_fraction": 0.0625}),
    "Black Sludge": ("Poison types recover 1/16 max HP each turn, others lose 1/8",
                     {"category": "battle_recovery", "recovery_fraction": 0.0625, "types": ["Poison"]}),
    "Shell Bell": ("Recover 1/8 of damage dealt",
                   {"category": "battle_recovery", "recovery_fraction": 0.125, "source": "damage_dealt"}),
    "Big Root": ("Draining moves recover 30% more", {"category": "drain_boost", "boost_value": 1.3}),
    "Choice Band": boost("attack", 1.5, "1.5x Attack, locked to one move", locked_move=True),
    "Choice Specs": boost("sp_attack", 1.5, "1.5x Sp. Atk, locked to one move", locked_move=True),
    "Choice Scarf": boost("speed", 1.5, "1.5x Speed, locked to one move", locked_move=True),
    "Life Orb": ("1.3x damage, lose 1/10 max HP per attack",
                 {"category": "damage_boost", "boost_value": 1.3, "recoil_fraction": 0.1}),
    "Expert Belt": ("1.2x super effective moves",
                    {"category": "damage_boost", "boost_value": 1.2, "condition": "super_effective"}),
    "Muscle Band": ("1.1x physical moves", {"category": "damage_boost", "boost_value": 1.1, "condition": "physical"}),
    "Wise Glasses": ("1.1x special moves", {"category": "damage_boost", "boost_value": 1.1, "condition": "special"}),
    "Metronome": ("Repeating a move raises its damage 10% each time, up to 2x",
                  {"category": "damage_boost", "boost_value": 1.1, "condition": "repeated_move"}),
    "Focus Sash": ("Survives a KO from full HP with 1 HP, once",
                   {"category": "endure", "proc_chance": 1.0, "condition": "full_hp", "consumed": True}),
    "Focus Band": ("10% chance to survive lethal hit with 1 HP", {"category": "endure", "proc_chance": 0.1}),
    "Scope Lens": ("Raises crit rate by 1 stage", {"category": "crit_boost", "crit_stages": 1}),
    "Razor Claw": ("Raises crit rate by 1 stage. Evolves Sneasel at night",
                   {"category": "crit_boost", "crit_stages": 1}),
    "Lucky Punch": ("Raises Chansey's crit rate by 2 stages",
                    {"category": "species_crit_boost", "species": ["Chansey"], "crit_stages": 2}),
    "Quick Claw": ("20% chance to move first", {"category": "speed_priority", "proc_chance": 0.2}),
    "Bright Powder": ("10% evasion boost", {"category": "evasion", "accuracy_penalty": 0.1}),
    "Lax Incense": ("10% evasion boost", {"category": "evasion", "accuracy_penalty": 0.1}),
    "King's Rock": ("10% flinch chance on damaging moves", {"category": "flinch", "proc_chance": 0.1}),
    "Razor Fang": ("10% flinch chance on damaging moves. Evolves Gligar at night",
                   {"category": "flinch", "proc_chance": 0.1}),
    "Wide Lens": ("1.1x accuracy", {"category": "accuracy", "boost_value": 1.1}),
    "Zoom Lens": ("1.2x accuracy when moving last", {"category": "accuracy", "boost_value": 1.2}),
    "White Herb": ("Restore lowered stats once", {"category": "stat_restore", "consumed": True}),
    "Power Herb": ("Skips the charging turn of a move, once", {"category": "charge_skip", "consumed": True}),
    "Flame Orb": ("Burns the holder", {"category": "self_status", "status": "burn"}),
    "Toxic Orb": ("Badly poisons the holder", {"category": "self_status", "status": "toxic"}),
    "Light Clay": ("Screens last 8 turns", {"category": "duration", "turns": 8, "moves": ["Reflect", "Light Screen"]}),
    "Heat Rock": ("Sunny Day lasts 8 turns", {"category": "duration", "turns": 8, "moves": ["Sunny Day"]}),
    "Damp Rock": ("Rain Dance lasts 8 turns", {"category": "duration", "turns": 8, "moves": ["Rain Dance"]}),
    "Smooth Rock": ("Sandstorm lasts 8 turns", {"category": "duration", "turns": 8, "moves": ["Sandstorm"]}),
    "Icy Rock": ("Hail lasts 8 turns", {"category": "duration", "turns": 8, "moves": ["Hail"]}),
    "Grip Claw": ("Binding moves last 5 turns", {"category": "duration", "turns": 5, "moves": ["Wrap", "Bind"]}),
    "Full Incense": ("Holder moves last in its priority", {"category": "speed_priority", "proc_chance": 0}),
    "Thick Club": ("2x Cubone/Marowak's Attack",
                   {"category": "species_boost", "species": ["Cubone", "Marowak"], "stat": "attack", "boost_value": 2}),
    "Light Ball": ("2x Pikachu's Attack and Sp. Atk",
                   {"category": "species_boost", "species": ["Pikachu"], "stat": "sp_attack", "boost_value": 2}),
    "Metal Powder": ("1.5x Ditto's Defense and Sp. Def",
                     {"category": "species_boost", "species": ["Ditto"], "stat": "defense", "boost_value": 1.5}),
    "Quick Powder": ("2x Ditto's Speed",
                     {"category": "species_boost", "species": ["Ditto"], "stat": "speed", "boost_value": 2}),
    "Amulet Coin": ("Double prize money", {"category": "money", "boost_value": 2.0}),
    "Smoke Ball": ("Guaranteed flee from wild battles", {"category": "flee", "guaranteed": True}),
    "Macho Brace": ("Double EV gain, halve speed in battle",
                    {"category": "training", "ev_multiplier": 2, "speed_penalty": 0.5}),
    "Exp. Share": ("Shares EXP with the holder", {"category": "exp_share"}),
    "Lucky Egg": ("1.5x EXP", {"category": "exp_boost", "boost_value": 1.5}),
    "Soothe Bell": ("Friendship grows faster", {"category": "friendship"}),
    "Everstone": ("Stops evolution", {"category": "no_evolution"}),
    **{name: (f"Evolves {who}", {"category": "evolution"}) for name, who in {
        "Dragon Scale": "Seadra (trade)", "Up-Grade": "Porygon (trade)", "Dubious Disc": "Porygon2 (trade)",
        "Protector": "Rhydon (trade)", "Electirizer": "Electabuzz (trade)", "Magmarizer": "Magmar (trade)",
        "Reaper Cloth": "Dusclops (trade)", "Oval Stone": "Happiny (level up by day)",
        "Deep Sea Tooth": "Clamperl (trade)", "Deep Sea Scale": "Clamperl (trade)"}.items()},
}
STONES = ["Fire Stone", "Water Stone", "Thunder Stone", "Leaf Stone", "Moon Stone", "Sun Stone",
          "Shiny Stone", "Dusk Stone", "Dawn Stone"]

# ── Places ───────────────────────────────────────────────────────────────────

PLACE_BADGE = {
    "platinum": {
        "Jubilife City": 0, "Jubilife TV": 0, "Sandgem Town": 0, "Floaroma Town": 1, "T.G. Eterna Bldg": 1,
        "Amity Square": 2, "Solaceon Town": 3, "Game Corner": 3, "Pokémon Mansion": 4, "Galactic HQ": 7, "Spring Path": 7,
        "Grand Lake": 4, "The Old Chateau": 2},
    "hgss": {
        "Goldenrod Tunnel": 2, "Radio Tower": 7, "Pokéathlon Dome": 3, "Lighthouse": 4, "Lavender Town": 12,
        "S.S. Aqua": 9, "Battle Frontier": 9, "Cinnabar Island": 15, "Sinjoh Ruins": NEVER},
}
PLACE_BADGE["dp"] = {
    "Jubilife City": 0, "Jubilife TV": 0, "Trainers' School": 0, "Sandgem Town": 0, "Oreburgh City": 0,
    "Floaroma Town": 1, "Flower Shop": 1, "T.G. Eterna Bldg": 1, "Cycle Shop": 1, "Amity Square": 2, "Contest Hall": 2,
    "Solaceon Town": 2, "Cafe": 2, "Game Corner": 2, "Veilstone Store": 2, "Grand Lake": 3, "Restaurant": 3,
    "The Old Chateau": 2, "Pokémon Mansion": 4, "Galactic HQ": 7, "Snowpoint City": 6, "Sunyshore Market": 7, "Vista Lighthouse": 7,
    "Spear Pillar": 7, "Verity Lakefront": 0, "Valor Cavern": 6, "Verity Cavern": 6, "Acuity Cavern": 7}
MAP_BADGE = {
    "platinum": {  # Surf 5, Rock Climb 7, Waterfall 8
        "oreburgh_gate_b1f": 5, "route_204_south": 5, "fuego_ironworks_building": 5,
        "route_210_north": 5, "mt_coronet_iceberg_ruins": 9, "iron_island_iron_ruins": 9, "route_228_rock_peak_ruins": 9,
        "eterna_forest_outside": 2, "victory_road_1f_room_2": 9,
        "mt_coronet_4f_rooms_1_and_2": 7, "mt_coronet_b1f": 7, "mt_coronet_outside_north": 7,
        "route_224": 9, "turnback_cave_giratina_room": 7, "veilstone_city_galactic_warehouse": 4,
        "pokemon_mansion_maids_room": 4},
    "hgss": {
        "D42R0101": 7, "D26R0103": 5, "R29": 1, "D37R0103": 7, "D37R0104": 7, "T07R0205": 10,
        "D24R0213": 5, "D24R0214": 5, "D24R0215": 5, "D25R0102": 5, "D25R0103": 5, "T20R0101": 1},
}
MAP_BADGE["dp"] = {
    "oreburgh_gate_b1f": 5, "route_204_south": 5, "fuego_ironworks_interior": 5, "ravaged_path": 5,
    "route_210_north": 5, "route_211_east": 5, "eterna_forest_exterior": 2, "mount_coronet_4f_room_1": 7,
    "mount_coronet_b1f": 7, "mount_coronet_north_mountainside": 7, "mount_coronet_north_1f_room_1": 7,
    "mount_coronet_south_2f": 7, "veilstone_galactic_warehouse_entrance": 4,
    "sandgem_rowans_lab": 9, "hearthome_bebe_house": 9, **{f"victory_road_1f_back_{n}": 9 for n in (1, 2, 3)}}
VERSION_LABELS = {"dp": {"d_only": "Diamond", "p_only": "Pearl"}}
# Machines that need more than the way to their map
TM_BADGE = {"TM01": 6, "TM05": 7, "TM09": 2, "TM38": 5, "TM39": 1, "TM46": 2, "TM51": 4, "TM77": 4}
# Items out of reach in maps that are otherwise open
ITEM_BADGE = {"valley_windworks_outside": 5, "valley_windworks_exterior": 5}
# Fights and wild Pokemon that wait for the story in places that open earlier
FIGHT_BADGE = {"platinum": {"Lake Verity": 6, "Lake Valor": 6, "Mt. Coronet": 7}, "hgss": {}}
WILD_BADGE = {"platinum": {"Mt. Coronet": 7}, "hgss": {}}
FIGHT_BADGE["dp"], WILD_BADGE["dp"] = FIGHT_BADGE["platinum"], WILD_BADGE["platinum"]
# Lists of the encounter files besides the grass, and the badges they need
METHODS = {"platinum": {"honey": 1, "surf": 5, "good_rod": 2, "super_rod": 9},
           "hgss": {"headbutt": 2, "bug_contest": 3, "surf": 4, "old_rod": 1, "good_rod": 4, "super_rod": 12}}
METHODS["dp"] = METHODS["platinum"]
LABEL_OF = {"honey": "honey trees", "surf": "surfing", "old_rod": "Old Rod", "good_rod": "Good Rod",
            "super_rod": "Super Rod", "headbutt": "headbutt", "bug_contest": "Bug-Catching Contest"}
ROAMING = {"platinum": {}, "dp": {}, "hgss": {"Route 11": ["Snorlax"], "Lake of Rage": ["Gyarados"]}}
# Gifts of the scripts that a normal game does not give
SKIP_MAPS = {"T22", "pal_park_lobby", "D51R0201"}
LABELS = {
    "platinum": {"canalave_city": "Canalave City"},
    "hgss": {
        "T23R0201": "Azalea Town (charcoal kiln)", "T21": "Cherrygrove City (old man)", "R29": "Route 29 (Tuscany, Tuesdays)",
        "R32": "Route 32", "R36": "Route 36 (Arthur, Thursdays)", "R37": "Route 37 (Sunny, Sundays)",
        "T07R0205": "Celadon City", "D42R0101": "Dark Cave (Blackthorn side)", "R25R0101": "Route 25 (Bill's grandfather)",
        "T25R1101": "Goldenrod Game Corner prize", "T25SP0101": "", "T07R0501": "Celadon Game Corner prize",
        "D24R0213": "Ruins of Alph (item room)", "D24R0214": "Ruins of Alph (item room)",
        "D24R0215": "Ruins of Alph (item room)", "D22R0102": ""},
    "dp": {"canalave": "Canalave City"},
}

# ── Trainers ─────────────────────────────────────────────────────────────────

# location: (nearest Pokemon Centers on the way in and out)
GAUNTLETS = {
    "platinum": {
        "Oreburgh Gate": ("Jubilife City", "Oreburgh City"), "Oreburgh Mine": ("Oreburgh City", "Oreburgh City"),
        "Valley Windworks": ("Floaroma Town", "Floaroma Town"), "Eterna Forest": ("Floaroma Town", "Eterna City"),
        "T.G. Eterna Bldg": ("Eterna City", "Eterna City"), "Wayward Cave": ("Eterna City", "Eterna City"),
        "Galactic HQ": ("Veilstone City", "Veilstone City"),
        "Iron Island": ("Canalave City", "Canalave City"), "Lake Valor": ("Pastoria City", "Pastoria City"),
        "Lake Verity": ("Sandgem Town", "Sandgem Town"), "Mt. Coronet": ("Hearthome City", "Hearthome City"),
        "Victory Road": ("Pokémon League", "Pokémon League"), "Stark Mountain": ("Survival Area", "Survival Area")},
    "hgss": {
        "Sprout Tower": ("Violet City", "Violet City"), "Union Cave": ("Violet City", "Azalea Town"),
        "Slowpoke Well": ("Azalea Town", "Azalea Town"),
        "Goldenrod Tunnel": ("Goldenrod City", "Goldenrod City"), "Burned Tower": ("Ecruteak City", "Ecruteak City"),
        "Lighthouse": ("Olivine City", "Olivine City"),
        "Mt. Mortar": ("Ecruteak City", "Mahogany Town"), "Rocket Hideout": ("Mahogany Town", "Mahogany Town"),
        "Radio Tower": ("Goldenrod City", "Goldenrod City"),
        "Dragon's Den": ("Blackthorn City", "Blackthorn City"),
        "S.S. Aqua": ("Olivine City", "Vermillion City"),
        "Viridian Forest": ("Pewter City", "Viridian City"),
        "Seafoam Islands": ("Cinnabar Island", "Cinnabar Island")},
}

GAUNTLETS["dp"] = GAUNTLETS["platinum"]
TITLES = {"dp": "Diamond/Pearl", "platinum": "Platinum", "hgss": "HeartGold/SoulSilver"}
SOURCES = {"dp": "pokediamond", "platinum": "pokeplatinum", "hgss": "pokeheartgold"}


def counted(badges):
    return f"{badges} badge{'s' if badges > 1 else ''}"


class Builder:
    def __init__(self, root, game):
        self.game, self.folder = game, DATA / game
        self.src = Path(root) / SOURCES[game]
        self.maps = Maps(root) if game == "dp" else None
        self.pret = load(root, game)
        self.names = {norm(k): k for k in read(self.folder / "species.json")}
        self.item_names = {form: v["name"].replace("é", "e") for k, v in self.pret.items().items()
                           for form in (k, norm(v["name"].replace("é", "e")))}
        moves = {norm(name): name for name in read(self.folder / "moves.json")}
        self.machine_names = {key: f"{key} {moves[move]}" for key, move in self.pret.tms().items()}
        self.item_names.update({norm(key): name for key, name in self.machine_names.items()})
        self.badges = dict(PLACE_BADGE[game])
        leaders, won = read(self.folder / "gym_leaders.json"), 0
        for boss, routes in read(self.folder / "route_progression.json"):
            for route in routes:
                self.badges.setdefault(route, won)
            won += boss in leaders
        self.found = {norm(k[5:]): v for k, v in sources(root, game).items()}

    def place(self, name):
        return ALIASES[self.game].get(name, name).replace("’", "'")

    def badge(self, name, area=""):
        return max(MAP_BADGE[self.game].get(area, 0), self.badges.get(self.place(name), 9))

    # ── Items ────────────────────────────────────────────────────────────────

    def wild(self):
        """{item: [(badge, source)]} for what wild Pokemon hold, one entry per item."""
        if self.game == "platinum":
            held = {norm(p.parent.name): list(read(p).get("held_items", {}).values())
                    for p in self.src.glob("res/pokemon/*/data.json")}
        else:  # Diamond's; only the Electabuzz and Magmar families hold their items less often in Pearl
            stats = read(self.src / "files/poketool/personal/personal.json")["baseStats"]
            held = {norm(d["species"]): d["items"] for d in stats}
        where = defaultdict(set)
        def add(route, badge, species, method=""):
            for one in species:
                where[one].add((max(badge, self.badge(route), WILD_BADGE[self.game].get(route, 0)), route + method))
        for table in ("encounters", "water_encounters"):
            for route, entry in read(self.folder / f"{table}.json").items():
                if route == "Starter":
                    continue
                for key in ("pokemon", *VERSION_LABELS.get(self.game, ())) if table == "encounters" else ():
                    label = VERSION_LABELS.get(self.game, {}).get(key)
                    add(route, 0, entry.get(key, []), f", {label} only" if label else "")
                for method, badge in METHODS[self.game].items():
                    add(route, badge, entry.get(method, []), ", " + LABEL_OF[method])
        for route, species in ROAMING[self.game].items():
            add(route, 0, species)
        out = defaultdict(list)
        for key, items in held.items():
            species = self.names.get(key)
            if species not in where or not items:
                continue
            badge, route = min(where[species])
            for item, chance in ([(items[0], 100)] if items[0] == items[-1] else zip(items, (50, 5))):
                out[norm(item[5:])].append((badge, species, route, chance))
        best = {}
        for item, rows in out.items():
            badge, species, route, chance = min(rows, key=lambda r: (r[0], -r[3], r[1]))
            best[item] = (badge, f"Wild {species} ({chance}% held, {route})")
        return best

    def spots(self, name):
        """[(badge, source)] of an item, the earliest first."""
        rows = {}
        for place, how, area in self.found.get(norm(name), []):
            if area in SKIP_MAPS:
                continue
            badge = max(self.badge(place, area), ITEM_BADGE.get(area, 0))
            label = LABELS[self.game].get(area)
            if label == "":
                continue
            place = self.place(place)
            if how == "bp":
                where = "Battle Park" if self.game == "dp" else "Battle Frontier"
                badge, label = 9, f"{where} ({area.split()[-1]} BP)"
            elif how == "prize":
                label = "Veilstone Game Corner prize"
            elif how == "athlete":
                badge, label = 3, "Pokéathlon Dome (points, changes each day)"
            elif how == "shop":
                continue
            elif self.game == "dp" and "_gym" in area:  # the leader hands it over
                badge, label = badge + 1, f"{place} Gym"
            label = label or (f"{place} (hidden)" if how == "hidden" else place)
            rows[label] = min(badge, rows.get(label, NEVER))
        for badge, shop in self.sold.get(norm(name), []):
            rows[f"{shop} (buy)"] = badge
        if self.game != "hgss" and norm(name) in self.underground():
            rows["Underground digging (Explorer Kit from Eterna City)"] = 1
        return sorted((badge, label) for label, badge in rows.items() if badge < NEVER)

    def underground(self):
        # The same treasures in the three games
        text = (self.src.parent / "pokeplatinum/src/underground/mining.c").read_text(encoding="utf-8")
        return {norm(name) for name, odd, even in re.findall(
            r"MINING_TREASURE_(\w+), \.oddTIDWeight = (\d+), \.evenTIDWeight = (\d+)", text) if int(odd) + int(even)}

    def items(self):
        wild, out = self.wild(), {}
        rows = [(name, f"1.2x {kind} moves", {"category": "type_boost", "boost_type": kind, "boost_value": 1.2})
                for kind, names in TYPE_ITEMS.items() for name in names]
        for name, effect, hold in rows + [(n, *v) for n, v in OTHER_ITEMS.items()]:
            spots = self.spots(name)
            if norm(name) in wild:
                spots = sorted(spots + [wild[norm(name)]])
            badge = spots[0][0] if spots else NEVER
            places = [label if at == badge else f"{label}, from {counted(at)}" for at, label in spots[:4]]
            out[name] = {"effect": effect,
                         "location": (places if len(places) > 1 else places[0]) if places else f"No known source in {TITLES[self.game]}",
                         "badge_req": badge, "hold_effect": hold}
        return out

    def stones(self):
        wild, out = self.wild(), {}
        evolves = defaultdict(dict)
        for species, entries in read(self.folder / "evolutions.json").items():
            for entry in entries if isinstance(entries, list) else [entries]:
                if entry.get("method", "").startswith("useItem"):
                    evolves[entry["item"]][species] = entry["evolves_to"]
        assert set(evolves) == set(STONES), set(evolves) ^ set(STONES)
        for name in STONES:
            spots = self.spots(name)
            if norm(name) in wild:
                spots = sorted(spots + [wild[norm(name)]])
            out[name] = {"locations": [{"source": label, "badge_req": badge} for badge, label in spots],
                         "evolves": evolves[name]}
        return out

    # ── Shops ────────────────────────────────────────────────────────────────

    def shop_tables(self):
        """[(name, badge, [items])]"""
        def listed(body):
            return [self.item_names.get(norm(i), i.replace("_", " ").title()) for i in re.findall(r"ITEM_(\w+)", body) if i != "END"]
        if self.game == "dp":
            rows, tiers = self.maps.marts()
            for area, items in rows:
                town, floor = self.place(self.maps.maps[area][0]), re.search(r"_(B?\d+)f$", area, re.I)
                name = f"Veilstone Dept. Store {floor[1].upper()}F" if "department" in area else \
                    f"{town} (herb shop)" if "herb" in area else town
                yield name, self.badge(town), listed(" ".join(f"ITEM_{i}" for i in items))
        elif self.game == "platinum":
            text = (self.src / "include/data/mart_items.h").read_text(encoding="utf-8")
            tiers = re.findall(r"\{\s*ITEM_(\w+),\s*(?:0x)?(\d)\s*\}", text)
            for name, body in re.findall(r"const u16 (\w+)\[\] = \{(.*?)\};", text, re.S):
                if not re.search(r"ITEM_\w+", body.replace("ITEM_END", "")) or "Sunyshore" in name and "Market" in name:
                    continue
                town = re.match(r"(PokemonLeague|[A-Z][a-z]+)", name)[1]
                floor = re.search(r"_(B?\d+F)", name)
                town = {"PokemonLeague": "Pokémon League", "Jubilife": "Jubilife City", "Floaroma": "Floaroma Town",
                        "Solaceon": "Solaceon Town", "Celestic": "Celestic Town"}.get(town, f"{town} City")
                extra = f" Dept. Store {floor[1]}" if floor else " (herb shop)" if "Herb" in name else ""
                yield town.replace(" City", "") + extra if floor else town + extra, self.badge(town), listed(body)
        else:
            text = (self.src / "src/scrcmd_mart.c").read_text(encoding="utf-8")
            tiers = re.findall(r"\{\s*ITEM_(\w+),\s*(\d)\s*\}", text)
            bodies = dict(re.findall(r"const u16 (_\w+)\[\] = \{(.*?)\};", text, re.S))
            order = re.findall(r"_020\w+", re.search(r"_0210FA3C\[\] = \{(.*?)\};", text, re.S)[1])
            places = hgss_places(self.src)
            for path in sorted((self.src / "files/fielddata/script/scr_seq").glob("*.s")):
                code = path.stem.split("_")[-1]
                for number in re.findall(r"SetVar VAR_SPECIAL_x8004, (\d+)\n(?:(?!SetVar|\w+:).*\n){0,3}?\s*CallStd "
                                         r"std_special_mart", path.read_text(encoding="utf-8")):
                    if code == "D47":  # the Safari Zone Gate's copies of other towns' shops
                        continue
                    town = self.place(places.get(code, "?"))
                    floor = re.fullmatch(r"T(?:25R100|07R010)(\d)", code)
                    yield (town + (f" Dept. Store {floor[1]}F" if floor else ""), self.badge(town),
                           listed(bodies[order[int(number)]]))
        for tier, badge in TIERS.items():
            yield (f"Any Poké Mart{f' ({counted(badge)})' if badge else ''}", badge,
                   [self.item_names[norm(i)] for i, t in tiers if int(t) == tier])

    def shops(self):
        out, self.sold = {}, defaultdict(list)
        for name, badge, items in self.shop_tables():
            for item in items:
                if item not in out.setdefault(name, []):
                    out[name].append(item)
                    self.sold[norm(item)].append((badge, name))
        return {name: sorted(items) for name, items in out.items()}

    # ── Met locations ────────────────────────────────────────────────────────

    def met(self):
        if self.game == "dp":
            rows = [{"en_US": name} for name in self.maps.locations]
        elif self.game == "platinum":
            rows = read(self.src / "res/text/location_names.json")["messages"]
        else:
            rows = read(self.src / "files/msgdata/msg/msg_0279.json")["messages"]
        named = {n: row["en_US"] for n, row in enumerate(rows) if row["en_US"].strip("-– ")}
        by_place = defaultdict(list)
        for n, name in named.items():
            by_place[self.place(name)].append(n)
        routes = [r for r in read(self.folder / "encounters.json") if r != "Starter"]
        if self.game != "hgss":  # its floors carry the name of the route outside
            by_place["The Lost Tower"] = by_place["Route 209"]
        missing = [r for r in routes if r not in by_place]
        assert not missing, missing
        return {str(n): self.place(name) for n, name in named.items()}, {r: by_place[r] for r in routes}

    # ── Trainers ─────────────────────────────────────────────────────────────

    def trainer_places(self):
        """[(location, trainer constant, map)] in map order."""
        if self.game == "dp":
            by_id = {int(key.split()[-1]): key for key in self.pret.trainers()}
            for place, number, area in self.maps.trainer_places():
                yield self.place(place), by_id.get(number, ""), area
        elif self.game == "platinum":
            names = {m["id"]: m["en_US"] for m in read(self.src / "res/text/location_names.json")["messages"]}
            for folder in sorted((self.src / "res/field/maps").iterdir()):
                if folder.name.startswith("unused") or not (folder / "header.json").exists():
                    continue
                text = "".join((folder / f).read_text(encoding="utf-8") for f in ("events.json", "scripts.s")
                               if (folder / f).exists())
                for key in dict.fromkeys(re.findall(r"\bTRAINER_(?!TYPE_|NONE)(\w+)", text)):
                    yield self.place(names.get(read(folder / "header.json")["locationName"], "?")), key, folder.name
        else:
            places = hgss_places(self.src)
            events = {p.stem.split("_", 1)[-1]: p for p in
                      (self.src / "files/fielddata/eventdata/zone_event").glob("*.json")}
            scripts = {p.stem.split("_")[-1]: p for p in (self.src / "files/fielddata/script/scr_seq").glob("*.s")}
            for code in sorted(set(events) | set(scripts)):
                seen, fights = (re.findall(pattern, files[code].read_text(encoding="utf-8")) if code in files else []
                                for pattern, files in ((r"std_trainer(?:_2)?\(TRAINER_(\w+)\)", events),
                                                       (r"TrainerBattle TRAINER_(\w+)", scripts)))
                for key in dict.fromkeys(seen + fights):
                    yield self.place(places.get(code, "?")), key, code

    def fighters(self):
        """{trainer constant: trainer}"""
        trainers = self.pret.trainers()
        if self.game == "hgss":
            ids = dict(re.findall(r"#define TRAINER_(\w+)\s+(\d+)",
                                  (self.src / "include/constants/trainers.h").read_text(encoding="utf-8")))
            by_id = {key.split()[-1]: value for key, value in trainers.items()}
            find = {key: by_id[n] for key, n in ids.items() if n in by_id}
        elif self.game == "dp":
            find = {k: t for k, t in trainers.items() if not t["class"].startswith(("PKMN_TRAINER", "LEADER"))}
        else:
            find = trainers
            for key, value in trainers.items():
                value["class"] = read(self.src / f"res/trainers/data/{key.lower()}.json")["class"][14:]
        return find

    def gauntlets(self):
        find = self.fighters()
        teams = defaultdict(dict)
        for place, key, area in self.trainer_places():
            if key in find and find[key]["party"] and not re.search(r"RIVAL|PASSERBY|REMATCH|COUNTERPART|CHERYL|MIRA_|"
                                                                    r"RILEY|MARLEY|BUCK|LEADER", key):
                badge = max(self.badge(place, area), FIGHT_BADGE[self.game].get(place, 0))
                teams[place, badge][key] = find[key]
        out = {}
        for place, badge in sorted(teams, key=lambda t: (t[1], list(GAUNTLETS[self.game]).index(t[0])
                                                         if t[0] in GAUNTLETS[self.game] else NEVER)):
            if place not in GAUNTLETS[self.game]:
                continue
            start, end = GAUNTLETS[self.game][place]
            title = place if badge == min(b for p, b in teams if p == place) else f"{place} (later floors)"
            rows = []
            for trainer in teams[place, badge].values():
                kind = re.sub(r"_(M|F|MALE|FEMALE|GS)$", "", trainer["class"]).replace("_", " ").title()
                name = trainer["name"].title()
                label = kind if name.lower() in kind.lower() else f"{kind} {name}".strip()
                rows.append([label, [[self.names[norm(m["species"])], m["level"]] for m in trainer["party"]]])
            out[re.sub(r"[^a-z0-9]+", "-", title.lower().replace("'", "")).strip("-")] = {
                "name": title, "from": start, "to": end, "badge_req": badge, "trainers": rows,
                "notes": f"{len(rows)} trainer{'s' if len(rows) > 1 else ''}."}
        missing = set(GAUNTLETS[self.game]) - {place for place, _ in teams}
        assert not missing, missing
        return out

    # ── Machines ─────────────────────────────────────────────────

    def machines(self):
        moves, out = read(self.folder / "moves.json"), {}
        for key, name in sorted(self.machine_names.items(), key=lambda kv: (kv[0][0] == "H", kv[0])):
            move = name.split(" ", 1)[1]
            spots = self.spots(key) + self.spots(name)  # shops use the whole name
            spots = sorted((max(badge, TM_BADGE.get(key, 0)) if "(" not in label else badge, label)
                           for badge, label in spots)
            sold = any(word in label for word in ("(buy)", "prize", " BP)") for _, label in spots)
            out[name] = {
                "move": move, "type": moves[move]["type"], "location": " / ".join(label for _, label in spots[:3]),
                "badge_req": spots[0][0], "renewable": sold}
        return out

    def build(self):
        shops = self.shops()  # first: the other lists look up what is sold
        met, ids = self.met()
        machines = {"tms": self.machines()} if self.game == "dp" else {}
        return {**machines, "shops": shops, "items": self.items(), "evolution_stones": self.stones(),
                "met_locations": met, "encounter_met_ids": ids, "gauntlets": self.gauntlets()}


def main():
    builder = Builder(sys.argv[1], sys.argv[2])
    for name, table in builder.build().items():
        print(f"{name}: {len(table)}")
        if "--write" in sys.argv:
            text = json.dumps(table, ensure_ascii=False, indent=2) + "\n"
            (builder.folder / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
