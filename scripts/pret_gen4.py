"""Reads game data from pokeplatinum and pokeheartgold, like pret_sources.py.

Both games share their constants and formats. Platinum keeps its tables as JSON;
part of HeartGold's (moves and learnsets) is only there as NARC archives.
"""

import json
import re
import struct
from functools import cached_property
from pathlib import Path

from pret_sources import NATURES, default_moves, norm

STATS = ("hp", "attack", "defense", "special_attack", "special_defense", "speed")
TYPES = ("Normal Fighting Flying Poison Ground Rock Bug Ghost Steel Mystery Fire Water Grass Electric "
         "Psychic Ice Dragon Dark").split()
GENDER_SPLIT = {"MALE_ONLY": 0, "FEMALE_12_5": 31, "FEMALE_25": 63, "FEMALE_50": 127, "FEMALE_75": 191,
                "FEMALE_87_5": 223, "FEMALE_ONLY": 254, "NO_GENDER": 255}

OVERRIDES = {"OFF": 0, "MALE": 1, "FEMALE": 2, "FIRST": 1, "SECOND": 2}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def narc(path):
    """The files inside a NARC archive."""
    data = Path(path).read_bytes()
    count = struct.unpack_from("<I", data, 24)[0]
    spans = [struct.unpack_from("<II", data, 28 + 8 * i) for i in range(count)]
    start = 16 + struct.unpack_from("<I", data, 20)[0]
    start += struct.unpack_from("<I", data, start + 4)[0] + 8
    return [data[start + a:start + b] for a, b in spans]


def random_steps(seed, steps):
    """The game's generator: the seed itself if it is never used."""
    value = seed
    for _ in range(steps):
        seed = (seed * 1103515245 + 24691) % 2 ** 32
        value = seed >> 16
    return value


class Gen4:
    """What both games have in common."""

    def tms(self):
        raise NotImplementedError

    def _party(self, trainer_id, class_id, female, mons):
        """Natures, abilities and genders come from a fixed seed."""
        low, party = 120 if female else 136, []
        for mon in mons:
            sp = mon["species"]
            split = self.species()[sp]["gender"]
            gender, ability = mon.pop("override", (0, 0))
            if gender:  # it stays for the rest of the team
                low = split + (2 if gender == 1 else -2)
            low = low & ~1 if ability == 1 else low | 1 if ability == 2 else low
            roll = random_steps(mon["iv"] + mon["level"] + self.species_ids[sp] + trainer_id, class_id)
            pid = ((roll << 8) + low) % 2 ** 32
            party.append({
                **mon, "moves": mon["moves"] or default_moves(self.learnsets[sp], mon["level"]),
                "nature": NATURES[pid % 25], "ability_slot": pid & 1,
                "gender": "N" if split == 255 else "M" if split == 0 else "F" if split == 254
                else "F" if split > pid & 255 else "M"})
        return party

    def tutor_compat(self):
        return {sp: d["tutor"] for sp, d in self.species().items()}

    def tm_compat(self):
        tms = self.tms()
        return {sp: {tms[t] for t in d["tmhm"]} for sp, d in self.species().items()}


class Platinum(Gen4):
    def __init__(self, root):
        self.dir = Path(root) / "pokeplatinum"
        self.learnsets = {sp: [(lv, norm(mv[5:])) for lv, mv in d["learnset"]["by_level"]]
                          for sp, d in self._raw.items()}

    def listing(self, name):
        """{constant: number} of generated/<name>.txt."""
        out, n = {}, 0
        for line in (self.dir / f"generated/{name}.txt").read_text(encoding="utf-8").splitlines():
            line = re.sub(r"(//|#).*", "", line).strip()
            if line:
                key, _, value = map(str.strip, line.partition("="))
                n = int(value, 0) if re.fullmatch(r"-?\d+|0x[\da-fA-F]+", value) else out.get(value, n)
                out[key], n = n, n + 1
        return out

    @cached_property
    def _raw(self):
        out = {}
        for path in sorted((self.dir / "res/pokemon").glob("*/data.json")):
            if path.parent.name not in ("none", "egg", "bad_egg"):
                out[norm(path.parent.name)] = read(path)
        return out

    @cached_property
    def species_ids(self):
        return {norm(k[8:]): v for k, v in self.listing("species").items()}

    @cached_property
    def _species(self):
        out = {}
        for sp, d in self._raw.items():
            learn = d["learnset"]
            out[sp] = {
                "stats": [d["base_stats"][s] for s in STATS], "types": sorted({norm(t[5:]) for t in d["types"]}),
                "abilities": [norm(a[8:]) for a in dict.fromkeys(d["abilities"]) if a != "ABILITY_NONE"],
                "catch": d["catch_rate"], "exp": d["base_exp_reward"], "growth": norm(d["exp_rate"][9:]),
                "gender": GENDER_SPLIT[d["gender_ratio"].replace("GENDER_RATIO_", "")],
                "items": [norm(d["held_items"][k][5:]) for k in ("common", "rare")],
                "tmhm": set(learn.get("by_tm", [])), "tutor": {norm(m[5:]) for m in learn.get("by_tutor", [])}}
        return out

    def species(self):
        return self._species

    def moves(self):
        out = {}
        for path in sorted((self.dir / "res/moves").glob("*/data.json")):
            d = read(path)
            out[norm(path.parent.name)] = {
                "type": norm(d["type"][5:]), "power": d["power"], "accuracy": d["accuracy"], "pp": d["pp"],
                "priority": d["priority"], "chance": d["effect"]["chance"], "effect": d["effect"]["type"],
                "category": d["class"][6:].title(), "range": d["range"][6:],
                "flags": [f[10:] for f in d["flags"]]}
        return out

    def evolutions(self):
        return {sp: [(norm(method[4:]), norm(re.sub(r"^(ITEM|MOVE|SPECIES)_", "", str(param))), norm(to[8:]))
                     for method, *rest, to in d.get("evolutions", []) for param in rest or [0]] for sp, d in self._raw.items()}

    def tms(self):
        return {d["name"]: norm(d["teachesMove"][5:]) for d in
                (read(p) for p in (self.dir / "res/items/data").glob("[th]m[0-9][0-9].json"))}

    def items(self):
        out = {}
        for path in (self.dir / "res/items/data").glob("*.json"):
            d = read(path)
            out[norm(path.stem)] = {"name": d["name"], "price": d["price"], "hold": d["holdEffect"],
                                    "param": d["effectParam"], "fling": d["flingPower"],
                                    "gift": (d["naturalGiftType"] or "")[5:].title(),
                                    "gift_power": d["naturalGiftPower"]}
        return out

    def trainers(self):
        ids, classes, bits = (self.listing(n) for n in ("trainers", "trainer_classes", "ai_flags"))
        text = (self.dir / "include/data/trainer_class_genders.h").read_text(encoding="utf-8")
        female = set(re.findall(r"\[(\w+)\]\s*= GENDER_FEMALE", text))
        out = {}
        for path in sorted((self.dir / "res/trainers/data").glob("*.json")):
            key = path.stem.upper()
            if f"TRAINER_{key}" not in ids:
                continue
            d = read(path)
            party = self._party(ids[f"TRAINER_{key}"], classes[d["class"]], d["class"] in female, [
                {"species": norm(m["species"][8:]), "level": m["level"], "iv": m["iv_scale"],
                 "item": norm((m.get("item") or "ITEM_NONE")[5:]).replace("none", ""),
                 "moves": [norm(v[5:]) for v in m.get("moves") or [] if v != "MOVE_NONE"]}
                for m in d["party"]])
            out[key] = {"party": party, "items": [norm(i[5:]) for i in d["items"] if i and i != "ITEM_NONE"],
                        "double": d["double_battle"], "name": d["name"],
                        "ai_flags": sum(1 << bits[f] - 1 for f in d["ai_flags"])}
        return out


class HeartGold(Gen4):
    def __init__(self, root):
        self.dir = Path(root) / "pokeheartgold"
        self.platinum = Platinum(root)  # names for what is only in binary here
        rows = narc(self.dir / "files/poketool/personal/wotbl.narc")
        moves = {v: norm(k[5:]) for k, v in self.define("moves", "MOVE").items()}
        self.learnsets = {}
        for sp, n in self.species_ids.items():
            if 0 < n <= 493:  # then come the eggs and other forms
                words = struct.unpack(f"<{len(rows[n]) // 2}H", rows[n])
                words = words[:words.index(0xFFFF)] if 0xFFFF in words else words
                self.learnsets[sp] = [(w >> 9, moves[w & 511]) for w in words]

    def define(self, name, prefix):
        text = (self.dir / f"include/constants/{name}.h").read_text(encoding="utf-8")
        found = re.findall(rf"#define\s+({prefix}_\w+)\s+\(?(\d+|0x[\da-fA-F]+)\)?", text)
        return {k: int(v, 0) for k, v in found if "_ATTRIBUTE_" not in k}

    @cached_property
    def species_ids(self):
        return {norm(k[8:]): v for k, v in self.define("species", "SPECIES").items()}

    @cached_property
    def _species(self):
        rows = read(self.dir / "files/poketool/personal/personal.json")
        rows = rows[next(iter(rows))] if isinstance(rows, dict) else rows
        tutors = {norm(e["mon"][8:]): {norm(m[6:]) for m in e["moves"]} for e in
                  read(self.dir / "files/fielddata/wazaoshie/waza_oshie.json")["tutor"]}
        out = {}
        for d in rows:
            sp = norm(d["species"])
            if sp not in self.learnsets or sp in out:
                continue
            ratio = d["genderRatio"]
            out[sp] = {
                "stats": [d[k] for k in ("hp", "atk", "def", "spatk", "spdef", "speed")],
                "types": sorted({norm(t[5:]) for t in d["types"]}),
                "abilities": [norm(a[8:]) for a in dict.fromkeys(d["abilities"]) if a != "ABILITY_NONE"],
                "catch": d["catchRate"], "exp": d["expYield"], "growth": norm(d["growthRate"]),
                "gender": self.platinum.species()[sp]["gender"] if sp in self.platinum.species() else ratio,
                "items": [norm(i[5:]) for i in d["items"]],
                "tmhm": {f"TM{n:02d}" for n in d["tms"]} | {f"HM{n:02d}" for n in d["hms"]},
                "tutor": tutors.get(sp, set())}
        return out

    def species(self):
        return self._species

    def moves(self):
        flags, ranges = list(self.platinum.listing("move_flags")), list(self.platinum.listing("move_ranges"))
        effects = list(self.platinum.listing("move_battle_effects"))
        rows, out = narc(self.dir / "files/poketool/waza/waza_tbl.narc"), {}
        for key, n in self.define("moves", "MOVE").items():
            if not 0 < n < 468:
                continue
            effect, category, power, kind, accuracy, pp, chance, reach, priority, bits = \
                struct.unpack_from("<HBBBBBBHbB", rows[n])
            out[norm(key[5:])] = {
                "type": norm(TYPES[kind]), "power": power, "accuracy": accuracy, "pp": pp, "priority": priority,
                "chance": chance, "effect": effects[effect],
                "category": ("Physical", "Special", "Status")[category],
                "range": ranges[reach.bit_length()][6:],
                "flags": [f[10:] for i, f in enumerate(flags) if bits >> i & 1]}
        return out

    def evolutions(self):
        rows = read(self.dir / "files/poketool/personal/evo.json")
        rows = rows[next(iter(rows))] if isinstance(rows, dict) else rows
        return {norm(d["baseSpecies"][8:]): [
            (norm(e["method"][4:]), norm(re.sub(r"^(ITEM|MOVE|SPECIES)_", "", str(e["param"]))), norm(e["target"][8:]))
            for e in d["evos"] if e["method"] != "EVO_NONE"] for d in rows}

    def tms(self):
        # Same machines, but Whirlpool takes the place of Defog
        return {**self.platinum.tms(), "HM05": "whirlpool"}

    def items(self):
        return self.platinum.items()

    def trainers(self):
        """{"FALKNER 20": ...}: the number is the trainer's own."""
        text = (self.dir / "src/trainer_data.c").read_text(encoding="utf-8")
        genders = re.findall(r"^\s*TRAINER_(MALE|FEMALE|DOUBLE),",
                             text.split("sTrainerGenders[] = {")[1].split("};")[0], re.M)
        classes = self.define("trainer_class", "TRAINERCLASS")
        out = {}
        for n, d in enumerate(read(self.dir / "files/poketool/trainer/trainers.json")["trainers"]):
            name = re.sub(r"\{.*?\}", "", d["name"])
            class_id = classes[d["class"]]
            party = self._party(n, class_id, genders[class_id] == "FEMALE", [
                {"species": norm(m["species"][8:]), "level": m["level"], "iv": m["difficulty"],
                 "item": norm(m["item"][5:]) if m.get("item", "ITEM_NONE") != "ITEM_NONE" else "",
                 "moves": [norm(v[5:]) for v in m.get("moves", []) if v != "MOVE_NONE"],
                 "override": tuple(OVERRIDES[m[k].rsplit("_", 1)[1]] for k in ("genderOverride", "abilityOverride"))}
                for m in d["party"]])
            flags = d["ai_flags"]
            out[f"{name.upper()} {n}"] = {
                "party": party, "class": d["class"][13:], "double": bool(d["double"]), "name": name,
                "items": [norm(i[5:]) for i in d["items"] if i != "ITEM_NONE"], "ai_flags": flags}
        return out


class Diamond(HeartGold):
    """Diamond and Pearl: both keep the same files but for the wild tables."""

    def __init__(self, root):
        self.dir = Path(root) / "pokediamond"
        self.platinum = Platinum(root)  # names, genders and items
        self.learnsets = {norm(d["species"]): [(m["level"], norm(m["move"])) for m in d["moves"]]
                          for d in self._rows("personal/wotbl")}

    def _rows(self, name):
        rows = read(self.dir / f"files/poketool/{name}.json")
        return rows[next(iter(rows))]

    @cached_property
    def _species(self):
        out = {}
        for d in self._rows("personal/personal"):
            sp = norm(d["species"])
            if sp not in self.platinum.species():
                continue
            out[sp] = {
                "stats": [d[k] for k in ("hp", "atk", "def", "spatk", "spdef", "speed")],
                "types": sorted({norm(t[5:]) for t in d["types"]}),
                "abilities": [norm(a[8:]) for a in dict.fromkeys(d["abilities"]) if a != "ABILITY_NONE"],
                "catch": d["catchRate"], "exp": d["expYield"], "growth": norm(d["growthRate"]),
                "gender": self.platinum.species()[sp]["gender"], "items": [norm(i[5:]) for i in d["items"]],
                "tmhm": {f"TM{n:02d}" for n in d["tms"]} | {f"HM{n:02d}" for n in d["hms"]}, "tutor": set()}
        return out

    def moves(self):
        return {norm(d["name"][5:]): {
            "type": norm(d["type"][5:]), "power": d["power"], "accuracy": d["accuracy"], "pp": d["pp"],
            "priority": d["priority"], "chance": d["effectChance"], "effect": d["effect"],
            "category": d["class"][6:].title()} for d in self._rows("waza/waza_tbl")[1:468]}

    def evolutions(self):
        return {norm(d["species"]): [
            (norm(e["method"][4:]), norm(re.sub(r"^(ITEM|MOVE|SPECIES)_", "", str(e.get("param", 0)))), norm(e["target"]))
            for e in d["evos"] if e["method"] != "EVO_NONE"] for d in self._rows("personal/evo")}

    def tms(self):
        return self.platinum.tms()

    def trainers(self):
        """{"ROARK 246": ...}: the number is the trainer's own."""
        text = (self.dir / "arm9/src/trainer_data.c").read_text(encoding="utf-8")
        genders = re.findall(r"\*/\s*(\d)",
                             text.split("sTrainerClassGenderCountTbl[] = {")[1].split("};")[0], re.M)
        classes = self.define("trainer_classes", "TRAINER_CLASS")
        out = {}
        for d in self._rows("trainer/trdata"):
            name = re.sub(r"\{.*?\}", "", d["name"])
            class_id = classes[d["class"]]
            party = self._party(d["index"], class_id, genders[class_id] == "1", [
                {"species": norm(m["species"][8:]), "level": m["level"], "iv": m["difficulty"],
                 "item": norm(m.get("item", "ITEM_NONE")[5:]).replace("none", ""),
                 "moves": [norm(v[5:]) for v in m.get("moves", []) if v != "MOVE_NONE"]} for m in d["party"]])
            out[f"{name.upper()} {d['index']}"] = {
                "party": party, "class": d["class"][14:], "double": bool(d["doubleBattle"]), "name": name,
                "items": [norm(i[5:]) for i in d["items"] if i != "ITEM_NONE"], "ai_flags": d["unkC"]}
        return out


def load(root, game):
    return {"platinum": Platinum, "hgss": HeartGold, "dp": Diamond}[game](root)
