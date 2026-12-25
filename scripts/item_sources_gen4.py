"""List every place where Diamond/Pearl, Platinum and HeartGold/SoulSilver give an item, from the pret decompilations.

Prints {item: [[location, how, map], ...]} as JSON. "how" is one of: ground, hidden, gift
(a character or an event), shop, prize (Game Corner), bp (Battle Points), athlete (Pokeathlon).

Usage: python scripts/item_sources_gen4.py SOURCE_DIR dp|platinum|hgss
SOURCE_DIR holds pokediamond, pokeplatinum and pokeheartgold.
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from pret_dp import Maps
from rebuild_encounters_gen4 import hgss_places, read

# Commands that ask for an item, take it away or only name it
NOT_GIVEN = ("CheckItem", "HasItem", "TakeItem", "RemoveItem", "GetItemQuantity", "BufferItem", "GoToIfEq", "GoToIfNe",
             "GoToIfLt", "GoToIfGe", "CallIf",
             "CheckParty", "Compare", "Case", "AddVar", "SetObject", "BufferTMHM", "//")


def constants(path):
    text = Path(path).read_text(encoding="utf-8")
    out = {}
    for name, number in re.findall(r"#define (ITEM_\w+)\s+(\d+)\b", text):
        out.setdefault(int(number), name)  # the constants that repeat a number come later
    return out


def given(text):
    """Item constants a script hands over."""
    return {m for line in text.splitlines() if not line.strip().startswith(NOT_GIVEN)
            for m in re.findall(r"\bITEM_(?!NONE)\w+", line)}


def blocks(text):
    return dict(re.findall(r"^(\w+):{1,2}\n(.*?)(?=^\w+:|\Z)", text, re.M | re.S))


def platinum(src):
    names = {m["id"]: m["en_US"] for m in read(src / "res/text/location_names.json")["messages"]}
    balls = {label: given(body) for label, body in
             blocks((src / "res/field/scripts/visible_items.s").read_text(encoding="utf-8")).items()}
    hidden = {flag: item for item, flag in re.findall(
        r"HIDDEN_ITEM_ENTRY\((ITEM_\w+),.*?(FLAG_\w+)\)",
        (src / "include/data/field/hidden_items.h").read_text(encoding="utf-8"))}
    for folder in sorted((src / "res/field/maps").iterdir()):
        if folder.name.startswith("unused") or not (folder / "header.json").exists():
            continue
        place = names.get(read(folder / "header.json")["locationName"], "?")
        events = (folder / "events.json").read_text(encoding="utf-8") if (folder / "events.json").exists() else ""
        for label in set(re.findall(r'"(VisibleItems_\w+)"', events)):
            for item in balls.get(label, ()):
                yield item, place, "ground", folder.name
        for flag in set(re.findall(r"FLAG_OBTAINED_HIDDEN_\w+", events)):
            if flag in hidden:
                yield hidden[flag], place, "hidden", folder.name
        if (folder / "scripts.s").exists():
            for item in given((folder / "scripts.s").read_text(encoding="utf-8")):
                yield item, place, "gift", folder.name
    marts = (src / "include/data/mart_items.h").read_text(encoding="utf-8")
    for shop, body in re.findall(r"const u16 (\w+)\[\] = \{(.*?)\};", marts, re.S):
        for item in re.findall(r"ITEM_\w+", body):
            if item != "ITEM_END":
                yield item, shop, "shop", shop
    for item in re.findall(r"\{ (ITEM_\w+), \d+ \}",
                           (src / "src/scrcmd_game_corner_prize.c").read_text(encoding="utf-8")):
        yield item, "Veilstone City", "prize", "game_corner"
    menu = (src / "src/overlay007/shop_menu.c").read_text(encoding="utf-8")
    for item, price in re.findall(r"\{ (ITEM_\w+), (\d+) \}", menu):
        yield item, "Battle Frontier", "bp", price


def hgss(src):
    places, ids = hgss_places(src), constants(src / "include/constants/items.h")
    scripts = src / "files/fielddata/script/scr_seq"
    flat = {re.sub(r"[^a-z0-9]", "", name[5:].lower()): name for name in ids.values()}
    for path in sorted((src / "files/fielddata/eventdata/zone_event").glob("*.json")):
        code = path.stem.split("_", 1)[1]
        text = path.read_text(encoding="utf-8")
        for kind, how in (("itemball", "ground"), ("hiddenitem", "hidden")):
            for label in re.findall(rf'"std_{kind}_(\w+)"', text):
                parts = label.split("_")
                item = next((flat[n] for i in range(1, len(parts)) for j in range(len(parts), i, -1)
                             if (n := "".join(parts[i:j])) in flat), None)
                yield item or f"? {label}", places.get(code, "?"), how, code
    for path in sorted(scripts.glob("scr_seq_*.s")):
        code = path.stem.split("_", 3)[3] if path.stem.count("_") >= 3 else ""
        if code.endswith("hdr"):
            continue
        text, place = path.read_text(encoding="utf-8"), places.get(code, "?")
        for item in given(text):
            yield item, place, "gift", code or path.stem
        for item, price in re.findall(r"SetVar VAR_SPECIAL_x8004, (\d+)\n\s*SetVar VAR_SPECIAL_x8005, 1\n"
                                      r"\s*SetVar VAR_SPECIAL_x8006, (\d+)", text):
            if code.startswith("D32"):  # elsewhere it is what somebody pays for them
                yield ids[int(item)], place, "bp", f"{code} {price}"
        for item in re.findall(r"SetVar VAR_SPECIAL_x8004, (\d+)\n\s*SetVar VAR_SPECIAL_x8005, 1\n"
                               r"\s*(?:GoTo|_\w+:|CallStd std_obtain|HasSpace)", text):
            yield ids[int(item)], place, "gift", code
    marts = (src / "src/scrcmd_mart.c").read_text(encoding="utf-8")
    order = re.search(r"\*_0210FA3C\[\] = \{(.*?)\};", marts, re.S)[1]
    stock = dict(re.findall(r"const u16 (_\w+)\[\] = \{(.*?)\};", marts, re.S))
    for number, table in enumerate(re.findall(r"_020\w+", order)):
        for item in re.findall(r"ITEM_\w+", stock[table]):
            yield item, f"special mart {number}", "shop", table
    for item in set(re.findall(r"\{ (ITEM_\w+),\s*\d+\s*\}", marts.split("sPokeathlonPrize", 1)[1])):
        if "DATA_CARD" not in item:
            yield item, "Pokéathlon Dome", "athlete", "pokeathlon"


def diamond(src):
    yield from Maps(src.parent).item_places()


def sources(root, game):
    src = Path(root) / {"dp": "pokediamond", "platinum": "pokeplatinum", "hgss": "pokeheartgold"}[game]
    out = defaultdict(set)
    for item, *where in {"dp": diamond, "platinum": platinum, "hgss": hgss}[game](src):
        out[item].add(tuple(where))
    return {item: sorted(where) for item, where in sorted(out.items())}


if __name__ == "__main__":
    print(json.dumps(sources(sys.argv[1], sys.argv[2]), indent=1, ensure_ascii=False))
