"""Extract tutor move compatibility from pret decompile tutor_learnsets.h files.

Parses the C header format:
  gTutorMoves[] — maps tutor index → MOVE_* constant
  sTutorLearnsets[] — per-species bitmask of TUTOR(MOVE_*) entries

Output: pret_tutor_compat.json — {species: [move, ...], ...}

Usage:
    python scripts/extract_pret_tutors.py pokeemerald
    python scripts/extract_pret_tutors.py pokefirered
    python scripts/extract_pret_tutors.py --all
"""

import json
import re
import sys
from pathlib import Path

PRET_DIR = Path(__file__).resolve().parent.parent.parent / "repos" / "pret"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# MOVE_* constant → display name conversion
def move_constant_to_name(const: str) -> str:
    """MOVE_SWORDS_DANCE → Swords Dance"""
    name = const.replace("MOVE_", "")
    return name.replace("_", " ").title()

def species_constant_to_name(const: str) -> str:
    """SPECIES_BULBASAUR → Bulbasaur"""
    name = const.replace("SPECIES_", "")
    # Handle MR_MIME → Mr. Mime, etc.
    special = {
        "MR_MIME": "Mr. Mime", "MIME_JR": "Mime Jr.",
        "FARFETCHD": "Farfetch'd", "HO_OH": "Ho-Oh",
        "PORYGON2": "Porygon2", "WOBBUFFET": "Wobbuffet",
        "NIDORAN_F": "Nidoran F", "NIDORAN_M": "Nidoran M",
        "JYNX": "Jynx",
    }
    if name in special:
        return special[name]
    return name.replace("_", " ").title()


def parse_tutor_file(h_path: Path):
    """Parse tutor_learnsets.h → {species: [move_names], ...}"""
    text = h_path.read_text(encoding="utf-8", errors="replace")

    # 1. Extract tutor moves mapping: index → MOVE_* constant
    #    Emerald: const u16 gTutorMoves[]   FRLG: static const u16 sTutorMoves[]
    tutor_moves = {}
    in_array = False
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r'(?:const\s+u16|static\s+const\s+u16)\s+[gs]TutorMoves', stripped):
            in_array = True
            continue
        if in_array:
            if stripped == "{" or stripped == "":
                continue
            if stripped == ");" or stripped.startswith("};"):
                in_array = False
                continue
            # Parse [TUTOR_MOVE_X] = MOVE_Y,
            m = re.match(r'\[(\w+)\]\s*=\s*(\w+)', stripped)
            if m:
                tutor_moves[m.group(1)] = m.group(2)

    # 2. Extract sTutorLearnsets: per-species TUTOR(MOVE_*) entries
    species_tutors = {}
    current_species = None
    current_moves = []

    in_learnsets = False
    for line in text.splitlines():
        stripped = line.strip()

        if re.match(r'static\s+const\s+u(?:16|32)\s+sTutorLearnsets', stripped):
            in_learnsets = True
            continue

        if not in_learnsets:
            continue

        if stripped.startswith("};"):
            if current_species:
                species_tutors[current_species] = current_moves
            break

        # Species header: [SPECIES_X] = (TUTOR...) or [SPECIES_X] = TUTOR(...)
        sp = re.match(r'\[(SPECIES_\w+)\]\s*=\s*\(?TUTOR', stripped)
        if sp:
            if current_species:
                species_tutors[current_species] = current_moves
            current_species = sp.group(1)
            current_moves = []
            line_moves = re.findall(r'TUTOR\((\w+)\)', stripped)
            current_moves.extend(line_moves)
            continue

        # Species with zero tutors: [SPECIES_X] = 0,
        sp_zero = re.match(r'\[(SPECIES_\w+)\]\s*=\s*0\s*,?\s*$', stripped)
        if sp_zero:
            if current_species:
                species_tutors[current_species] = current_moves
            current_species = None
            current_moves = []
            # Record as empty but don't store (skip species with 0 tutors)
            continue

        # Species header with parens: [SPECIES_X] = (\n TUTOR...)
        sp2 = re.match(r'\[(SPECIES_\w+)\]\s*=\s*\(', stripped)
        if sp2:
            if current_species:
                species_tutors[current_species] = current_moves
            current_species = sp2.group(1)
            current_moves = []
            line_moves = re.findall(r'TUTOR\((\w+)\)', stripped)
            current_moves.extend(line_moves)
            continue

        # TUTOR(MOVE_X) lines
        tutors = re.findall(r'TUTOR\((\w+)\)', stripped)
        if tutors:
            current_moves.extend(tutors)

        # Standalone zero entry inside parens: (0), or (0)
        if stripped in ("(0),", "(0)"):
            if current_species:
                species_tutors[current_species] = []
            current_species = None
            current_moves = []

    # 3. Convert to display names
    # Build tutor index → move name from gTutorMoves
    tutor_idx_to_move = {}
    for tutor_const, move_const in tutor_moves.items():
        tutor_idx_to_move[tutor_const] = move_constant_to_name(move_const)

    # Convert species → list of move display names
    result = {}
    for species_const, tutor_flags in species_tutors.items():
        species_name = species_constant_to_name(species_const)
        move_names = sorted(set(
            tutor_idx_to_move.get("TUTOR_" + flag, flag)
            for flag in tutor_flags
        ))
        if move_names:
            result[species_name] = move_names

    return result


def extract_for_game(game_repo: str):
    """Extract tutor compat for one game and save."""
    repo_dir = PRET_DIR / game_repo
    h_file = repo_dir / "src" / "data" / "pokemon" / "tutor_learnsets.h"

    if not h_file.exists():
        print(f"  SKIP: {h_file} not found")
        return

    print(f"  Parsing {h_file.name}...")
    tutor_compat = parse_tutor_file(h_file)

    # Determine output game_id from repo name
    game_map = {
        "pokeemerald": "emerald",
        "pokefirered": "frlg",
        "pokeruby": "rs",
    }
    game_id = game_map.get(game_repo, game_repo.replace("poke", ""))

    out_path = DATA_DIR / game_id / "pret_tutor_compat.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(tutor_compat, f, indent=2, ensure_ascii=False)

    print(f"  → {out_path}: {len(tutor_compat)} species")
    # Show sample
    for sp in sorted(tutor_compat.keys())[:3]:
        moves = tutor_compat[sp]
        print(f"    {sp}: {len(moves)} tutors — {', '.join(moves[:4])}{'...' if len(moves) > 4 else ''}")


def main():
    if "--all" in sys.argv:
        games = ["pokeemerald", "pokefirered"]
    else:
        games = sys.argv[1:]

    if not games:
        print("Usage: python extract_pret_tutors.py <game_repo> [--all]")
        print("  game_repo: pokeemerald, pokefirered")
        sys.exit(1)

    for game in games:
        extract_for_game(game)


if __name__ == "__main__":
    main()