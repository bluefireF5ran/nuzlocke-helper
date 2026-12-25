"""Rewrites the base data of a game from its pret decompilation, or from the ROM (Black/White).

Species (stats, types, abilities), catch rates, moves and level-up learnsets.
From Gen 4 on also growth rates, base experience and what each species learns from
machines and tutors. The display names already used in data/ are kept. Run
audit_game_data.py after.

Usage: python scripts/rebuild_base_data.py PRET_DIR (emerald|platinum|hgss|dp|bw)
For bw, PRET_DIR is the Black ROM or a folder that holds it.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pret_sources import load, norm  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
SPECIAL = {"fire", "water", "grass", "electric", "psychic", "ice", "dragon", "dark"}


def read(game, name):
    return json.loads((DATA / game / f"{name}.json").read_text(encoding="utf-8"))


def write(game, name, value):
    path = DATA / game / f"{name}.json"
    raw = path.read_bytes() if path.exists() else b"\n"
    text = json.dumps(value, indent=2, ensure_ascii=False)
    if raw.endswith(b"\n"):
        text += "\n"
    path.write_bytes((text.replace("\n", "\r\n") if b"\r\n" in raw else text).encode())


def main():
    src, game = load(sys.argv[1], sys.argv[2]), sys.argv[2]
    species, moves, learnsets = (read(game, n) for n in ("species", "moves", "learnsets"))
    ability_names = {norm(a): a for g in ("emerald", "frlg", game) for v in read(g, "species").values()
                     for a in v["abilities"]}
    real, real_moves = src.species(), src.moves()
    gen4 = game in ("platinum", "hgss", "dp", "bw")
    if game == "bw":
        ability_names.update({norm(a): a for a in src.ability_names})
    if gen4:
        moves.update({name: {"category": ""} for name in ("Destiny Bond", "Encore", "Lock-On", "Worry Seed")
                      if name not in moves})
    if game == "bw":
        have = {norm(name) for name in moves}
        moves.update({name: {"category": ""} for name in src.move_names[1:] if norm(name) not in have})
    move_names = {norm(k): k for k in moves}
    for name, entry in species.items():
        r = real[norm(name)]
        entry["types"] = sorted((t.title() for t in r["types"]),
                                key=lambda t: entry["types"].index(t) if t in entry["types"] else 9)
        entry["base_stats"] = dict(zip(("hp", "atk", "def", "spa", "spd", "spe"), r["stats"]))
        entry["abilities"] = [ability_names[a] for a in r["abilities"]]
    catch = {name: real[norm(name)]["catch"] for name in read(game, "catch_rates")}
    for name, entry in moves.items():
        r = real_moves.get(norm(name))
        if not r:
            continue  # Hidden Power by type
        entry["accuracy"], entry["pp"] = r["accuracy"], r["pp"]
        entry["type"] = "???" if r["type"] == "mystery" else r["type"].title()
        if r["power"] != 1:  # 1 marks fixed or variable damage
            entry["power"] = r["power"]
        if "category" in entry:
            entry["category"] = r["category"] if gen4 else ("Status" if r["power"] == 0 else
                                 "Special" if r["type"] in SPECIAL else "Physical")
        if "priority" in entry:
            entry["priority"] = r["priority"]
    learnsets = {name: [[lv, move_names[mv]] for lv, mv in src.learnsets[norm(name)]] for name in learnsets}
    write(game, "species", species)
    write(game, "catch_rates", catch)
    write(game, "moves", moves)
    write(game, "learnsets", learnsets)
    if gen4:
        machines, tutors = src.tm_compat(), src.tutor_compat()
        write(game, "tm_compat", {n: sorted(move_names[m] for m in machines[norm(n)])
                                  for n in species if machines[norm(n)]})
        write(game, "pret_tutor_compat", {n: sorted(move_names[m] for m in tutors[norm(n)])
                                          for n in species if tutors[norm(n)]})
        write(game, "base_exp", {n: real[norm(n)]["exp"] for n in species})
        rates = {}
        for name in species:
            rates.setdefault(real[norm(name)]["growth"], []).append(name)
        write(game, "growth_rates", {rate: mons if isinstance(mons, str) else sorted(rates[norm(rate)])
                                     for rate, mons in read(game, "growth_rates").items()})


if __name__ == "__main__":
    main()
