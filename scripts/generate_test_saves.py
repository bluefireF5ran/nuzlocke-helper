#!/usr/bin/env python3
"""
Generate FRLG battle test saves from base saves.

Takes a base save positioned in front of a boss, generates 5 test teams
using the existing team generation algorithm, and injects each team into
a copy of the base save. Produces playable .sav files for mGBA.

Usage:
    cd Nuzlocke_Helper
    python scripts/generate_test_saves.py --boss brock
    python scripts/generate_test_saves.py --all
    python scripts/generate_test_saves.py --boss 03_brock --dry-run

Directory convention:
    Emulator/testSave/frlg/{NN}_{boss_name}/
      base.sav                  <- user provides this
      team1_lucky.sav           <- generated
      team2_above_average.sav
      team3_average.sav
      team4_below_average.sav
      team5_unlucky.sav
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.save.parse_save_binary import find_active_slot, parse_pokemon
from core.save.save_writer import extract_ot_info, inject_team_into_save
from scripts.generate_test_teams import (
    build_pk3,
    filter_boss_team,
    generate_teams_for_boss,
)

# ── Paths ─────────────────────────────────────────────────────────────────────

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
TEST_SAVE_ROOT = PROJECT_DIR.parent / "Emulator" / "testSave" / "frlg"


# ── Boss Discovery ────────────────────────────────────────────────────────────

def discover_boss_saves():
    """Find all boss folders with a base.sav. Returns list of (folder_path, boss_folder_name)."""
    results = []
    if not TEST_SAVE_ROOT.exists():
        return results
    for d in sorted(TEST_SAVE_ROOT.iterdir()):
        if not d.is_dir():
            continue
        base = d / "base.sav"
        if base.exists():
            results.append((d, d.name))
    return results


def boss_folder_to_boss_name(folder_name):
    """Convert folder name like '03_brock' to boss name 'Brock' for the generator."""
    # Strip numeric prefix: "03_brock" -> "brock", "04_rival_cerulean" -> "rival_cerulean"
    parts = folder_name.split("_", 1)
    slug = parts[1] if len(parts) > 1 else folder_name
    # Normalize: accept both _ and - in keys
    slug_to_boss = {
        "starter": None,  # No boss fight
        "pre-22": "Rival - Route 22",
        "brock": "Brock",
        "rival_cerulean": "Rival - Cerulean City",
        "misty": "Misty",
        "rival_ss_anne": "Rival - S.S. Anne",
        "lt_surge": "Lt. Surge",
        "rival_tower": "Rival - Pokemon Tower",
        "giovanni_rocket": "Giovanni - Rocket Hideout",
        "erika": "Erika",
        "rival_silph": "Rival - Silph Co.",
        "giovanni_silph": "Giovanni - Silph Co.",
        "koga": "Koga",
        "sabrina": "Sabrina",
        "blaine": "Blaine",
        "giovanni": "Giovanni - Viridian Gym",
        "rival_22_rematch": "Rival - Route 22 Rematch",
        "pre_e4": None,  # Pre-E4 checkpoint, not a boss fight itself
        "lorelei": "Lorelei",
        "bruno": "Bruno",
        "agatha": "Agatha",
        "lance": "Lance",
        "champion": "Champion",
    }
    return slug_to_boss.get(slug)


# ── Save Generation ───────────────────────────────────────────────────────────

def generate_saves_for_boss(boss_folder, boss_name, starter="Squirtle", dry_run=False):
    """Generate 5 test saves for a boss from its base save.

    Args:
        boss_folder: Path to the boss folder containing base.sav
        boss_name: Boss name for team generation (e.g., "Brock")
        starter: Starter pokemon name
        dry_run: If True, only print what would be generated

    Returns: list of generated file paths
    """
    base_path = boss_folder / "base.sav"
    base_data = base_path.read_bytes()

    # Extract OT info from base save for owned-pokemon consistency
    slot_offset, _ = find_active_slot(base_data)
    ot = extract_ot_info(base_data, slot_offset)
    print(f"  Base save: {ot['ot_name']} (TID={ot['ot_tid']})")

    # Generate 5 teams
    teams = generate_teams_for_boss(boss_name, starter)
    if not teams:
        print(f"  No teams generated for {boss_name}")
        return []

    generated = []
    for team in teams:
        quality = team["quality"]
        team_id = team["team_id"]
        out_name = f"team{team_id}_{quality}.sav"
        out_path = boss_folder / out_name

        # Build PK3 bytes for each party member using base save OT
        pk3_pairs = []
        for member in team["party"]:
            pk3 = build_pk3(
                species_name=member["species"],
                level=member["level"],
                moves=member["moves"],
                ivs=member["ivs"],
                evs=member["evs"],
                nature=member["nature"],
                growth_rate=member.get("growth_rate", "medium_fast"),
                base_stats=member.get("base_stats"),
                friendship=member.get("friendship", 70),
                ot_name=ot["ot_name"],
                ot_tid=ot["ot_tid"],
                ot_sid=ot["ot_sid"],
            )
            pk3_pairs.append((pk3, member))

        if dry_run:
            party_str = ", ".join(
                f"{m['species']} Lv.{m['level']}" for m in team["party"]
            )
            print(f"  Would write {out_name}: {party_str}")
            generated.append(out_path)
            continue

        # Inject and write
        modified = inject_team_into_save(base_data, pk3_pairs)
        out_path.write_bytes(modified)

        party_str = ", ".join(
            f"{m['species']} Lv.{m['level']}" for m in team["party"]
        )
        print(f"  {out_name}: {party_str}")
        generated.append(out_path)

    return generated


# ── Validation ────────────────────────────────────────────────────────────────

def validate_save(save_path):
    """Quick validation: read back party and check species are correct."""
    data = save_path.read_bytes()
    slot_offset, _ = find_active_slot(data)
    from core.save.parse_save_binary import get_section
    sections = get_section(data, slot_offset)
    s1 = sections[1]
    import struct
    pc = struct.unpack_from('<I', s1, 0x34)[0]
    if pc == 0 or pc > 6:
        return False, f"Invalid party count: {pc}"
    for i in range(pc):
        mon = parse_pokemon(s1, 0x38 + i * 100)
        if mon["species_id"] == 0:
            return False, f"Slot {i+1} has species ID 0"
    return True, f"{pc} valid pokemon"


# ── Entry Point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Generate FRLG battle test saves from base saves"
    )
    parser.add_argument(
        "--boss",
        help="Boss folder name or substring (e.g., 'brock', '03_brock')",
    )
    parser.add_argument(
        "--all", action="store_true",
        help="Generate saves for all bosses with base.sav",
    )
    parser.add_argument(
        "--starter", default="Squirtle",
        help="Starter pokemon (default: Squirtle)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Show what would be generated without writing files",
    )
    parser.add_argument(
        "--validate", action="store_true",
        help="Validate generated saves after writing",
    )
    args = parser.parse_args()

    if not args.boss and not args.all:
        parser.error("Specify --boss <name> or --all")

    # Discover available bosses
    all_bosses = discover_boss_saves()
    if not all_bosses:
        print(f"No boss folders with base.sav found in {TEST_SAVE_ROOT}")
        return 1

    # Filter to requested boss(es)
    if args.all:
        selected = all_bosses
    else:
        boss_lower = args.boss.lower()
        selected = [
            (d, name) for d, name in all_bosses
            if boss_lower in name.lower()
        ]
        if not selected:
            print(f"No boss folder matching '{args.boss}'")
            print(f"Available: {[name for _, name in all_bosses]}")
            return 1

    print(f"Test save root: {TEST_SAVE_ROOT}")
    print(f"Selected: {[name for _, name in selected]}\n")

    total = 0
    for boss_folder, folder_name in selected:
        boss_name = boss_folder_to_boss_name(folder_name)
        if boss_name is None:
            print(f"[{folder_name}] Skipping (no boss fight at this checkpoint)")
            continue

        print(f"[{folder_name}] Generating saves for {boss_name}...")
        generated = generate_saves_for_boss(
            boss_folder, boss_name, args.starter, args.dry_run
        )

        if args.validate and generated:
            print(f"  Validating...")
            for path in generated:
                ok, msg = validate_save(path)
                status = "OK" if ok else "FAIL"
                print(f"    {path.name}: {status} - {msg}")

        total += len(generated)
        print()

    print(f"Done. Generated {total} saves.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
