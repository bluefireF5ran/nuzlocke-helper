"""Compare any two game datasets side-by-side.

Usage:
    python scripts/compare_game_data.py frlg emerald
    python scripts/compare_game_data.py frlg emerald --file species.json
    python scripts/compare_game_data.py rs emerald --summary
    python scripts/compare_game_data.py frlg crystal --file species.json --diff

Compares JSON files in data/{game_a}/ vs data/{game_b}/ and reports:
- File presence differences
- Entry counts per file
- Added/removed/changed keys
- For species/moves: specific stat/type differences
"""

import json
import sys
from pathlib import Path
from collections import OrderedDict

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Files to always compare (core data files present in most games)
CORE_FILES = [
    "game.json",
    "species.json",
    "moves.json",
    "learnsets.json",
    "evolutions.json",
    "catch_rates.json",
    "growth_rates.json",
    "bosses.json",
    "encounters.json",
    "route_progression.json",
    "rival_fights.json",
    "starter_families.json",
    "tm_compat.json",
    "tms.json",
    "items.json",
    "gifts.json",
    "move_tutors.json",
]

# Files that may or may not exist (optional/game-specific)
OPTIONAL_FILES = [
    "water_encounters.json",
    "surf_only_routes.json",
    "route_access_requirements.json",
    "key_item_progression.json",
    "evolution_stones.json",
    "met_locations.json",
    "encounter_met_ids.json",
    "shops.json",
    "gym_leaders.json",
    "pret_encounters.json",
    "pret_water_encounters.json",
    "pret_trainers.json",
    "pret_items.json",
    "pret_tms.json",
    "pret_gifts.json",
]


def load_json(path: Path) -> dict | list | None:
    """Load a JSON file, return None if missing."""
    if not path.exists():
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        print(f"  ERROR reading {path.name}: {e}")
        return None


def count_entries(data) -> int:
    """Count top-level entries in a JSON structure."""
    if data is None:
        return 0
    if isinstance(data, dict):
        return len(data)
    if isinstance(data, list):
        return len(data)
    return 0


def compare_dicts(a: dict, b: dict, path: str = "") -> list[str]:
    """Compare two dicts and return list of differences."""
    diffs = []
    a_keys = set(a.keys())
    b_keys = set(b.keys())

    added = b_keys - a_keys
    removed = a_keys - b_keys
    common = a_keys & b_keys

    if added:
        diffs.append(f"  + Added: {sorted(added)}")
    if removed:
        diffs.append(f"  - Removed: {sorted(removed)}")

    # Check value changes for common keys
    changed = []
    for key in sorted(common):
        va, vb = a[key], b[key]
        if va != vb:
            if isinstance(va, dict) and isinstance(vb, dict):
                sub_diffs = compare_dicts(va, vb, f"{path}.{key}")
                if sub_diffs:
                    changed.append(key)
            elif isinstance(va, list) and isinstance(vb, list):
                if sorted(str(x) for x in va) != sorted(str(x) for x in vb):
                    changed.append(key)
            else:
                changed.append(key)

    if changed:
        diffs.append(f"  ~ Changed: {changed}")
    return diffs


def compare_species(a: dict, b: dict) -> list[str]:
    """Compare species.json files with stat-level detail."""
    diffs = []
    a_species = set(a.keys())
    b_species = set(b.keys())

    added = b_species - a_species
    removed = a_species - b_species

    if added:
        diffs.append(f"  + Species only in B: {sorted(added)}")
    if removed:
        diffs.append(f"  - Species only in A: {sorted(removed)}")

    # Compare shared species stats
    stat_changes = 0
    type_changes = 0
    ability_changes = 0
    for name in sorted(a_species & b_species):
        sa, sb = a[name], b[name]
        if isinstance(sa, dict) and isinstance(sb, dict):
            a_types = sa.get("types", [])
            b_types = sb.get("types", [])
            if a_types != b_types:
                type_changes += 1
                if type_changes <= 5:
                    diffs.append(f"  ~ {name} types: {a_types} → {b_types}")

            a_stats = sa.get("base_stats", {})
            b_stats = sb.get("base_stats", {})
            if a_stats != b_stats:
                stat_changes += 1
                if stat_changes <= 5:
                    diff_stats = {k: (a_stats.get(k), b_stats.get(k))
                                  for k in set(a_stats) | set(b_stats)
                                  if a_stats.get(k) != b_stats.get(k)}
                    diffs.append(f"  ~ {name} stats: {diff_stats}")

            a_abilities = sa.get("abilities", [])
            b_abilities = sb.get("abilities", [])
            if a_abilities != b_abilities:
                ability_changes += 1

    if stat_changes > 5:
        diffs.append(f"  ... and {stat_changes - 5} more stat differences")
    if type_changes > 5:
        diffs.append(f"  ... and {type_changes - 5} more type differences")
    if ability_changes:
        diffs.append(f"  ~ {ability_changes} species with different abilities")

    return diffs


def compare_moves(a: dict, b: dict) -> list[str]:
    """Compare moves.json files."""
    diffs = []
    a_moves = set(a.keys())
    b_moves = set(b.keys())

    added = b_moves - a_moves
    removed = a_moves - a_moves

    if added:
        diffs.append(f"  + Moves only in B: {len(added)} ({sorted(added)[:10]}{'...' if len(added) > 10 else ''})")
    if removed:
        diffs.append(f"  - Moves only in A: {len(removed)} ({sorted(removed)[:10]}{'...' if len(removed) > 10 else ''})")

    # Compare shared moves
    power_changes = 0
    type_changes = 0
    for name in sorted(a_moves & b_moves):
        ma, mb = a[name], b[name]
        if isinstance(ma, dict) and isinstance(mb, dict):
            if ma.get("power") != mb.get("power"):
                power_changes += 1
            if ma.get("type") != mb.get("type"):
                type_changes += 1

    if power_changes:
        diffs.append(f"  ~ {power_changes} moves with different power")
    if type_changes:
        diffs.append(f"  ~ {type_changes} moves with different type")

    return diffs


def compare_file(game_a: str, game_b: str, filename: str,
                 show_diff: bool = False) -> str:
    """Compare a single file between two games. Returns summary string."""
    path_a = DATA_DIR / game_a / filename
    path_b = DATA_DIR / game_b / filename

    a = load_json(path_a)
    b = load_json(path_b)

    if a is None and b is None:
        return f"  {filename}: MISSING in both"
    if a is None:
        return f"  {filename}: MISSING in {game_a} (B has {count_entries(b)} entries)"
    if b is None:
        return f"  {filename}: MISSING in {game_b} (A has {count_entries(a)} entries)"

    ca, cb = count_entries(a), count_entries(b)
    status = f"  {filename}: {ca} vs {cb} entries"
    if ca == cb:
        status += " (same count)"

    if show_diff:
        # Detailed diff
        if filename == "species.json" and isinstance(a, dict) and isinstance(b, dict):
            diffs = compare_species(a, b)
        elif filename == "moves.json" and isinstance(a, dict) and isinstance(b, dict):
            diffs = compare_moves(a, b)
        elif isinstance(a, dict) and isinstance(b, dict):
            diffs = compare_dicts(a, b)
        else:
            diffs = ["  (raw comparison - different structure)"]

        if diffs:
            status += "\n" + "\n".join(diffs)

    return status


def compare_games(game_a: str, game_b: str, filename: str = None,
                  show_diff: bool = False, summary_only: bool = False):
    """Compare two game datasets."""
    dir_a = DATA_DIR / game_a
    dir_b = DATA_DIR / game_b

    if not dir_a.exists():
        print(f"ERROR: {dir_a} does not exist")
        return
    if not dir_b.exists():
        print(f"ERROR: {dir_b} does not exist")
        return

    print(f"\n{'='*60}")
    print(f"  Comparing: {game_a} vs {game_b}")
    print(f"{'='*60}\n")

    if filename:
        # Compare single file
        result = compare_file(game_a, game_b, filename, show_diff=True)
        print(result)
        return

    # Find all JSON files across both directories
    all_files = set()
    for d in (dir_a, dir_b):
        for f in d.glob("*.json"):
            all_files.add(f.name)

    # Categorize files
    core = [f for f in CORE_FILES if f in all_files]
    optional = [f for f in OPTIONAL_FILES if f in all_files]
    other = sorted(f for f in all_files if f not in core and f not in optional)

    if summary_only:
        # Just show counts table
        print(f"{'File':<35} {game_a:<12} {game_b:<12} {'Match':<8}")
        print("-" * 70)

        for file_list_name, files in [("Core", core), ("Optional", optional), ("Other", other)]:
            if not files:
                continue
            if file_list_name != "Core":
                print()
            for fn in sorted(files):
                a = load_json(dir_a / fn)
                b = load_json(dir_b / fn)
                ca, cb = count_entries(a), count_entries(b)
                match = "✓" if a == b else "≠" if (a is not None and b is not None) else "—"
                print(f"  {fn:<33} {ca:<12} {cb:<12} {match:<8}")
        return

    # Full comparison
    for file_list_name, files in [("CORE FILES", core), ("OPTIONAL FILES", optional), ("OTHER FILES", other)]:
        if not files:
            continue
        print(f"\n── {file_list_name} ──\n")
        for fn in sorted(files):
            result = compare_file(game_a, game_b, fn, show_diff=show_diff)
            print(result)

    # Summary
    a_only = set()
    b_only = set()
    for fn in all_files:
        in_a = (dir_a / fn).exists()
        in_b = (dir_b / fn).exists()
        if in_a and not in_b:
            a_only.add(fn)
        elif in_b and not in_a:
            b_only.add(fn)

    if a_only or b_only:
        print(f"\n── FILE PRESENCE ──\n")
        if a_only:
            print(f"  Only in {game_a}: {sorted(a_only)}")
        if b_only:
            print(f"  Only in {game_b}: {sorted(b_only)}")


def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="Compare two game datasets",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  python scripts/compare_game_data.py frlg emerald
  python scripts/compare_game_data.py frlg emerald --summary
  python scripts/compare_game_data.py frlg emerald --file species.json --diff
  python scripts/compare_game_data.py rs emerald --diff
""",
    )
    parser.add_argument("game_a", nargs="?", help="First game ID (e.g. frlg)")
    parser.add_argument("game_b", nargs="?", help="Second game ID (e.g. emerald)")
    parser.add_argument("--file", "-f", help="Compare a specific file only")
    parser.add_argument("--diff", "-d", action="store_true",
                        help="Show detailed differences")
    parser.add_argument("--summary", "-s", action="store_true",
                        help="Summary table only (counts)")
    parser.add_argument("--list", "-l", action="store_true",
                        help="List available games and exit")

    args = parser.parse_args()

    if args.list:
        print("Available game datasets:")
        for d in sorted(DATA_DIR.iterdir()):
            if d.is_dir() and not d.name.startswith("_"):
                json_count = len(list(d.glob("*.json")))
                print(f"  {d.name:<15} ({json_count} JSON files)")
        return

    compare_games(args.game_a, args.game_b,
                  filename=args.file,
                  show_diff=args.diff,
                  summary_only=args.summary)


if __name__ == "__main__":
    main()