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
}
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
    names, move_names = {norm(k): k for k in species}, {norm(k): k for k in moves}
    held = {norm(p["item"]): p["item"] for b in bosses.values() for p in b["pokemon"] if p.get("item")}

    def fill(boss, ids, data):
        teams = [trainers[t]["party"] for t in ids]
        together = boss in ("Maxie & Tabitha",)
        merged = [(m, None) for t in teams for m in t] if together else merge(teams)
        team = []
        for mon, variant in merged:
            name = names[mon["species"]]
            entry = {"name": name, "level": mon["level"], "types": species[name]["types"],
                     "moves": [move_names[m] for m in mon["moves"]]}
            if game != "crystal":
                # Bit 0 of a trainer mon's personality is always 0: first ability
                entry["ability"] = species[name]["abilities"][0]
                entry["nature"] = mon["nature"]
                entry["iv"] = mon["iv"]
            if mon["item"]:
                entry["item"] = held.get(mon["item"]) or items_name(items, mon["item"])
            if variant is not None:
                entry["notes"] = VARIANTS[game][variant]
            team.append(entry)
        data["pokemon"] = team
        first = trainers[ids[0]]
        data["trainer_items"] = [ITEM_NAMES[i] for i in first["items"]]
        if game == "crystal":
            data["dvs"], data["ai_layers"] = first["dvs"], first["flags"]
            data["ai_behaviour"] = first["behaviour"]
        else:
            data.pop("ai_flags_by_starter", None)
            data.update(ai_fields([trainers[t] for t in ids]))
            data["doubles"] = first["double"] or together
        return data

    for boss, ids in BOSSES[game].items():
        fill(boss, ids, bosses[boss])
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
