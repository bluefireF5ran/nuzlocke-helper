"""Extract game data from external sources into Nuzlocke Helper data/ format.

Reads from:
  - scripts/_cache/pokedex.json, moves.json    (pre-extracted from Showdown TS)
  - scripts/_cache/gen{N}_pokedex.json, etc.   (gen-specific overrides)
  - data/learnsets/output/gen{N}.json (learnsets by learn method)
  - data/pokedex/pokedex/data/csv/            (catch rates from veekun)

Prerequisite:
  node scripts/extract_showdown_json.js         (generates _cache/ JSON files)

Usage:
  python scripts/extract_showdown_data.py          (extracts all games)
  python scripts/extract_showdown_data.py rse      (extract RSE only)
"""

import json
import re
import sys
import csv
from pathlib import Path

# ── Paths ────────────────────────────────────────────────────────────────────

SCRIPT_DIR = Path(__file__).resolve().parent
WORKSPACE = SCRIPT_DIR.parent.parent  # Pokemon/
HELPER = WORKSPACE / "Nuzlocke_Helper"
CACHE = SCRIPT_DIR / "_cache"
LEARNSETS_REPO = WORKSPACE / "data" / "learnsets"
POKEDEX_CSV = WORKSPACE / "data" / "pokedex" / "pokedex" / "data" / "csv"
DATA_OUT = HELPER / "data"

# ── Game Definitions ─────────────────────────────────────────────────────────

GAMES = {
    "crystal": {
        "name": "Pokemon Crystal",
        "generation": 2,
        "save_format": "gen2",
        "region": "Johto",
        "learnset_gen": 2,
        "national_dex_max": 251,
    },
    "rse": {
        "name": "Pokemon Ruby / Sapphire / Emerald",
        "generation": 3,
        "save_format": "gen3",
        "region": "Hoenn",
        "learnset_gen": 3,
        "national_dex_max": 386,
    },
    "dppt": {
        "name": "Pokemon Diamond / Pearl / Platinum",
        "generation": 4,
        "save_format": "gen4",
        "region": "Sinnoh",
        "learnset_gen": 4,
        "national_dex_max": 493,
    },
    "hgss": {
        "name": "Pokemon HeartGold / SoulSilver",
        "generation": 4,
        "save_format": "gen4",
        "region": "Johto",
        "learnset_gen": 4,
        "national_dex_max": 493,
    },
    "bw": {
        "name": "Pokemon Black / White",
        "generation": 5,
        "save_format": "gen5",
        "region": "Unova",
        "learnset_gen": 5,
        "national_dex_max": 649,
    },
    "b2w2": {
        "name": "Pokemon Black 2 / White 2",
        "generation": 5,
        "save_format": "gen5",
        "region": "Unova",
        "learnset_gen": 5,
        "national_dex_max": 649,
    },
}

# ── Cache Loader ─────────────────────────────────────────────────────────────

def _load_cache(filename):
    """Load a JSON file from scripts/_cache/."""
    path = CACHE / filename
    if not path.exists():
        print(f"  WARNING: Cache file {filename} not found. Run: node scripts/extract_showdown_json.js")
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_pokedex(gen):
    """Load base pokedex + apply gen-specific overrides."""
    pokedex = _load_cache("pokedex.json")
    overrides = _load_cache(f"gen{gen}_pokedex.json")
    for key, override in overrides.items():
        if isinstance(override, dict) and key in pokedex and isinstance(pokedex[key], dict):
            pokedex[key].update({k: v for k, v in override.items() if k != "inherit"})
    return pokedex


def load_moves(gen):
    """Load base moves + apply gen-specific overrides."""
    moves = _load_cache("moves.json")
    overrides = _load_cache(f"gen{gen}_moves.json")
    for key, override in overrides.items():
        if isinstance(override, dict):
            if key in moves and isinstance(moves[key], dict):
                moves[key].update({k: v for k, v in override.items() if k != "inherit"})
            else:
                moves[key] = override
    return moves


# ── Name Normalization ───────────────────────────────────────────────────────

def _normalize_showdown_id(name):
    """Convert a display name to Showdown ID format."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


# ── Species Extraction ───────────────────────────────────────────────────────

def extract_species(game_id, game_def, pokedex):
    """Extract species.json from cached Showdown pokedex data."""
    print(f"  Extracting species for {game_id}...")

    gen = game_def["generation"]
    max_dex = game_def["national_dex_max"]
    species = {}

    for sid, data in pokedex.items():
        if not isinstance(data, dict):
            continue
        num = data.get("num", 0)
        if not isinstance(num, int) or num < 1 or num > max_dex:
            continue
        # Skip alternate forms, megas, etc.
        if data.get("forme") or data.get("baseSpecies"):
            continue

        name = data.get("name", sid.title())
        types_raw = data.get("types", [])
        types = types_raw if isinstance(types_raw, list) else []

        bs = data.get("baseStats", {})
        if isinstance(bs, str):
            continue  # Malformed
        base_stats = {}
        for stat_key, json_key in [("hp", "hp"), ("atk", "atk"), ("def", "def"),
                                    ("spa", "spa"), ("spd", "spd"), ("spe", "spe")]:
            val = bs.get(json_key, bs.get(stat_key, 0))
            base_stats[stat_key] = val if isinstance(val, int) else 0

        abilities_raw = data.get("abilities", {})
        abilities = []
        if isinstance(abilities_raw, dict):
            for k in sorted(abilities_raw.keys()):
                if k != "H":  # Exclude hidden abilities for Gen 3
                    ab = abilities_raw[k]
                    if ab and isinstance(ab, str) and ab not in abilities:
                        abilities.append(ab)
            # Add hidden ability for Gen 4+
            if gen >= 4 and "H" in abilities_raw:
                h = abilities_raw["H"]
                if h and isinstance(h, str) and h not in abilities:
                    abilities.append(h)

        species[name] = {
            "types": types,
            "base_stats": base_stats,
            "abilities": abilities,
        }

    print(f"    {len(species)} species extracted")
    return species


# ── Move Extraction ──────────────────────────────────────────────────────────

# Max move number per generation (last move introduced in that gen)
MOVE_MAX_NUM = {2: 251, 3: 354, 4: 467, 5: 559, 6: 621, 7: 742, 8: 850, 9: 1000}


def extract_moves(game_id, game_def, raw_moves):
    """Extract moves.json from cached Showdown moves data."""
    print(f"  Extracting moves for {game_id}...")

    gen = game_def["generation"]
    max_move_num = MOVE_MAX_NUM.get(gen, 1000)
    moves = {}

    for mid, data in raw_moves.items():
        if not isinstance(data, dict):
            continue
        num = data.get("num", 0)
        if not isinstance(num, int) or num < 1 or num > max_move_num:
            continue

        name = data.get("name", mid.title())
        mtype = data.get("type", "Normal")
        power = data.get("basePower", 0)
        accuracy = data.get("accuracy", 100)
        if accuracy is True:
            accuracy = 0  # Never-miss moves

        if not isinstance(power, (int, float)):
            power = 0
        if not isinstance(accuracy, (int, float)):
            accuracy = 100

        # Determine category — Gen 1-3 used type-based split
        category = data.get("category", "Physical")

        moves[name] = {
            "type": mtype,
            "power": int(power),
            "accuracy": int(accuracy) if accuracy else 0,
        }

        # Add pp and priority for richer data
        pp = data.get("pp", 0)
        priority = data.get("priority", 0)
        if isinstance(pp, int) and pp > 0:
            moves[name]["pp"] = pp
        if isinstance(priority, int) and priority != 0:
            moves[name]["priority"] = priority
        if isinstance(category, str):
            moves[name]["category"] = category

    print(f"    {len(moves)} moves extracted")
    return moves


# ── Learnset Extraction ──────────────────────────────────────────────────────

def extract_learnsets(game_id, game_def, species_names):
    """Extract learnsets.json from data/learnsets repo."""
    gen = game_def["learnset_gen"]
    learnset_file = LEARNSETS_REPO / "output" / f"gen{gen}.json"
    print(f"  Extracting learnsets for {game_id} (gen{gen})...")

    if not learnset_file.exists():
        print(f"  ERROR: {learnset_file} not found")
        return {}

    with open(learnset_file, encoding="utf-8") as f:
        raw = json.load(f)

    # Build reverse name lookup: showdown_id -> display name
    id_to_name = {}
    for display_name in species_names:
        sid = _normalize_showdown_id(display_name)
        id_to_name[sid] = display_name

    learnsets = {}
    for sid, data in raw.items():
        name = id_to_name.get(sid)
        if not name:
            continue

        level_moves = data.get("level", {})
        # Convert to our format: [[level, "MoveName"], ...]
        moves = []
        for lv_str, move_id in sorted(level_moves.items(), key=lambda x: int(x[0])):
            level = int(lv_str)
            # Convert showdown move ID to display name
            move_name = _move_id_to_name(move_id)
            if level > 0:  # Skip level 0 (pre-evolution)
                moves.append([level, move_name])

        if moves:
            learnsets[name] = moves

    print(f"    {len(learnsets)} learnsets extracted")
    return learnsets


# ── Move Name Conversion ─────────────────────────────────────────────────────

# Will be populated from moves data
_MOVE_NAME_CACHE = {}


def _move_id_to_name(move_id):
    """Convert Showdown move ID to display name."""
    if _MOVE_NAME_CACHE:
        return _MOVE_NAME_CACHE.get(move_id, move_id.title())

    # Fallback: capitalize and add spaces
    name = move_id
    # Common special cases
    special = {
        "doubleedge": "Double-Edge",
        "thundershock": "Thunder Shock",
        "thunderpunch": "Thunder Punch",
        "solarbeam": "Solar Beam",
        "poisonpowder": "Poison Powder",
        "sleeppowder": "Sleep Powder",
        "thunderwave": "Thunder Wave",
        "dragonrage": "Dragon Rage",
        "leechseed": "Leech Seed",
        "vinewhip": "Vine Whip",
        "razorleaf": "Razor Leaf",
        "sweetscent": "Sweet Scent",
        "willowisp": "Will-O-Wisp",
        "hiddenpower": "Hidden Power",
        "shadowball": "Shadow Ball",
        "mudslap": "Mud-Slap",
        "rockslide": "Rock Slide",
        "crosschop": "Cross Chop",
        "drillpeck": "Drill Peck",
        "furyattack": "Fury Attack",
        "skyattack": "Sky Attack",
        "steelwing": "Steel Wing",
        "metalclaw": "Metal Claw",
        "quickattack": "Quick Attack",
        "extremespeed": "Extreme Speed",
        "irontail": "Iron Tail",
        "irondefense": "Iron Defense",
        "swordsdance": "Swords Dance",
        "bulkup": "Bulk Up",
        "calmmind": "Calm Mind",
        "gigadrain": "Giga Drain",
        "megadrain": "Mega Drain",
        "sludgebomb": "Sludge Bomb",
        "flamethrower": "Flamethrower",
        "tailwhip": "Tail Whip",
    }
    if name in special:
        return special[name]
    return name.title() if name == name.lower() else name


def _build_move_name_cache(moves_dict):
    """Build move_id -> display_name cache from extracted moves."""
    global _MOVE_NAME_CACHE
    for display_name in moves_dict:
        sid = _normalize_showdown_id(display_name)
        _MOVE_NAME_CACHE[sid] = display_name


# ── Evolution Extraction ─────────────────────────────────────────────────────

def extract_evolutions(game_id, game_def, pokedex):
    """Extract evolutions.json from Showdown pokedex data.

    Showdown stores evoLevel on the EVOLVED form (the target), not the base.
    e.g. grovyle has evoLevel:16 meaning treecko evolves at 16.
    We want: {"Treecko": {"evolves_to": "Grovyle", "level": 16}}
    """
    print(f"  Extracting evolutions for {game_id}...")

    evolutions = {}
    max_dex = game_def["national_dex_max"]

    # Build name->data lookup for finding target info
    name_to_data = {}
    for sid, data in pokedex.items():
        if not isinstance(data, dict):
            continue
        name = data.get("name", sid.title())
        name_to_data[name] = data

    for sid, data in pokedex.items():
        if not isinstance(data, dict):
            continue
        num = data.get("num", 0)
        if not isinstance(num, int) or num < 1 or num > max_dex:
            continue
        if data.get("forme") or data.get("baseSpecies"):
            continue

        name = data.get("name", sid.title())
        evos = data.get("evos", [])

        if not evos or not isinstance(evos, list):
            continue

        for target_name in evos:
            # Look up the target's evolution info
            target_data = name_to_data.get(target_name, {})
            target_num = target_data.get("num", 0)
            # Skip evolutions to Pokemon beyond this gen's dex
            if isinstance(target_num, int) and target_num > max_dex:
                continue
            # Skip alternate forms as targets
            if target_data.get("forme") or target_data.get("baseSpecies"):
                continue

            evo_level = target_data.get("evoLevel")
            entry = {"evolves_to": target_name}

            if isinstance(evo_level, int):
                entry["level"] = evo_level
            else:
                evo_type = target_data.get("evoType", "")
                evo_item = target_data.get("evoItem", "")
                evo_condition = target_data.get("evoCondition", "")
                if evo_type:
                    entry["method"] = evo_type
                if evo_item:
                    entry["item"] = evo_item
                if evo_condition:
                    entry["condition"] = evo_condition

            evolutions.setdefault(name, [])
            evolutions[name].append(entry)

    # Convert single-entry lists to single objects, keep multi-evo as lists
    result = {}
    for name, evo_list in evolutions.items():
        if len(evo_list) == 1:
            result[name] = evo_list[0]
        else:
            result[name] = evo_list

    print(f"    {len(result)} evolutions extracted")
    return result


# ── Catch Rate Extraction ────────────────────────────────────────────────────

def extract_catch_rates(game_id, game_def, species_names):
    """Extract catch_rates.json from veekun CSV data, using species_names for name matching."""
    print(f"  Extracting catch rates for {game_id}...")

    species_csv = POKEDEX_CSV / "pokemon_species.csv"

    if not species_csv.exists():
        print(f"  WARNING: {species_csv} not found, skipping catch rates")
        return {}

    # Build lowercase lookup from our species names
    name_lookup = {}
    for name in species_names:
        key = re.sub(r"[^a-z0-9]", "", name.lower())
        name_lookup[key] = name

    # Read species data (has capture_rate and identifier)
    catch_rates = {}
    with open(species_csv, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            species_id = int(row["id"])
            if species_id > game_def["national_dex_max"]:
                continue
            identifier = row["identifier"]
            rate = int(row["capture_rate"])
            # Match identifier to our species name
            key = re.sub(r"[^a-z0-9]", "", identifier.lower())
            name = name_lookup.get(key)
            if name:
                catch_rates[name] = rate

    print(f"    {len(catch_rates)} catch rates extracted")
    return catch_rates


# ── Growth Rate Extraction ───────────────────────────────────────────────────

# Veekun growth rate IDs -> our names
GROWTH_RATE_NAMES = {
    "1": "slow",
    "2": "medium_fast",  # veekun calls it "medium", we use "medium_fast"
    "3": "fast",
    "4": "medium_slow",
    "5": "erratic",
    "6": "fluctuating",
}


def extract_growth_rates(game_id, game_def, species_names):
    """Extract growth_rates.json from veekun CSV data.
    
    Format: {"slow": ["Pokemon1", ...], "medium_fast": "default"}
    Only non-default groups are listed; medium_fast is the default.
    """
    print(f"  Extracting growth rates for {game_id}...")

    species_csv = POKEDEX_CSV / "pokemon_species.csv"
    if not species_csv.exists():
        print(f"  WARNING: {species_csv} not found, skipping growth rates")
        return {}

    # Build lookup
    name_lookup = {}
    for name in species_names:
        key = re.sub(r"[^a-z0-9]", "", name.lower())
        name_lookup[key] = name

    # Group Pokemon by growth rate
    groups = {}
    with open(species_csv, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            species_id = int(row["id"])
            if species_id > game_def["national_dex_max"]:
                continue
            identifier = row["identifier"]
            gr_id = row["growth_rate_id"]
            gr_name = GROWTH_RATE_NAMES.get(gr_id, f"unknown_{gr_id}")

            key = re.sub(r"[^a-z0-9]", "", identifier.lower())
            name = name_lookup.get(key)
            if name:
                groups.setdefault(gr_name, []).append(name)

    # Sort each group and mark medium_fast as default
    result = {}
    for gr_name, pokemon_list in sorted(groups.items()):
        if gr_name == "medium_fast":
            result[gr_name] = "default"
        else:
            result[gr_name] = sorted(pokemon_list)

    print(f"    {sum(len(v) if isinstance(v, list) else 0 for v in result.values())} non-default species in {len(result)} growth rate groups")
    return result


# ── Main Pipeline ────────────────────────────────────────────────────────────

def extract_game(game_id):
    """Run full extraction for one game."""
    if game_id not in GAMES:
        print(f"Unknown game: {game_id}")
        return

    game_def = GAMES[game_id]
    out_dir = DATA_OUT / game_id
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n{'='*60}")
    print(f"  Extracting: {game_def['name']} ({game_id})")
    print(f"  Generation: {game_def['generation']}")
    print(f"  Max Dex: {game_def['national_dex_max']}")
    print(f"{'='*60}")

    # 1. Game metadata
    game_json = {
        "id": game_id,
        "name": game_def["name"],
        "generation": game_def["generation"],
        "save_format": game_def["save_format"],
        "region": game_def["region"],
    }
    _write_json(out_dir / "game.json", game_json)

    # 2. Load cached Showdown data
    gen = game_def["generation"]
    pokedex = load_pokedex(gen)
    raw_moves = load_moves(gen)

    # 3. Species
    species = extract_species(game_id, game_def, pokedex)
    _write_json(out_dir / "species.json", species)

    # 4. Moves
    moves = extract_moves(game_id, game_def, raw_moves)
    _write_json(out_dir / "moves.json", moves)

    # 5. Build move name cache for learnsets
    _build_move_name_cache(moves)

    # 6. Learnsets (level-up only, matching FRLG format)
    learnsets = extract_learnsets(game_id, game_def, species.keys())
    _write_json(out_dir / "learnsets.json", learnsets)

    # 7. Evolutions
    evolutions = extract_evolutions(game_id, game_def, pokedex)
    _write_json(out_dir / "evolutions.json", evolutions)

    # 8. Catch rates
    catch_rates = extract_catch_rates(game_id, game_def, species.keys())
    _write_json(out_dir / "catch_rates.json", catch_rates)

    # 9. Growth rates
    growth_rates = extract_growth_rates(game_id, game_def, species.keys())
    _write_json(out_dir / "growth_rates.json", growth_rates)

    # 9. Shared type chart (copy if not exists)
    shared_dir = DATA_OUT / "shared"
    shared_dir.mkdir(exist_ok=True)
    if not (shared_dir / "type_chart.json").exists():
        print("  Shared type chart not found, would need to extract")

    print(f"\n  Done! Files written to: data/{game_id}/")
    print(f"  Files: game.json, species.json, moves.json, learnsets.json, evolutions.json, catch_rates.json")


def _write_json(path, data):
    """Write dict to JSON with consistent formatting."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"    Wrote {path.name} ({len(data)} entries)")


def main():
    targets = sys.argv[1:] if len(sys.argv) > 1 else list(GAMES.keys())

    for game_id in targets:
        game_id = game_id.lower()
        if game_id not in GAMES:
            print(f"Unknown game: {game_id}")
            print(f"Available: {', '.join(GAMES.keys())}")
            continue
        extract_game(game_id)

    print(f"\nExtraction complete!")


if __name__ == "__main__":
    main()
