"""Fill the item, machine, shop, stone, met location and trainer lists of Black and White from the ROM.

Run it after rebuild_encounters_gen5.py: the badge of each place comes from
route_progression.json. PLACE_BADGE and ZONE_BADGE hold the places it does not list and the
maps that open later (9 is after the league).

Usage: python -X utf8 scripts/build_gen5_lists.py ROM_DIR [--write]
"""

import json
import re
import sys
from collections import defaultdict

import build_gen4_lists as gen4
from gen5_maps import Maps
from gen5_rom import u16s
from pret_gen5 import Black
from rebuild_encounters_gen4 import norm, read
from rebuild_encounters_gen5 import AFTER, NEEDS, places

SURF, LEAGUE = 6, 9  # badges
AFTER_ITEM = {"after_lenora": 2, "after_brycen": 7, "postgame": LEAGUE, "surf": SURF}
PLACE_BADGE = {
    "Nuvema Town": 0, "Accumula Town": 0, "Striaton City": 0, "Nacrene Gate": 2, "Skyarrow Bridge": 2, "Castelia Gate": 3,
    "Musical Theater": 3, "Nimbasa Gate": 3, "Gear Station": 3, "Royal Unova": 9, "Battle Subway": 3, "Bridge Gate": 4,
    "Tubeline Bridge": 7, "Shopping Mall": 7, "Pokémon League": 8, "N's Castle": 8, "Opelucid Gate": 7, "Anville Town": 3,
    "Route Gate": 8}
ZONE_BADGE = {
    **{zone: AFTER_ITEM[item] for zone, item in NEEDS.items()}, 154: 1,
    325: SURF, 390: 0, 203: SURF, 113: SURF}
GYMS = {7, 19, 29, 63, 98, 108, 114, 121, 194}  # the leader's machine takes one more badge (Clay gives his in 194)
NO_EXTRA = {194}
# (zone, item): badges, where the script waits for the story
ITEM_BADGE = {
    (152, "TM75"): LEAGUE, (374, "TM08"): LEAGUE, (387, "TM32"): LEAGUE, (181, "TM04"): LEAGUE, (193, "TM01"): LEAGUE,
    (390, "Super Rod"): LEAGUE, (120, "Master Ball"): 8, (158, "RageCandyBar"): 7, (118, "RageCandyBar"): 6,
    (96, "HM02"): 5, (387, "HM05"): SURF}
LATER = 6  # levels over the next leader that mark a trainer of a later visit
SEEN = {"TM54": 25, "TM17": 60, "TM10": 115}  # Professor Juniper, by species seen in the Pokedex
SEEN_BADGE = {"TM54": 1, "TM17": 4, "TM10": 9}  # rough: they depend on the player
MARTS = {None: 0, 1: 1, 2: 3, 3: 5, 4: 7, 5: 8}  # list of the Poke Mart -> badges
SHOP_NAMES = {0: "", 105: " market"}

GEN5_ITEMS = {
    "Eviolite": ("1.5x Defense and Sp. Def if the holder can still evolve",
                 {"category": "stat_boost", "stat": "defense", "boost_value": 1.5, "condition": "not_fully_evolved"}),
    "Rocky Helmet": ("Attackers that make contact lose 1/6 max HP", {"category": "contact_damage", "fraction": 1 / 6}),
    "Air Balloon": ("Immune to Ground until hit", {"category": "immunity", "types": ["Ground"], "consumed": True}),
    "Red Card": ("Being hit forces the attacker out, once", {"category": "force_switch", "consumed": True}),
    "Eject Button": ("The holder switches out when hit, once", {"category": "self_switch", "consumed": True}),
    "Ring Target": ("Removes the holder's type immunities", {"category": "drawback"}),
    "Binding Band": ("Binding moves deal 1/8 max HP a turn", {"category": "binding", "fraction": 0.125}),
    "Absorb Bulb": ("+1 Sp. Atk when hit by a Water move, once", {"category": "on_hit_boost", "stat": "sp_attack", "consumed": True}),
    "Cell Battery": ("+1 Attack when hit by an Electric move, once",
                     {"category": "on_hit_boost", "stat": "attack", "consumed": True}),
    "Float Stone": ("Halves the holder's weight", {"category": "weight"}),
    "Iron Ball": ("Halves Speed and grounds the holder", {"category": "drawback"}),
    "Prism Scale": ("Evolves Feebas (trade)", {"category": "evolution"}),
}
GEMS = {f"{kind} Gem": (f"1.5x the first {kind} move, once", {"category": "gem", "boost_type": kind, "boost_value": 1.5,
                                                             "consumed": True}) for kind in gen4.TYPE_ITEMS}

gen4.GAUNTLETS["bw"] = {
    "Dreamyard": ("Striaton City", "Striaton City"), "Wellspring Cave": ("Nacrene City", "Nacrene City"),
    "Pinwheel Forest": ("Nacrene City", "Castelia City"), "Desert Resort": ("Nimbasa City", "Nimbasa City"),
    "Relic Castle": ("Nimbasa City", "Nimbasa City"), "Cold Storage": ("Driftveil City", "Driftveil City"),
    "Chargestone Cave": ("Driftveil City", "Mistralton City"), "Celestial Tower": ("Mistralton City", "Mistralton City"),
    "Mistralton Cave": ("Driftveil City", "Driftveil City"), "Twist Mountain": ("Mistralton City", "Icirrus City"),
    "Dragonspiral Tower": ("Icirrus City", "Icirrus City"), "Victory Road": ("Opelucid City", "Pokémon League"),
    "Challenger's Cave": ("Shopping Mall", "Shopping Mall")}
gen4.TITLES["bw"] = "Black/White"
gen4.ALIASES["bw"], gen4.MAP_BADGE["bw"], gen4.VERSION_LABELS["bw"] = {}, ZONE_BADGE, {"black_only": "Black", "white_only": "White"}
gen4.FIGHT_BADGE["bw"], gen4.WILD_BADGE["bw"], gen4.TM_BADGE = {"Dreamyard": 1}, {}, {}
gen4.LABEL_OF.update(dark_grass="dark grass", shaking="shaking spots", rippling="rippling water", rippling_rod="rippling water, Super Rod")
gen4.METHODS["bw"] = {"dark_grass": 0, "shaking": 0, "surf": SURF, "rippling": SURF, "super_rod": LEAGUE, "rippling_rod": LEAGUE}
STORY_CLASSES = re.compile(r"PKMN Trainer|Pokémon Trainer|Leader|Elite Four|Champion|Boss|GAME FREAK", re.I)


class Builder(gen4.Builder):
    def __init__(self, root):
        self.game, self.folder = "bw", gen4.DATA / "bw"
        self.pret = Black(root)
        self.maps = Maps(self.pret)
        self.named = places(self.maps)
        self.names = {norm(k): k for k in read(self.folder / "species.json")}
        moves = {norm(name): name for name in read(self.folder / "moves.json")}
        self.machine_names = {key: f"{key} {moves[move]}" for key, move in self.pret.tms().items()}
        self.item_names = {norm(name): name.replace("é", "e") for name in self.pret.item_names}
        self.item_names.update({norm(key): name for key, name in self.machine_names.items()})
        self.badges, won = dict(PLACE_BADGE), 0
        leaders = read(self.folder / "gym_leaders.json")
        for boss, routes in read(self.folder / "route_progression.json"):
            won = LEAGUE if boss == AFTER else won
            for route in routes:
                self.badges.setdefault(route, won)
            won += boss in leaders
        self.found = defaultdict(list)
        for item, how, zone in self.maps.items():
            self.found[norm(self.pret.item_names[item])].append((zone, how))
        self.points = {norm(self.pret.item_names[i]): price for i, price in self.maps.point_shops().items()}

    def name(self, item):
        return self.item_names[norm(self.pret.item_names[item])]

    def wild(self):
        personal, held = self.pret.rom.pack(16), {}
        for number, species in enumerate(self.pret.species_names):
            if norm(species) in self.names and number < len(personal):
                held[norm(species)] = u16s(personal[number], 12, 3)
        return self.holders(held)

    def holders(self, held):
        where, dark = defaultdict(set), defaultdict(set)
        land, water = (read(self.folder / f"{name}.json") for name in ("encounters", "water_encounters"))
        for route in {**land, **water}:
            if route == "Starter":
                continue
            entry, other = land.get(route, {}), water.get(route, {})
            rows = [("", 0, "", entry)] + [(m, badge, gen4.LABEL_OF[m], other) for m, badge in gen4.METHODS["bw"].items()]
            for method, badge, label, table in rows:
                needs = table.get(f"{method}_needs" if method else "needs", {})
                for version in ("", *gen4.VERSION_LABELS["bw"]):
                    key = "_".join(filter(None, (version, method))) or "pokemon"
                    words = [w for w in (label, version and f"{gen4.VERSION_LABELS['bw'][version]} only") if w]
                    for species in table.get(key, []):
                        at = max(badge, self.badge(route), AFTER_ITEM.get(needs.get(species), 0))
                        where[species].add((at, ", ".join([route, *words])))
                        if method == "dark_grass":
                            dark[species].add((at, ", ".join([route, *words])))
        out = defaultdict(list)
        for key, items in held.items():
            species = self.names[key]
            if species in where and any(items):
                rows = [(items[0], 100)] if items[0] == items[1] else zip(items, (50, 5, 1))
                for item, chance in rows:
                    spots = dark[species] if chance == 1 else where[species]  # the third item only shows in dark grass
                    if item and spots:
                        badge, route = min(spots)
                        out[norm(self.pret.item_names[item])].append((badge, species, route, chance))
        best = {}
        for item, rows in out.items():
            badge, species, route, chance = min(rows, key=lambda r: (r[0], -r[3], r[1]))
            best[item] = (badge, f"Wild {species} ({chance}% held, {route})")
        return best

    def spots(self, name):
        rows = {}
        key = norm(name)
        for zone, how in self.found.get(key, []):
            place, badge = self.named[zone], self.badge(self.named[zone], zone)
            label = f"{place} (hidden)" if how == "hidden" else place
            if zone in GYMS and how == "gift" and name[:2] == "TM":
                label, badge = (label, badge) if zone in NO_EXTRA else (f"{place} Gym", badge + 1)
            badge = ITEM_BADGE.get((zone, name), badge)
            rows[label] = min(badge, rows.get(label, gen4.NEVER))
        if key in self.points:
            rows[f"Battle Subway ({self.points[key]} BP)"] = 3
        if name in SEEN:
            rows[f"Professor Juniper ({SEEN[name]} species seen)"] = SEEN_BADGE[name]
        if name.endswith(" Gem"):
            rows["Dust clouds in caves"] = 1
        for badge, shop in self.sold.get(key, []):
            rows[f"{shop} (buy)"] = badge
        return sorted((badge, label) for label, badge in rows.items())

    def shop_tables(self):
        for zone, stock in self.maps.shops().items():
            place = self.named[zone]
            yield place + SHOP_NAMES.get(zone, ""), self.badge(place), [self.name(i) for i in stock]
        for number, stock in enumerate(self.maps.general_stock()):
            badge = MARTS.get(number or None)
            yield (f"Any Poké Mart{f' ({gen4.counted(badge)})' if badge else ''}", badge, [self.name(i) for i in stock])

    def met(self):
        names = [n.replace("’", "'") for n in self.pret.rom.text[89]]
        used = {z[13] & 0xFF for z in self.maps.zones}
        named = {n: name for n, name in enumerate(names) if n in used and name.strip("－-– ")}
        by_place = defaultdict(list)
        for n, name in named.items():
            by_place[name].append(n)
        routes = [r for r in {**read(self.folder / "encounters.json"), **read(self.folder / "water_encounters.json")} if r != "Starter"]
        assert not (missing := [r for r in routes if r not in by_place]), missing
        return {str(n): name for n, name in named.items()}, {r: by_place[r] for r in routes}

    def trainer_places(self):
        by_id = {int(key.split()[-1]): key for key in self.pret.trainers()}
        for number, zone in self.maps.trainers():
            if number in by_id:
                yield self.named[zone], by_id[number], zone

    def gauntlets(self):
        """Without the trainers of each place that wait for a much later moment of the game."""
        out, bosses = super().gauntlets(), read(self.folder / "bosses.json")
        caps = [bosses[name]["level_cap"] for name in read(self.folder / "gym_leaders.json")] + [bosses["Ghetsis"]["level_cap"], 100]
        for entry in out.values():
            top = caps[entry["badge_req"]] + LATER
            entry["trainers"] = [row for row in entry["trainers"] if max(level for _, level in row[1]) <= top]
            count = len(entry["trainers"])
            entry["notes"] = f"{count} trainer{'s' if count > 1 else ''}."
        return out

    def fighters(self):
        return {k: t for k, t in self.pret.trainers().items()
                if not STORY_CLASSES.search(t["class"]) and t["name"] not in ("N", "Ghetsis", "Bianca", "Cheren")}


def main():
    gen4.OTHER_ITEMS.update({**GEN5_ITEMS, **GEMS})
    builder = Builder(sys.argv[1])
    shops = builder.shops()
    met, ids = builder.met()
    out = {"tms": builder.machines(), "shops": shops, "items": builder.items(), "evolution_stones": builder.stones(),
           "met_locations": met, "encounter_met_ids": ids, "gauntlets": builder.gauntlets()}
    for name, table in out.items():
        print(f"{name}: {len(table)}")
        if "--write" in sys.argv:
            (builder.folder / f"{name}.json").write_text(json.dumps(table, ensure_ascii=False, indent=2) + "\n",
                                                         encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
