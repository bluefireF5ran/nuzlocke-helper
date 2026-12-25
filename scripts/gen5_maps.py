"""Reads what the maps of Black and White hold: items, shops, trainers, gifts and wild tables.

A zone is one map. Its header names the script file, the text file, the people and
the wild table. Scripts from 3000 on are shared by every zone: SHARED gives their files.
"""

import re
import struct
from collections import defaultdict
from functools import cached_property

from gen5_rom import narc, u16s

SCRIPTS, EVENTS, WILD, ZONES, TRADES = 57, 125, 126, 12, 165
SHARED = {"item": (7000, 864), "hidden": (8000, 865)}  # {kind: (first script, file)}
TRAINER, DOUBLE = 3000, 5000  # a trainer's script is this plus the trainer's number minus one
GENERAL_CLERK, SHOP_CALL, GIVE_CALLS = 2100, 10110, (2801, 2802, 2805, 2806, 2807, 2814)
# What follows the item and the amount when a script hands them over: a shared script, or a third value
GIVEN = [*(b"\x1c\x00" + struct.pack("<H", call) for call in GIVE_CALLS), b"\x2a\x00\x02\x80"]
MARTS = {"overlay": 21, "base": 0x2187F00, "lists": 0x562C0, "sizes": 0x516E4, "count": 20,
         "badges": 0x562A8, "badge_sizes": 0x516DE}
POINT_SHOPS = (0x51850, 0x518A0)  # [(item, price)] of the Battle Subway's two counters
SLOTS = {"wild": (8, 12), "dark_grass": (56, 12), "shaking": (104, 12), "surf": (152, 5), "rippling": (172, 5),
         "super_rod": (192, 5), "rippling_rod": (212, 5)}
RATE_BYTE = {method: i for i, method in enumerate(SLOTS)}
SEASON = 232  # bytes of one table; a zone has one or one per season


def starts(script):
    """Where each script of a file begins."""
    out, pos = [], 0
    while pos + 4 <= min([len(script), *out]) and u16s(script, pos, 1)[0] != 0xFD13:
        out.append(pos + 4 + struct.unpack_from("<i", script, pos)[0])
        pos += 4
    return out


class Maps:
    def __init__(self, source):
        self.src, rom = source, source.rom
        self.scripts, self.events = rom.pack(SCRIPTS), rom.pack(EVENTS)
        headers, names = rom.pack(ZONES)[0], rom.text[89]
        self.zones = [u16s(headers, 48 * i, 24) for i in range(len(headers) // 48)]
        self.places = [names[z[13] & 0xFF] for z in self.zones]
        self.people, self.objects = [], []
        for zone in self.zones:
            data = self.events[zone[11]]
            count, people = data[4:6]
            self.objects.append([u16s(data, 8 + 20 * k, 10) for k in range(count)])
            self.people.append([u16s(data, 8 + 20 * count + 36 * k, 18) for k in range(people)])

    def script(self, zone):
        return self.scripts[self.zones[zone][3]]

    @cached_property
    def shared(self):
        """{script number: item} of the balls on the ground and the hidden items."""
        out = {}
        for first, file in SHARED.values():
            data = self.scripts[file]
            for n, pos in enumerate(starts(data)[:800]):
                out[first + n] = u16s(data, pos + 6, 1)[0]
        return out

    def items(self):
        """(item id, how, zone); how is ground, hidden or gift."""
        for zone in range(len(self.zones)):
            for script in [p[5] for p in self.people[zone]]:
                if 7000 <= script < 7800:
                    yield self.shared[script], "ground", zone
            for script in [o[0] for o in self.objects[zone]]:
                if 8000 <= script < 8800:
                    yield self.shared[script], "hidden", zone
            for after in GIVEN:
                pattern = rb"\x2a\x00\x00\x80(..)\x2a\x00\x01\x80.." + re.escape(after)
                for found in re.finditer(pattern, self.script(zone), re.S):
                    item, = u16s(found[1], 0, 1)
                    if 0 < item < len(self.src.item_names):
                        yield item, "gift", zone

    def shops(self):
        """{zone: [item ids]} of the clerks with a stock of their own."""
        code, out = self.src.rom.overlay(MARTS["overlay"]), defaultdict(list)
        for zone in range(len(self.zones)):
            pattern = rb"\x2a\x00\x00\x80(..)\x2a\x00\x01\x80..\x1c\x00" + struct.pack("<H", SHOP_CALL)
            for found in re.finditer(pattern, self.script(zone), re.S):
                number, = u16s(found[1])
                if number < MARTS["count"]:
                    out[zone] += self._stock(code, MARTS["lists"], MARTS["sizes"], number)
        return dict(out)

    @staticmethod
    def _stock(code, lists, sizes, number):
        pointer, = struct.unpack_from("<I", code, lists + 4 * number)
        return u16s(code, pointer - MARTS["base"], code[sizes + number])

    def general_stock(self):
        """The six stocks of every Poke Mart, which grow with the badges."""
        code = self.src.rom.overlay(MARTS["overlay"])
        return [self._stock(code, MARTS["badges"], MARTS["badge_sizes"], n) for n in range(6)]

    def general_clerks(self):
        return [z for z, people in enumerate(self.people) if any(p[5] == GENERAL_CLERK for p in people)]

    def point_shops(self):
        """{item id: price in Battle Points}"""
        code, out = self.src.rom.overlay(MARTS["overlay"]), {}
        for pos in POINT_SHOPS:
            while True:
                item, _, price, _ = u16s(code, pos, 4)
                if not 0 < item < len(self.src.item_names) or not 0 < price < 100:
                    break
                out[item] = price
                pos += 8
        return out

    def trainers(self):
        """(trainer id, zone), from the people on the map and the battles in the scripts."""
        for zone, people in enumerate(self.people):
            for person in people:
                for first in (TRAINER, DOUBLE):
                    if first < person[5] + 1 <= first + 616:
                        yield person[5] - first + 1, zone
            for found in re.finditer(rb"\x85\x00(..)\x00\x00[\x00\x01]\x00", self.script(zone), re.S):
                number, = u16s(found[1])
                if 0 < number < 616:
                    yield number, zone

    def pokemon(self):
        """(species id, level, how, zone); how is gift, egg or static."""
        for zone in range(len(self.zones)):
            script = self.script(zone)
            for found in re.finditer(rb"\x0c\x01.\x80(..)\x00\x00(..)", script, re.S):
                yield u16s(found[1])[0], u16s(found[2])[0], "gift", zone
            for found in re.finditer(rb"\x0f\x01.\x80(..)", script, re.S):
                yield u16s(found[1])[0], 1, "egg", zone
            for found in re.finditer(rb"\x78\x01(..)(..)[\x01\x20-\x2d][\x00\x80]", script, re.S):
                yield u16s(found[1])[0], u16s(found[2])[0], "static", zone

    def wild(self, table=None):
        """(zone, season, method, [(species id, form, lowest level, highest level)]).

        *table* is the content of a/1/2/6 of another version.
        """
        packs = narc(table) if table else self.src.rom.pack(WILD)
        for zone, header in enumerate(self.zones):
            if header[10] == 0xFFFF:
                continue
            data = packs[header[10]]
            for season in range(len(data) // SEASON):
                for method, (start, count) in SLOTS.items():
                    if not data[SEASON * season + RATE_BYTE[method]]:
                        continue
                    row = u16s(data, SEASON * season + start, 2 * count)
                    yield zone, season, method, [(s & 0x7FF, s >> 11, lv & 0xFF, lv >> 8)
                                                 for s, lv in zip(row[::2], row[1::2])]
