"""
Generate encounters.json and water_encounters.json from the decompiled
pokefirered wild_encounters.json.

Reads the ground-truth encounter data from the pret decompilation and
produces the two JSON files the Nuzlocke Helper app uses:
  - data/frlg/encounters.json   (land encounters per route/dungeon)
  - data/frlg/water_encounters.json  (surf/fishing per location)

Manual overlay data (static encounters, gifts, notes, method flags)
is preserved from a separate overlay file.

The percentages written here count slots as if all were equally likely. Run
scripts/update_encounter_rates.py afterwards: it writes the real ones.

Usage:
    python scripts/generate_encounters_from_decompile.py
"""

import json
import os
import sys
from collections import Counter, OrderedDict, defaultdict

# ─── Paths ────────────────────────────────────────────────────────────────────

PROJ_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(PROJ_ROOT, "data", "frlg")

DECOMPILED_PATH = os.path.join(
    os.path.dirname(PROJ_ROOT),
    "repos", "pret", "pokefirered", "src", "data", "wild_encounters.json",
)

ENCOUNTERS_OUT = os.path.join(DATA_DIR, "encounters.json")
WATER_ENC_OUT  = os.path.join(DATA_DIR, "water_encounters.json")
OVERLAY_PATH   = os.path.join(DATA_DIR, "encounters_extra.json")

# ─── Map-name → route-name mapping ───────────────────────────────────────────

# Aggregate multi-floor/area maps into single location names.
# Order matters: first match wins, so more specific prefixes go first.
_PREFIX_GROUPS = [
    ("MAP_ROUTE21_",                     "Route 21"),
    ("MAP_MT_MOON_",                     "Mt. Moon"),
    ("MAP_ROCK_TUNNEL_",                 "Rock Tunnel"),
    ("MAP_POKEMON_TOWER_",               "Pokemon Tower"),
    ("MAP_SAFARI_ZONE_",                 "Safari Zone"),
    ("MAP_SEAFOAM_ISLANDS_",             "Seafoam Islands"),
    ("MAP_POKEMON_MANSION_",             "Pokemon Mansion"),
    ("MAP_VICTORY_ROAD_",                "Victory Road"),
    ("MAP_CERULEAN_CAVE_",               "Cerulean Cave"),
    ("MAP_MT_EMBER_SUMMIT_PATH_",        "Mt. Ember"),
    ("MAP_MT_EMBER_RUBY_PATH_",          "Mt. Ember"),
    ("MAP_MT_EMBER_",                    "Mt. Ember"),
    ("MAP_FOUR_ISLAND_ICEFALL_CAVE_",    "Icefall Cave"),
    ("MAP_FIVE_ISLAND_LOST_CAVE_",       "Lost Cave"),
    ("MAP_SEVEN_ISLAND_SEVAULT_CANYON",   "Sevault Canyon"),
    ("MAP_SEVEN_ISLAND_TANOBY_RUINS",     "Tanoby Ruins"),
    ("MAP_SIX_ISLAND_ALTERING_CAVE",      "Altering Cave"),
]

_EXACT_OVERRIDES = {
    "MAP_VIRIDIAN_FOREST":   "Viridian Forest",
    "MAP_DIGLETTS_CAVE_B1F": "Diglett's Cave",
    "MAP_POWER_PLANT":       "Power Plant",
    "MAP_SSANNE_EXTERIOR":   "S.S. Anne",
    # Cities – water-only locations
    "MAP_PALLET_TOWN":       "Pallet Town",
    "MAP_VIRIDIAN_CITY":     "Viridian City",
    "MAP_CERULEAN_CITY":     "Cerulean City",
    "MAP_VERMILION_CITY":    "Vermilion City",
    "MAP_CELADON_CITY":      "Celadon City",
    "MAP_FUCHSIA_CITY":      "Fuchsia City",
    "MAP_CINNABAR_ISLAND":   "Cinnabar Island",
    # Sevii Islands
    "MAP_ONE_ISLAND":                      "One Island",
    "MAP_ONE_ISLAND_KINDLE_ROAD":          "Kindle Road",
    "MAP_ONE_ISLAND_TREASURE_BEACH":       "Treasure Beach",
    "MAP_TWO_ISLAND_CAPE_BRINK":           "Cape Brink",
    "MAP_THREE_ISLAND_BOND_BRIDGE":        "Bond Bridge",
    "MAP_THREE_ISLAND_PORT":               "Three Island Port",
    "MAP_THREE_ISLAND_BERRY_FOREST":       "Berry Forest",
    "MAP_FOUR_ISLAND":                     "Four Island",
    "MAP_FIVE_ISLAND":                     "Five Island",
    "MAP_FIVE_ISLAND_RESORT_GORGEOUS":     "Resort Gorgeous",
    "MAP_FIVE_ISLAND_WATER_LABYRINTH":     "Water Labyrinth",
    "MAP_FIVE_ISLAND_MEADOW":             "Five Island Meadow",
    "MAP_FIVE_ISLAND_MEMORIAL_PILLAR":    "Memorial Pillar",
    "MAP_SIX_ISLAND_PATTERN_BUSH":        "Pattern Bush",
    "MAP_SIX_ISLAND_OUTCAST_ISLAND":      "Outcast Island",
    "MAP_SIX_ISLAND_GREEN_PATH":          "Green Path",
    "MAP_SIX_ISLAND_WATER_PATH":          "Water Path",
    "MAP_SIX_ISLAND_RUIN_VALLEY":         "Ruin Valley",
    "MAP_SEVEN_ISLAND_TRAINER_TOWER":     "Trainer Tower",
}


def map_name_to_route(map_name: str) -> str | None:
    """Convert a MAP_* constant to the human-readable route name."""
    if map_name in _EXACT_OVERRIDES:
        return _EXACT_OVERRIDES[map_name]

    for prefix, name in _PREFIX_GROUPS:
        if map_name.startswith(prefix):
            return name

    # Routes: MAP_ROUTE1 → Route 1, MAP_ROUTE10 → Route 10
    if map_name.startswith("MAP_ROUTE"):
        num = map_name.replace("MAP_ROUTE", "")
        if num.isdigit():
            return f"Route {num}"

    return None


# ─── Species name conversion ─────────────────────────────────────────────────

def species_name(raw: str) -> str:
    """SPECIES_NIDORAN_M → Nidoran M, SPECIES_TENTACOOL → Tentacool, etc."""
    name = raw.replace("SPECIES_", "")
    specials = {
        "NIDORAN_M": "Nidoran M",
        "NIDORAN_F": "Nidoran F",
        "MR_MIME": "Mr. Mime",
        "FARFETCHD": "Farfetch'd",
        "HO_OH": "Ho-Oh",
    }
    if name in specials:
        return specials[name]
    return name.replace("_", " ").title()


# ─── Parsing ──────────────────────────────────────────────────────────────────

def parse_decompiled():
    """Parse the decompiled wild_encounters.json.

    Returns:
        land_data: dict {route_name: {"fr": set, "lg": set}}
        water_data: dict {route_name: {"fr": {type: [species]}, "lg": {type: [species]}}}
    """
    with open(DECOMPILED_PATH, "r") as f:
        raw = json.load(f)

    group = raw["wild_encounter_groups"][0]
    encounters = group["encounters"]

    # Find fishing rod slot groupings
    fishing_groups = {}
    for field in group["fields"]:
        if field["type"] == "fishing_mons":
            fishing_groups = field.get("groups", {})

    land_data = defaultdict(lambda: {"fr": set(), "lg": set()})
    water_data = defaultdict(lambda: {"fr": defaultdict(list), "lg": defaultdict(list)})
    # Rate tracking: count slots per species for encounter probability
    land_rates = defaultdict(lambda: {"fr": Counter(), "lg": Counter()})
    water_rates = defaultdict(lambda: {"fr": defaultdict(Counter), "lg": defaultdict(Counter)})

    for entry in encounters:
        map_name = entry["map"]
        label = entry["base_label"]
        route = map_name_to_route(map_name)
        if route is None:
            print(f"  SKIP: {map_name} ({label}) — no route mapping")
            continue

        version = "fr" if "_FireRed" in label else "lg" if "_LeafGreen" in label else None
        if version is None:
            # Handle Altering Cave variants (e.g., sSixIslandAlteringCave_2_FireRed)
            if "FireRed" in label:
                version = "fr"
            elif "LeafGreen" in label:
                version = "lg"
            else:
                print(f"  SKIP: {label} — can't determine version")
                continue

        # ── Land encounters ──
        if "land_mons" in entry:
            for mon in entry["land_mons"]["mons"]:
                sp = species_name(mon["species"])
                land_data[route][version].add(sp)
                land_rates[route][version][sp] += 1

        # ── Water encounters ──
        if "water_mons" in entry:
            seen = set()
            for mon in entry["water_mons"]["mons"]:
                sp = species_name(mon["species"])
                water_rates[route][version]["surf"][sp] += 1
                if sp not in seen:
                    water_data[route][version]["surf"].append(sp)
                    seen.add(sp)

        # ── Fishing encounters ──
        if "fishing_mons" in entry:
            # Build rod → set of species (unique, preserving order)
            rod_species = defaultdict(list)
            rod_seen = defaultdict(set)
            for i, mon in enumerate(entry["fishing_mons"]["mons"]):
                sp = species_name(mon["species"])
                rod = None
                for rod_name, indices in fishing_groups.items():
                    if i in indices:
                        rod = rod_name
                        break
                if rod and sp not in rod_seen[rod]:
                    rod_species[rod].append(sp)
                    rod_seen[rod].add(sp)
                if rod:
                    water_rates[route][version][rod][sp] += 1

            for rod in ["old_rod", "good_rod", "super_rod"]:
                if rod in rod_species:
                    water_data[route][version][rod] = rod_species[rod]

        # ── Rock smash ──
        if "rock_smash_mons" in entry:
            seen = set()
            for mon in entry["rock_smash_mons"]["mons"]:
                sp = species_name(mon["species"])
                water_rates[route][version]["rock_smash"][sp] += 1
                if sp not in seen:
                    water_data[route][version]["rock_smash"].append(sp)
                    seen.add(sp)

    return dict(land_data), dict(water_data), dict(land_rates), dict(water_rates)


# ─── Building output ─────────────────────────────────────────────────────────

def build_encounters(land_data, overlay, land_rates=None):
    """Build encounters.json from land data + overlay.

    Includes encounter_rates: per-species percentage from slot counts.
    Gen 3 land encounters have 12 slots; each slot = 1/12 ≈ 8.33%.
    """
    LAND_SLOTS = 12  # Gen 3 always has 12 land encounter slots
    result = OrderedDict()

    # Use the route order from overlays plus any new routes
    known_routes = list(overlay.keys())
    all_routes = list(land_data.keys())
    # Add routes from land_data that aren't in overlay
    for r in all_routes:
        if r not in known_routes:
            known_routes.append(r)

    for route in known_routes:
        entry = OrderedDict()

        if route in land_data:
            fr_species = land_data[route]["fr"]
            lg_species = land_data[route]["lg"]

            shared = sorted(fr_species & lg_species)
            fr_only = sorted(fr_species - lg_species)
            lg_only = sorted(lg_species - fr_species)

            if shared:
                entry["pokemon"] = shared
            if fr_only:
                entry["fr_only"] = fr_only
            if lg_only:
                entry["lg_only"] = lg_only

            # Compute encounter rates from slot counts
            if land_rates and route in land_rates:
                fr_counts = land_rates[route].get("fr", Counter())
                lg_counts = land_rates[route].get("lg", Counter())
                rates = OrderedDict()
                # Shared + FR-only use FR slot counts
                for sp in shared + fr_only:
                    count = fr_counts.get(sp, 0)
                    if count > 0:
                        rates[sp] = round(count / LAND_SLOTS * 100)
                # LG-only use LG slot counts
                for sp in lg_only:
                    count = lg_counts.get(sp, 0)
                    if count > 0:
                        rates[sp] = round(count / LAND_SLOTS * 100)
                if rates:
                    entry["encounter_rates"] = rates

        elif route in overlay:
            # Route only in overlay (e.g., gift-only like Celadon Mansion)
            ov = overlay[route]
            if "pokemon" in ov:
                entry["pokemon"] = ov["pokemon"]

        # Merge overlay fields (static, gift, notes, method)
        if route in overlay:
            ov = overlay[route]
            for key in ["gift", "method", "static", "notes"]:
                if key in ov:
                    entry[key] = ov[key]

        if entry:
            result[route] = entry

    return result


def build_water_encounters(water_data, water_rates=None):
    """Build water_encounters.json from parsed water data.

    Includes {method}_rates: per-species percentage from slot counts.
    """
    result = OrderedDict()

    for route in sorted(water_data.keys()):
        fr = water_data[route]["fr"]
        lg = water_data[route]["lg"]

        entry = OrderedDict()

        # For each encounter type, determine shared vs version-exclusive
        all_types = set(list(fr.keys()) + list(lg.keys()))

        for enc_type in ["surf", "old_rod", "good_rod", "super_rod", "rock_smash"]:
            if enc_type not in all_types:
                continue

            fr_list = fr.get(enc_type, [])
            lg_list = lg.get(enc_type, [])
            fr_set = set(fr_list)
            lg_set = set(lg_list)

            shared = [s for s in fr_list if s in lg_set]
            # Deduplicate while preserving order
            seen = set()
            shared_dedup = []
            for s in shared:
                if s not in seen:
                    shared_dedup.append(s)
                    seen.add(s)
            shared = shared_dedup

            fr_only = [s for s in fr_list if s not in lg_set]
            lg_only = [s for s in lg_list if s not in fr_set]

            if shared:
                entry[enc_type] = shared
            if fr_only:
                entry[f"fr_only_{enc_type}"] = fr_only
            if lg_only:
                entry[f"lg_only_{enc_type}"] = lg_only

            # Compute encounter rates for this method
            if water_rates and route in water_rates:
                fr_counts = water_rates[route].get("fr", {}).get(enc_type, Counter())
                lg_counts = water_rates[route].get("lg", {}).get(enc_type, Counter())
                total_slots = sum(fr_counts.values()) or sum(lg_counts.values()) or 1
                rates = OrderedDict()
                for sp in shared + fr_only:
                    count = fr_counts.get(sp, 0)
                    if count > 0:
                        rates[sp] = round(count / total_slots * 100)
                for sp in lg_only:
                    count = lg_counts.get(sp, 0)
                    if count > 0:
                        rates[sp] = round(count / total_slots * 100)
                if rates:
                    entry[f"{enc_type}_rates"] = rates

        if entry:
            result[route] = entry

    return result


# ─── Overlay handling ─────────────────────────────────────────────────────────

def load_overlay():
    """Load the manual overlay data (static, gift, notes, method)."""
    if os.path.exists(OVERLAY_PATH):
        with open(OVERLAY_PATH, "r") as f:
            return json.load(f, object_pairs_hook=OrderedDict)

    # First run: extract overlay from the current encounters.json
    print("No overlay file found. Extracting from current encounters.json...")
    with open(ENCOUNTERS_OUT, "r") as f:
        current = json.load(f, object_pairs_hook=OrderedDict)

    overlay = OrderedDict()
    for route, data in current.items():
        ov = OrderedDict()
        for key in ["pokemon", "gift", "method", "static", "notes"]:
            if key in data:
                ov[key] = data[key]
        overlay[route] = ov

    # Save the overlay
    with open(OVERLAY_PATH, "w") as f:
        json.dump(overlay, f, indent=2, ensure_ascii=False)
    print(f"  Saved overlay to {OVERLAY_PATH}")
    return overlay


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    if not os.path.exists(DECOMPILED_PATH):
        print(f"ERROR: Decompiled data not found at {DECOMPILED_PATH}")
        sys.exit(1)

    print("Parsing decompiled wild_encounters.json...")
    land_data, water_data, land_rates, water_rates = parse_decompiled()
    print(f"  Found {len(land_data)} land locations, {len(water_data)} water locations")

    print("Loading overlay data...")
    overlay = load_overlay()

    print("Building encounters.json...")
    encounters = build_encounters(land_data, overlay, land_rates)
    with open(ENCOUNTERS_OUT, "w") as f:
        json.dump(encounters, f, indent=2, ensure_ascii=False)
    print(f"  Wrote {len(encounters)} routes to {ENCOUNTERS_OUT}")

    print("Building water_encounters.json...")
    water = build_water_encounters(water_data, water_rates)
    with open(WATER_ENC_OUT, "w") as f:
        json.dump(water, f, indent=2, ensure_ascii=False)
    print(f"  Wrote {len(water)} locations to {WATER_ENC_OUT}")

    # ── Validation: compare with old data ──
    print("\n── Validation ──")
    for route, data in encounters.items():
        pokemon = data.get("pokemon", [])
        fr = data.get("fr_only", [])
        lg = data.get("lg_only", [])
        if not pokemon and not fr and not lg and not data.get("gift"):
            print(f"  WARNING: {route} has no species (check overlay)")

    print("\nDone!")


if __name__ == "__main__":
    main()
