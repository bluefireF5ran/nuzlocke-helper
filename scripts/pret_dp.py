"""Reads the maps of Diamond and Pearl from pokediamond: headers, events, scripts and wild tables.

The scripts are only there compiled. Commands are found by their number and checked against
what they can hold (species, items, trainers), which is enough to list gifts and fights.
"""

import json
import re
import struct
from functools import cached_property
from pathlib import Path

# Command numbers, the same as Platinum's
SET_VAR, ADD_ITEM, GIVE_MON, GIVE_EGG, TRAINER_BATTLE, WILD_BATTLE, MART, TAG_BATTLE = \
    0x28, 0x7B, 0x96, 0x97, 0xE5, 0x124, 0x148, 0x2A0
ITEM_VAR, COUNT_VAR = 0x8004, 0x8005
MART_MAPS = ("pokemart", "herb_shop", "celestic_shop", "league_pokecenter")
TRAINERS, PARTNERS, BALLS, HIDDEN = 3000, 5000, 7000, 8000  # first number of each kind of common script


# Maps the game shows with the name of the place outside
PLACES = {"route_209_lost_tower": "Lost Tower", "eterna_galactic_building": "T.G. Eterna Bldg"}
# Scripts that hand over whatever the player wins or finds, or that no longer run
NOT_GIFTS = {"eterna_underground_man_house", "route_221_pal_park_entrance"}

# Prizes for showing a Pokemon of the level asked for; the script picks one through a variable
LEVEL_HOUSE = ("ITEM_BLACK_BELT", "ITEM_EXPERT_BELT", "ITEM_FOCUS_SASH")


def text(path):
    return Path(path).read_text(encoding="utf-8")


class Maps:
    def __init__(self, root):
        self.dir = Path(root) / "pokediamond"

    def numbers(self, header, prefix):
        out = {}
        for name, n in re.findall(rf"#define ({prefix}_\w+)\s+(\d+|0x[\da-fA-F]+)\b",
                                  text(self.dir / f"include/constants/{header}.h")):
            out.setdefault(int(n, 0), name)
        return out

    @cached_property
    def locations(self):
        """Names by number."""
        rows = re.findall(r'index="\d+">.*?<language name="English">(.*?)</language>',
                          text(self.dir / "files/msgdata/msg/narc_0382.gmm"), re.S)
        return [row.replace("’", "'") for row in rows]

    @cached_property
    def maps(self):
        """{map: (location, events number, scripts number, wild tables number or None)}"""
        sections = {name: n for n, name in self.numbers("map_sections", "MAPSEC").items()}
        out = {}
        for row in re.findall(r"^\s*\{ (.*MAPSEC_.*)$", text(self.dir / "arm9/src/map_header.c"), re.M):
            section, name = re.search(r"(MAPSEC_\w+)", row)[1], re.search(r"// MAP_(\w+)", row)[1].lower()
            wild = re.search(r"NARC_d_enc_data_narc_(\d+)_bin", row)
            place = next((p for start, p in PLACES.items() if name.startswith(start)), self.locations[sections[section]])
            out[name] = (place,
                         int(re.search(r"NARC_zone_event_release_narc_(\d+)", row)[1]),
                         int(re.search(r"NARC_scr_seq_release_narc_(\d+)", row)[1]), wild and int(wild[1]))
        return out

    def binary(self, folder, number):
        return (self.dir / f"files/fielddata/{folder}/narc_{number:04d}.bin").read_bytes()

    def events(self, name):
        """Numbers of the scripts that the signs, hidden items and characters of a map start."""
        data = self.binary("eventdata/zone_event_release", self.maps[name][1])
        count, = struct.unpack_from("<I", data)
        signs = [struct.unpack_from("<H", data, 4 + 20 * i)[0] for i in range(count)]
        at = 4 + 20 * count
        count, = struct.unpack_from("<I", data, at)
        people = [struct.unpack_from("<H", data, at + 4 + 32 * i + 10)[0] for i in range(count)]
        return signs, people

    def script(self, number):
        return self.binary("script/scr_seq_release", number)

    @staticmethod
    def commands(data, command, size):
        """Arguments of every place that looks like the command."""
        head, at = struct.pack("<H", command), data.find(struct.pack("<H", command))
        while at >= 0:
            if at + 2 + 2 * size <= len(data):
                yield at, struct.unpack_from(f"<{size}H", data, at + 2)
            at = data.find(head, at + 1)

    @staticmethod
    def pair(data, item_var, count_var):
        """[(item, count)] of the places that prepare an item to hand it over."""
        pattern = b"".join(re.escape(struct.pack("<HH", SET_VAR, var)) + b"(..)" for var in (item_var, count_var))
        return [struct.unpack("<HH", a + b) for a, b in re.findall(pattern, data, re.S)]

    @cached_property
    def balls(self):
        """Item of each script of the balls on the ground."""
        data, starts, at = self.script(370), [], 0
        while struct.unpack_from("<H", data, at)[0] != 0xFD13:
            starts.append(at + 4 + struct.unpack_from("<I", data, at)[0])
            at += 4
        found = [self.pair(data[start:start + 12], 0x8008, 0x8009) for start in starts]
        return {BALLS + i: pair[0][0] for i, pair in enumerate(found) if pair}

    def item_places(self):
        """(item, location, how, map), like item_sources_gen4.py."""
        items = self.numbers("items", "ITEM")
        # The table is in the game's main program, which pokediamond keeps as raw bytes
        hidden = json.loads(text(Path(__file__).with_name("dp_hidden_items.json")))
        for name, (place, _, script, _) in self.maps.items():
            signs, people = self.events(name)
            for n in people:
                if n in self.balls:
                    yield items[self.balls[n]], place, "ground", name
            for n in signs:
                if str(n - HIDDEN) in hidden:
                    yield hidden[str(n - HIDDEN)], place, "hidden", name
            if name in NOT_GIFTS:
                continue
            for item, _ in self.pair(self.script(script), ITEM_VAR, COUNT_VAR):
                if item in items and item:
                    yield items[item], place, "gift", name
        for item in LEVEL_HOUSE:
            yield item, "Route 221", "gift", "route_221_level_item_house"
        for item in re.findall(r"\{ (ITEM_\w+),", text(self.dir / "arm9/src/scrcmd_prizes.c")):
            yield item, "Veilstone City", "prize", "game_corner"
        # The main program holds the same list of prizes as Platinum
        for item, price in re.findall(r"\{ (ITEM_\w+), (\d+) \}",
                                      text(self.dir.parent / "pokeplatinum/src/overlay007/shop_menu.c")):
            yield item, "Battle Park", "bp", price

    def trainer_places(self):
        """(location, trainer number, map)"""
        for name, (place, _, script, _) in self.maps.items():
            _, people = self.events(name)
            found = [n - TRAINERS + 1 for n in people if TRAINERS <= n < PARTNERS]
            found += [n - PARTNERS + 1 for n in people if PARTNERS <= n < BALLS]
            data = self.script(script)
            found += [n for _, args in self.commands(data, TRAINER_BATTLE, 2) for n in args if 0 < n < 850]
            for n in dict.fromkeys(found):
                yield place, n, name

    def marts(self):
        """(map, [items]) of the counters that sell something of their own, and [(item, badge tier)]."""
        code = text(self.dir / "arm9/src/scrcmd_mart.c")
        stock = {name: re.findall(r"ITEM_(\w+)", body) for name, body in
                 re.findall(r"const u16 (\w+)\[\] = \{(.*?)\};", code, re.S)}
        order = max((re.findall(r"UNK_\w+", body) for body in re.findall(r"\[\] = \{([^{}]*)\};", code)), key=len)
        rows = [(name, stock[order[args[0]]]) for name, (_, _, script, _) in self.maps.items()
                if name.endswith(MART_MAPS) or "department_store" in name
                for _, args in self.commands(self.script(script), MART, 1) if args[0] < len(order)]
        return rows, re.findall(r"\{ ITEM_(\w+),\s*(\d) \}", code)

    def wild(self, version, number):
        """The tables of a map, as Platinum's encounters.json has them."""
        data = self.binary(f"encountdata/{version}_enc_data", number)
        words = struct.unpack("<106I", data)
        species = self.numbers("species", "SPECIES")
        mons = [species.get(n, "SPECIES_NONE") for n in words]
        out = {"land_rate": words[0], "land_encounters": mons[2:25:2], "swarms": mons[25:27], "day": mons[27:29],
               "night": mons[29:31], "radar": mons[31:35]}
        for i, cartridge in enumerate(("ruby", "sapphire", "emerald", "firered", "leafgreen")):
            out[cartridge] = mons[41 + 2 * i:43 + 2 * i]
        for i, method in enumerate(("surf", "rock_smash", "old_rod", "good_rod", "super_rod")):
            at = 51 + 11 * i
            out[f"{method}_rate"], out[f"{method}_encounters"] = words[at], mons[at + 2:at + 11:2]
        return out
