"""Extracts the enemy AI and the battle move data from the pret decompilations.

Writes data/<game>/battle_ai.json (Gen 3: the AI scripts as instructions;
Crystal: the move lists its AI consults) and data/crystal/battle_moves.json.

Usage: python scripts/build_ai_data.py PRET_DIR [game ...]
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from core.move_names import canonical_move  # noqa: E402
from pret_sources import load, norm  # noqa: E402

DATA = ROOT / "data"
PREFIXES = ("MOVE_", "ABILITY_", "TYPE_")
NUMBERS = {"TRUE": 1, "FALSE": 0, "ITEM_NONE": 0, "MIN_STAT_STAGE": 0, "DEFAULT_STAT_STAGE": 6, "MAX_STAT_STAGE": 12}
# Same command, different name in each game
RENAMED = {"count_alive_pokemon": "count_usable_party_mons", "get_last_used_bank_move": "get_last_used_move",
           "if_equal_": "if_equal", "if_not_equal_": "if_not_equal"}


def names(game):
    """{pret constant: name used by the app} for moves, abilities and types."""
    species = json.loads((DATA / game / "species.json").read_text(encoding="utf-8"))
    out = {}
    for sp in species.values():
        out.update({"ABILITY_" + norm(a): a for a in sp.get("abilities", [])})
        out.update({"TYPE_" + norm(t): t for t in sp["types"]})
    moves = json.loads((DATA / game / "moves.json").read_text(encoding="utf-8"))
    out.update({"MOVE_" + norm(m): canonical_move(m) for m in moves})
    return out


def scripts(text, known):
    """(entry labels, instructions, label -> position, tables) of battle_ai_scripts.s."""
    def value(token):
        token = NUMBERS.get(token, token)
        if isinstance(token, int) or re.fullmatch(r"[+-]?\d+", token):
            return int(token)
        if token == "MOVE_POWER_DISCOURAGED":  # FireRed's name for the same value
            return "MOVE_POWER_OTHER"
        for prefix in PREFIXES:
            if token.startswith(prefix):
                return known.get(prefix + norm(token[len(prefix):]), token)
        return token.replace("WEATHER_TYPE_SUNNY", "AI_WEATHER_SUN").replace(
            "WEATHER_TYPE_", "AI_WEATHER_")

    entries, code, labels, tables, current = [], [], {}, {}, []
    for line in text.splitlines():
        line = re.sub(r"@.*", "", line).strip()
        if not line or line.startswith("#"):
            continue
        label = re.fullmatch(r"(\w+)::?", line)
        if label:
            current = current if current and labels.get(current[-1]) == len(code) and current[-1] not in tables else []
            current.append(label[1])
            labels[label[1]] = len(code)
            continue
        op, _, rest = line.partition(" ") if " " in line else line.partition("\t")
        args = [a.strip() for a in rest.split(",") if a.strip()]
        if op == ".4byte":
            entries.append(args[0])
        elif op in (".byte", ".2byte"):
            tables.setdefault(current[-1], []).extend(v for v in map(value, args) if v != -1)
        elif not op.startswith("."):
            code.append([RENAMED.get(op, op), *map(value, args)])
    return entries, code, {k: v for k, v in labels.items() if k not in tables}, tables


def gen3(root, game):
    src = load(root, game)
    folder = src.dir.parent.parent
    entries, code, labels, tables = scripts((folder / "data/battle_ai_scripts.s").read_text(encoding="utf-8"),
                                            names(game))
    chart = re.search(r"gTypeEffectiveness\[\d*\] =\s*\{(.*?)\};",
                      (folder / "src/battle_main.c").read_text(encoding="utf-8"), re.S)[1]
    mult = {"NOT_EFFECTIVE": 5, "SUPER_EFFECTIVE": 20, "NO_EFFECT": 0, "NORMAL": 10}
    rows = [[a.title(), d.title(), mult[m]] for a, d, m in
            re.findall(r"TYPE_(\w+), TYPE_(\w+), TYPE_MUL_(\w+)", chart) if a not in ("FORESIGHT", "ENDTABLE")]
    items = json.loads((folder / "src/data/items.json").read_text(encoding="utf-8"))["items"] if (
        folder / "src/data/items.json").exists() else []
    held = {norm(i["english"] if "english" in i else i["itemId"][5:]): i["holdEffect"]
            for i in items if i["holdEffect"] != "HOLD_EFFECT_NONE"}
    if not held:
        for key, body in src._entries("items.h", "ITEM").items():
            effect = re.search(r"\.holdEffect = (HOLD_EFFECT_\w+)", body)
            if effect and effect[1] != "HOLD_EFFECT_NONE":
                held[key] = effect[1]
    return {"entries": entries, "code": code, "labels": labels, "tables": tables, "type_chart": rows,
            "hold_effects": held}


def crystal(root):
    src = load(root, "crystal")
    known, out = names("crystal"), {}
    for path in sorted((src.dir / "data/battle/ai").glob("*.asm")):
        text = re.sub(r";.*", "", path.read_text(encoding="utf-8"))
        label, tokens = re.search(r"(\w+):", text)[1], re.findall(r"db (\w+)", text)
        out[label] = [t if t.startswith("EFFECT_") else known["MOVE_" + norm(t)] for t in tokens]
    # The first ones that are not in the table are effects 0 and 1
    effects = re.findall(r"^\s*const (EFFECT_\w+)", src.text("constants/move_effect_constants.asm"), re.M)
    out["StatUp"] = [e for e in effects if re.fullmatch(r"EFFECT_\w+_UP(_2)?", e)]
    out["StatDown"] = [e for e in effects if re.fullmatch(r"EFFECT_\w+_DOWN(_2)?", e)]
    return out


def crystal_moves(root):
    """Crystal's moves with the effect names the simulator uses (Gen 3's)."""
    src = load(root, "crystal")
    gen3_moves = json.loads((DATA / "move_effects.json").read_text(encoding="utf-8"))["moves"]
    by_id = {norm(k): v for k, v in gen3_moves.items()}
    vocabulary = {m["effect"] for m in gen3_moves.values()}
    high_crit = {norm(m) for m in re.findall(r"db (\w+)", src.text("data/moves/critical_hit_moves.asm"))}
    priority = {e: int(n) - 1 for e, n in
                re.findall(r"db (EFFECT_\w+),\s*(\d)", src.text("data/moves/effects_priorities.asm"))}
    app = names("crystal")
    out = {}
    for key, move in src.moves().items():
        other, effect = by_id[key], move["effect"]
        if effect == "EFFECT_NORMAL_HIT":
            same = "EFFECT_HIGH_CRITICAL" if key in high_crit else "EFFECT_HIT"
        elif effect == "EFFECT_RECOIL_HIT":
            same = "EFFECT_RECOIL"  # always a quarter, Double-Edge included
        else:
            same = effect if effect in vocabulary else other["effect"]
        out[app["MOVE_" + key]] = {
            "effect": same, "ai_effect": effect, "power": move["power"],
            "type": "Mystery" if move["type"] == "mystery" else app["TYPE_" + move["type"]],
            # Moves that cannot miss have 100 in Crystal and 0 in Gen 3
            "accuracy": move["accuracy"] if other["accuracy"] else 0,
            "pp": move["pp"], "secondary_chance": move["chance"],
            "priority": -1 if key == "vitalthrow" else priority.get(effect, 0)}
    return {"moves": out}


def add_flags(root):
    """Add to move_effects.json whom each Gen 3 move targets, and the flags the simulator uses."""
    text = load(root, "emerald").text("battle_moves.h")
    found = {norm(name): body for name, body in re.findall(r"\[MOVE_(\w+)\] =\s*\{(.*?)\}", text, re.S)}
    path = DATA / "move_effects.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for name, move in data["moves"].items():
        body = found[norm(name)]
        move["contact"] = "FLAG_MAKES_CONTACT" in body
        move["target"] = re.search(r"MOVE_TARGET_(\w+)", body)[1]
        move["flags"] = [f for f in ("SNATCH", "MAGIC_COAT") if f"FLAG_{f}_AFFECTED" in body]
    path.write_text(json.dumps(data, indent=2), encoding="utf-8", newline="\n")


def main():
    root, *games = sys.argv[1:]
    for game in games or ("frlg", "emerald", "crystal"):
        write(game, "battle_ai", crystal(root) if game == "crystal" else gen3(root, game))
        if game == "crystal":
            write(game, "battle_moves", crystal_moves(root))
        if game == "emerald":
            add_flags(root)


def write(game, name, data):
    lines = [f" {json.dumps(k)}: " + dump(v) for k, v in data.items()]
    (DATA / game / f"{name}.json").write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8", newline="\n")


def dump(value):
    """One entry per line: these files are generated, but their diffs should be readable."""
    rows = [f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in value.items()] \
        if isinstance(value, dict) else [json.dumps(v, ensure_ascii=False) for v in value]
    return ("{%s}" if isinstance(value, dict) else "[%s]") % (",\n  ".join(rows))


if __name__ == "__main__":
    main()
