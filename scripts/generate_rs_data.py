"""Generate missing RS data files from pret pokeruby data and Emerald templates.

RS shares Hoenn with Emerald but has version differences:
- No move tutors (Emerald exclusive)
- Different wild encounters in some areas
- Different gifts
- Different available Pokemon (Groudon vs Kyogre, etc.)

This script reads pret_*.json files already in data/rs/ and generates
the curated game-specific JSON files the app expects.
"""

import json
import os
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
RS_DIR = DATA_DIR / "rs"
EMERALD_DIR = DATA_DIR / "emerald"


def load_json(path):
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_json(path, data, label=""):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    if isinstance(data, dict):
        print(f"  {label}: {len(data)} entries → {path.name}")
    elif isinstance(data, list):
        print(f"  {label}: {len(data)} entries → {path.name}")


def generate_water_encounters():
    """Convert pret_water_encounters.json → water_encounters.json (Emerald format)."""
    pret = load_json(RS_DIR / "pret_water_encounters.json")
    if not pret:
        print("  SKIP water_encounters: pret_water_encounters.json not found")
        return

    # pret format: {location: {method: [species, ...], ...}}
    # Emerald format: same structure — direct copy with species name cleanup
    result = {}
    for location, methods in pret.items():
        loc_data = {}
        for method, species_list in methods.items():
            # Clean up species names
            cleaned = []
            for sp in species_list:
                name = sp.replace("_", " ").title()
                # Fix special names
                fixes = {
                    "Mr Mime": "Mr. Mime",
                    "Ho Oh": "Ho-Oh",
                    "Porygon2": "Porygon2",
                    "Farfetch D": "Farfetch'd",
                    "Mime Jr": "Mime Jr.",
                    "Nidoran F": "Nidoran F",
                    "Nidoran M": "Nidoran M",
                    "Type Null": "Type: Null",
                    "Jangmo O": "Jangmo-o",
                    "Hakamo O": "Hakamo-o",
                    "Kommo O": "Kommo-o",
                    "Tapu Koko": "Tapu Koko",
                }
                cleaned.append(fixes.get(name, name))
            if cleaned:
                loc_data[method] = cleaned
        if loc_data:
            result[location] = loc_data

    save_json(RS_DIR / "water_encounters.json", result, "water_encounters")


def generate_gifts():
    """Generate RS gifts.json — starters, fossils, Castform, Beldum (post-game)."""
    gifts = [
        {
            "pokemon": "Treecko",
            "type": "starter",
            "location": "Littleroot Town",
            "when": "Roxanne",
            "badge_req": 0,
            "notes": "Grass starter from Professor Birch"
        },
        {
            "pokemon": "Torchic",
            "type": "starter",
            "location": "Littleroot Town",
            "when": "Roxanne",
            "badge_req": 0,
            "notes": "Fire starter from Professor Birch"
        },
        {
            "pokemon": "Mudkip",
            "type": "starter",
            "location": "Littleroot Town",
            "when": "Roxanne",
            "badge_req": 0,
            "notes": "Water starter from Professor Birch"
        },
        {
            "pokemon": "Wynaut",
            "type": "egg",
            "location": "Lavaridge Town",
            "when": "Flannery",
            "badge_req": 4,
            "notes": "Egg from woman near hot springs, lv5"
        },
        {
            "pokemon": "Castform",
            "type": "gift",
            "location": "Weather Institute",
            "when": "Winona",
            "badge_req": 6,
            "notes": "Gift after clearing Weather Institute, lv25"
        },
        {
            "pokemon": "Lileep",
            "type": "fossil",
            "location": "Devon Corp (Rustboro)",
            "when": "Roxanne",
            "badge_req": 1,
            "notes": "Revived from Root Fossil (Ruby exclusive), lv20"
        },
        {
            "pokemon": "Anorith",
            "type": "fossil",
            "location": "Devon Corp (Rustboro)",
            "when": "Roxanne",
            "badge_req": 1,
            "notes": "Revived from Claw Fossil (Sapphire exclusive), lv20"
        },
    ]
    save_json(RS_DIR / "gifts.json", gifts, "gifts")


def generate_tms():
    """Generate RS tms.json from pret_tms.json with badge requirements."""
    pret_tms = load_json(RS_DIR / "pret_tms.json")
    if not pret_tms:
        print("  SKIP tms: pret_tms.json not found")
        return

    # Badge requirements for RS TMs (curated)
    # RS has same 50 TMs as Emerald, same locations mostly
    emerald_tms = load_json(EMERALD_DIR / "tms.json")

    result = {}
    for key, data in pret_tms.items():
        if not key.startswith("TM"):
            continue
        tm_num = key
        move = data.get("move", data.get("name", ""))

        # Try to match with Emerald TM data for location/badge info
        emerald_tm = emerald_tms.get(tm_num, {})
        location = emerald_tm.get("location", "Unknown")
        badge_req = emerald_tm.get("badge_req", 0)
        renewable = emerald_tm.get("renewable", False)

        result[tm_num] = {
            "move": move,
            "location": location,
            "badge_req": badge_req,
            "renewable": renewable,
        }

    save_json(RS_DIR / "tms.json", result, "tms")


def generate_move_tutors():
    """RS has no move tutors (those were Emerald/FRLG exclusive)."""
    save_json(RS_DIR / "move_tutors.json", [], "move_tutors (empty — RS has none)")


def generate_key_item_progression():
    """HM/key item availability by gym leader for RS (same Hoenn as Emerald)."""
    # RS has identical HM progression to Emerald
    emerald_kip = load_json(EMERALD_DIR / "key_item_progression.json")
    if emerald_kip:
        save_json(RS_DIR / "key_item_progression.json", emerald_kip, "key_item_progression")
    else:
        # Manual fallback
        kip = {
            "mach_bike": "Wattson",
            "hm01_cut": "Roxanne",
            "hm02_fly": "Winona",
            "hm03_surf": "Norman",
            "hm04_strength": "Flannery",
            "hm05_flash": "Roxanne",
            "hm06_rock_smash": "Wattson",
            "hm07_waterfall": "Wallace",
            "hm08_dive": "Tate & Liza",
            "old_rod": "Roxanne",
            "good_rod": "Wattson",
            "super_rod": "Wallace",
            "go_goggles": "Flannery",
            "devon_scope": "Winona",
        }
        save_json(RS_DIR / "key_item_progression.json", kip, "key_item_progression")


def generate_surf_only_routes():
    """RS surf-only routes (same Hoenn region as Emerald)."""
    emerald_surf = load_json(EMERALD_DIR / "surf_only_routes.json")
    if emerald_surf:
        save_json(RS_DIR / "surf_only_routes.json", emerald_surf, "surf_only_routes")
    else:
        surf = [
            "Route 105", "Route 106", "Route 107", "Route 108", "Route 109",
            "Route 124", "Route 125", "Route 126", "Route 127", "Route 128",
            "Route 129", "Route 130", "Route 131", "Route 132", "Route 133", "Route 134",
            "Underwater Route 124", "Underwater Route 126", "Underwater Route 127",
            "Underwater Route 128", "Underwater Route 129",
            "Shoal Cave Low Tide Entrance Room", "Shoal Cave Low Tide Inner Room",
            "Abandoned Ship Rooms B1F", "Abandoned Ship Hidden Floor Corridors",
            "Seafloor Cavern Entrance", "Seafloor Cavern Room6", "Seafloor Cavern Room7",
        ]
        save_json(RS_DIR / "surf_only_routes.json", {"routes": surf}, "surf_only_routes")


def generate_route_access_requirements():
    """Route access requirements (HM gating) — same Hoenn as Emerald."""
    emerald_rar = load_json(EMERALD_DIR / "route_access_requirements.json")
    if emerald_rar:
        save_json(RS_DIR / "route_access_requirements.json", emerald_rar, "route_access_requirements")
    else:
        save_json(RS_DIR / "route_access_requirements.json", {}, "route_access_requirements (empty)")


def generate_items():
    """Battle-relevant held items for RS."""
    emerald_items = load_json(EMERALD_DIR / "items.json")
    if emerald_items:
        # RS items are very similar to Emerald
        save_json(RS_DIR / "items.json", emerald_items, "items (from Emerald)")
    else:
        save_json(RS_DIR / "items.json", {}, "items (empty)")


def generate_evolution_stones():
    """Evolution stones for RS."""
    emerald_stones = load_json(EMERALD_DIR / "evolution_stones.json")
    if emerald_stones:
        save_json(RS_DIR / "evolution_stones.json", emerald_stones, "evolution_stones")
    else:
        save_json(RS_DIR / "evolution_stones.json", {}, "evolution_stones (empty)")


def generate_met_locations():
    """RS met locations — same Gen 3 format as Emerald, very similar."""
    emerald_ml = load_json(EMERALD_DIR / "met_locations.json")
    if emerald_ml:
        # RS and Emerald share most Hoenn locations
        save_json(RS_DIR / "met_locations.json", emerald_ml, "met_locations (from Emerald)")
    else:
        save_json(RS_DIR / "met_locations.json", {}, "met_locations (empty)")


def generate_encounter_met_ids():
    """Map encounter route names → met location IDs for RS."""
    emerald_emi = load_json(EMERALD_DIR / "encounter_met_ids.json")
    if emerald_emi:
        # RS encounters have same names as Emerald for most routes
        save_json(RS_DIR / "encounter_met_ids.json", emerald_emi, "encounter_met_ids (from Emerald)")
    else:
        save_json(RS_DIR / "encounter_met_ids.json", {}, "encounter_met_ids (empty)")


def generate_gauntlets():
    """RS gauntlets — trainer sections between Pokemon Centers."""
    emerald_g = load_json(EMERALD_DIR / "gauntlets.json")
    if emerald_g:
        save_json(RS_DIR / "gauntlets.json", emerald_g, "gauntlets (from Emerald)")
    else:
        save_json(RS_DIR / "gauntlets.json", {}, "gauntlets (empty)")


def main():
    print("=== Generating RS data files ===\n")

    # Files that need pret conversion
    generate_water_encounters()
    generate_gifts()
    generate_tms()
    generate_move_tutors()

    # Files that can be copied from Emerald (same Hoenn region)
    generate_key_item_progression()
    generate_surf_only_routes()
    generate_route_access_requirements()
    generate_items()
    generate_evolution_stones()
    generate_met_locations()
    generate_encounter_met_ids()
    generate_gauntlets()

    # Verify all files
    print("\n=== RS data file inventory ===")
    expected = [
        "bosses.json", "catch_rates.json", "encounters.json", "evolutions.json",
        "game.json", "growth_rates.json", "gym_leaders.json", "learnsets.json",
        "moves.json", "rival_fights.json", "route_progression.json", "species.json",
        "starter_families.json", "tm_compat.json",
        # Newly generated:
        "water_encounters.json", "gifts.json", "tms.json", "move_tutors.json",
        "key_item_progression.json", "surf_only_routes.json",
        "route_access_requirements.json", "items.json", "evolution_stones.json",
        "met_locations.json", "encounter_met_ids.json", "gauntlets.json",
    ]
    for f in sorted(expected):
        exists = (RS_DIR / f).exists()
        status = "OK" if exists else "MISSING"
        print(f"  [{status}] {f}")

    print(f"\nDone! {len(expected)} files expected.")


if __name__ == "__main__":
    main()