"""Write data/bw/battle_moves.json: what every move does in battle, from the ROM of Black.

The game numbers the effects as Gen 4 does and goes on from 277, so the known ones take
their names from Platinum's table. NEW names the rest and gives each one the older effect
that the enemy AI should take it for: the AI scripts used in Gen 5 are Platinum's.

Usage: python -X utf8 scripts/build_gen5_battle_data.py ROM_DIR [--write]
"""

import json
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

from gen5_rom import u16s
from pret_gen5 import Black
from rebuild_encounters_gen4 import norm

DATA = Path(__file__).resolve().parent.parent / "data"
MOVES = 21  # archive of the move data
NEW = {  # number: (effect, effect for the AI)
    277: ("HONE_CLAWS", "BULK_UP"), 278: ("WIDE_GUARD", "HELPING_HAND"), 279: ("GUARD_SPLIT", "HIT"),
    280: ("POWER_SPLIT", "HIT"), 281: ("WONDER_ROOM", "HIT"), 282: ("PSYSHOCK", "HIT"), 283: ("VENOSHOCK", "HIT"),
    284: ("AUTOTOMIZE", "SPEED_UP_2"), 285: ("TELEKINESIS", "LOCK_ON"), 286: ("MAGIC_ROOM", "HIT"),
    287: ("SMACK_DOWN", "HIT"), 288: ("ALWAYS_CRITICAL", "HIT"), 289: ("FLAME_BURST", "HIT"),
    290: ("QUIVER_DANCE", "CALM_MIND"), 291: ("HEAVY_SLAM", "LOW_KICK"), 292: ("SYNCHRONOISE", "HIT"),
    293: ("ELECTRO_BALL", "HIT"), 294: ("SOAK", "HIT"), 295: ("SPEED_UP_HIT", "HIT"), 296: ("LOWER_SP_DEF_2_HIT",) * 2,
    297: ("FOUL_PLAY", "HIT"), 298: ("SIMPLE_BEAM", "SUPPRESS_ABILITY"), 299: ("ENTRAINMENT", "ROLE_PLAY"),
    300: ("AFTER_YOU", "HELPING_HAND"), 301: ("ROUND", "HIT"), 302: ("ECHOED_VOICE", "HIT"), 303: ("IGNORE_STAGES", "HIT"),
    304: ("CLEAR_SMOG", "HIT"), 305: ("STORED_POWER", "HIT"), 306: ("QUICK_GUARD", "HELPING_HAND"),
    307: ("ALLY_SWITCH", "HELPING_HAND"), 308: ("SHELL_SMASH", "SWORDS_DANCE"), 309: ("HEAL_PULSE", "HELPING_HAND"),
    310: ("HEX", "HIT"), 311: ("SEMI_INVULNERABLE",) * 2, 312: ("SHIFT_GEAR", "DRAGON_DANCE"),
    313: ("HIT_AND_DRAG", "HIT"), 314: ("INCINERATE", "HIT"), 315: ("QUASH", "HELPING_HAND"), 316: ("GROWTH", "SPECIAL_ATTACK_UP"),
    317: ("ACROBATICS", "HIT"), 318: ("REFLECT_TYPE", "HIT"), 319: ("RETALIATE", "HIT"), 320: ("FINAL_GAMBIT", "MEMENTO"),
    321: ("SPECIAL_ATTACK_UP_3", "SPECIAL_ATTACK_UP_2"), 322: ("COIL", "BULK_UP"), 323: ("BESTOW", "HIT"),
    **dict.fromkeys((324, 325, 326), ("PLEDGE", "HIT")), 327: ("WORK_UP", "ATTACK_UP"),
    328: ("DEFENSE_UP_3", "DEFENSE_UP_2"), 329: ("SLEEP_HIT", "HIT"), 330: ("SPEED_DOWN_HIT",) * 2,
    331: ("CHARGE_PARALYZE", "SKY_ATTACK"), 332: ("CHARGE_BURN", "SKY_ATTACK"), 334: ("V_CREATE", "OVERHEAT"),
    335: ("FUSION_FLARE", "HIT"), 336: ("FUSION_BOLT", "HIT"), 337: ("HURRICANE", "THUNDER"),
}
BOTH = 5  # code of the moves that reach the two foes
CONTACT, MAGIC_COAT, SNATCH, PUNCH, SOUND = 0, 4, 5, 7, 8  # bits of the flags
FLAGS = {"SNATCH": SNATCH, "MAGIC_COAT": MAGIC_COAT, "PUNCH": PUNCH, "SOUND": SOUND}


def most(rows):
    return {key: Counter(values).most_common(1)[0][0] for key, values in rows.items()}


def build(rom_dir):
    source = Black(rom_dir)
    before = json.loads((DATA / "platinum/battle_moves.json").read_text(encoding="utf-8"))["moves"]
    old = {norm(k): v for k, v in before.items()}
    names = {norm(k): k for k in json.loads((DATA / "bw/moves.json").read_text(encoding="utf-8"))}
    rows = [(names[norm(name)], old.get(norm(name)), data)
            for name, data in zip(source.move_names, source.rom.pack(MOVES)) if norm(name) in names]
    effects, targets, types = defaultdict(list), defaultdict(list), source.rom.text[199]
    for _, known, data in rows:
        if known:
            effects[u16s(data, 16, 1)[0]].append((known["effect"], known["ai_effect"]))
            targets[data[20]].append(known["target"])
    effects, targets, out = most(effects), most(targets), {}
    for name, known, data in rows:
        number, = u16s(data, 16, 1)
        effect, for_ai = [f"EFFECT_{e}" for e in NEW[number]] if number in NEW else effects[number]
        flags, = struct.unpack_from("<I", data, 32)
        power, chances = data[3], [data[10], data[15], *data[27:30]]
        out[name] = {
            "effect": effect, "ai_effect": for_ai, "power": power, "type": types[data[0]],
            "accuracy": 0 if data[4] > 100 else data[4], "pp": data[5],
            "secondary_chance": max(chances) if power else 0, "priority": struct.unpack("b", data[6:7])[0],
            "contact": bool(flags >> CONTACT & 1), "target": known["target"] if known and data[20] != BOTH else targets[data[20]],
            "flags": [flag for flag, bit in FLAGS.items() if flags >> bit & 1]}
        if known and "--check" in sys.argv:
            for key, value in out[name].items():
                if key not in ("pp", "power", "accuracy", "flags", "type") and value != known[key]:
                    print(f"  {name}: {key} {known[key]} -> {value}")
    return out


if __name__ == "__main__":
    moves = build(sys.argv[1])
    print(f"{len(moves)} moves")
    if "--write" in sys.argv:
        (DATA / "bw/battle_moves.json").write_text(
            json.dumps({"moves": moves}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
