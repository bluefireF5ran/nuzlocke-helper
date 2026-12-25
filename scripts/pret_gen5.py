"""Reads Black and White's data from a Black ROM, with the methods of pret_sources.py.

There is no decompilation with readable tables: everything here comes from the
ROM's own files and, for the trainers' natures and abilities, its program
(the function at 0x202a4d8 of the English Black).
"""

import struct
from functools import cached_property
from pathlib import Path

from gen5_rom import Rom, u16s
from pret_sources import NATURES, default_moves, norm

GROWTH = ("mediumfast", "erratic", "fluctuating", "mediumslow", "fast", "slow")
EVOLUTIONS = (None, "happiness", "happiness day", "happiness night", "level", "trade", "trade item", "trade species",
              "item", "stat atk gt def", "stat atk eq def", "stat atk lt def", "level silcoon", "level cascoon",
              "level ninjask", "level shedinja", "beauty", "item male", "item female", "hold item day",
              "hold item night", "move", "party species", "level male", "level female", "magnetic field",
              "moss rock", "ice rock")
CATEGORIES = ("Status", "Physical", "Special")
TUTOR_MOVES = ("grasspledge", "firepledge", "waterpledge", "frenzyplant", "blastburn", "hydrocannon", "dracometeor")
FIRST_MACHINES = struct.pack("<3H", 468, 337, 473)  # Hone Claws, Dragon Claw, Psyshock
MULTIPLIER, INCREMENT = 0x5D588B656C078965, 0x269EC3
WOMEN = 0x9BF1C  # one byte per trainer class in the program
# {(trainer, species): nature} set by hand in the program: N's dragons
FIXED_NATURES = {(586, 643): 13, (587, 644): 10}


def find_rom(root):
    path = Path(root)
    found = [path] if path.is_file() else [p for p in path.rglob("*.nds") if p.open("rb").read(16)[12:15] == b"IRB"]
    if not found:
        raise FileNotFoundError(f"no Black ROM under {root}")
    return found[0]


class Black:
    def __init__(self, root):
        self.rom = Rom(find_rom(root))
        text = self.rom.text
        self.item_names, self.species_names = text[54], text[70][:650]
        self.ability_names, self.trainer_names = text[182], text[190]
        self.class_names, self.move_names = text[191], text[203]
        self.type_names = [norm(t) for t in text[199]]
        self.moves_by_id = [norm(m) for m in self.move_names]
        self.species_by_id = [norm(s) for s in self.species_names]
        self.items_by_id = [norm(i) for i in self.item_names]
        self.learnsets = {self.species_by_id[i]: self._learnset(data)
                          for i, data in enumerate(self.rom.pack(18)[:650]) if i}

    def _learnset(self, data):
        codes = u16s(data)
        return [(level, self.moves_by_id[move]) for move, level in zip(codes[::2], codes[1::2]) if move != 0xFFFF]

    @cached_property
    def species_ids(self):
        return {sp: i for i, sp in enumerate(self.species_by_id) if i}

    @cached_property
    def machines(self):
        """Move ids in the order of the program: TM01-92, HM01-06, TM93-95."""
        moves = u16s(self.rom.program, self.rom.program.index(FIRST_MACHINES), 101)
        names = [f"TM{n:02d}" for n in range(1, 93)] + [f"HM{n:02d}" for n in range(1, 7)] + ["TM93", "TM94", "TM95"]
        return dict(zip(names, moves))

    def tms(self):
        return {name: self.moves_by_id[move] for name, move in sorted(self.machines.items())}

    @cached_property
    def _species(self):
        order = [f"TM{n:02d}" for n in range(1, 96)] + [f"HM{n:02d}" for n in range(1, 7)]
        out = {}
        for i, d in enumerate(self.rom.pack(16)[1:650], 1):
            hp, attack, defense, speed, special_attack, special_defense = d[:6]
            learns, tutor = int.from_bytes(d[40:53], "little"), d[56]
            items = [self.items_by_id[x] for x in u16s(d, 12, 3)]
            out[self.species_by_id[i]] = {
                "stats": [hp, attack, defense, special_attack, special_defense, speed],
                "types": sorted({self.type_names[t] for t in d[6:8]}),
                "abilities": [norm(self.ability_names[a]) for a in dict.fromkeys(d[24:26]) if a],
                "hidden": norm(self.ability_names[d[26]]) if d[26] else None, "slots": list(d[24:27]),
                "catch": d[8], "exp": u16s(d, 34, 1)[0], "growth": GROWTH[d[21]], "gender": d[18],
                "items": ["none" if x == "none" else x for x in items],
                "tmhm": {t for n, t in enumerate(order) if learns >> n & 1},
                "tutor": {m for n, m in enumerate(TUTOR_MOVES) if tutor >> n & 1}}
        return out

    def species(self):
        return self._species

    def moves(self):
        out = {}
        for i, d in enumerate(self.rom.pack(21)):
            if i:
                out[self.moves_by_id[i]] = {
                    "type": self.type_names[d[0]], "category": CATEGORIES[d[2]], "power": d[3],
                    "accuracy": 0 if d[4] == 101 else d[4], "pp": d[5], "priority": struct.unpack_from("b", d, 6)[0],
                    "effect": u16s(d, 16, 1)[0], "chance": d[10], "data": d}
        return out

    def evolutions(self):
        out = {}
        for i, d in enumerate(self.rom.pack(19)[:650]):
            rows = [u16s(d, 6 * n, 3) for n in range(7)]
            if i:
                out[self.species_by_id[i]] = [(EVOLUTIONS[m], self._evolution_need(EVOLUTIONS[m], p), self.species_by_id[t])
                                              for m, p, t in rows if m]
        return out

    def _evolution_need(self, method, value):
        table = (self.items_by_id if "item" in method else self.moves_by_id if method == "move"
                 else self.species_by_id if method == "party species" else None)
        return table[value] if table else str(value)

    def items(self):
        return {norm(name): {"name": name} for name in self.item_names if name not in ("None", "???")}

    def tutor_compat(self):
        return {sp: d["tutor"] for sp, d in self.species().items()}

    def tm_compat(self):
        tms = self.tms()
        return {sp: {tms[t] for t in d["tmhm"]} for sp, d in self.species().items()}

    @cached_property
    def female_classes(self):
        """Classes whose trainers count as women for the personality number."""
        table = self.rom.program[WOMEN:WOMEN + len(self.class_names)]
        return {i for i, value in enumerate(table) if value == 1}

    def _party(self, trainer, class_id, mons):
        low, party = 0x78 if class_id in self.female_classes else 0x88, []
        for mon in mons:
            sp, override, ability = mon["species"], mon.pop("override"), mon.pop("ability")
            data, number = self.species()[sp], self.species_ids[sp]
            split = data["gender"]
            if override:  # it stays for the rest of the team
                low = split + (2 if override == 1 else -2)
            low = low & ~1 if ability == 1 else low | 1 if ability == 2 else low
            value = mon["iv"] + mon["level"] + number + trainer
            for _ in range(class_id):
                value = (value * MULTIPLIER + INCREMENT) % 2 ** 64
            pid = ((value >> 48 if class_id else value) * 256 + low) % 2 ** 32
            first, second, hidden = data["slots"]
            slot = (hidden if ability == 3 else second if ability == 2 or not ability and pid >> 16 & 1 else first) or first
            party.append({
                **mon, "moves": mon["moves"] or default_moves(self.learnsets[sp], mon["level"]),
                "nature": NATURES[FIXED_NATURES.get((trainer, number), (pid >> 8) % 25)],
                "ability": norm(self.ability_names[slot]), "ability_slot": int(slot == second != first),
                "gender": "N" if split == 255 else "M" if split == 0 else "F" if split == 254
                else "F" if split > pid & 255 else "M"})
        return party

    def trainers(self):
        """{"LENORA 21": ...}: the number is the trainer's own."""
        out, teams = {}, self.rom.pack(93)
        for i, d in enumerate(self.rom.pack(92)):
            if not i or not d[3]:
                continue
            has_moves, has_item = d[0] & 1, d[0] >> 1 & 1
            size, mons = 8 + 2 * has_item + 8 * has_moves, []
            for n in range(d[3]):
                m = teams[i][n * size:(n + 1) * size]
                level, number, form = u16s(m, 2, 3)
                extra = u16s(m, 8)
                item = self.items_by_id[extra.pop(0)] if has_item else ""
                mons.append({"species": self.species_by_id[number], "form": form, "level": level, "iv": m[0],
                             "override": m[1] & 15, "ability": m[1] >> 4, "item": item.replace("none", ""),
                             "moves": [self.moves_by_id[x] for x in extra if x]})
            name = self.trainer_names[i]
            out[f"{name.upper()} {i}"] = {
                "name": name, "class": self.class_names[d[1]].replace("⒆⒇", "PKMN"), "party": self._party(i, d[1], mons),
                "battle": d[2], "double": d[2] == 1, "items": [self.items_by_id[x] for x in u16s(d, 4, 4) if x],
                "ai_flags": struct.unpack_from("<I", d, 12)[0]}
        return out
