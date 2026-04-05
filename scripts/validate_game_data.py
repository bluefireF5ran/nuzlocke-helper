#!/usr/bin/env python3
"""Validate each game's data/ directory for completeness and basic integrity."""

import json
import os
import sys

# ── File categories ──────────────────────────────────────────────────────────
REQUIRED = {
    "game.json":             {"min_keys": ["name", "generation"]},
    "species.json":          {"min_items": 100, "kind": "dict"},
    "moves.json":            {"min_items": 50,  "kind": "dict"},
    "encounters.json":       {"min_items": 5,   "kind": "dict"},
    "learnsets.json":        {"min_items": 50,  "kind": "dict"},
    "evolutions.json":       {"min_items": 20,  "kind": "dict"},
    "tms.json":              {"min_items": 10,  "kind": "list_or_dict"},
    "tm_compat.json":        {"min_items": 10,  "kind": "dict"},
    "bosses.json":           {"min_items": 5,   "kind": "list_or_dict"},
    "route_progression.json":{"min_items": 5,   "kind": "list"},
}

IMPORTANT = {
    "items.json":            {"min_items": 5,   "kind": "list_or_dict"},
    "catch_rates.json":      {"min_items": 50,  "kind": "dict"},
    "gifts.json":            {"min_items": 1,   "kind": "list_or_dict"},
    "water_encounters.json": {"min_items": 1,   "kind": "dict"},
    "growth_rates.json":     {"min_items": 4,   "kind": "dict"},
    "gauntlets.json":        {"min_items": 1,   "kind": "list_or_dict"},
    "evolution_stones.json": {"min_items": 1,   "kind": "list_or_dict"},
    "gym_leaders.json":      {"min_items": 1,   "kind": "list_or_dict"},
    "starter_families.json": {"min_items": 1,   "kind": "list_or_dict"},
}

NICE_TO_HAVE = [
    "trainer_map.json",
    "items_extra.json",
    "encounters_extra.json",
    "shops.json",
    "move_tutors.json",
    "met_locations.json",
    "encounter_met_ids.json",
    "rival_fights.json",
    "route_access_requirements.json",
    "key_item_progression.json",
    "surf_only_routes.json",
]


def _count(data, kind):
    if kind == "dict":
        return len(data) if isinstance(data, dict) else None
    if kind == "list":
        return len(data) if isinstance(data, list) else None
    if kind == "list_or_dict":
        return len(data) if isinstance(data, (list, dict)) else None
    return None


def _validate_file(path, spec):
    """Return list of issue strings (empty = OK)."""
    issues = []
    if not os.path.isfile(path):
        issues.append("MISSING")
        return issues
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        issues.append(f"PARSE ERROR: {exc}")
        return issues

    if "min_keys" in spec:
        for k in spec["min_keys"]:
            if not isinstance(data, dict) or k not in data:
                issues.append(f"missing key '{k}'")

    if "min_items" in spec and "kind" in spec:
        count = _count(data, spec["kind"])
        if count is None:
            issues.append(f"expected {spec['kind']}, got {type(data).__name__}")
        elif count < spec["min_items"]:
            issues.append(f"only {count} items (expected >= {spec['min_items']})")

    return issues


def validate_game(game_dir):
    """Validate a single game directory. Returns (errors, warnings, info)."""
    errors, warnings, info = [], [], []
    game_name = os.path.basename(game_dir)

    for fname, spec in REQUIRED.items():
        path = os.path.join(game_dir, fname)
        issues = _validate_file(path, spec)
        if issues:
            errors.append(f"  [REQUIRED]  {fname}: {'; '.join(issues)}")

    for fname, spec in IMPORTANT.items():
        path = os.path.join(game_dir, fname)
        issues = _validate_file(path, spec)
        if issues:
            warnings.append(f"  [IMPORTANT] {fname}: {'; '.join(issues)}")

    for fname in NICE_TO_HAVE:
        path = os.path.join(game_dir, fname)
        if not os.path.isfile(path):
            info.append(f"  [OPTIONAL]  {fname}: not present")

    # Check cache directory
    cache_dir = os.path.join(game_dir, "cache")
    if os.path.isdir(cache_dir):
        cache_files = [f for f in os.listdir(cache_dir) if f.startswith("boss_") and f.endswith(".json")]
        # Cross-check boss count
        bosses_path = os.path.join(game_dir, "bosses.json")
        if os.path.isfile(bosses_path):
            try:
                with open(bosses_path, encoding="utf-8") as f:
                    bosses = json.load(f)
                boss_count = len(bosses)
                if len(cache_files) < boss_count:
                    warnings.append(
                        f"  [CACHE]     cache/ has {len(cache_files)} files but bosses.json has {boss_count} bosses"
                    )
            except Exception:
                pass
    else:
        info.append("  [CACHE]     cache/ directory not present (run precompute_boss_matchups.py)")

    # Items enrichment check
    items_path = os.path.join(game_dir, "items.json")
    if os.path.isfile(items_path):
        try:
            with open(items_path, encoding="utf-8") as f:
                items = json.load(f)
            if isinstance(items, dict):
                enriched = sum(1 for v in items.values() if isinstance(v, dict) and "hold_effect" in v)
            else:
                enriched = sum(1 for it in items if isinstance(it, dict) and "hold_effect" in it)
            total = len(items)
            if enriched < total:
                warnings.append(f"  [ENRICH]    items.json: {enriched}/{total} items have hold_effect")
        except Exception:
            pass

    return errors, warnings, info


def main():
    base = os.path.join(os.path.dirname(__file__), "..", "data")
    base = os.path.normpath(base)

    # Directories that aren't real game configs (scraped data, backups, shared assets)
    SKIP = {"__pycache__", "shared", "fr_scraped", "lg_scraped", "frlg_backup"}

    games = sorted(
        d for d in os.listdir(base)
        if os.path.isdir(os.path.join(base, d)) and d.lower() not in SKIP
    )

    total_errors = 0
    for game in games:
        game_dir = os.path.join(base, game)
        errors, warnings, info = validate_game(game_dir)
        total_errors += len(errors)

        status = "PASS" if not errors else "FAIL"
        print(f"\n{'='*60}")
        print(f"  {game.upper()}  [{status}]")
        print(f"{'='*60}")
        for line in errors:
            print(f"  ERROR   {line}")
        for line in warnings:
            print(f"  WARN    {line}")
        for line in info:
            print(f"  INFO    {line}")
        if not errors and not warnings and not info:
            print("  All checks passed.")

    print(f"\n{'─'*60}")
    print(f"  Total errors: {total_errors}")
    return 1 if total_errors else 0


if __name__ == "__main__":
    sys.exit(main())
