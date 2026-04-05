"""
Generate tm_compat.json from the decompiled pokefirered source code.

Parses the C header files that define TM/HM and tutor learnsets as bitfields
and produces a JSON mapping of species → learnable move names.

Source files:
  - pokefirered/include/constants/items.h          (TM/HM → move name mapping)
  - pokefirered/src/data/pokemon/tmhm_learnsets.h  (species → TM bitfield)
  - pokefirered/src/data/pokemon/tutor_learnsets.h  (species → tutor bitfield)

Output:
  - data/frlg/tm_compat.json  {species_name: [move_name, ...]}

Usage:
    python scripts/generate_tm_compat_from_decompile.py
"""

import json
import os
import re
import sys

# ─── Paths ────────────────────────────────────────────────────────────────────

PROJ_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJ_ROOT, "data", "frlg")

DECOMPILE_ROOT = os.path.join(
    os.path.dirname(PROJ_ROOT),
    "repos", "pret", "pokefirered",
)

ITEMS_H       = os.path.join(DECOMPILE_ROOT, "include", "constants", "items.h")
TMHM_LEARNSETS = os.path.join(DECOMPILE_ROOT, "src", "data", "pokemon", "tmhm_learnsets.h")
TUTOR_LEARNSETS = os.path.join(DECOMPILE_ROOT, "src", "data", "pokemon", "tutor_learnsets.h")

OUTPUT_PATH = os.path.join(DATA_DIR, "tm_compat.json")

# ─── Species name conversion ─────────────────────────────────────────────────

_SPECIES_NAME_MAP = {
    "NIDORAN_M": "Nidoran M",
    "NIDORAN_F": "Nidoran F",
    "MR_MIME": "Mr. Mime",
    "FARFETCHD": "Farfetch'd",
    "HO_OH": "Ho-Oh",
}


def species_name(raw: str) -> str:
    """SPECIES_CHARMANDER → Charmander, SPECIES_NIDORAN_M → Nidoran M."""
    name = raw.replace("SPECIES_", "")
    if name in _SPECIES_NAME_MAP:
        return _SPECIES_NAME_MAP[name]
    return name.replace("_", " ").title()


def move_name(raw: str) -> str:
    """MOVE_FOCUS_PUNCH → Focus Punch, MOVE_DOUBLE_EDGE → Double-Edge."""
    name = raw.replace("MOVE_", "")
    # Known special cases
    specials = {
        "DOUBLE_EDGE": "Double-Edge",
        "SOFT_BOILED": "Soft-Boiled",
        "SELF_DESTRUCT": "Self-Destruct",
        "WILL_O_WISP": "Will-O-Wisp",
        "LOCK_ON": "Lock-On",
        "MUD_SLAP": "Mud-Slap",
    }
    if name in specials:
        return specials[name]
    return name.replace("_", " ").title()


def tm_label_to_move(tm_const: str) -> str:
    """TM26_EARTHQUAKE → Earthquake, HM01_CUT → Cut."""
    # Strip the TM##_ or HM##_ prefix
    parts = tm_const.split("_", 1)
    if len(parts) < 2:
        return tm_const.title()
    move_part = parts[1]
    return move_name("MOVE_" + move_part)


# ─── Parse TM/HM definitions ─────────────────────────────────────────────────

def parse_tm_hm_names() -> dict[str, str]:
    """Parse items.h to get TM##_MOVE → move_name mapping.

    Returns dict: {"TM01_FOCUS_PUNCH": "Focus Punch", ...}
    """
    # Pattern: #define ITEM_TM01_FOCUS_PUNCH ITEM_TM01
    pattern = re.compile(r"#define\s+ITEM_((?:TM|HM)\d+_\w+)\s+ITEM_(?:TM|HM)\d+")

    tm_names = {}
    with open(ITEMS_H, "r") as f:
        for line in f:
            m = pattern.match(line)
            if m:
                const = m.group(1)  # e.g., "TM01_FOCUS_PUNCH"
                move = tm_label_to_move(const)
                tm_names[const] = move

    return tm_names


# ─── Parse TM/HM learnsets ───────────────────────────────────────────────────

def parse_tmhm_learnsets(tm_names: dict[str, str]) -> dict[str, list[str]]:
    """Parse tmhm_learnsets.h to get species → [move_name, ...].

    Each species entry looks like:
        [SPECIES_BULBASAUR] = TMHM_LEARNSET(TMHM(TM06_TOXIC)
                                          | TMHM(TM09_BULLET_SEED)
                                          ...),
    """
    with open(TMHM_LEARNSETS, "r") as f:
        content = f.read()

    # Parse line-by-line, tracking the current species and collecting TMHM refs
    result = {}
    current_species = None
    current_moves = []

    for line in content.split("\n"):
        # Start of a new species entry
        sp_match = re.match(r"\s*\[SPECIES_(\w+)\]\s*=\s*(.*)", line)
        if sp_match:
            # Save previous species
            if current_species and current_moves:
                sp_name = species_name("SPECIES_" + current_species)
                result[sp_name] = sorted(set(current_moves))
            current_species = sp_match.group(1)
            current_moves = []
            rest = sp_match.group(2)
            for ref in re.findall(r"TMHM\((\w+)\)", rest):
                if ref in tm_names:
                    current_moves.append(tm_names[ref])
        elif current_species:
            # Continuation line — collect more TMHM refs
            for ref in re.findall(r"TMHM\((\w+)\)", line):
                if ref in tm_names:
                    current_moves.append(tm_names[ref])

    # Save last species
    if current_species and current_moves:
        sp_name = species_name("SPECIES_" + current_species)
        result[sp_name] = sorted(set(current_moves))

    return result


# ─── Parse tutor learnsets ────────────────────────────────────────────────────

def parse_tutor_learnsets() -> tuple[list[str], dict[str, list[str]]]:
    """Parse tutor_learnsets.h to get:
    1. List of tutor move names
    2. Species → [tutor_move_name, ...]
    """
    with open(TUTOR_LEARNSETS, "r") as f:
        content = f.read()

    # Parse the sTutorMoves array to get index → move name
    tutor_moves_pattern = re.compile(
        r"\[TUTOR_MOVE_(\w+)\]\s*=\s*MOVE_(\w+)",
    )
    tutor_index_to_move = {}
    tutor_tag_to_move = {}
    for m in tutor_moves_pattern.finditer(content):
        tag = m.group(1)      # e.g. "MEGA_PUNCH"
        raw_move = m.group(2)  # e.g. "MEGA_PUNCH"
        name = move_name("MOVE_" + raw_move)
        tutor_tag_to_move[tag] = name

    tutor_move_list = list(tutor_tag_to_move.values())

    # Parse species entries
    species_pattern = re.compile(
        r"\[SPECIES_(\w+)\]\s*=\s*(TUTOR\(.*?)(?:,\s*$|\n\n|\n\s*\[SPECIES_)",
        re.DOTALL | re.MULTILINE,
    )

    # Simpler: parse line by line tracking current species
    result = {}
    current_species = None
    current_moves = []

    for line in content.split("\n"):
        # Start of new species
        sp_match = re.match(r"\s*\[SPECIES_(\w+)\]\s*=\s*(.*)", line)
        if sp_match:
            # Save previous
            if current_species and current_moves:
                result[current_species] = sorted(set(current_moves))
            current_species = sp_match.group(1)
            current_moves = []
            rest = sp_match.group(2)
            # Extract tutor refs from this line
            for tm in re.findall(r"TUTOR\(MOVE_(\w+)\)", rest):
                if tm in tutor_tag_to_move:
                    current_moves.append(tutor_tag_to_move[tm])
        elif current_species:
            # Continuation line
            for tm in re.findall(r"TUTOR\(MOVE_(\w+)\)", line):
                if tm in tutor_tag_to_move:
                    current_moves.append(tutor_tag_to_move[tm])

    # Save last
    if current_species and current_moves:
        result[current_species] = sorted(set(current_moves))

    # Convert species names
    named_result = {}
    for sp_raw, moves in result.items():
        if sp_raw == "NONE":
            continue
        sp_name = species_name("SPECIES_" + sp_raw)
        named_result[sp_name] = moves

    return tutor_move_list, named_result


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    for path in [ITEMS_H, TMHM_LEARNSETS, TUTOR_LEARNSETS]:
        if not os.path.exists(path):
            print(f"ERROR: {path} not found")
            sys.exit(1)

    print("Parsing TM/HM definitions from items.h...")
    tm_names = parse_tm_hm_names()
    print(f"  Found {len(tm_names)} TM/HM definitions")

    # Show TM → move mapping
    for const, move in sorted(tm_names.items()):
        label = const.split("_", 1)[0]  # TM01, HM01
        if label.startswith("TM") or label.startswith("HM"):
            pass  # Already good

    print("\nParsing TM/HM learnsets...")
    tmhm_data = parse_tmhm_learnsets(tm_names)
    print(f"  Found {len(tmhm_data)} species with TM/HM data")

    print("\nParsing tutor learnsets...")
    tutor_moves, tutor_data = parse_tutor_learnsets()
    print(f"  Found {len(tutor_moves)} tutor moves: {tutor_moves}")
    print(f"  Found {len(tutor_data)} species with tutor data")

    # Merge TM/HM + tutor into single compat
    print("\nMerging TM/HM + Tutor data...")
    merged = {}
    all_species = set(tmhm_data.keys()) | set(tutor_data.keys())
    for sp in sorted(all_species):
        moves = set()
        if sp in tmhm_data:
            moves.update(tmhm_data[sp])
        if sp in tutor_data:
            moves.update(tutor_data[sp])
        merged[sp] = sorted(moves)

    print(f"  Total: {len(merged)} species with learnable moves")

    # Write output
    with open(OUTPUT_PATH, "w") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)
    print(f"\nWrote {OUTPUT_PATH}")

    # ── Validation ──
    print("\n── Validation ──")
    for sp in ["Bulbasaur", "Charmander", "Pikachu", "Snorlax", "Geodude"]:
        moves = merged.get(sp, [])
        print(f"  {sp}: {len(moves)} moves — {moves[:6]}...")


if __name__ == "__main__":
    main()
