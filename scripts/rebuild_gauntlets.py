"""Rewrites the trainers of each section in data/<game>/gauntlets.json from pret's maps.

Usage: python scripts/rebuild_gauntlets.py PRET_DIR [frlg|crystal ...]
Section names, badge requirements and notes are kept; bosses are left out.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_game_data import BOSSES  # noqa: E402
from pret_sources import load, norm  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "data"
MAPS = {
    "frlg": {
        "viridian-forest": "ViridianForest", "pewter-gym": "PewterCity_Gym", "route-3": "Route3",
        "mt-moon": "MtMoon_*", "route-24-25": "Route24 Route25", "cerulean-gym": "CeruleanCity_Gym",
        "route-6": "Route6", "ss-anne": "SSAnne_*", "vermilion-gym": "VermilionCity_Gym",
        "route-9-rock-tunnel": "Route9 Route10 RockTunnel_1F RockTunnel_B1F", "pokemon-tower": "PokemonTower_*",
        "route-8": "Route8", "rocket-hideout": "RocketHideout_*", "celadon-gym": "CeladonCity_Gym",
        "routes-12-15": "Route12 Route13 Route14 Route15", "cycling-road": "Route16 Route17 Route18",
        "koga-gym": "FuchsiaCity_Gym",
        "silph-co": " ".join(f"SilphCo_{n}F" for n in range(1, 12)), "fighting-dojo": "SaffronCity_Dojo",
        "sabrina-gym": "SaffronCity_Gym", "routes-19-20": "Route19 Route20", "pokemon-mansion": "PokemonMansion_*",
        "blaine-gym": "CinnabarIsland_Gym", "giovanni-gym": "ViridianCity_Gym", "victory-road": "VictoryRoad_*"},
    "crystal": {
        "sprout-tower": "SproutTower1F SproutTower2F SproutTower3F", "falkner-gym": "VioletGym",
        "route-32": "Route32", "bugsy-gym": "AzaleaGym", "ilex-forest": "IlexForest", "whitney-gym": "GoldenrodGym",
        "morty-gym": "EcruteakGym", "chuck-gym": "CianwoodGym", "jasmine-gym": "OlivineGym",
        "pryce-gym": "MahoganyGym", "rocket-hideout": "TeamRocketBaseB1F TeamRocketBaseB2F TeamRocketBaseB3F",
        "radio-tower": "RadioTower1F RadioTower2F RadioTower3F RadioTower4F RadioTower5F "
                       "GoldenrodUndergroundSwitchRoomEntrances GoldenrodUndergroundWarehouse",
        "clair-gym": "BlackthornGym1F BlackthornGym2F", "routes-26-27": "Route27 Route26"},
}
CLASSES = {"cooltrainerm": "Cooltrainer", "cooltrainerf": "Cooltrainer", "pokefanm": "Pokefan", "pokefanf": "Pokefan",
           "gruntm": "Rocket Grunt", "gruntf": "Rocket Grunt", "swimmerm": "Swimmer", "swimmerf": "Swimmer",
           "blackbeltt": "Black Belt", "psychict": "Psychic", "executivem": "Executive", "executivef": "Executive"}


def places(folder, patterns):
    for pattern in patterns.split():
        yield from sorted(folder.glob(pattern))


def frlg(root, src):
    trainers = src.trainers()
    everything = "".join(p.read_text(encoding="utf-8") for p in (src.dir.parent.parent / "data/scripts").glob("*.inc"))
    maps = src.dir.parent.parent / "data/maps"
    for key, patterns in MAPS["frlg"].items():
        out = []
        for folder in places(maps, patterns):
            text = (folder / "scripts.inc").read_text(encoding="utf-8") if (folder / "scripts.inc").exists() else ""
            text += "\n".join(re.findall(rf"^{folder.name}_EventScript_\w+::.*?(?=^\w+::|\Z)", everything, re.M | re.S))
            for name in dict.fromkeys(re.findall(r"trainerbattle_(?:single|double|no_intro) TRAINER_(\w+)", text)):
                title = re.sub(r"_\d+$", "", name).replace("_FEMALE", "").replace("_MALE", "")
                out.append((name, title.replace("_", " ").title(), trainers[name]["party"]))
        yield key, out


def crystal(root, src):
    order, group = {}, None
    for word, name in re.findall(r"^\s*(trainerclass|const) (\w+)", src.text("constants/trainer_constants.asm"), re.M):
        if word == "trainerclass":
            group, count = norm(name), 0
        elif group:
            count += 1
            order[name] = (group, count)
    trainers = {(norm(k.rsplit(" ", 1)[0]), int(k.rsplit(" ", 1)[1])): (k, t) for k, t in src.trainers().items()}
    for key, patterns in MAPS["crystal"].items():
        out = []
        for path in places(src.dir / "maps", patterns.replace(" ", ".asm ") + ".asm"):
            for cls, name in re.findall(r"^\s*trainer (\w+), (\w+)", path.read_text(encoding="utf-8"), re.M):
                at, number = order[name]
                # BLACKBELT_T and PSYCHIC_T are the groups Blackbelt and Psychic
                ident, trainer = trainers.get((at, number)) or trainers.get((at[:-1], number)) or (None, None)
                if not trainer:
                    print("no party for", cls, name)
                    continue
                label = CLASSES.get(norm(cls), cls.replace("_", " ").title())
                who = trainer["name"].title()
                out.append((ident, label if "Grunt" in label else f"{label} {who}", trainer["party"]))
        yield key, out


def main():
    root, *games = sys.argv[1:]
    for game in games or list(MAPS):
        path = DATA / game / "gauntlets.json"
        raw = path.read_bytes()
        sections = json.loads(raw)
        species = {norm(k): k for k in json.loads((DATA / game / "species.json").read_text(encoding="utf-8"))}
        bosses = {i for ids in BOSSES[game].values() for i in ids}
        for key, rows in {"frlg": frlg, "crystal": crystal}[game](root, load(root, game)):
            seen, titles = set(), set()
            sections[key]["trainers"] = [
                [title, [[species[m["species"]], m["level"]] for m in party]]
                for ident, title, party in rows
                if party and ident not in bosses and not (ident in seen or seen.add(ident))
                and ("Grunt" in title or not (title in titles or titles.add(title)))]
        text = json.dumps(sections, indent=2, ensure_ascii=False) + ("\n" if raw.endswith(b"\n") else "")
        path.write_bytes((text.replace("\n", "\r\n") if b"\r\n" in raw else text).encode("utf-8"))


if __name__ == "__main__":
    main()
