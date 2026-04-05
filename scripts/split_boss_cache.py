"""Split monolithic boss_matchup_cache.json into per-boss files.

Usage:  python scripts/split_boss_cache.py [game_id ...]
        Default: splits all games that have a monolithic cache.

Creates  data/{game}/cache/boss_{slug}.json  for each boss,
plus    data/{game}/cache/_meta.json          for the meta block.
"""
import json
import os
import re
import sys


def slugify(name: str) -> str:
    """Convert a boss name to a filesystem-safe slug."""
    s = name.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    return s.strip("_")


def split_cache(game_id: str, data_root: str) -> None:
    mono_path = os.path.join(data_root, game_id, "boss_matchup_cache.json")
    if not os.path.isfile(mono_path):
        print(f"  {game_id}: no monolithic cache — skipping")
        return

    with open(mono_path, "r", encoding="utf-8") as f:
        cache = json.load(f)

    bosses = cache.get("bosses", {})
    meta = cache.get("meta", {})
    if not bosses:
        print(f"  {game_id}: cache has no bosses — skipping")
        return

    cache_dir = os.path.join(data_root, game_id, "cache")
    os.makedirs(cache_dir, exist_ok=True)

    # Write meta
    meta_path = os.path.join(cache_dir, "_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    print(f"  {game_id}: wrote _meta.json")

    # Write per-boss files
    for boss_name, boss_data in bosses.items():
        slug = slugify(boss_name)
        boss_data_with_name = dict(boss_data)
        boss_data_with_name["boss_name"] = boss_name
        out_path = os.path.join(cache_dir, f"boss_{slug}.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(boss_data_with_name, f, indent=2)

    print(f"  {game_id}: split {len(bosses)} bosses into cache/")


def main():
    data_root = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
    games = sys.argv[1:] if len(sys.argv) > 1 else []

    if not games:
        # Auto-detect games with monolithic caches
        for entry in os.listdir(data_root):
            mono = os.path.join(data_root, entry, "boss_matchup_cache.json")
            if os.path.isfile(mono):
                games.append(entry)

    if not games:
        print("No games with boss_matchup_cache.json found.")
        return

    print(f"Splitting caches for: {', '.join(games)}")
    for game_id in games:
        split_cache(game_id, data_root)
    print("Done.")


if __name__ == "__main__":
    main()
