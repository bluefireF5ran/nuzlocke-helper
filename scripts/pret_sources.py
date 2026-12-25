"""Reads game data from the pret decompilations (sources for the audit scripts).

Every name is returned as an id: lower case letters and digits only.
"""

import json
import re
from collections import defaultdict
from pathlib import Path

REPOS = {"frlg": "pokefirered", "emerald": "pokeemerald", "crystal": "pokecrystal"}
# Other spellings of the same thing: assembler tokens and old move names
ALIASES = {"psychicm": "psychic", "psychictype": "psychic", "cursetype": "mystery",
           "faintattack": "feintattack", "hijumpkick": "highjumpkick",
           "smellingsalt": "smellingsalts", "vicegrip": "visegrip"}


def norm(name):
    name = name.lower().replace("\\s", "").replace("♂", "m").replace("♀", "f").replace("é", "e")
    flat = re.sub(r"[^a-z0-9]", "", name)
    return ALIASES.get(flat, flat)


class Gen3:
    def __init__(self, root, game):
        self.dir = Path(root) / REPOS[game] / "src/data"
        self.learnsets = self._learnsets()

    def text(self, name):
        text = (self.dir / name).read_text(encoding="utf-8")
        # FireRed's side of version splits, always written with LeafGreen second
        return re.sub(r"#if defined\(FIRERED\)\n(.*?)#elif defined\(LEAFGREEN\)\n.*?#endif\n", r"\1", text, flags=re.S)

    def _entries(self, name, prefix):
        """{id: body} of `[PREFIX_X] = {...},` initialisers."""
        parts = re.split(rf"^\s*\[{prefix}_(\w+)\]\s*=", self.text(name), flags=re.M)
        return {norm(k): v for k, v in zip(parts[1::2], parts[2::2])}

    @staticmethod
    def _field(body, field):
        m = re.search(rf"\.{field}\s*=\s*(.+?),?\s*$", body, re.M)
        return m[1] if m else None

    def species(self):
        out = {}
        for sp, body in self._entries("pokemon/species_info.h", "SPECIES").items():
            if "baseHP" not in body:
                continue
            num = lambda f: int(self._field(body, f))
            types = re.findall(r"TYPE_(\w+)", self._field(body, "types"))
            abilities = re.findall(r"ABILITY_(\w+)", self._field(body, "abilities"))
            out[sp] = {
                "stats": [num(f"base{s}") for s in ("HP", "Attack", "Defense", "SpAttack", "SpDefense", "Speed")],
                "types": sorted({norm(t) for t in types}),
                "abilities": [norm(a) for a in dict.fromkeys(abilities) if a != "NONE"],  # slot order
                "catch": num("catchRate"), "exp": num("expYield"),
                "growth": norm(re.search(r"GROWTH_(\w+)", self._field(body, "growthRate"))[1]),
                "items": [norm(self._field(body, f).replace("ITEM_", "")) for f in ("itemCommon", "itemRare")],
            }
        return out

    def moves(self):
        out = {}
        for mv, body in self._entries("battle_moves.h", "MOVE").items():
            if ".power" in body:
                out[mv] = {"type": norm(self._field(body, "type")[5:]),
                           **{k: int(self._field(body, k)) for k in ("power", "accuracy", "pp", "priority")},
                           "chance": int(self._field(body, "secondaryEffectChance")),
                           "effect": self._field(body, "effect")}
        return out

    def _learnsets(self):
        text = self.text("pokemon/level_up_learnsets.h")
        tables = {name: [(int(lv), norm(mv)) for lv, mv in
                         re.findall(r"LEVEL_UP_MOVE\(\s*(\d+),\s*MOVE_(\w+)\)", body)]
                  for name, body in re.findall(r"(s\w+LevelUpLearnset)\[\] = \{(.*?)\};", text, re.S)}
        return {norm(sp): tables[name] for sp, name in
                re.findall(r"\[SPECIES_(\w+)\]\s*=\s*(s\w+)", self.text("pokemon/level_up_learnset_pointers.h"))
                if name in tables}

    def evolutions(self):
        out = {}
        for sp, body in self._entries("pokemon/evolution.h", "SPECIES").items():
            out[sp] = [(norm(m), norm(p.replace("ITEM_", "")), norm(to)) for m, p, to in
                       re.findall(r"\{EVO_(\w+),\s*(\w+),\s*SPECIES_(\w+)\}", body)]
        return out

    def tm_compat(self):
        out = {}
        for sp, body in self._entries("pokemon/tmhm_learnsets.h", "SPECIES").items():
            # Emerald uses `.TOXIC = TRUE`, FireRed `TMHM(TM06_TOXIC)`
            out[sp] = {norm(m) for m in re.findall(r"TMHM\([TH]M\d+_(\w+)\)", body)
                       or re.findall(r"\.(\w+)\s*=\s*TRUE", body)}
        return out

    def tutor_compat(self):
        return {sp: {norm(m) for m in re.findall(r"TUTOR\(MOVE_(\w+)\)|\.(\w+)\s*=\s*TRUE", body) for m in m if m}
                for sp, body in self._entries("pokemon/tutor_learnsets.h", "SPECIES").items()}

    def item_sources(self):
        """{item: [(map, how)]}, how being ball, hidden, gift or shop."""
        out = defaultdict(set)
        data = self.dir.parent.parent / "data"
        for path in sorted(data.rglob("*.inc")):
            text = path.read_text(encoding="utf-8")
            for label, body in re.findall(r"^(\w+)::?[^\n]*\n(.*?)(?=^\w+::?|\Z)", text, re.M | re.S):
                place = path.parent.name if path.parent.parent.name == "maps" else label.split("_EventScript")[0]
                for command, item in re.findall(r"^\s*(finditem|giveitem\w*|\.2byte|setvar) .*?\b(ITEM_\w+)", body, re.M):
                    how = {"finditem": "ball", ".2byte": "shop"}.get(command, "gift")
                    out[norm(item[5:])].add((place, how))
        for path in sorted((data / "maps").glob("*/map.json")):
            for event in json.loads(path.read_text(encoding="utf-8")).get("bg_events") or []:
                if event.get("type") == "hidden_item":
                    out[norm(event["item"][5:])].add((path.parent.name, "hidden"))
        return {k: sorted(v) for k, v in out.items()}

    def tms(self):
        folder = self.dir.parent.parent / "include/constants"
        if not (folder / "tms_hms.h").exists():  # FireRed
            return {n: norm(m) for n, m in re.findall(
                r"#define ITEM_([TH]M\d\d)_(\w+)", (folder / "items.h").read_text(encoding="utf-8"))}
        text = (folder / "tms_hms.h").read_text(encoding="utf-8")
        return {f"{kind}{i:02d}": norm(m) for kind in ("TM", "HM") for i, m in enumerate(
            re.findall(r"F\((\w+)\)", text.split(f"define FOREACH_{kind}(F)")[1].split("#define")[0]), 1)}

    def _name_values(self):
        """Sum of the character codes of each species name (input of the trainer hash)."""
        return {norm(sp): self._encode(name) for sp, name in
                re.findall(r'\[SPECIES_(\w+)\]\s*=\s*_\("(.*?)"\)', self.text("text/species_names.h"))}

    def _encode(self, name):
        if not hasattr(self, "_chars"):
            text = (self.dir.parent.parent / "charmap.txt").read_text(encoding="utf-8")
            self._chars = {c: int(v, 16) for c, v in re.findall(r"^'\\?(.)'\s*=\s*([0-9A-F]{2})\s*$", text, re.M)}
        return sum(self._chars[c] for c in name)

    def trainers(self):
        parties, names = {}, self._name_values()
        for name, body in re.findall(r"(sParty_\w+)\[\] = \{(.*?)\};", self.text("trainer_parties.h"), re.S | re.M):
            party = []
            for mon in re.split(r"\n    \{", body)[1:]:
                sp, level = norm(re.search(r"SPECIES_(\w+)", mon)[1]), int(re.search(r"\.lvl = (\d+)", mon)[1])
                item = re.search(r"ITEM_(\w+)", mon)
                moves = re.search(r"\.moves = \{(.*?)\}", mon, re.S)
                party.append({
                    "species": sp, "level": level, "iv": int(re.search(r"\.iv = (\d+)", mon)[1]),
                    "item": norm(item[1]) if item and item[1] != "NONE" else "",
                    "moves": [norm(m) for m in re.findall(r"MOVE_(\w+)", moves[1]) if m != "NONE"]
                    if moves else default_moves(self.learnsets[sp], level)})
            parties[name] = party
        out = {}
        for name, body in re.findall(
                r"\[TRAINER_(\w+)\]\s*=\s*\{(.*?)^    \},", self.text("trainers.h"), re.S | re.M):
            party = re.search(r"sParty_\w+", body)
            out[name] = {
                "party": parties.get(party[0], []) if party else [],
                "items": [norm(i) for i in re.findall(r"ITEM_(\w+)", self._field(body, "items") or "") if i != "NONE"],
                "double": "TRUE" in (self._field(body, "doubleBattle") or ""),
                "flags": sorted(re.findall(r"AI_SCRIPT_(\w+)", self._field(body, "aiFlags") or "")),
                "name": re.search(r'_\("(.*?)"\)', body)[1]}
            # CreateNPCTrainerParty: the personality, and so the nature, is fixed by the names
            entry, total = out[name], 0
            low = 0x80 if entry["double"] else 0x78 if "F_TRAINER_FEMALE" in body else 0x88
            for i, mon in enumerate(entry["party"]):
                total += self._encode(entry["name"]) + names[mon["species"]]
                entry["party"][i] = {**mon, "nature": NATURES[(low + (total << 8)) % 2 ** 32 % 25]}
        return out


NATURES = ("Hardy Lonely Brave Adamant Naughty Bold Docile Relaxed Impish Lax Timid Hasty Serious "
           "Jolly Naive Modest Mild Quiet Bashful Rash Calm Gentle Sassy Careful Quirky").split()


def default_moves(learnset, level):
    """The last four different moves learned up to *level*, like the games do."""
    known = []
    for lv, mv in learnset:
        if lv <= level and mv not in known:
            known.append(mv)
            known = known[-4:]
    return known


class Gen2:
    def __init__(self, root, game="crystal"):
        self.dir = Path(root) / REPOS[game]
        self._base = self._base_stats()
        self.learnsets, self._evos = self._evos_attacks()

    def text(self, name):
        text = (self.dir / name).read_text(encoding="utf-8")
        return re.sub(r";.*", "", text)

    def _base_stats(self):
        out = {}
        for path in sorted((self.dir / "data/pokemon/base_stats").glob("*.asm")):
            text = path.read_text(encoding="utf-8")
            sp = norm(re.search(r"db (\w+) ;", text)[1])
            hp, atk, dfn, spe, spa, spd = map(int, re.search(
                r"db\s+(\d+),\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+)", text).groups())
            types = re.search(r"db (\w+), (\w+) ; type", text).groups()
            tmhm = re.search(r"^\s*tmhm ?(.*)$", text, re.M)
            out[sp] = {
                "stats": [hp, atk, dfn, spa, spd, spe], "types": sorted({norm(t) for t in types}),
                "abilities": [], "catch": int(re.search(r"db (\d+) ; catch rate", text)[1]),
                "exp": int(re.search(r"db (\d+) ; base exp", text)[1]),
                "growth": norm(re.search(r"GROWTH_(\w+)", text)[1]),
                "items": [norm(i) for i in re.search(r"db (\w+), (\w+) ; items", text).groups()],
                "tmhm": {norm(m) for m in tmhm[1].split(",") if m.strip()} if tmhm else set()}
        return out

    def species(self):
        return self._base

    def moves(self):
        rows = re.findall(r"^\s*move (\w+),\s*(\w+),\s*(\d+),\s*(\w+),\s*(\d+),\s*(\d+),\s*(\d+)",
                          self.text("data/moves/moves.asm"), re.M)
        return {norm(n): {"effect": e, "power": int(p), "type": norm(t), "accuracy": int(a),
                          "pp": int(pp), "chance": int(c)} for n, e, p, t, a, pp, c in rows}

    def _evos_attacks(self):
        learnsets, evos = {}, {}
        parts = re.split(r"^(\w+)EvosAttacks:", self.text("data/pokemon/evos_attacks.asm"), flags=re.M)
        for name, body in zip(parts[1::2], parts[2::2]):
            sp = norm(name)
            head, _, tail = body.partition("db 0")
            evos[sp] = []
            for row in re.findall(r"db EVOLVE_(\w+), (.*)", head):
                args = [a.strip() for a in row[1].split(",")]
                evos[sp].append((norm(row[0]), norm(" ".join(args[:-1])), norm(args[-1])))
            learnsets[sp] = [(int(lv), norm(mv)) for lv, mv in re.findall(r"db (\d+), (\w+)", tail)]
        return learnsets, evos

    def evolutions(self):
        return self._evos

    def tm_compat(self):
        return {sp: d["tmhm"] for sp, d in self._base.items()}

    def tutor_compat(self):
        return {}

    def tms(self):
        text = self.text("constants/item_constants.asm")
        out = {f"TM{i:02d}": norm(m) for i, m in enumerate(re.findall(r"^\s*add_tm (\w+)", text, re.M), 1)}
        out.update({f"HM{i:02d}": norm(m) for i, m in enumerate(re.findall(r"^\s*add_hm (\w+)", text, re.M), 1)})
        return out

    def item_sources(self):
        """{item: [(map, how)]}, how being ball, hidden, gift or shop."""
        out = defaultdict(set)
        marts = dict(re.findall(r"^(Mart\w+):\n(.*?)db -1", self.text("data/items/marts.asm"), re.M | re.S))
        how = {"itemball": "ball", "hiddenitem": "hidden"}
        for path in sorted((self.dir / "maps").glob("*.asm")):
            text = path.read_text(encoding="utf-8")
            for command, item in re.findall(
                    r"^\s*(itemball|hiddenitem|verbosegiveitem|giveitem)\s+(\w+)", text, re.M):
                out[norm(item)].add((path.stem, how.get(command, "gift")))
            for mart in re.findall(r"pokemart \w+, MART_(\w+)", text):
                body = next((b for m, b in marts.items() if norm(m) == "mart" + norm(mart)), "")
                for item in re.findall(r"^\s*db ([A-Z]\w+)", body, re.M):
                    out[norm(item)].add((path.stem, "shop"))
        return {k: sorted(v) for k, v in out.items()}

    def trainers(self):
        """{"FalknerGroup 1": {...}}; the number is the order inside the class."""
        out = {}
        text = self.text("data/trainers/parties.asm")
        parts = re.split(r"^(\w+)Group:", text, flags=re.M)
        for group, body in zip(parts[1::2], parts[2::2]):
            rows = re.split(r'^\s*db "(.*?)@?", TRAINERTYPE_(\w+)', body, flags=re.M)
            for i, (name, kind, mons) in enumerate(zip(rows[1::3], rows[2::3], rows[3::3]), 1):
                party = []
                for level, rest in re.findall(r"^\s*db\s+(\d+),\s*(.+?)\s*$", mons, re.M):
                    cells = [norm(c) for c in rest.split(",")]
                    sp = cells.pop(0)
                    item = cells.pop(0) if "ITEM" in kind else ""
                    party.append({"species": sp, "level": int(level),
                                  "item": "" if item == "noitem" else item,
                                  "moves": [c for c in cells if c != "nomove"] if "MOVES" in kind
                                  else default_moves(self.learnsets[sp], int(level))})
                out[f"{group} {i}"] = {"party": party, "name": name.rstrip("@")}
        attrs = re.split(r"\n\s*db (?=\w+, \w+\s*\n\s*db \d+)", self.text("data/trainers/attributes.asm"))[1:]
        classes = parts[1::2]
        dvs = re.findall(r"^\s*dn\s+(\d+),\s*(\d+),\s*(\d+),\s*(\d+)", self.text("data/trainers/dvs.asm"), re.M)
        for group, body, dv in zip(classes, attrs, dvs, strict=True):
            items = [norm(i) for i in body.split("\n")[0].split(",")]
            flags = sorted(re.findall(r"AI_(\w+)", body))
            for key in out:
                if key.rsplit(" ", 1)[0] == group:
                    out[key].update(
                        items=[i for i in items if i != "noitem"], flags=flags,
                        dvs=dict(zip(("atk", "def", "spe", "spc"), map(int, dv))),
                        behaviour=re.findall(r"CONTEXT_USE|UNKNOWN_USE|ALWAYS_USE|SWITCH_\w+", body))
        return out


def load(root, game):
    if game == "bw":
        import pret_gen5
        return pret_gen5.Black(root)
    if game in ("platinum", "hgss", "dp"):
        import pret_gen4
        return pret_gen4.load(root, game)
    return Gen2(root) if game == "crystal" else Gen3(root, game)
