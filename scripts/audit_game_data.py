"""Compares data/<game> with the pret decompilations and prints every difference.

Usage: python scripts/audit_game_data.py PRET_DIR [game ...]
PRET_DIR holds clones of pokefirered, pokeemerald, pokecrystal, pokeplatinum
and pokeheartgold (only those of the games asked for).
Read-only: it never writes to data/.
"""

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pret_sources import load, norm  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"


def by_starter(prefix, order=("SQUIRTLE", "BULBASAUR", "CHARMANDER")):
    return [f"{prefix}_{s}" for s in order]


def may(place):
    return by_starter(f"MAY_{place}", ("TREECKO", "TORCHIC", "MUDKIP"))


def brendan(trainer):
    """Same fight when the player is the girl."""
    return trainer.replace("MAY_", "BRENDAN_")


AI_BITS = ("CHECK_BAD_MOVE", "TRY_TO_FAINT", "CHECK_VIABILITY", "SETUP_FIRST_TURN", "RISKY",
           "PREFER_POWER_EXTREMES", "PREFER_BATON_PASS", "DOUBLE_BATTLE", "HP_AWARE")


def barry(place):
    """His teams by the player's starter."""
    return by_starter(f"RIVAL_{place}", ("TURTWIG", "CHIMCHAR", "PIPLUP"))


def numbered(name, *numbers):
    return [f"{name} {n}" for n in numbers]


def silver(*numbers):
    return numbered("SILVER", *numbers)


def ai_fields(trainers):
    """The AI flags of a boss; the rival's can change with the starter."""
    flags = [t["ai_flags"] if "ai_flags" in t else sum(1 << AI_BITS.index(f) for f in t["flags"]) for t in trainers]
    if len(trainers) != 3 or len(set(flags)) == 1:
        return {"ai_flags": flags[0]}
    usual = max(flags, key=flags.count)
    return {"ai_flags": usual, "ai_flags_by_starter": {
        s: f for s, f in zip(("Treecko", "Torchic", "Mudkip"), flags) if f != usual}}


BOSSES = {
    "frlg": {
        "Rival - Oak's Lab": by_starter("RIVAL_OAKS_LAB"), "Rival - Route 22": by_starter("RIVAL_ROUTE22_EARLY"),
        "Brock": ["LEADER_BROCK"], "Rival - Cerulean City": by_starter("RIVAL_CERULEAN"),
        "Misty": ["LEADER_MISTY"], "Rival - S.S. Anne": by_starter("RIVAL_SS_ANNE"),
        "Lt. Surge": ["LEADER_LT_SURGE"], "Rival - Pokemon Tower": by_starter("RIVAL_POKEMON_TOWER"),
        "Giovanni - Rocket Hideout": ["BOSS_GIOVANNI"], "Erika": ["LEADER_ERIKA"],
        "Rival - Silph Co.": by_starter("RIVAL_SILPH"), "Giovanni - Silph Co.": ["BOSS_GIOVANNI_2"],
        "Koga": ["LEADER_KOGA"], "Sabrina": ["LEADER_SABRINA"], "Blaine": ["LEADER_BLAINE"],
        "Giovanni - Viridian Gym": ["LEADER_GIOVANNI"],
        "Rival - Route 22 Rematch": by_starter("RIVAL_ROUTE22_LATE"), "Lorelei": ["ELITE_FOUR_LORELEI"],
        "Bruno": ["ELITE_FOUR_BRUNO"], "Agatha": ["ELITE_FOUR_AGATHA"], "Lance": ["ELITE_FOUR_LANCE"],
        "Champion": by_starter("CHAMPION_FIRST"),
    },
    "emerald": {
        "May - Route 103": may("ROUTE_103"), "Roxanne": ["ROXANNE_1"], "May - Rustboro city": may("RUSTBORO"),
        "Brawly": ["BRAWLY_1"], "May - Rout 110": may("ROUTE_110"), "Wally - Mauville City": ["WALLY_MAUVILLE"],
        "Wattson": ["WATTSON_1"], "Tabitha - Mt. Chimney": ["TABITHA_MT_CHIMNEY"],
        "Maxie - Mt. Chimney": ["MAXIE_MT_CHIMNEY"], "Flannery": ["FLANNERY_1"],
        "Norman": ["NORMAN_1"], "Shelly - Weather Institute": ["SHELLY_WEATHER_INSTITUTE"],
        "May - Rout 119": may("ROUTE_119"), "Winona": ["WINONA_1"],
        "Tabitha - Team Magma Hideout": ["TABITHA_MAGMA_HIDEOUT"], "Maxie": ["MAXIE_MAGMA_HIDEOUT"],
        "May - Lilycove": may("LILYCOVE"), "Matt": ["MATT"], "Tate & Liza": ["TATE_AND_LIZA_1"],
        "Maxie & Tabitha": ["MAXIE_MOSSDEEP", "TABITHA_MOSSDEEP"],
        "Shelly - Seafloor Cavern": ["SHELLY_SEAFLOOR_CAVERN"], "Archie": ["ARCHIE"], "Juan": ["JUAN_1"],
        "Wally - Victory Road": ["WALLY_VR_1"], "Sidney": ["SIDNEY"], "Phoebe": ["PHOEBE"],
        "Glacia": ["GLACIA"], "Drake": ["DRAKE"], "Wallace": ["WALLACE"], "Steven": ["STEVEN"],
    },
    "crystal": {
        "Silver - Cherrygrove city": ["Rival1 1", "Rival1 2", "Rival1 3"], "Falkner": ["Falkner 1"],
        "Bugsy": ["Bugsy 1"], "Silver - Azalea Town": ["Rival1 4", "Rival1 5", "Rival1 6"],
        "Whitney": ["Whitney 1"], "Silver - Burned tower": ["Rival1 7", "Rival1 8", "Rival1 9"],
        "Morty": ["Morty 1"], "Eusine": ["Mysticalman 1"], "Chuck": ["Chuck 1"], "Jasmine": ["Jasmine 1"],
        "Executive Petrel - Rocket Hideout": ["ExecutiveM 4"], "Executive Ariana & Grunt": ["ExecutiveF 2"],
        "Pryce": ["Pryce 1"], "Silver - Goldenrod tunnel": ["Rival1 10", "Rival1 11", "Rival1 12"],
        "Executive Petrel - Goldenrod Radio Tower": ["ExecutiveM 3"], "Executive Proton": ["ExecutiveM 2"],
        "Executive Ariana": ["ExecutiveF 1"], "Executive Archer": ["ExecutiveM 1"], "Clair": ["Clair 1"],
        "Silver - Victory road": ["Rival1 13", "Rival1 14", "Rival1 15"], "Will": ["Will 1"],
        "Koga": ["Koga 1"], "Bruno": ["Bruno 1"], "Karen": ["Karen 1"], "Lance": ["Champion 1"],
        "Lt. Surge": ["LtSurge 1"], "Sabrina": ["Sabrina 1"], "Erika": ["Erika 1"], "Misty": ["Misty 1"],
        "Janine": ["Janine 1"], "Brock": ["Brock 1"], "Silver - Mt Moon": ["Rival2 1", "Rival2 2", "Rival2 3"],
        "Blaine": ["Blaine 1"], "Blue": ["Blue 1"], "Red": ["Red 1"],
    },
    "platinum": {
        "Barry - Route 201": barry("ROUTE_201"), "Barry - Route 203": barry("ROUTE_203"),
        "Roark": ["LEADER_ROARK"], "Mars - valley windworks post": ["COMMANDER_MARS_VALLEY_WINDWORKS"],
        "Gardenia": ["LEADER_GARDENIA"], "Jupiter": ["COMMANDER_JUPITER_TEAM_GALACTIC_ETERNA_BUILDING"],
        "Fantina": ["LEADER_FANTINA"], "Barry - Hearthome City": barry("ROUTE_209"),
        "Maylene": ["LEADER_MAYLENE"], "Barry - Pastoria City": barry("PASTORIA_CITY"),
        "Crasher Wake": ["LEADER_WAKE"], "Cyrus - Celestic Town": ["GALACTIC_BOSS_CYRUS_CELESTIC_TOWN_RUINS"],
        "Barry - Canalave City": barry("CANALAVE_CITY"), "Byron": ["LEADER_BYRON"],
        "Saturn - Vallor Cavern": ["COMMANDER_SATURN_VALOR_CAVERN"],
        "Mars - Lake Verity": ["COMMANDER_MARS_LAKE_VERITY"], "Candice": ["LEADER_CANDICE"],
        "Cyrus - Galactic Headquarters": ["GALACTIC_BOSS_CYRUS_GALACTIC_HQ"],
        "Saturn - Galactic HQ": ["COMMANDER_SATURN_GALACTIC_HQ"],
        "Mars & Jupiter": ["COMMANDER_MARS_SPEAR_PILLAR", "COMMANDER_JUPITER_SPEAR_PILLAR"],
        "Cyrus - Distortion World": ["GALACTIC_BOSS_CYRUS_DISTORTION_WORLD"], "Volkner": ["LEADER_VOLKNER"],
        "Barry - Victory Road": barry("POKEMON_LEAGUE"), "Aaron": ["ELITE_FOUR_AARON"],
        "Bertha": ["ELITE_FOUR_BERTHA"], "Flint": ["ELITE_FOUR_FLINT"], "Lucian": ["ELITE_FOUR_LUCIAN"],
        "Cynthia": ["CHAMPION_CYNTHIA"],
    },
    "dp": {  # the rival is called Cedric in the data
        "Barry - Route 203": numbered("CEDRIC", 247, 248, 249), "Roark": ["ROARK 246"],
        "Mars - valley windworks post": ["MARS 295"], "Gardenia": ["GARDENIA 315"], "Jupiter": ["JUPITER 406"],
        "Barry - Hearthome City": numbered("CEDRIC", 470, 471, 472), "Maylene": ["MAYLENE 317"],
        "Crasher Wake": ["WAKE 316"], "Barry - Pastoria City": numbered("CEDRIC", 473, 474, 475),
        "Fantina": ["FANTINA 318"], "Barry - Canalave City": numbered("CEDRIC", 476, 477, 478),
        "Byron": ["BYRON 250"], "Saturn - Vallor Cavern": ["SATURN 408"], "Mars - Lake Verity": ["MARS 405"],
        "Candice": ["CANDICE 319"], "Cyrus - Galactic Headquarters": ["CYRUS 403"],
        "Saturn - Galactic HQ": ["SATURN 409"], "Mars & Jupiter": ["MARS 528", "JUPITER 407"],
        "Cyrus - Spear Pillar": ["CYRUS 404"], "Volkner": ["VOLKNER 320"],
        "Barry - Victory Road": numbered("CEDRIC", 479, 480, 481), "Aaron": ["AARON 261"], "Bertha": ["BERTHA 262"],
        "Flint": ["FLINT 263"], "Lucian": ["LUCIAN 264"], "Cynthia": ["CYNTHIA 267"],
    },
    "hgss": {
        # Silver's teams by the player's starter: Chikorita, Cyndaquil, Totodile
        "Silver - Cherrygrove City": silver(2, 3, 265), "Elder Li": ["LI 290"], "Falkner": ["FALKNER 20"],
        "Executive Proton - Slowpoke Well": ["PROTON 486"], "Bugsy": ["BUGSY 21"],
        "Silver - Exit to Ilex Forest": silver(266, 269, 1), "Whitney": ["WHITNEY 30"],
        "Silver - Burned tower": silver(267, 270, 263), "Morty": ["MORTY 31"], "Eusine": ["EUSINE 498"],
        "Chuck": ["CHUCK 34"], "Jasmine": ["JASMINE 33"], "Executive Petrel - Rocket Hideout": ["PETREL 488"],
        "Executive Ariana & Grunt": ["ARIANA 479", "GRUNT 499"], "Pryce": ["PRYCE 32"],
        "Silver - Goldenrod tunnel": silver(289, 271, 288),
        "Executive Petrel - Goldenrod Radio Tower": ["PETREL 487"],
        "Executive Proton - Goldenrod Radio Tower": ["PROTON 706"], "Executive Ariana": ["ARIANA 478"],
        "Executive Archer": ["ARCHER 485"], "Clair": ["CLAIR 35"],
        "Kimono Girls": ["ZUKI 162", "NAOKO 160", "MIKI 164", "SAYO 161", "KUNI 163"],
        "Silver - Victory road": silver(268, 272, 264), "Will": ["WILL 245"], "Koga": ["KOGA 247"],
        "Bruno": ["BRUNO 418"], "Karen": ["KAREN 246"], "Lance": ["LANCE 244"], "Lt. Surge": ["LT. SURGE 255"],
        "Sabrina": ["SABRINA 258"], "Erika": ["ERIKA 256"], "Janine": ["JANINE 257"], "Misty": ["MISTY 254"],
        "Brock": ["BROCK 253"], "Silver - Mt Moon": silver(286, 287, 285), "Blaine": ["BLAINE 259"],
        "Blue": ["BLUE 261"], "Red": ["RED 260"],
    },
    "bw": {  # by the player's starter: Snivy, Tepig, Oshawott
        "Bianca - Nuvema Town": numbered("BIANCA", 59, 60, 61), "Cheren - Nuvema Town": numbered("CHEREN", 53, 54, 55),
        "N - Accumula Town": ["N 64"], "Bianca - Route 2": numbered("BIANCA", 498, 499, 500),
        "Cheren - Striaton City": numbered("CHEREN", 287, 288, 289),
        "Chili, Cress or Cilan": ["CHILI 11", "CRESS 13", "CILAN 12"],
        "Cheren - Route 3": numbered("CHEREN", 56, 57, 58), "N - Nacrene City": ["N 65"], "Lenora": ["LENORA 21"],
        "Burgh": ["BURGH 22"], "Bianca - Castelia City": numbered("BIANCA", 507, 508, 509),
        "Cheren - Route 4": numbered("CHEREN", 403, 404, 405), "N - Nimbasa City": ["N 89"], "Elesa": ["ELESA 23"],
        "Cheren - Route 5": numbered("CHEREN", 90, 91, 92), "Clay": ["CLAY 24"],
        "Bianca - Driftveil City": numbered("BIANCA", 491, 492, 493), "N - Chargestone Cave": ["N 218"],
        "Skyla": ["SKYLA 25"], "Cheren - Twist Mountain": numbered("CHEREN", 539, 540, 541), "Brycen": ["BRYCEN 131"],
        "Bianca - Route 8": numbered("BIANCA", 494, 495, 496), "Drayden or Iris": ["DRAYDEN 133"],
        "Cheren - Route 10": numbered("CHEREN", 588, 589, 590), "Shauntal": ["SHAUNTAL 228"],
        "Grimsley": ["GRIMSLEY 230"], "Caitlin": ["CAITLIN 231"], "Marshal": ["MARSHAL 229"],
        "N": ["N 587", "N 586"], "Ghetsis": ["GHETSIS 232"], "Bianca - Nuvema Town (postgame)": numbered("BIANCA", 594, 595, 596),
        "Cheren - Victory Road (postgame)": numbered("CHEREN", 591, 592, 593), "Shauntal (rematch)": ["SHAUNTAL 563"],
        "Grimsley (rematch)": ["GRIMSLEY 565"], "Caitlin (rematch)": ["CAITLIN 566"],
        "Marshal (rematch)": ["MARSHAL 564"], "Alder": ["ALDER 407"], "Cynthia": ["CYNTHIA 567"],
        "Morimoto": ["MORIMOTO 542"],
    },
}


class Audit:
    def __init__(self, src, game):
        self.src, self.game, self.count = src, game, Counter()

    def data(self, name):
        path = DATA / self.game / f"{name}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def say(self, kind, *text):
        self.count[kind] += 1
        print(f"{self.game} {kind}:", *text)

    def keys(self, kind, mine, real):
        if set(mine) - set(real):
            self.say(kind, "not in the game:", sorted(set(mine) - set(real)))
        if set(real) - set(mine):
            self.say(kind, "missing:", sorted(set(real) - set(mine)))
        return sorted(set(mine) & set(real))

    def species(self):
        real = self.src.species()
        mine = {norm(k): v for k, v in self.data("species").items()}
        for sp in self.keys("species", mine, {k for k in real if k in mine or not k.startswith("old")}):
            m, r = mine[sp], real[sp]
            stats = [m["base_stats"][k] for k in ("hp", "atk", "def", "spa", "spd", "spe")]
            if stats != r["stats"]:
                self.say("species", sp, "stats", stats, "->", r["stats"])
            if sorted(map(norm, m["types"])) != r["types"]:
                self.say("species", sp, "types", m["types"], "->", r["types"])
            if self.game != "crystal" and [norm(a) for a in m["abilities"]] != r["abilities"]:
                self.say("species", sp, "abilities", m["abilities"], "->", r["abilities"])
        for name, field in (("catch_rates", "catch"), ("base_exp", "exp")):
            for sp, value in self.data(name).items():
                if real[norm(sp)][field] != value:
                    self.say(name, sp, value, "->", real[norm(sp)][field])
        for rate, mons in self.data("growth_rates").items():
            for sp in mons if isinstance(mons, list) else ():
                if real[norm(sp)]["growth"] != norm(rate):
                    self.say("growth", sp, rate, "->", real[norm(sp)]["growth"])

    def moves(self):
        real = self.src.moves()
        mine = {norm(k): v for k, v in self.data("moves").items()}
        real.pop("none", None)
        mine = {k: v for k, v in mine.items() if not (k.startswith("hiddenpower") and k != "hiddenpower")}
        for mv in self.keys("moves", mine, real):
            for field in ("type", "power", "accuracy", "pp"):
                m, r = mine[mv].get(field), real[mv][field]
                if (mv, field) == ("curse", "type") or (field == "power" and r == 1):
                    continue  # no type, and damage that does not come from the power
                m = norm(m) if field == "type" else (m or 0)
                if m != r:
                    self.say("moves", mv, field, m, "->", r, f"({real[mv]['effect']})")

    def learnsets(self):
        real = self.src.learnsets
        mine = {norm(k): [(lv, norm(mv)) for lv, mv in v] for k, v in self.data("learnsets").items()}
        for sp in self.keys("learnsets", mine, {k for k in real if k in mine}):
            wrong, lost = Counter(mine[sp]) - Counter(real[sp]), Counter(real[sp]) - Counter(mine[sp])
            if wrong or lost:
                self.say("learnsets", sp, "wrong", sorted(wrong), "missing", sorted(lost))

    def evolutions(self):
        real = {k: v for k, v in self.src.evolutions().items() if v}
        mine = {norm(k): v for k, v in self.data("evolutions").items()}
        for sp in self.keys("evolutions", mine, real):
            entry = mine[sp]
            options = entry if isinstance(entry, list) else [entry]
            targets = set()
            for e in options:
                to = e["evolves_to"]
                targets |= {norm(t if isinstance(t, str) else t.get("evolves_to", t.get("species", "")))
                            for t in (to if isinstance(to, list) else [to])}
            if targets != {t for *_, t in real[sp]}:
                self.say("evolutions", sp, json.dumps(entry)[:160], "->", real[sp])
            for e in options:
                levels = [int(p) for m, p, t in real[sp] if m.startswith(("level", "stat")) and p.split()[0].isdigit()]
                if e.get("level") and levels and e["level"] not in levels:
                    self.say("evolutions", sp, "level", e["level"], "->", levels)
                if e.get("level") and not levels and sp != "tyrogue":
                    self.say("evolutions", sp, "has level", e["level"], "->", real[sp])

    def machines(self):
        real = self.src.tms()
        mine = {k.split(" ")[0]: norm(v["move"]) for k, v in self.data("tms").items()}
        real = {k: v for k, v in real.items() if k in mine or (self.game, k) != ("frlg", "HM08")}  # unused
        for key in self.keys("tms", mine, real):
            if mine[key] != real[key]:
                self.say("tms", key, mine[key], "->", real[key])
        for name, table in (("tm_compat", self.src.tm_compat()), ("pret_tutor_compat", self.src.tutor_compat())):
            for sp, moves in self.data(name).items():
                m, r = {norm(x) for x in moves}, table.get(norm(sp), set())
                if self.game == "crystal":
                    r = r - {norm(t["move"]) for t in self.data("move_tutors")}
                    m = m - {norm(t["move"]) for t in self.data("move_tutors")}
                if m != r:
                    self.say(name, sp, "wrong", sorted(m - r), "missing", sorted(r - m))
            have = {norm(sp) for sp in self.data(name)}
            empty = [sp for sp, r in table.items() if r and sp not in have and not sp.startswith("old")]
            if have and empty:
                self.say(name, "species without an entry:", sorted(empty))

    def bosses(self):
        trainers = self.src.trainers()
        mine = self.data("bosses")
        for boss in self.keys("bosses", mine, BOSSES[self.game]):
            ids = BOSSES[self.game][boss]
            self.boss(boss, mine[boss], [trainers[t] for t in ids])
            if "if_girl" in mine[boss]:
                self.boss(f"{boss} (Brendan)", {**mine[boss], **mine[boss]["if_girl"]},
                          [trainers[brendan(t)] for t in ids])

    def boss(self, boss, data, real):
        fields = ["species", "level", "moves", "item"] + (["iv", "nature"] if self.game != "crystal" else [])
        theirs = {tuple(self.cell(p, f) for f in fields) for t in real for p in t["party"]}
        ours = {tuple(self.cell({**p, "species": norm(p["name"])}, f) for f in fields) for p in data["pokemon"]}
        for mon in sorted(ours - theirs, key=str):
            close = [t for t in theirs - ours if t[0] == mon[0]]
            self.say("bosses", boss, "|", *mon, "->", close or "not in this team")
        for mon in sorted(theirs - ours, key=str):
            if not any(o[0] == mon[0] for o in ours - theirs):
                self.say("bosses", boss, "| missing", *mon)
        types = self.src.species()
        for p in data["pokemon"]:
            if sorted(map(norm, p.get("types", []))) != types[norm(p["name"])]["types"]:
                self.say("bosses", boss, p["name"], "types", p.get("types"))
        items = sorted(i for t in real for i in t.get("items", [])) if len({str(t.get("items")) for t in real}) > 1 \
            else sorted(real[0].get("items", []))
        if sorted(map(norm, data.get("trainer_items", []))) != items:
            self.say("bosses", boss, "bag", data.get("trainer_items"), "->", items)
        if self.game != "crystal":
            flags = ai_fields(real)
            if flags != {k: data[k] for k in ("ai_flags", "ai_flags_by_starter") if k in data}:
                self.say("bosses", boss, "ai_flags", data.get("ai_flags"), "->", flags)
        elif data.get("dvs") != real[0]["dvs"] or data.get("ai_layers") != real[0]["flags"]:
            self.say("bosses", boss, "dvs or AI", data.get("dvs"), "->", real[0]["dvs"], real[0]["flags"])
        top = max(p["level"] for t in real for p in t["party"])
        # S.S. Anne keeps Lt. Surge's cap: he is the next fight
        if data["level_cap"] != top and boss != "Rival - S.S. Anne":
            self.say("bosses", boss, "level_cap", data["level_cap"], "->", top)

    @staticmethod
    def cell(mon, field):
        if field == "moves":
            return " ".join(sorted(norm(m) for m in mon["moves"]))
        return norm(mon.get("item") or "") if field == "item" else mon.get(field)

    def run(self):
        for part in (self.bosses, self.species, self.moves, self.learnsets, self.evolutions, self.machines):
            part()
        print(f"== {self.game}: {dict(self.count) or 'no differences'}")


if __name__ == "__main__":
    for name in sys.argv[2:] or ("frlg", "emerald", "crystal"):
        Audit(load(sys.argv[1], name), name).run()
