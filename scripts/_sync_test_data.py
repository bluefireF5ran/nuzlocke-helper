#!/usr/bin/env python3
"""Extract team data from .sav files and generate team_info.json in battle test data."""

import argparse
import json
import os
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.save.parse_save_binary import find_active_slot, get_section, parse_pokemon
from core.save.save_writer import extract_ot_info
from core.game_data import SPECIES_DATA, MOVE_DATA, BOSSES
from core.gen_mechanics import GEN

PROJECT_DIR = Path(__file__).resolve().parent.parent
SAVE_ROOT = PROJECT_DIR.parent / "Emulator" / "testSave" / "frlg"
TEST_DIR = PROJECT_DIR / "tests" / "battle_test_data" / "frlg"
BOSS_DATA_PATH = PROJECT_DIR / "data" / "frlg" / "bosses.json"

FOLDER_TO_BOSS = {
    "01_starter": None,
    "02_pre-22": "Rival - Route 22",
    "03_brock": "Brock",
    "04_rival_cerulean": "Rival - Cerulean City",
    "05_misty": "Misty",
    "06_rival_ss_anne": "Rival - S.S. Anne",
    "07_lt_surge": "Lt. Surge",
    "08_rival_tower": "Rival - Pokemon Tower",
    "09_giovanni_rocket": "Giovanni - Rocket Hideout",
    "10_erika": "Erika",
    "11_rival_silph": "Rival - Silph Co.",
    "12_giovanni_silph": "Giovanni - Silph Co.",
    "13_koga": "Koga",
    "14_sabrina": "Sabrina",
    "15_blaine": "Blaine",
    "16_giovanni": "Giovanni - Viridian Gym",
    "17_rival_22_rematch": "Rival - Route 22 Rematch",
    "18_pre_e4": None,
    "19_lorelei": "Lorelei",
    "20_bruno": "Bruno",
    "21_agatha": "Agatha",
    "22_lance": "Lance",
    "23_champion": "Champion",
}

QUALITY_MAP = {
    "team1_lucky": {"quality": "lucky", "seed": 11111, "team_id": 1},
    "team2_above_average": {"quality": "above_average", "seed": 22222, "team_id": 2},
    "team3_average": {"quality": "average", "seed": 33333, "team_id": 3},
    "team4_below_average": {"quality": "below_average", "seed": 44444, "team_id": 4},
    "team5_unlucky": {"quality": "unlucky", "seed": 55555, "team_id": 5},
}


def extract_party(save_path):
    """Extract party pokemon from a save file."""
    data = save_path.read_bytes()
    slot, _ = find_active_slot(data)
    sections = get_section(data, slot)
    pc = struct.unpack_from("<I", sections[1], 0x34)[0]

    party = []
    for i in range(pc):
        mon = parse_pokemon(sections[1], 0x38 + i * 100)
        sp_name = mon.get("species", "Unknown")
        level = mon.get("level", 5)
        nature = mon.get("nature", "Hardy")
        ivs = mon.get("ivs", {})
        evs = mon.get("evs", {})
        friendship = mon.get("friendship", 70)

        # Clean moves: parse_pokemon returns "MoveName (NNpp)"
        raw_moves = mon.get("moves", [])
        move_names = []
        for m in raw_moves:
            if isinstance(m, str):
                # Strip PP suffix like " (30pp)"
                name = m.split(" (")[0] if " (" in m else m
                move_names.append(name)

        # Species data for types/ability/growth_rate
        sp_data = SPECIES_DATA.get(sp_name)
        if sp_data is None:
            continue
        if isinstance(sp_data, tuple):
            types = sp_data[0] if sp_data else ["Normal"]
            abilities = sp_data[2] if len(sp_data) > 2 else []
        elif isinstance(sp_data, dict):
            types = sp_data.get("types", ["Normal"])
            abilities = sp_data.get("abilities", [])
        else:
            types = ["Normal"]
            abilities = []

        ability = abilities[0] if abilities else ""
        growth_rate = "Medium Fast"
        # Check growth_rate from JSON if available
        if isinstance(sp_data, dict):
            growth_rate = sp_data.get("growth_rate", "Medium Fast")

        item = mon.get("item", "")
        if isinstance(item, int) or item == 0 or item == "(none)":
            item = ""

        party.append({
            "species": sp_name,
            "level": level,
            "nature": nature,
            "ability": ability,
            "item": item,
            "ivs": ivs,
            "evs": evs,
            "types": types,
            "moves": move_names,
            "growth_rate": growth_rate,
            "friendship": friendship,
        })

    return party


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--boss", help="Specific boss folder name")
    args = parser.parse_args()

    os.environ["PYTHONUTF8"] = "1"
    os.environ["PYTHONIOENCODING"] = "utf-8"
    sys.stdout.reconfigure(encoding="utf-8")

    all_bosses = json.load(open(BOSS_DATA_PATH, encoding="utf-8"))

    total = 0
    total_updated = 0

    for boss_folder in sorted(SAVE_ROOT.iterdir()):
        if not boss_folder.is_dir():
            continue
        folder_name = boss_folder.name
        if args.boss and args.boss != folder_name:
            continue

        test_key = FOLDER_TO_BOSS.get(folder_name)
        if not test_key:
            continue

        boss_data = all_bosses.get(test_key)
        if not boss_data:
            continue

        boss_name = test_key
        level_cap = boss_data.get("level_cap", 50)
        boss_index = boss_data.get("order", 0)
        boss_team_raw = boss_data.get("pokemon", [])
        ai_flags = boss_data.get("ai_flags", 7)
        trainer_items = boss_data.get("trainer_items", [])

        for sav_file in sorted(boss_folder.glob("team*.sav")):
            sav_stem = sav_file.stem
            quality_info = QUALITY_MAP.get(sav_stem)
            if not quality_info:
                continue

            party = extract_party(sav_file)

            # Detect starter from party
            starter = None
            for mon in party:
                if mon["species"] in ("Squirtle", "Bulbasaur", "Charmander"):
                    starter = mon["species"]
                    break

            rival_starter = {
                "Squirtle": "Bulbasaur",
                "Bulbasaur": "Charmander",
                "Charmander": "Squirtle",
            }.get(starter, "Bulbasaur")

            # Filter boss team for correct rival starter
            boss_team_fmt = []
            for bm in boss_team_raw:
                notes = bm.get("notes", "")
                if "Rival starter:" not in notes:
                    boss_team_fmt.append({
                        "name": bm["name"],
                        "level": bm.get("level", level_cap),
                        "types": bm.get("types", []),
                        "moves": bm.get("moves", []),
                    })
                elif f"Rival starter: {rival_starter}" in notes:
                    boss_team_fmt.append({
                        "name": bm["name"],
                        "level": bm.get("level", level_cap),
                        "types": bm.get("types", []),
                        "moves": bm.get("moves", []),
                    })

            team_info = {
                "boss_name": boss_name,
                "boss_index": boss_index,
                "level_cap": level_cap,
                "starter": starter,
                "rival_starter": rival_starter,
                "quality": quality_info["quality"],
                "team_id": quality_info["team_id"],
                "seed": quality_info["seed"],
                "boss_team": boss_team_fmt,
                "trainer_items": trainer_items,
                "ai_flags": ai_flags,
                "party": party,
            }

            starter_lower = (starter or "squirtle").lower()
            test_dir = TEST_DIR / starter_lower / folder_name / sav_stem
            test_dir.mkdir(parents=True, exist_ok=True)
            out_path = test_dir / "team_info.json"

            action = "Updated" if out_path.exists() else "Created"
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(team_info, f, indent=2)

            species_str = ", ".join(m["species"] for m in party)
            print(f"  [{folder_name}] {action} {sav_stem}: {species_str}")
            total += 1
            if action == "Updated":
                total_updated += 1

    print(f"\nDone. {total} team_info.json processed ({total_updated} updated).")


if __name__ == "__main__":
    main()
