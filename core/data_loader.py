"""
JSON data loader with caching.
Loads game data from data/{game_id}/ and shared data from data/shared/.
"""
import json
import os

_cache = {}


def _load_json(filepath):
    """Load a JSON file, with caching."""
    if filepath in _cache:
        return _cache[filepath]
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    _cache[filepath] = data
    return data


def load_game_file(data_dir, game_id, filename):
    """Load a game-specific JSON file from data/{game_id}/{filename}.
    Returns empty dict/list if file doesn't exist (not all games have all data files)."""
    path = os.path.join(data_dir, game_id, filename)
    if not os.path.exists(path):
        return {}
    return _load_json(path)


def load_shared_file(data_dir, filename):
    """Load a shared JSON file from data/shared/{filename}.
    Returns empty dict if file doesn't exist."""
    path = os.path.join(data_dir, "shared", filename)
    if not os.path.exists(path):
        return {}
    return _load_json(path)


def clear_cache():
    """Clear the data cache (useful for testing or reloading)."""
    _cache.clear()
