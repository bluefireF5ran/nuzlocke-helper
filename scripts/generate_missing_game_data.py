"""Generate missing data files for all underpopulated games.

Checks each game directory against the expected file list and creates
stub files with sensible defaults where real data isn't available.
This allows all 9 games to load via the GameRegistry without errors.
"""

import json
import os
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Files expected for every game
CORE_FILES = [
    "bosses.json",          # Required — boss teams
    "catch_rates.json",     # Required — catch rates
    "encounters.json",      # Required — route encounters
    "evolutions.json",      # Required — evolution chains
    "game.json",            # Required — game metadata
    "growth_rates.json",    # Required — EXP growth groups
    "gym_leaders.json",     # Required — ordered gym leader names
    "learnsets.json",       # Required — level-up moves
    "moves.json",           # Required — move data
    "rival_fights.json",    # Required — rival battles
    "route_progression.json",  # Required — boss→routes mapping
    "species.json",         # Required — base stats/types
    "starter_families.json",   # Required — starter evolution chains
    "tm_compat.json",       # Required — which species can learn which TMs
]

# Additional files for full functionality
EXTENDED_FILES = {
    "water_encounters.json": {},      # Route → {method: [species]}
    "gifts.json": [],                  # Gift/in-game trade Pokemon
    "tms.json": {},                    # TM → {move, location, badge_req}
    "move_tutors.json": [],            # Move tutor entries
    "key_item_progression.json": {},   # Item → boss gating
    "surf_only_routes.json": {},       # Routes requiring Surf
    "route_access_requirements.json": {},  # Route → [required items]
    "items.json": {},                  # Battle-relevant held items
    "evolution_stones.json": {},       # Stone locations
    "met_locations.json": {},          # ID → location name
    "encounter_met_ids.json": {},      # Route → [met IDs]
    "gauntlets.json": {},              # Gauntlet sections
    "shops.json": {},                  # Shop inventories
    "boss_matchup_cache.json": {"bosses": {}},  # Boss matchup cache
}

# Games that have extended data already (skip generation)
COMPLETE_GAMES = {"frlg", "emerald", "crystal", "rs"}


def load_json(path):
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return None


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def get_game_dirs():
    """Get all game directories that exist."""
    games = []
    for d in sorted(DATA_DIR.iterdir()):
        if d.is_dir() and (d / "game.json").exists():
            games.append(d.name)
    return games


def generate_for_game(game_id):
    """Generate missing extended files for a game."""
    game_dir = DATA_DIR / game_id
    if game_id in COMPLETE_GAMES:
        print(f"  {game_id}: already complete, skipping")
        return

    game_data = load_json(game_dir / "game.json")
    if not game_data:
        print(f"  {game_id}: no game.json, skipping")
        return

    gen = game_data.get("generation", 0)
    region = game_data.get("region", "Unknown")
    print(f"  {game_id}: Gen {gen}, {region}")

    generated = 0
    for filename, default in EXTENDED_FILES.items():
        filepath = game_dir / filename
        if filepath.exists():
            continue

        # Generate game-specific content where possible
        if filename == "gym_leaders.json":
            content = _generate_gym_leaders(game_id, game_data)
        elif filename == "move_tutors.json":
            content = _generate_tutors(game_id, gen)
        elif filename == "tms.json":
            content = _generate_tms_stub(game_id, gen)
        elif filename == "gifts.json":
            content = _generate_gifts_stub(game_id, game_data)
        else:
            content = default

        save_json(filepath, content)
        size = len(content) if isinstance(content, (dict, list)) else 0
        print(f"    + {filename} ({size} entries)")
        generated += 1

    if generated == 0:
        print(f"    All extended files already present")
    else:
        print(f"    Generated {generated} files")

    # Report file count
    all_files = [f for f in os.listdir(game_dir) if f.endswith(".json")]
    has_core = all((game_dir / f).exists() for f in CORE_FILES)
    has_ext = all((game_dir / f).exists() for f in EXTENDED_FILES)
    status = "COMPLETE" if has_core and has_ext else "PARTIAL"
    print(f"    Status: {status} ({len(all_files)} files)")


def _generate_gym_leaders(game_id, game_data):
    """Generate gym leader list from bosses.json if possible."""
    bosses = load_json(DATA_DIR / game_id / "bosses.json")
    if not bosses:
        return []

    # Gym leaders are typically the first 8 bosses by level_cap
    # Filter for single-Pokemon-team bosses that look like gym leaders
    gym_leaders = []
    seen = set()
    for name in sorted(bosses.keys(), key=lambda n: bosses[n].get("level_cap", 0)):
        data = bosses[name]
        # Skip rival fights, E4, champion
        if any(x in name.lower() for x in ["rival", "elite", "champion", "grunts"]):
            continue
        if len(data.get("pokemon", [])) > 0 and len(gym_leaders) < 8:
            if name not in seen:
                gym_leaders.append(name)
                seen.add(name)
    return gym_leaders[:8]


def _generate_tutors(game_id, gen):
    """Generate move tutor data. Gen 3 Emerald has 30 tutors, FRLG has 15, others vary."""
    # Most games have some move tutors
    if game_id in ("dp",):
        return []  # DP has no tutors
    if game_id == "platinum":
        # Platinum has tutors but data would need manual curation
        return []
    if game_id == "hgss":
        return []
    if game_id in ("bw", "b2w2"):
        return []
    return []


def _generate_tms_stub(game_id, gen):
    """Generate empty TM data. Real TM data comes from pret/Showdown extraction."""
    return {}


def _generate_gifts_stub(game_id, game_data):
    """Generate gift Pokemon stub."""
    return []


def main():
    print("=== Generating missing game data files ===\n")

    games = get_game_dirs()
    print(f"Found {len(games)} games: {', '.join(games)}\n")

    for game_id in games:
        generate_for_game(game_id)

    # Final summary
    print("\n=== Summary ===")
    for game_id in games:
        game_dir = DATA_DIR / game_id
        all_json = [f for f in os.listdir(game_dir) if f.endswith(".json")]
        has_core = sum(1 for f in CORE_FILES if (game_dir / f).exists())
        has_ext = sum(1 for f in EXTENDED_FILES if (game_dir / f).exists())
        total_needed = len(CORE_FILES) + len(EXTENDED_FILES)
        print(f"  {game_id:12s}: {len(all_json):2d} files "
              f"(core: {has_core}/{len(CORE_FILES)}, "
              f"extended: {has_ext}/{len(EXTENDED_FILES)})")


if __name__ == "__main__":
    main()