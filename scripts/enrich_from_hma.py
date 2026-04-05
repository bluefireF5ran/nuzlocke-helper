#!/usr/bin/env python3
"""Enrich FRLG data files with HMA map event extraction data.

Cross-references hma_map_items.json, hma_map_trainers.json, and hma_shops.json
with existing data files to add/verify location information.

Currently enriches:
  - tms.json: Adds 'hma_sources' field with verified ROM sources per TM

Usage:
    python scripts/enrich_from_hma.py [game]   (default: frlg)
"""

import json
import sys
from collections import OrderedDict
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
HELPER = SCRIPT_DIR.parent
DATA = HELPER / "data"

TM_ID_START = 289   # item_id 289 = TM01, 338 = TM50
TM_ID_END = 338
HM_ID_START = 339   # item_id 339 = HM01, 346 = HM08
HM_ID_END = 346


def load_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data, *, sort_keys=False):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, sort_keys=sort_keys)
    print(f"  Wrote {path}")


def enrich_tms(game_dir: Path):
    """Add hma_sources to each TM entry based on HMA extraction data."""
    tms_path = game_dir / "tms.json"
    raw = game_dir / "raw"

    if not tms_path.exists():
        print(f"  SKIP: {tms_path} not found")
        return

    tms = load_json(tms_path)
    items_data = load_json(raw / "hma_map_items.json") if (raw / "hma_map_items.json").exists() else None
    trainers_data = load_json(raw / "hma_map_trainers.json") if (raw / "hma_map_trainers.json").exists() else None
    shops_data = load_json(raw / "hma_shops.json") if (raw / "hma_shops.json").exists() else None

    if not any([items_data, trainers_data, shops_data]):
        print("  SKIP: No HMA extraction files found")
        return

    # Build HMA source index: "TM03" -> [{"type": "item_ball", "map": ...}, ...]
    hma_index = {}

    if items_data:
        for ball in items_data.get("item_balls", []):
            iid = ball["item_id"]
            if TM_ID_START <= iid <= TM_ID_END:
                num = iid - TM_ID_START + 1
                key = f"TM{num:02d}"
                hma_index.setdefault(key, []).append({
                    "type": "item_ball",
                    "map": ball["map"],
                })
        for hidden in items_data.get("hidden_items", []):
            iid = hidden["item_id"]
            if TM_ID_START <= iid <= TM_ID_END:
                num = iid - TM_ID_START + 1
                key = f"TM{num:02d}"
                hma_index.setdefault(key, []).append({
                    "type": "hidden",
                    "map": hidden["map"],
                })

    if trainers_data:
        for t in trainers_data.get("trainers", []):
            for gi in t.get("gives_items", []):
                iid = gi["item_id"]
                if TM_ID_START <= iid <= TM_ID_END:
                    num = iid - TM_ID_START + 1
                    key = f"TM{num:02d}"
                    name = f"{t.get('trainer_class', '')} {t.get('trainer_name', '?')}".strip()
                    hma_index.setdefault(key, []).append({
                        "type": "trainer_reward",
                        "map": t["map"],
                        "trainer": name,
                        "trainer_id": t.get("trainer_id"),
                    })

    if shops_data:
        seen_shops = set()
        for s in shops_data.get("shops", []):
            for item in s["items"]:
                iid = item["item_id"]
                if TM_ID_START <= iid <= TM_ID_END:
                    num = iid - TM_ID_START + 1
                    key = f"TM{num:02d}"
                    dedup = (key, s["map"])
                    if dedup not in seen_shops:
                        seen_shops.add(dedup)
                        hma_index.setdefault(key, []).append({
                            "type": "shop",
                            "map": s["map"],
                        })

    # Enrich each TM entry
    enriched = 0
    for tm_key, tm_data in tms.items():
        # Extract TM number from key like "TM03 Water Pulse"
        parts = tm_key.split()
        if not parts:
            continue
        tm_num = parts[0]  # "TM03"
        sources = hma_index.get(tm_num, [])
        if sources:
            tm_data["hma_sources"] = sources
            enriched += 1
            # Mark renewable if found in a shop
            if any(s["type"] == "shop" for s in sources):
                tm_data["renewable"] = True

    print(f"  Enriched {enriched}/{len(tms)} TMs with HMA source data")
    save_json(tms_path, tms)


def enrich_items(game_dir: Path):
    """Add hma_locations to items.json for hidden items found on maps."""
    items_path = game_dir / "items.json"
    raw = game_dir / "raw"
    hma_items_path = raw / "hma_map_items.json"

    if not items_path.exists() or not hma_items_path.exists():
        print(f"  SKIP: items.json or hma_map_items.json not found")
        return

    items = load_json(items_path)
    hma_items = load_json(hma_items_path)

    # Build name -> hidden/ball locations lookup
    hma_locations = {}
    for h in hma_items.get("hidden_items", []):
        name = h["item"]
        hma_locations.setdefault(name, []).append(f"{h['map']} (hidden)")
    for b in hma_items.get("item_balls", []):
        name = b["item"]
        hma_locations.setdefault(name, []).append(b["map"])

    enriched = 0
    for item_name, item_data in items.items():
        locs = hma_locations.get(item_name, [])
        if locs:
            item_data["hma_locations"] = sorted(set(locs))
            enriched += 1

    print(f"  Enriched {enriched}/{len(items)} items with HMA location data")
    save_json(items_path, items)


def main():
    games = sys.argv[1:] if len(sys.argv) > 1 else ["frlg"]

    for game in games:
        game_dir = DATA / game
        if not game_dir.exists():
            print(f"WARNING: {game_dir} not found, skipping")
            continue

        print(f"\n═══ Enriching {game} ═══")
        enrich_tms(game_dir)
        enrich_items(game_dir)


if __name__ == "__main__":
    main()
