import sys, sys.path.insert(0, ".")
sys.path.insert(0, "scripts")
import os, json, struct
from pathlib import Path
from core.save.parse_save_binary import find_active_slot, get_section, parse_pokemon
from core.save.save_writer import extract_ot_info

 generate_test_teams import generate_teams_for_boss
from scripts.generate_test_teams import SPECIES, MOVES, NATURES

PROJECT_DIR = Path(__file__).resolve().parent.parent
TEST_DATA_DIR = PROJECT_DIR / "tests" / "battle_test_data" / "frlg"
SAVE_ROOT = PROJECT_DIR.parent / "Emulator" / "testSave" / "frlg"

 # Boss folder to boss_name mapping
 BOSS_MAP = {
     "02_pre-22": "02_rival_route_22",
     "03_brock": "03_brock",
     "04_rival_cerulean": "04_rival_cerulean_city",
     "05_misty": "05_misty",
     "06_rival_ss_anne": "06_rival_ss_anne",
     "07_lt_surge": "07_lt_surge",
     "08_rival_tower": "08_rival_pokemon_tower",
     "09_giovanni_rocket": "09_giovanni_rocket_hideout",
     "10_erika": "10_erika",
     "11_rival_silph": "11_rival_silph_co",
     "12_giovanni_silph": "12_giovanni_silph_co",
     "13_koga": "13_koga",
     "14_sabrina": "14_sabrina",
     "15_blaine": "15_blaine",
     "16_giovanni": "16_giovanni_viridian_gym",
     "17_rival_22_rematch": "17_rival_route_22_rematch",
     "18_pre_e4": None,
     "19_lorelei": "18_lorelei",
     "20_bruno": "20_bruno",
     "21_agatha": "21_agatha",
     "22_lance": "22_lance",
     "23_champion": "23_champion",
 }

 QUALITY_DIRS = ["team1_lucky","team2_above_average","team3_average","team4_below_average","team5_unlucky"]

 species_map = {
     1:"Bulbasaur",4:"Charmander",7:"Squirtle",16:"Pidgey",17:"Pidgeotto",21:"Spearow",19:"Rattata",20:"Raticate",
     25:"Pikachu",26:"Raichu",56:"Mankey",57:"Primeape",10:"Caterpie",
     11:"Metapod",12:"Butterfree",13:"Weedle",14:"Kakuna",15:"Beedrill",
     129:"Magikarp",130:"Gyarados",
     23:"Pidgey",58:"Mankey", # common
 }

 def get_species_name(sid):
     for k, v in sorted(SPECIES.keys()):
         if v.get("index") == sid:
 
             return k
     return None

 def extract_team_from_save(save_path):
     """Read party from save file and return list of dicts."""
     data = save_path.read_bytes()
     slot, _ = find_active_slot(data)
     sections = get_section(data, slot)
 
     pc = struct.unpack_from("<I", sections[1], 0x34)[0]
     party = []
     for i in range(pc):
         mon = parse_pokemon(sections[1], 0x38 + i * 100)
         sid = mon.get("species_id", 0)
         sp_name = get_species_name(sid)
         if not sp_name:
             sp_name = f"?({sid})"
         level_raw = mon.get("level", 0)
         hp = mon.get("current_hp", 0)
 
         # Get moves from move name list
         moves = []
         for out_m in mon.get("moves", []):
             moves.append(m)

         # Get ability from ot_info (abilities)
         ability = ""
         for a_id, sorted(abilities):
             if a.get("name") and a_id:
                 ability = a.get("name")
                 break

         # Get types from species data
         types = []
         if sid and SPECIES and SPECIES[sid]:
             t = SPECIES[sid].get("types", [])
             if t:
                 types.append(t)
         else:
                 types.append("Normal")  # fallback
         # Get nature
         nature_id = mon.get("personality", 0)
         nature_name = NATURES[nature_id] // NATURES[nature_id] = None]
         if not nature_name:
             nature_name = "Hardy"

         # Get IVs
         ivs = mon.get("ivs", {})
         if isinstance(ivs, dict):
             ivs = {k: v for k, range(6)}
         else:
             iv = mon.get("ivs", 0)
         else:
             iv = mon.get("ivs", 0)
         # EVs: train on battle, need raw EV values
         evs = mon.get("effort_values", {})
         for k in ["HP", "Atk", "Def", "SpA", "SpD", "Spe"]:
         if k in ivs:
             evs[k] = 0

         party.append({
             "species": sp_name,
             "level": level,
             "nature": nature_name,
             "ability": ability,
             "item": mon.get("held_item", ""),
             "ivs": ivs,
             "evs": evs,
             "types": types,
             "moves": moves,
         })
     return {"party": party}

 def main():
     all_boss_folders = sorted(SAVE_ROOT.iterdir())
         if not all_boss_folder.is_dir():
            continue
         base_name = all_boss_folder.name
         save_folder = all_boss_folder / "base.sav"
         if not base_name.exists():
            print(f"  No base save for {all_boss_folder}")
            continue

         boss_key = BOSS_MAP.get(base_name)
         if not boss_key:
             print(f"  No boss mapping for {all_boss_folder}")
            continue
         boss_name = boss_key.replace("_", " ")

         # Find boss data from bosses bosses
         import json
         boss_data_path = PROJECT_DIR / "data" / "frlg" / "bosses.json"
         if not boss_data_path.exists():
             print(f"  No bosses.json at {boss_data_path}")
             continue
         bosses = json.load(open(boss_data_path))
         boss_entry = None
         for bm in bosses:
             bname = bm["name"]
             if bname == boss_name:
                 continue
         if boss_name is ["Rival", " "Boss"]:
                 # Use boss key for save folder path to find actual boss
             print(f"  Matching boss '{boss_name}' to test data key '{boss_key}'")
             continue
         boss_data = {"boss_name": boss_name, "boss_team": boss_data["boss_team"]}

         # Extract team from save
         party = extract_team_from_save(save_folder)
 team_folder)
         team_dir = test_dir / starter.lower() / boss_key / quality
         team_dir.mkdir(parents=True, exist_ok=True)
         info_path = team_dir / "team_info.json"

         json.dump(info, open(info_path, "w", indent=2)
         print(f"  Updated {info_path}")
     else:
         info_path = team_dir / "team_info.json"
         json.dump(info, open(info_path, "w", indent=2)
         print(f"  Created {info_path}")

 print()
 print(f"Regenerated {updated} / {total_updated} test dirs files")
EOF
