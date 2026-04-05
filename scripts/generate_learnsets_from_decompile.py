"""Extract level-up learnsets from pokefirered decompilation.

Reads:
  - pokefirered/include/constants/moves.h      (MOVE_XXX -> id)
  - pokefirered/include/constants/species.h     (SPECIES_XXX -> id)
  - pokefirered/src/data/pokemon/level_up_learnsets.h
  - Nuzlocke_Helper/data/frlg/moves.json        (canonical move names)

Writes:
  - Nuzlocke_Helper/data/frlg/learnsets.json
"""
from __future__ import annotations
import json, re, os, sys
from pathlib import Path

SCRIPT_DIR  = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
DECOMP_DIR  = PROJECT_DIR.parent / "repos" / "pret" / "pokefirered"

# ── Parse move constants ────────────────────────────────────────────────────

def parse_move_constants(path: Path) -> dict[int, str]:
    """MOVE_XXX -> display name.  e.g. MOVE_HYDRO_PUMP -> 'Hydro Pump'"""
    id_to_const: dict[int, str] = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            m = re.match(r"#define\s+(MOVE_\w+)\s+(\d+)", line)
            if m:
                name, num = m.group(1), int(m.group(2))
                id_to_const[num] = name
    return id_to_const

def const_to_display(const: str) -> str:
    """MOVE_HYDRO_PUMP -> 'Hydro Pump', MOVE_WILL_O_WISP -> 'Will-O-Wisp'."""
    raw = const.removeprefix("MOVE_")
    # Special cases
    OVERRIDES = {
        "SELF_DESTRUCT": "Self-Destruct",
        "DOUBLE_EDGE": "Double-Edge",
        "WILL_O_WISP": "Will-O-Wisp",
        "SOFT_BOILED": "Soft-Boiled",
        "U_TURN": "U-turn",
        "X_SCISSOR": "X-Scissor",
        "LOCK_ON": "Lock-On",
        "MUD_SLAP": "Mud-Slap",
        "VICE_GRIP": "Vice Grip",
        "DYNAMIC_PUNCH": "DynamicPunch",
        "THUNDER_PUNCH": "ThunderPunch",
        "FIRE_PUNCH": "Fire Punch",
        "ICE_PUNCH": "Ice Punch",
        "EXTREME_SPEED": "ExtremeSpeed",
        "SUNNY_DAY": "Sunny Day",
        "RAIN_DANCE": "Rain Dance",
        "DRAGON_BREATH": "DragonBreath",
        "FAINT_ATTACK": "Faint Attack",
        "SMOKE_SCREEN": "Smokescreen",
        "THUNDER_SHOCK": "ThunderShock",
        "SAND_ATTACK": "Sand-Attack",
        "SMELLING_SALT": "SmellingSalt",
        "HI_JUMP_KICK": "Hi Jump Kick",
        "SOLAR_BEAM": "Solar Beam",
        "POISON_POWDER": "PoisonPowder",
        "SLEEP_POWDER": "Sleep Powder",
        "STUN_SPORE": "Stun Spore",
        "THUNDER_WAVE": "Thunder Wave",
        "ANCIENT_POWER": "AncientPower",
    }
    if raw in OVERRIDES:
        return OVERRIDES[raw]
    # Default: Title Case with spaces
    return raw.replace("_", " ").title()


# ── Parse species constants ─────────────────────────────────────────────────

def parse_species_constants(path: Path) -> dict[str, str]:
    """SPECIES_XXX const -> display name.  Returns {const: display}."""
    OVERRIDES = {
        "SPECIES_NIDORAN_F": "Nidoran F",
        "SPECIES_NIDORAN_M": "Nidoran M",
        "SPECIES_FARFETCHD": "Farfetch'd",
        "SPECIES_MR_MIME": "Mr. Mime",
        "SPECIES_HO_OH": "Ho-Oh",
    }
    result: dict[str, str] = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            m = re.match(r"#define\s+(SPECIES_\w+)\s+(\d+)", line)
            if m:
                const = m.group(1)
                if const in ("SPECIES_NONE", "SPECIES_EGG"):
                    continue
                if const.startswith("SPECIES_OLD_UNOWN"):
                    continue
                if const in OVERRIDES:
                    result[const] = OVERRIDES[const]
                else:
                    raw = const.removeprefix("SPECIES_")
                    result[const] = raw.replace("_", " ").title()
    return result

# ── Parse level-up learnsets ─────────────────────────────────────────────────

def parse_learnsets(path: Path, move_id_map: dict[int, str],
                    moves_display: set[str]) -> dict[str, list]:
    """Parse level_up_learnsets.h into {arrayName: [[level, move], ...]}."""
    arrays: dict[str, list[tuple[int, str]]] = {}
    current_array = None

    with open(path, encoding="utf-8") as f:
        for line in f:
            # Match array declaration: static const u16 sBulbasaurLevelUpLearnset[] = {
            arr_m = re.match(r"static\s+const\s+u16\s+(s\w+LevelUpLearnset)\[\]\s*=", line)
            if arr_m:
                current_array = arr_m.group(1)
                arrays[current_array] = []
                continue

            if current_array is None:
                continue

            # Match LEVEL_UP_END
            if "LEVEL_UP_END" in line:
                current_array = None
                continue

            # Match LEVEL_UP_MOVE(level, MOVE_XXX)
            move_m = re.match(r"\s*LEVEL_UP_MOVE\(\s*(\d+)\s*,\s*(MOVE_\w+)\s*\)", line)
            if move_m:
                level = int(move_m.group(1))
                move_const = move_m.group(2)
                display = const_to_display(move_const)

                # Validate against existing moves.json — try exact match first
                if display not in moves_display:
                    # Try common alternatives
                    alt = display.replace(" ", "")
                    for real in moves_display:
                        if real.replace(" ", "").replace("-", "").lower() == alt.replace("-", "").lower():
                            display = real
                            break

                arrays[current_array].append([level, display])

    return arrays


def parse_pointer_table(path: Path) -> dict[str, str]:
    """Parse level_up_learnset_pointers.h -> {SPECIES_XXX: sArrayName}."""
    result: dict[str, str] = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            m = re.match(r"\s*\[(SPECIES_\w+)\]\s*=\s*(s\w+LevelUpLearnset)", line)
            if m:
                result[m.group(1)] = m.group(2)
    return result


def main():
    moves_h = DECOMP_DIR / "include" / "constants" / "moves.h"
    species_h = DECOMP_DIR / "include" / "constants" / "species.h"
    learnsets_h = DECOMP_DIR / "src" / "data" / "pokemon" / "level_up_learnsets.h"
    pointers_h = DECOMP_DIR / "src" / "data" / "pokemon" / "level_up_learnset_pointers.h"
    moves_json = PROJECT_DIR / "data" / "frlg" / "moves.json"
    output = PROJECT_DIR / "data" / "frlg" / "learnsets.json"

    for p in [moves_h, species_h, learnsets_h, pointers_h, moves_json]:
        if not p.exists():
            print(f"ERROR: Missing {p}")
            sys.exit(1)

    # Load canonical move names from existing moves.json
    with open(moves_json, encoding="utf-8") as f:
        moves_display = set(json.load(f).keys())

    print(f"Loaded {len(moves_display)} canonical move names")

    # Parse decomp files
    move_id_map = parse_move_constants(moves_h)
    print(f"Parsed {len(move_id_map)} move constants")

    species_map = parse_species_constants(species_h)
    print(f"Parsed {len(species_map)} species constants")

    arrays = parse_learnsets(learnsets_h, move_id_map, moves_display)
    print(f"Parsed {len(arrays)} learnset arrays")

    pointers = parse_pointer_table(pointers_h)
    print(f"Parsed {len(pointers)} pointer entries")

    # Build final learnsets: species_display_name -> [[level, move], ...]
    result: dict[str, list] = {}
    unmatched_moves = set()

    for species_const, array_name in pointers.items():
        if species_const not in species_map:
            continue
        if array_name not in arrays:
            continue

        display_name = species_map[species_const]
        entries = arrays[array_name]

        # Validate move names and collect unmatched
        clean = []
        for level, move in entries:
            if move in moves_display:
                clean.append([level, move])
            else:
                unmatched_moves.add(move)
                clean.append([level, move])  # keep it anyway

        if clean:
            result[display_name] = clean

    # Sort by species name
    result = dict(sorted(result.items()))

    # Report
    print(f"\nOutput: {len(result)} species with learnsets")
    if unmatched_moves:
        print(f"WARNING: {len(unmatched_moves)} moves not in moves.json:")
        for m in sorted(unmatched_moves):
            print(f"  - {m}")

    # Compare with old
    if output.exists():
        with open(output, encoding="utf-8") as f:
            old = json.load(f)
        old_species = set(old.keys())
        new_species = set(result.keys())
        added = new_species - old_species
        removed = old_species - new_species
        if added:
            print(f"\nNew species added ({len(added)}):")
            for s in sorted(added):
                print(f"  + {s}")
        if removed:
            print(f"\nSpecies removed ({len(removed)}):")
            for s in sorted(removed):
                print(f"  - {s}")

    # Write output
    with open(output, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(f"\nWritten to {output}")


if __name__ == "__main__":
    main()
