"""
Merge FR and LG scraped ROM data into a unified data/frlg/ dataset.

- For identical files: copies FR version (both are the same)
- For encounters: merges both, marking version-exclusive Pokemon with
  fr_only / lg_only suffixes (matching game.json version_exclusives schema)
- For gifts: merges with fr_only / lg_only variants
- For learnsets: keeps FR version (Deoxys forme + Dugtrio order is cosmetic)
- Preserves manually-curated fields from existing data/frlg/ files (notes, etc.)
"""

import json
import os
import sys
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
FR_DIR = DATA / "fr_scraped"
LG_DIR = DATA / "lg_scraped"
OUT_DIR = DATA / "frlg"


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data, sort_keys=False):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, sort_keys=sort_keys)
    print(f"  Wrote {path.name} ({path.stat().st_size / 1024:.1f} KB)")


# ── Merge encounters (land or water) ──────────────────────────────────────────

def merge_encounters(fr_file, lg_file, existing_file, out_file, is_water=False):
    """
    Merge FR and LG encounter files.
    - Shared Pokemon go in 'pokemon' (or surf/old_rod/good_rod/super_rod for water)
    - FR-only go in '{field}_fr_only'
    - LG-only go in '{field}_lg_only'
    - Preserves existing notes/metadata.
    """
    fr = load_json(fr_file)
    lg = load_json(lg_file)
    existing = load_json(existing_file) if existing_file.exists() else {}

    all_locations = sorted(set(fr.keys()) | set(lg.keys()))
    result = {}

    for loc in all_locations:
        fr_entry = fr.get(loc, {})
        lg_entry = lg.get(loc, {})
        existing_entry = existing.get(loc, {})
        merged = {}

        if is_water:
            fields = ["surf", "old_rod", "good_rod", "super_rod"]
            for field in fields:
                fr_set = set(fr_entry.get(field, []))
                lg_set = set(lg_entry.get(field, []))
                shared = sorted(fr_set & lg_set)
                fr_only = sorted(fr_set - lg_set)
                lg_only = sorted(lg_set - fr_set)

                if shared:
                    merged[field] = shared
                if fr_only:
                    merged[f"{field}_fr_only"] = fr_only
                if lg_only:
                    merged[f"{field}_lg_only"] = lg_only
        else:
            fr_poke = set(fr_entry.get("pokemon", []))
            lg_poke = set(lg_entry.get("pokemon", []))
            shared = sorted(fr_poke & lg_poke)
            fr_only = sorted(fr_poke - lg_poke)
            lg_only = sorted(lg_poke - fr_poke)

            merged["pokemon"] = shared
            if fr_only:
                merged["fr_only"] = fr_only
            if lg_only:
                merged["lg_only"] = lg_only

            # Include level range from FR (same in LG)
            if "levels" in fr_entry:
                merged["levels"] = fr_entry["levels"]

        # Preserve existing manual notes/metadata
        for key in ["notes", "type", "method", "when"]:
            if key in existing_entry:
                merged[key] = existing_entry[key]

        result[loc] = merged

    # Also preserve any manually-added locations from existing data
    for loc in existing:
        if loc not in result:
            result[loc] = existing[loc]

    save_json(out_file, result)
    return result


# ── Merge gifts/trades ────────────────────────────────────────────────────────

def merge_gifts(fr_file, lg_file, existing_file, out_file):
    """Merge trade data, noting version-specific trades."""
    fr = load_json(fr_file)
    lg = load_json(lg_file)
    existing = load_json(existing_file) if existing_file.exists() else []

    merged = []
    for i in range(max(len(fr), len(lg))):
        fr_trade = fr[i] if i < len(fr) else None
        lg_trade = lg[i] if i < len(lg) else None

        if fr_trade == lg_trade:
            merged.append(fr_trade)
        else:
            # Mark version-specific variants
            entry = dict(fr_trade) if fr_trade else dict(lg_trade)
            if fr_trade and lg_trade:
                if fr_trade.get("pokemon") != lg_trade.get("pokemon"):
                    entry["pokemon"] = fr_trade["pokemon"]
                    entry["pokemon_lg"] = lg_trade["pokemon"]
                if fr_trade.get("nickname") != lg_trade.get("nickname"):
                    entry["nickname"] = fr_trade["nickname"]
                    entry["nickname_lg"] = lg_trade["nickname"]
            merged.append(entry)

    # Overlay existing manual data (locations, notes, etc.)
    existing_list = existing if isinstance(existing, list) else existing.get("value", [])
    for i, ex in enumerate(existing_list):
        if i < len(merged):
            for key in ["location", "when", "notes", "type"]:
                if key in ex and key not in merged[i]:
                    merged[i][key] = ex[key]

    save_json(out_file, merged)
    return merged


# ── Direct copy (identical data) ──────────────────────────────────────────────

def upgrade_file(fr_file, out_file, merge_existing=False, existing_file=None):
    """Copy scraped file, optionally merging non-overlapping fields from existing."""
    data = load_json(fr_file)

    if merge_existing and existing_file and existing_file.exists():
        existing = load_json(existing_file)
        if isinstance(data, dict) and isinstance(existing, dict):
            # For dict files, merge at top level (existing fields don't overwrite scraped)
            for key in existing:
                if key not in data:
                    data[key] = existing[key]

    save_json(out_file, data)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    if not FR_DIR.exists():
        print(f"ERROR: {FR_DIR} not found. Run HexManiac.Bridge --all first.")
        return 1
    if not LG_DIR.exists():
        print(f"ERROR: {LG_DIR} not found. Run HexManiac.Bridge --all on LeafGreen ROM first.")
        return 1

    # Backup existing data
    backup = DATA / "frlg_backup"
    if not backup.exists():
        print(f"Backing up existing data/frlg/ → data/frlg_backup/")
        shutil.copytree(OUT_DIR, backup)
    else:
        print(f"Backup already exists at {backup}, skipping.")

    print("\n── Upgrading identical files ──")

    # Species: 386 vs 159 — strictly more complete
    upgrade_file(FR_DIR / "species.json", OUT_DIR / "species.json")

    # Moves: 354 vs 252, adds pp field
    upgrade_file(FR_DIR / "moves.json", OUT_DIR / "moves.json")

    # Learnsets: identical count, use FR (Deoxys forme diff is cosmetic)
    upgrade_file(FR_DIR / "learnsets.json", OUT_DIR / "learnsets.json")

    # Evolutions: identical
    upgrade_file(FR_DIR / "evolutions.json", OUT_DIR / "evolutions.json")

    # Catch rates: identical
    upgrade_file(FR_DIR / "catch_rates.json", OUT_DIR / "catch_rates.json")

    # Growth rates: 6 groups vs 3
    upgrade_file(FR_DIR / "growth_rates.json", OUT_DIR / "growth_rates.json")

    # TM compat: same count, different order (use scraped)
    upgrade_file(FR_DIR / "tm_compat.json", OUT_DIR / "tm_compat.json")

    print("\n── Merging version-specific encounters ──")

    # Land encounters
    merge_encounters(
        FR_DIR / "pret_encounters.json",
        LG_DIR / "pret_encounters.json",
        OUT_DIR / "encounters.json",
        OUT_DIR / "encounters.json",
        is_water=False,
    )

    # Water encounters
    merge_encounters(
        FR_DIR / "pret_water_encounters.json",
        LG_DIR / "pret_water_encounters.json",
        OUT_DIR / "water_encounters.json",
        OUT_DIR / "water_encounters.json",
        is_water=True,
    )

    print("\n── Merging version-specific gifts ──")
    merge_gifts(
        FR_DIR / "pret_gifts.json",
        LG_DIR / "pret_gifts.json",
        OUT_DIR / "gifts.json",
        OUT_DIR / "gifts.json",
    )

    print("\n── Copying raw files for reference ──")
    raw_dir = OUT_DIR / "raw"
    raw_dir.mkdir(exist_ok=True)
    for name in [
        "pret_trainers.json", "pret_items.json", "pret_tms.json",
    ]:
        shutil.copy2(FR_DIR / name, raw_dir / name)
        print(f"  Copied {name} → raw/")

    print("\nDone! Merged data written to data/frlg/")
    print("Backup at data/frlg_backup/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
