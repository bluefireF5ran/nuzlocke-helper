"""Extract game data from pret decompilation repos into Nuzlocke Helper data/ format.

Reads from:
  repos/pret/pokefirered/   (Gen 3 FRLG)
  repos/pret/pokeemerald/   (Gen 3 Emerald)
  repos/pret/pokeruby/      (Gen 3 RS)
  repos/pret/pokeplatinum/  (Gen 4 Platinum)

Outputs to:
  data/{game_id}/pret_encounters.json      — all land encounters by map
  data/{game_id}/pret_water_encounters.json — surf/rod encounters by map
  data/{game_id}/pret_trainers.json         — all trainer parties
  data/{game_id}/pret_tms.json              — TM→move mappings
  data/{game_id}/pret_items.json            — item definitions
  data/{game_id}/pret_gifts.json            — in-game trades/gifts

Usage:
  python scripts/extract_pret_data.py               (extract all games)
  python scripts/extract_pret_data.py frlg           (extract FRLG only)
  python scripts/extract_pret_data.py platinum       (extract Platinum only)
  python scripts/extract_pret_data.py --encounters   (encounters only, all games)
  python scripts/extract_pret_data.py frlg --trainers (trainers only, FRLG)
"""

import json
import re
import sys
from pathlib import Path
from collections import OrderedDict

# ── Paths ────────────────────────────────────────────────────────────────────

SCRIPT_DIR = Path(__file__).resolve().parent
WORKSPACE = SCRIPT_DIR.parent.parent          # Pokemon/
HELPER = WORKSPACE / "Nuzlocke_Helper"
PRET_DIR = WORKSPACE / "repos" / "pret"

# ── Game configs ─────────────────────────────────────────────────────────────

GAME_CONFIGS = {
    "frlg": {
        "gen": 3,
        "pret_repo": "pokefirered",
        "data_dir": "src/data",
        "label": "FireRed/LeafGreen",
    },
    "emerald": {
        "gen": 3,
        "pret_repo": "pokeemerald",
        "data_dir": "src/data",
        "label": "Emerald",
    },
    "rs": {
        "gen": 3,
        "pret_repo": "pokeruby",
        "data_dir": "src/data",
        "label": "Ruby/Sapphire",
    },
    "platinum": {
        "gen": 4,
        "pret_repo": "pokeplatinum",
        "data_dir": "res",
        "label": "Platinum",
    },
}

# ── Name helpers ─────────────────────────────────────────────────────────────

def species_name(raw: str) -> str:
    """Convert SPECIES_PIKACHU → Pikachu, SPECIES_NIDORAN_F → Nidoran F, etc."""
    name = raw.replace("SPECIES_", "")
    # Special cases
    special = {
        "NIDORAN_M": "Nidoran M",
        "NIDORAN_F": "Nidoran F",
        "MR_MIME": "Mr. Mime",
        "FARFETCHD": "Farfetch'd",
        "HO_OH": "Ho-Oh",
        "MIME_JR": "Mime Jr.",
        "PORYGON_Z": "Porygon-Z",
        "PORYGON2": "Porygon2",
    }
    if name in special:
        return special[name]
    # Title-case with spaces
    return name.replace("_", " ").title()


def move_name(raw: str) -> str:
    """Convert MOVE_THUNDER_WAVE → Thunder Wave, etc."""
    name = raw.replace("MOVE_", "")
    if name == "NONE":
        return None
    return name.replace("_", " ").title()


def item_name(raw: str) -> str:
    """Convert ITEM_SITRUS_BERRY → Sitrus Berry, etc."""
    name = raw.replace("ITEM_", "")
    if name == "NONE":
        return None
    return name.replace("_", " ").title()


def map_to_location(map_name: str) -> str:
    """Convert MAP_ROUTE1 → Route 1, MAP_CERULEAN_CITY → Cerulean City, etc."""
    loc = map_name.replace("MAP_", "")
    # Handle route numbers
    loc = re.sub(r'ROUTE(\d+)', r'Route \1', loc)
    # Replace underscores with spaces, title case
    loc = loc.replace("_", " ").title()
    # Fix common patterns
    loc = loc.replace("Pokemon ", "Pokémon ")
    loc = loc.replace("Ssanne", "S.S. Anne")
    loc = loc.replace("Mt ", "Mt. ")
    return loc


# ══════════════════════════════════════════════════════════════════════════════
# ENCOUNTERS — Gen 3 (monolithic wild_encounters.json)
# ══════════════════════════════════════════════════════════════════════════════

def _extract_species_list(mons_data: list) -> list:
    """Extract unique species from a mons array, preserving order."""
    pokemon = []
    seen = set()
    for mon in mons_data:
        sp_raw = mon.get("species", "SPECIES_NONE")
        if sp_raw == "SPECIES_NONE":
            continue
        sp = species_name(sp_raw)
        if sp not in seen:
            seen.add(sp)
            pokemon.append(sp)
    return pokemon


def _level_range(mons_data: list) -> str:
    """Get min-max level range string from mons array."""
    levels = []
    for mon in mons_data:
        levels.append(mon.get("min_level", mon.get("level", 0)))
        levels.append(mon.get("max_level", mon.get("level", 0)))
    levels = [l for l in levels if l > 0]
    if not levels:
        return ""
    return f"{min(levels)}-{max(levels)}"


def extract_encounters_gen3(game_id: str, config: dict):
    """Parse pokefirered/pokeemerald/pokeruby wild_encounters.json.

    FRLG has version-split entries (FireRed + LeafGreen for each map).
    We merge them: shared species go in 'pokemon', version-exclusives
    go in 'fr_only' / 'lg_only' keys.
    """
    repo = PRET_DIR / config["pret_repo"]
    enc_file = repo / config["data_dir"] / "wild_encounters.json"
    if not enc_file.exists():
        print(f"  ✗ {enc_file} not found")
        return

    with open(enc_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    encounters_out = OrderedDict()
    water_out = OrderedDict()

    # fishing groups definition (from the fields header)
    fishing_groups = {}
    for group in data.get("wild_encounter_groups", []):
        for field in group.get("fields", []):
            if field["type"] == "fishing_mons" and "groups" in field:
                fishing_groups = field["groups"]
                break

        # Group encounters by map to merge version variants
        by_map = {}
        for enc in group.get("encounters", []):
            map_name = enc.get("map", "")
            label = enc.get("base_label", "")

            # Determine version from base_label
            version = "neutral"
            if "_FireRed" in label:
                version = "fr"
            elif "_LeafGreen" in label:
                version = "lg"

            if map_name not in by_map:
                by_map[map_name] = {}
            # For Altering Cave duplicates, keep only the first entry per version
            if version not in by_map[map_name]:
                by_map[map_name][version] = enc

        for map_name, versions in by_map.items():
            location = map_to_location(map_name)

            # Decide which entries to process
            fr_enc = versions.get("fr")
            lg_enc = versions.get("lg")
            neutral_enc = versions.get("neutral")

            # ── Land encounters ──
            if neutral_enc and "land_mons" in neutral_enc:
                # No version split
                land = neutral_enc["land_mons"]
                pokemon = _extract_species_list(land.get("mons", []))
                if pokemon:
                    encounters_out[location] = {
                        "pokemon": pokemon,
                        "levels": _level_range(land.get("mons", [])),
                    }
            elif fr_enc or lg_enc:
                # Merge FR + LG
                fr_land = fr_enc.get("land_mons", {}).get("mons", []) if fr_enc else []
                lg_land = lg_enc.get("land_mons", {}).get("mons", []) if lg_enc else []
                fr_sp = _extract_species_list(fr_land)
                lg_sp = _extract_species_list(lg_land)

                fr_set = set(fr_sp)
                lg_set = set(lg_sp)
                shared = [s for s in fr_sp if s in lg_set]  # preserve FR order
                fr_only = [s for s in fr_sp if s not in lg_set]
                lg_only = [s for s in lg_sp if s not in fr_set]

                all_mons = fr_land if fr_land else lg_land
                if shared or fr_only or lg_only:
                    entry = {"pokemon": shared}
                    if all_mons:
                        entry["levels"] = _level_range(all_mons)
                    if fr_only:
                        entry["fr_only"] = fr_only
                    if lg_only:
                        entry["lg_only"] = lg_only
                    encounters_out[location] = entry

            # ── Water encounters (usually identical between versions, use FR or neutral) ──
            water_enc = neutral_enc or fr_enc or lg_enc
            if not water_enc:
                continue

            water_entry = {}

            if "water_mons" in water_enc:
                water = water_enc["water_mons"]
                surf_mons = _extract_species_list(water.get("mons", []))
                if surf_mons:
                    water_entry["surf"] = surf_mons

                # Check if LG has different water mons
                if lg_enc and "water_mons" in lg_enc and fr_enc:
                    lg_surf = _extract_species_list(lg_enc["water_mons"].get("mons", []))
                    if set(lg_surf) != set(surf_mons):
                        water_entry["surf_fr"] = surf_mons
                        water_entry["surf_lg"] = lg_surf

            if "fishing_mons" in water_enc:
                fish = water_enc["fishing_mons"]
                mons_list = fish.get("mons", [])

                old_rod_idx = fishing_groups.get("old_rod", [0, 1])
                good_rod_idx = fishing_groups.get("good_rod", [2, 3, 4])
                super_rod_idx = fishing_groups.get("super_rod", [5, 6, 7, 8, 9])

                for rod_name, indices in [("old_rod", old_rod_idx), ("good_rod", good_rod_idx), ("super_rod", super_rod_idx)]:
                    rod_mons = []
                    seen = set()
                    for i in indices:
                        if i < len(mons_list):
                            sp_raw = mons_list[i]["species"]
                            if sp_raw == "SPECIES_NONE":
                                continue
                            sp = species_name(sp_raw)
                            if sp not in seen:
                                seen.add(sp)
                                rod_mons.append(sp)
                    if rod_mons:
                        water_entry[rod_name] = rod_mons

            if "rock_smash_mons" in water_enc:
                rock = water_enc["rock_smash_mons"]
                rs_mons = _extract_species_list(rock.get("mons", []))
                if rs_mons:
                    water_entry["rock_smash"] = rs_mons

            if water_entry:
                water_out[location] = water_entry

    # Write outputs
    out_dir = HELPER / "data" / game_id
    out_dir.mkdir(parents=True, exist_ok=True)

    enc_path = out_dir / "pret_encounters.json"
    with open(enc_path, "w", encoding="utf-8") as f:
        json.dump(encounters_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {enc_path.name}: {len(encounters_out)} locations")

    water_path = out_dir / "pret_water_encounters.json"
    with open(water_path, "w", encoding="utf-8") as f:
        json.dump(water_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {water_path.name}: {len(water_out)} locations with water/fishing")


# ══════════════════════════════════════════════════════════════════════════════
# ENCOUNTERS — Gen 4 (individual encounter JSON files)
# ══════════════════════════════════════════════════════════════════════════════

def extract_encounters_gen4(game_id: str, config: dict):
    """Parse pokeplatinum res/field/encounters/*.json."""
    repo = PRET_DIR / config["pret_repo"]
    enc_dir = repo / config["data_dir"] / "field" / "encounters"
    if not enc_dir.exists():
        print(f"  ✗ {enc_dir} not found")
        return

    encounters_out = OrderedDict()
    water_out = OrderedDict()

    enc_files = sorted(enc_dir.glob("encounters_*.json"))
    for enc_file in enc_files:
        # Derive location name from filename: encounters_route_201.json → Route 201
        loc_raw = enc_file.stem.replace("encounters_", "")
        location = loc_raw.replace("_", " ").title()
        location = re.sub(r'Route (\d+)', r'Route \1', location)
        location = location.replace("Mt ", "Mt. ")

        with open(enc_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        # ── Land encounters ──
        if data.get("land_rate", 0) > 0 and "land_encounters" in data:
            pokemon = []
            seen = set()
            level_min = float('inf')
            level_max = 0
            for mon in data["land_encounters"]:
                sp = species_name(mon["species"])
                lvl = mon.get("level", 0)
                if lvl:
                    level_min = min(level_min, lvl)
                    level_max = max(level_max, lvl)
                if sp not in seen and mon["species"] != "SPECIES_NONE":
                    seen.add(sp)
                    pokemon.append(sp)
            if pokemon:
                entry = {"pokemon": pokemon}
                if level_min <= level_max:
                    entry["levels"] = f"{level_min}-{level_max}" if level_min != level_max else str(level_min)
                # Day/night are replacement species for certain slots
                if "day" in data:
                    day_sp = list(dict.fromkeys(species_name(s) for s in data["day"] if s != "SPECIES_NONE"))
                    day_extra = [s for s in day_sp if s not in seen]
                    if day_extra:
                        entry["day_pokemon"] = day_extra
                if "night" in data:
                    night_sp = list(dict.fromkeys(species_name(s) for s in data["night"] if s != "SPECIES_NONE"))
                    night_extra = [s for s in night_sp if s not in seen]
                    if night_extra:
                        entry["night_pokemon"] = night_extra
                if "swarms" in data:
                    swarm_sp = list(dict.fromkeys(species_name(s) for s in data["swarms"] if s != "SPECIES_NONE"))
                    swarm_extra = [s for s in swarm_sp if s not in seen]
                    if swarm_extra:
                        entry["swarm"] = swarm_extra
                if "radar" in data:
                    radar_sp = list(dict.fromkeys(species_name(s) for s in data["radar"] if s != "SPECIES_NONE"))
                    radar_extra = [s for s in radar_sp if s not in seen]
                    if radar_extra:
                        entry["radar"] = radar_extra
                encounters_out[location] = entry

        # ── Water encounters ──
        water_entry = {}
        for rod_key, rate_key in [("surf", "surf_rate"), ("old_rod", "old_rod_rate"),
                                   ("good_rod", "good_rod_rate"), ("super_rod", "super_rod_rate")]:
            enc_key = rod_key + "_encounters"
            if data.get(rate_key, 0) > 0 and enc_key in data:
                rod_mons = []
                seen = set()
                for mon in data[enc_key]:
                    sp_raw = mon.get("species", "SPECIES_NONE")
                    if sp_raw == "SPECIES_NONE":
                        continue
                    sp = species_name(sp_raw)
                    if sp not in seen:
                        seen.add(sp)
                        rod_mons.append(sp)
                if rod_mons:
                    water_entry[rod_key] = rod_mons

        if water_entry:
            water_out[location] = water_entry

    # Write outputs
    out_dir = HELPER / "data" / game_id
    out_dir.mkdir(parents=True, exist_ok=True)

    enc_path = out_dir / "pret_encounters.json"
    with open(enc_path, "w", encoding="utf-8") as f:
        json.dump(encounters_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {enc_path.name}: {len(encounters_out)} locations")

    water_path = out_dir / "pret_water_encounters.json"
    with open(water_path, "w", encoding="utf-8") as f:
        json.dump(water_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {water_path.name}: {len(water_out)} locations with water/fishing")


# ══════════════════════════════════════════════════════════════════════════════
# TRAINERS — Gen 3 (trainers.h + trainer_parties.h)
# ══════════════════════════════════════════════════════════════════════════════

def extract_trainers_gen3(game_id: str, config: dict):
    """Parse trainers.h and trainer_parties.h from Gen 3 repos.

    Handles both formats:
    - pokefirered/pokeemerald: .party = MACRO(sParty_Name)
    - pokeruby: .party = {.Type = gTrainerParty_Name}
    """
    repo = PRET_DIR / config["pret_repo"]

    # Find trainers file (may be trainers.h or trainers_en.h)
    trainers_file = repo / config["data_dir"] / "trainers.h"
    if not trainers_file.exists():
        trainers_file = repo / config["data_dir"] / "trainers_en.h"
    parties_file = repo / config["data_dir"] / "trainer_parties.h"

    if not trainers_file.exists() or not parties_file.exists():
        print(f"  ✗ trainer files not found in {repo / config['data_dir']}")
        return

    # ── Parse trainer_parties.h ──
    parties = {}
    with open(parties_file, "r", encoding="utf-8") as f:
        content = f.read()

    # Match each party definition (both sParty_Name and gTrainerParty_Name)
    # Handles both `static const struct` and `const struct`
    party_pattern = re.compile(
        r'(?:static\s+)?const\s+struct\s+(\w+)\s+(\w+)\[\]\s*=\s*\{(.*?)\};',
        re.DOTALL
    )

    for m in party_pattern.finditer(content):
        struct_type = m.group(1)
        party_name = m.group(2)
        body = m.group(3)

        has_item = "Item" in struct_type and "NoItem" not in struct_type
        has_moves = "CustomMoves" in struct_type

        # Parse each mon in the party
        # Use balanced brace matching to handle nested {moves} fields
        mons = []
        depth = 0
        mon_start = None
        for i, ch in enumerate(body):
            if ch == '{':
                if depth == 0:
                    mon_start = i
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0 and mon_start is not None:
                    mon_text = body[mon_start + 1 : i]
                    mon_start = None

                    # Extract fields (handle both .lvl and .level)
                    sp_m = re.search(r'\.species\s*=\s*(\w+)', mon_text)
                    lvl_m = re.search(r'\.(?:lvl|level)\s*=\s*(\d+)', mon_text)
                    iv_m = re.search(r'\.iv\s*=\s*(\d+)', mon_text)

                    if not sp_m or not lvl_m:
                        continue

                    mon_data = {
                        "species": species_name(sp_m.group(1)),
                        "level": int(lvl_m.group(1)),
                    }
                    if iv_m:
                        mon_data["iv"] = int(iv_m.group(1))

                    if has_item:
                        item_m = re.search(r'\.heldItem\s*=\s*(\w+)', mon_text)
                        if item_m:
                            it = item_name(item_m.group(1))
                            if it:
                                mon_data["item"] = it

                    if has_moves:
                        # Handle both: .moves = {MOVE_A, MOVE_B} (FRLG/Emerald)
                        #          and: .moves = MOVE_A, MOVE_B   (Ruby)
                        moves_m = re.search(r'\.moves\s*=\s*\{([^}]+)\}', mon_text)
                        if not moves_m:
                            moves_m = re.search(r'\.moves\s*=\s*(MOVE_\w+(?:\s*,\s*MOVE_\w+)*)', mon_text)
                        if moves_m:
                            moves_raw = [m.strip() for m in moves_m.group(1).split(",")]
                            moves = [move_name(m) for m in moves_raw if move_name(m)]
                            if moves:
                                mon_data["moves"] = moves

                    mons.append(mon_data)

        if mons:
            parties[party_name] = mons

    # ── Parse trainers.h ──
    trainers_out = OrderedDict()
    with open(trainers_file, "r", encoding="utf-8") as f:
        content = f.read()

    trainer_pattern = re.compile(
        r'\[(\w+)\]\s*=\s*\{(.*?)\},?\s*(?=\[|\Z)',
        re.DOTALL
    )

    for m in trainer_pattern.finditer(content):
        trainer_id = m.group(1)
        body = m.group(2)

        if trainer_id == "TRAINER_NONE":
            continue

        name_m = re.search(r'\.trainerName\s*=\s*_\("([^"]*)"\)', body)
        class_m = re.search(r'\.trainerClass\s*=\s*(\w+)', body)
        double_m = re.search(r'\.doubleBattle\s*=\s*(\w+)', body)
        items_m = re.search(r'\.items\s*=\s*\{([^}]*)\}', body)
        # Get party - handle both macro style and struct assignment style
        # Style 1 (FRLG/Emerald): .party = NO_ITEM_CUSTOM_MOVES(sParty_Name)
        party_m = re.search(r'\.party\s*=\s*\w+\((\w+)\)', body)
        if not party_m:
            # Style 2 (Ruby): .party = {.NoItemDefaultMoves = gTrainerParty_Name}
            party_m = re.search(r'\.party\s*=\s*\{[^}]*=\s*(\w+)\s*\}', body)

        trainer_name = name_m.group(1) if name_m else trainer_id
        trainer_class = class_m.group(1).replace("TRAINER_CLASS_", "").replace("_", " ").title() if class_m else ""
        is_double = double_m and double_m.group(1) == "TRUE"

        # Parse items
        t_items = []
        if items_m:
            raw_items = [i.strip() for i in items_m.group(1).split(",") if i.strip()]
            t_items = [item_name(i) for i in raw_items if item_name(i)]

        # Get party
        party = []
        if party_m:
            party_key = party_m.group(1)
            party = parties.get(party_key, [])

        if not party:
            continue  # Skip trainers with no party (DUMMY entries)

        # Clean up trainer name — make it readable
        display_name = trainer_name.title() if trainer_name == trainer_name.upper() else trainer_name

        entry = {
            "name": display_name,
            "class": trainer_class,
            "trainer_id": trainer_id,
            "party": party,
        }
        if is_double:
            entry["double_battle"] = True
        if t_items:
            entry["items"] = t_items

        trainers_out[trainer_id] = entry

    # Write output
    out_dir = HELPER / "data" / game_id
    out_dir.mkdir(parents=True, exist_ok=True)

    out_path = out_dir / "pret_trainers.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(trainers_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {out_path.name}: {len(trainers_out)} trainers ({sum(len(t['party']) for t in trainers_out.values())} total mons)")


# ══════════════════════════════════════════════════════════════════════════════
# TRAINERS — Gen 4 (individual JSON files)
# ══════════════════════════════════════════════════════════════════════════════

def extract_trainers_gen4(game_id: str, config: dict):
    """Parse pokeplatinum res/trainers/data/*.json."""
    repo = PRET_DIR / config["pret_repo"]
    trainer_dir = repo / config["data_dir"] / "trainers" / "data"
    if not trainer_dir.exists():
        print(f"  ✗ {trainer_dir} not found")
        return

    trainers_out = OrderedDict()
    trainer_files = sorted(trainer_dir.glob("*.json"))

    for tf in trainer_files:
        if tf.stem == "none":
            continue

        with open(tf, "r", encoding="utf-8") as f:
            data = json.load(f)

        trainer_id = tf.stem
        party = []
        for mon in data.get("party", []):
            mon_data = {
                "species": species_name(mon["species"]),
                "level": mon["level"],
            }
            held = mon.get("item")
            if held and held not in (None, "ITEM_NONE"):
                mon_data["item"] = item_name(held)
            raw_moves = mon.get("moves") or []
            moves = [move_name(m) for m in raw_moves if move_name(m)]
            if moves:
                mon_data["moves"] = moves
            if mon.get("iv_scale", 0) > 0:
                mon_data["iv_scale"] = mon["iv_scale"]
            party.append(mon_data)

        if not party:
            continue

        trainer_class = data.get("class", "").replace("TRAINER_CLASS_", "").replace("_", " ").title()

        entry = {
            "name": data.get("name", trainer_id),
            "class": trainer_class,
            "trainer_id": trainer_id,
            "party": party,
        }
        if data.get("double_battle"):
            entry["double_battle"] = True
        items = [item_name(i) for i in data.get("items", []) if item_name(i)]
        if items:
            entry["items"] = items

        trainers_out[trainer_id] = entry

    # Write output
    out_dir = HELPER / "data" / game_id
    out_dir.mkdir(parents=True, exist_ok=True)

    out_path = out_dir / "pret_trainers.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(trainers_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {out_path.name}: {len(trainers_out)} trainers ({sum(len(t['party']) for t in trainers_out.values())} total mons)")


# ══════════════════════════════════════════════════════════════════════════════
# TMs — Gen 3 (items.json with moveId field)
# ══════════════════════════════════════════════════════════════════════════════

def extract_tms_gen3(game_id: str, config: dict):
    """Parse items.json (FRLG) or items.h (Emerald/Ruby) to extract TM→move mappings and items."""
    repo = PRET_DIR / config["pret_repo"]
    items_json = repo / config["data_dir"] / "items.json"
    items_h = repo / config["data_dir"] / "items.h"
    items_h_en = repo / config["data_dir"] / "items_en.h"

    if items_json.exists():
        _extract_tms_from_json(game_id, items_json)
    elif items_h.exists():
        _extract_tms_from_header(game_id, items_h, repo)
    elif items_h_en.exists():
        _extract_tms_from_header(game_id, items_h_en, repo)
    else:
        print(f"  ✗ No items file found in {repo / config['data_dir']}")


def _extract_tms_from_json(game_id: str, items_file: Path):
    """Parse items.json (FRLG format) for TM/HM→move and items."""

    with open(items_file, "r", encoding="utf-8") as f:
        raw = json.load(f)

    items_data = raw.get("items", raw) if isinstance(raw, dict) else raw

    tms_out = OrderedDict()
    items_out = OrderedDict()

    for entry in items_data:
        english = entry.get("english", "")
        item_id = entry.get("itemId", "")
        pocket = entry.get("pocket", "")

        # TM/HM entries have moveId
        if "moveId" in entry and entry["moveId"]:
            move = entry["moveId"]
            # Convert camelCase → Title Case
            move_display = re.sub(r'([A-Z])', r' \1', move).strip().title()
            # Fix common move name issues
            move_display = move_display.replace("Hi Jump Kick", "Hi Jump Kick")

            key = f"{english} {move_display}" if not english.startswith("HM") else f"{english} {move_display}"
            tms_out[english] = {
                "move": move_display,
                "item_id": item_id,
            }

        # All item definitions
        if english:
            items_out[english] = {
                "item_id": item_id,
                "pocket": pocket.replace("POCKET_", "").replace("_", " ").title() if pocket else "",
                "price": entry.get("price", 0),
            }
            desc = entry.get("description_english", "")
            if desc:
                items_out[english]["description"] = desc
            if entry.get("importance", 0) > 0:
                items_out[english]["key_item"] = True
            field_use = entry.get("fieldUseFunc", "")
            if field_use == "FieldUseFunc_EvoItem":
                items_out[english]["evolution_item"] = True

    # Write outputs
    out_dir = HELPER / "data" / game_id
    out_dir.mkdir(parents=True, exist_ok=True)

    tms_path = out_dir / "pret_tms.json"
    with open(tms_path, "w", encoding="utf-8") as f:
        json.dump(tms_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {tms_path.name}: {len(tms_out)} TMs/HMs")

    items_path = out_dir / "pret_items.json"
    with open(items_path, "w", encoding="utf-8") as f:
        json.dump(items_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {items_path.name}: {len(items_out)} items")


def _extract_tms_from_header(game_id: str, items_file: Path, repo: Path):
    """Parse items.h/.h_en (Emerald/Ruby) for TM→move from item_to_tm_hm_table."""
    # TM→move mapping typically lives in a separate include
    # Try to find the TM table
    tms_out = OrderedDict()
    items_out = OrderedDict()

    with open(items_file, "r", encoding="utf-8") as f:
        content = f.read()

    # Parse item entries from C struct: { .name = _("TM01"), .itemId = ITEM_TM01, ... }
    item_pattern = re.compile(
        r'\{\s*(.*?)\}',
        re.DOTALL
    )

    for m in item_pattern.finditer(content):
        body = m.group(1)
        name_m = re.search(r'\.name\s*=\s*_\("([^"]*)"\)', body)
        item_id_m = re.search(r'\.itemId\s*=\s*(\w+)', body)
        pocket_m = re.search(r'\.pocket\s*=\s*(\w+)', body)
        price_m = re.search(r'\.price\s*=\s*(\d+)', body)
        importance_m = re.search(r'\.importance\s*=\s*(\d+)', body)

        if not name_m:
            continue

        english = name_m.group(1)
        item_id = item_id_m.group(1) if item_id_m else ""
        pocket = pocket_m.group(1).replace("POCKET_", "").replace("_", " ").title() if pocket_m else ""
        price = int(price_m.group(1)) if price_m else 0

        items_out[english] = {
            "item_id": item_id,
            "pocket": pocket,
            "price": price,
        }
        if importance_m and int(importance_m.group(1)) > 0:
            items_out[english]["key_item"] = True

    # TM→move mapping: look in include/constants/tms_hms.h
    tm_table = None
    for candidate in [
        repo / "include" / "constants" / "tms_hms.h",
        repo / "src" / "data" / "tms_hms.h",
    ]:
        if candidate.exists():
            tm_table = candidate
            break

    if tm_table:
        with open(tm_table, "r", encoding="utf-8") as f:
            tm_content = f.read()

        # Parse FOREACH_TM(F) \ F(FOCUS_PUNCH) \ F(DRAGON_CLAW) ...
        tm_moves = re.findall(r'F\((\w+)\)', tm_content.split("FOREACH_HM")[0]
                              if "FOREACH_HM" in tm_content else tm_content)
        # Parse FOREACH_HM(F)
        hm_moves = []
        if "FOREACH_HM" in tm_content:
            hm_section = tm_content.split("FOREACH_HM")[1].split("#define")[0] if "#define" in tm_content.split("FOREACH_HM")[1] else tm_content.split("FOREACH_HM")[1]
            # Find the first block after FOREACH_HM
            hm_block_match = re.search(r'FOREACH_HM\(F\)\s*\\(.*?)(?:#define|\Z)', tm_content, re.DOTALL)
            if hm_block_match:
                hm_moves = re.findall(r'F\((\w+)\)', hm_block_match.group(1))

        for i, move_raw in enumerate(tm_moves, 1):
            move_display = move_raw.replace("_", " ").title()
            tm_name = f"TM{i:02d}"
            tms_out[tm_name] = {
                "move": move_display,
                "item_id": f"ITEM_{tm_name}",
            }

        for i, move_raw in enumerate(hm_moves, 1):
            move_display = move_raw.replace("_", " ").title()
            hm_name = f"HM{i:02d}"
            tms_out[hm_name] = {
                "move": move_display,
                "item_id": f"ITEM_{hm_name}",
            }

        # Fallback: try ITEM_TM01_MOVE_NAME defines (Ruby format in include/constants/items.h)
        if not tm_moves:
            tm_items_h = repo / "include" / "constants" / "items.h"
            if tm_items_h.exists():
                with open(tm_items_h, "r", encoding="utf-8") as f:
                    items_h_content = f.read()
                # Pattern: #define ITEM_TM01_FOCUS_PUNCH 289
                tm_defines = re.findall(r'ITEM_(TM\d+|HM\d+)_(\w+)\s+\d+', items_h_content)
                for tm_name, move_raw in tm_defines:
                    move_display = move_raw.replace("_", " ").title()
                    tms_out[tm_name] = {
                        "move": move_display,
                        "item_id": f"ITEM_{tm_name}_{move_raw}",
                    }

    # Fallback for repos without tms_hms.h: try ITEM_TM01_MOVE_NAME defines
    if not tms_out:
        tm_items_h = repo / "include" / "constants" / "items.h"
        if tm_items_h.exists():
            with open(tm_items_h, "r", encoding="utf-8") as f:
                items_h_content = f.read()
            tm_defines = re.findall(r'ITEM_(TM\d+|HM\d+)_(\w+)\s+\d+', items_h_content)
            for tm_name, move_raw in tm_defines:
                move_display = move_raw.replace("_", " ").title()
                tms_out[tm_name] = {
                    "move": move_display,
                    "item_id": f"ITEM_{tm_name}_{move_raw}",
                }

    out_dir = HELPER / "data" / game_id
    out_dir.mkdir(parents=True, exist_ok=True)

    tms_path = out_dir / "pret_tms.json"
    with open(tms_path, "w", encoding="utf-8") as f:
        json.dump(tms_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {tms_path.name}: {len(tms_out)} TMs/HMs")

    items_path = out_dir / "pret_items.json"
    with open(items_path, "w", encoding="utf-8") as f:
        json.dump(items_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {items_path.name}: {len(items_out)} items")


# ══════════════════════════════════════════════════════════════════════════════
# IN-GAME TRADES — Gen 3 (ingame_trades.h)
# ══════════════════════════════════════════════════════════════════════════════

def extract_gifts_gen3(game_id: str, config: dict):
    """Parse ingame_trades.h / trade.h from Gen 3 repos."""
    repo = PRET_DIR / config["pret_repo"]
    # Try different file names used by different repos
    trades_file = None
    for name in ["ingame_trades.h", "trade.h"]:
        candidate = repo / config["data_dir"] / name
        if candidate.exists():
            trades_file = candidate
            break
    if not trades_file:
        print(f"  ✗ No trades file found in {repo / config['data_dir']} (skipping gifts)")
        return

    with open(trades_file, "r", encoding="utf-8") as f:
        content = f.read()

    gifts_out = []

    # Match each trade entry
    trade_pattern = re.compile(r'\{([^}]+)\}', re.DOTALL)
    for m in trade_pattern.finditer(content):
        body = m.group(1)

        sp_m = re.search(r'\.species\s*=\s*(\w+)', body)
        nick_m = re.search(r'\.nickname\s*=\s*_\("([^"]*)"\)', body)
        req_m = re.search(r'\.requestedSpecies\s*=\s*(\w+)', body)

        if not sp_m:
            continue

        sp = species_name(sp_m.group(1))
        nickname = nick_m.group(1) if nick_m else ""
        requested = species_name(req_m.group(1)) if req_m else ""

        entry = {
            "pokemon": sp,
            "type": "trade",
        }
        if nickname:
            entry["nickname"] = nickname
        if requested:
            entry["trade_for"] = requested

        gifts_out.append(entry)

    # Write output
    out_dir = HELPER / "data" / game_id
    out_dir.mkdir(parents=True, exist_ok=True)

    out_path = out_dir / "pret_gifts.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(gifts_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {out_path.name}: {len(gifts_out)} trades/gifts")


# ══════════════════════════════════════════════════════════════════════════════
# TMs — Gen 4 (sTMHMMoves table in src/item.c)
# ══════════════════════════════════════════════════════════════════════════════

def extract_tms_gen4(game_id: str, config: dict):
    """Parse pokeplatinum src/item.c for sTMHMMoves table and res/items CSV."""
    repo = PRET_DIR / config["pret_repo"]
    item_c = repo / "src" / "item.c"
    if not item_c.exists():
        print(f"  ✗ {item_c} not found")
        return

    with open(item_c, "r", encoding="utf-8") as f:
        content = f.read()

    tms_out = OrderedDict()

    # Parse [TMHM_ID(TM01)] = MOVE_FOCUS_PUNCH patterns
    tm_pattern = re.findall(r'TMHM_ID\((TM\d+|HM\d+)\)\]\s*=\s*MOVE_(\w+)', content)
    for tm_name, move_raw in tm_pattern:
        move_display = move_raw.replace("_", " ").title()
        tms_out[tm_name] = {
            "move": move_display,
            "item_id": f"ITEM_{tm_name}",
        }

    # Parse items from CSV
    items_out = OrderedDict()
    items_csv = repo / config["data_dir"] / "items" / "pl_item_data.csv"
    if items_csv.exists():
        import csv
        with open(items_csv, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                item_id = row.get("item", "")
                if not item_id or item_id == "ITEM_NONE":
                    continue
                name = item_id.replace("ITEM_", "").replace("_", " ").title()
                items_out[name] = {
                    "item_id": item_id,
                    "pocket": row.get("fieldPocket", "").replace("POCKET_", "").replace("_", " ").title(),
                    "price": int(row.get("price", 0)),
                }

    out_dir = HELPER / "data" / game_id
    out_dir.mkdir(parents=True, exist_ok=True)

    tms_path = out_dir / "pret_tms.json"
    with open(tms_path, "w", encoding="utf-8") as f:
        json.dump(tms_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {tms_path.name}: {len(tms_out)} TMs/HMs")

    if items_out:
        items_path = out_dir / "pret_items.json"
        with open(items_path, "w", encoding="utf-8") as f:
            json.dump(items_out, f, indent=2, ensure_ascii=False)
        print(f"  ✓ {items_path.name}: {len(items_out)} items")


# ══════════════════════════════════════════════════════════════════════════════
# IN-GAME TRADES — Gen 4 (res/field/trades/*.json)
# ══════════════════════════════════════════════════════════════════════════════

def extract_gifts_gen4(game_id: str, config: dict):
    """Parse pokeplatinum res/field/trades/*.json."""
    repo = PRET_DIR / config["pret_repo"]
    trades_dir = repo / config["data_dir"] / "field" / "trades"
    if not trades_dir.exists():
        print(f"  ✗ {trades_dir} not found (skipping gifts)")
        return

    gifts_out = []
    trade_files = sorted(trades_dir.glob("*.json"))

    for tf in trade_files:
        with open(tf, "r", encoding="utf-8") as f:
            data = json.load(f)

        sp = data.get("species", "")
        if not sp or sp == "SPECIES_NONE":
            continue

        entry = {
            "pokemon": species_name(sp),
            "type": "trade",
            "trade_id": tf.stem,
        }
        nickname = data.get("nickname", "")
        if nickname:
            entry["nickname"] = nickname
        req = data.get("requested_species", "")
        if req:
            entry["trade_for"] = species_name(req)
        gifts_out.append(entry)

    out_dir = HELPER / "data" / game_id
    out_dir.mkdir(parents=True, exist_ok=True)

    out_path = out_dir / "pret_gifts.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(gifts_out, f, indent=2, ensure_ascii=False)
    print(f"  ✓ {out_path.name}: {len(gifts_out)} trades/gifts")


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def extract_game(game_id: str, targets: set):
    """Extract all requested data types for a game."""
    config = GAME_CONFIGS[game_id]
    gen = config["gen"]

    repo_path = PRET_DIR / config["pret_repo"]
    if not repo_path.exists():
        print(f"  ✗ Repo not found: {repo_path}")
        return

    print(f"\n{'='*60}")
    print(f"  {config['label']} ({game_id}) — Gen {gen}")
    print(f"  Repo: {repo_path}")
    print(f"{'='*60}")

    extract_all = "all" in targets

    if extract_all or "encounters" in targets:
        print(f"\n── Encounters ──")
        if gen == 3:
            extract_encounters_gen3(game_id, config)
        elif gen == 4:
            extract_encounters_gen4(game_id, config)

    if extract_all or "trainers" in targets:
        print(f"\n── Trainers ──")
        if gen == 3:
            extract_trainers_gen3(game_id, config)
        elif gen == 4:
            extract_trainers_gen4(game_id, config)

    if extract_all or "tms" in targets:
        print(f"\n── TMs & Items ──")
        if gen == 3:
            extract_tms_gen3(game_id, config)
        elif gen == 4:
            extract_tms_gen4(game_id, config)

    if extract_all or "gifts" in targets:
        print(f"\n── Gifts & Trades ──")
        if gen == 3:
            extract_gifts_gen3(game_id, config)
        elif gen == 4:
            extract_gifts_gen4(game_id, config)


def main():
    args = sys.argv[1:]

    # Parse game filter and target filter
    games = []
    targets = set()
    for arg in args:
        if arg.startswith("--"):
            targets.add(arg[2:])
        elif arg in GAME_CONFIGS:
            games.append(arg)
        else:
            print(f"Unknown argument: {arg}")
            print(f"Games: {', '.join(GAME_CONFIGS.keys())}")
            print(f"Targets: --encounters, --trainers, --tms, --gifts")
            sys.exit(1)

    if not games:
        games = list(GAME_CONFIGS.keys())
    if not targets:
        targets = {"all"}

    print(f"Extracting pret data → Nuzlocke Helper")
    print(f"Games: {', '.join(games)}")
    print(f"Targets: {', '.join(targets)}")

    for game_id in games:
        extract_game(game_id, targets)

    print(f"\n{'='*60}")
    print(f"  Done!")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
