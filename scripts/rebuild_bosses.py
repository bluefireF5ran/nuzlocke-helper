"""Rewrites data/<game>/bosses.json teams from the pret decompilations.

Teams, order, levels, moves, items, IVs/DVs, natures, abilities, trainer bags
and AI flags. Boss names, level caps, strategy notes and any other field stay.

Usage: python scripts/rebuild_bosses.py PRET_DIR [game ...]
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_game_data import BOSSES, ai_fields, brendan  # noqa: E402
from pret_sources import load, norm  # noqa: E402
from rebuild_base_data import read, write  # noqa: E402

# Label of each rival team, in the order used by BOSSES
VARIANTS = {
    "frlg": [f"Rival starter: {s}" for s in ("Squirtle", "Bulbasaur", "Charmander")],
    "emerald": [f"If player chose {s}" for s in ("Treecko", "Torchic", "Mudkip")],
    # Silver's teams come as Meganium's, Typhlosion's and Feraligatr's line
    "crystal": [f"If player chose {s}" for s in ("Totodile", "Chikorita", "Cyndaquil")],
    "platinum": [f"If player chose {s}" for s in ("Turtwig", "Chimchar", "Piplup")],
    "dp": [f"If player chose {s}" for s in ("Turtwig", "Chimchar", "Piplup")],
    "hgss": [f"If player chose {s}" for s in ("Chikorita", "Cyndaquil", "Totodile")],
    "bw": [f"If player chose {s}" for s in ("Snivy", "Tepig", "Oshawott")],
}
# Several trainers in one fight; Lance and the Kimono Girls' player stand alone in the app
TOGETHER = {"Maxie & Tabitha", "Mars & Jupiter", "Executive Ariana & Grunt", "Kimono Girls"}
# {boss: (partner, his teams in the order of the starters)}
PARTNERS = {
    "Mars & Jupiter": ("Barry", [f"RIVAL_SPEAR_PILLAR_{s}" for s in ("TURTWIG", "CHIMCHAR", "PIPLUP")]),
    "Executive Ariana & Grunt": ("Lance", ["LANCE 675"]),
}
BY_VERSION = {"N": ("black", "white")}  # {boss: the version of each team}
DP_BARRY = ["CEDRIC 607", "CEDRIC 619", "CEDRIC 620"]  # at the Spear Pillar
NEW = {"platinum": {"Cyrus - Celestic Town": "Barry - Canalave City"}}  # {boss: the next one}
ITEM_NAMES = {"fullrestore": "Full Restore", "hyperpotion": "Hyper Potion", "superpotion": "Super Potion",
              "maxpotion": "Max Potion", "fullheal": "Full Heal", "potion": "Potion", "direhit": "Dire Hit"}


def merge(teams):
    """[(mon, variant or None)] so that every filtered team keeps its own order."""
    if len(teams) == 1:
        return [(m, None) for m in teams[0]]
    shared = [m for m in teams[0] if all(m in t for t in teams)]
    if any([m for m in t if m in shared] != shared for t in teams):
        shared = []
    out, rest = [], [list(t) for t in teams]
    for anchor in shared + [None]:
        for i, team in enumerate(rest):
            cut = team.index(anchor) if anchor else len(team)
            out += [(m, i) for m in team[:cut]]
            rest[i] = team[cut + 1:]
        if anchor:
            out.append((anchor, None))
    return out


def main(root, game):
    src, bosses = load(root, game), read(game, "bosses")
    trainers, base = src.trainers(), src.species()
    species, moves, items = read(game, "species"), read(game, "moves"), read(game, "items")
    gen4 = game in ("platinum", "hgss", "dp", "bw")
    names, move_names = {norm(k): k for k in species}, {norm(k): k for k in moves}
    held = {norm(p["item"]): p["item"] for b in bosses.values() for p in b["pokemon"] if p.get("item")}

    known = src.items() if gen4 else {}

    def fill(boss, ids, data):
        teams = [trainers[t]["party"] for t in ids]
        together = game != "crystal" and boss in TOGETHER
        merged = [(m, None) for t in teams for m in t] if together else merge(teams)
        team = []
        for mon, variant in merged:
            name = names[mon["species"]]
            entry = {"name": name, "level": mon["level"], "types": species[name]["types"],
                     "moves": [move_names[m] for m in mon["moves"]]}
            if game != "crystal":
                # Bit 0 of a trainer mon's personality is always 0 but for some in HeartGold
                abilities = species[name]["abilities"]
                entry["ability"] = next((a for a in abilities if norm(a) == mon.get("ability")), None) \
                    or abilities[min(mon.get("ability_slot", 0), len(abilities) - 1)]
                entry["nature"] = mon["nature"]
                entry["iv"] = mon["iv"]
            if "gender" in mon:
                entry["gender"] = mon["gender"]
            if mon["item"]:
                entry["item"] = known[mon["item"]]["name"] if known else (
                    held.get(mon["item"]) or items_name(items, mon["item"]))
            if variant is not None and boss in BY_VERSION:
                entry["version"] = BY_VERSION[boss][variant]
            elif variant is not None:
                entry["notes"] = VARIANTS[game][variant]
            team.append(entry)
        data["pokemon"] = team
        first = trainers[ids[0]]
        if gen4 and len(ids) == 2:
            data["first_trainer_mons"] = len(teams[0])
        data["trainer_items"] = [ITEM_NAMES[i] for i in first["items"]]
        if game == "crystal":
            data["dvs"], data["ai_layers"] = first["dvs"], first["flags"]
            data["ai_behaviour"] = first["behaviour"]
        else:
            data.pop("ai_flags_by_starter", None)
            data.update(ai_fields([trainers[t] for t in ids]))
            data["doubles"] = first["double"] or together and len(ids) == 2
        return data

    if game == "bw":  # in the order of the story
        bosses = {boss: bosses.get(boss, {}) for boss in BOSSES[game]}
    for boss, after in NEW.get(game, {}).items():
        if boss not in bosses:
            rows = list(bosses.items())
            rows.insert(list(bosses).index(after), (boss, {}))
            bosses = dict(rows)
    for boss, ids in BOSSES[game].items():
        data = fill(boss, ids, bosses[boss])
        data["level_cap"] = max(m["level"] for m in data["pokemon"]) if gen4 else data["level_cap"]
        if gen4 and boss in PARTNERS:
            partner, teams = PARTNERS[boss]
            teams = DP_BARRY if game == "dp" else teams
            data["partner"] = {"name": partner, "pokemon": fill(partner, teams, {})["pokemon"]}
            data["team_size"] = 6
        if boss.startswith("May"):
            team = fill(boss, [brendan(t) for t in ids], {})
            bosses[boss]["if_girl"] = {k: team[k] for k in team if k.startswith("ai_") or k == "pokemon"}
    write(game, "bosses", bosses)


def items_name(items, key):
    text = str(items)
    found = [m for m in re.findall(r"'([A-Z][\w' .-]+)'", text) if norm(m) == key]
    return found[0] if found else key.title()


if __name__ == "__main__":
    for g in sys.argv[2:] or BOSSES:
        main(sys.argv[1], g)
