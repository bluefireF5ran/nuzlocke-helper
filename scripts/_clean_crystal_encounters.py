#!/usr/bin/env python3
"""Rebuild data/crystal/encounters.json from pret_encounters.json (authoritative).

Fixes:
- ~25 Kanto routes with completely wrong data (copied from wrong Johto sources)
- Water-only species mixed into "pokemon" arrays (~40 locations)
- Headbutt-only species ungated in "pokemon"
- Pure-water locations with non-empty "pokemon"
- Event/gift species in encounters

Uses pret_encounters.json as the gold standard for grass/cave encounters,
adds "headbutt" keys for Johto locations, and preserves valid notes from
the current encounters.json.
"""

from __future__ import annotations

import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "crystal"

# ── Species classification sets ──────────────────────────────────────────────

# Species that only appear via Surf/Rod in Crystal — never in grass
WATER_ONLY = frozenset({
    "Tentacool", "Tentacruel", "Magikarp", "Gyarados",
    "Kingler", "Goldeen", "Seaking",
    "Staryu", "Starmie", "Corsola", "Shellder", "Cloyster",
    "Chinchou", "Lanturn", "Horsea", "Seadra",
    "Qwilfish", "Mantine", "Dewgong",
    "Dratini", "Dragonair", "Lapras",
})  # NOTE: Krabby/Seel excluded — they're cave encounters in Whirl Islands

# Species that only appear via Headbutt in Crystal — never in grass
HEADBUTT_ONLY = frozenset({"Exeggcute", "Pineco", "Aipom", "Heracross"})

# Event/gift/static encounters — handled by the gifts system, not encounters
EVENTS = frozenset({
    "Celebi", "Suicune", "Ho-Oh", "Togepi",
    "Electrode", "Xatu", "Tyrogue", "Lugia",
    "Sudowoodo", "Shuckle",
})

# Psyduck appears under "pokemon" in pret for these locations but is actually
# surf-only there (confirmed from encounter slot tables)
PSYDUCK_SURF_ONLY = frozenset({"Ilex Forest", "Route 35", "Route 6"})

# Locations where pret "pokemon" is actually surf data (town/water-only areas).
# Everything from pret "pokemon" at these locations must be discarded since the
# real encounters are already captured in water_encounters.json.
SURF_MISCLASSIFIED = frozenset({
    "Violet City", "Ecruteak City", "Blackthorn City",
    "Viridian City", "Cerulean City",
    # NOTE: New Bark Town, Cherrygrove City, Olivine City, Cianwood City,
    # Route 40/41, Route 12/19/20, Pallet Town, Cinnabar Island are also
    # surf-misclassified but already handled by WATER_ONLY species filter.
})

# ── Pret location name → route_progression name mapping ─────────────────────

# Multi-floor locations: pret key prefix → merged target name
# NOTE: Dark Cave is NOT here — the two entrances are mapped individually
# in RENAMES because they have very different species pools.
MULTI_FLOOR_PREFIXES = {
    "Sprout Tower": "Sprout Tower",
    "Tin Tower": "Tin Tower",
    "Burned Tower": "Burned Tower",
    "Union Cave": "Union Cave",
    "Slowpoke Well": "Slowpoke Well",
    "Mount Mortar": "Mt. Mortar",
    "Ice Path": "Ice Path",
    "Whirl Island": "Whirl Islands",
    "Silver Cave": "Mt. Silver",
    "Rock Tunnel": "Rock Tunnel",
}

# Direct renames (pret name → encounters name)
RENAMES = {
    "Route 10 North": "Route 10",
    "Dark Cave Violet Entrance": "Dark Cave",
    "Dark Cave Blackthorn Entrance": "Dark Cave Blackthorn",
    "Union Cave B2F": "Union Cave B2F",
    "Ruins Of Alph Outside": "Ruins of Alph Outside",
    "Ruins Of Alph Inner Chamber": "Ruins of Alph",
    "Lake Of Rage": "Lake of Rage",
    "Dragons Den B1F": "Dragon's Den",
    "Digletts Cave": "Diglett's Cave",
    "Mount Moon": "Mt. Moon",
    "Silver Cave Outside": "Route 28",
    "Fuchsia City": "Fuschia City",
    "Vermilion City": "Vermillion City",
}

# Skip these pret locations entirely (covered by other entries or not in progression)
SKIP = frozenset({
    "Olivine Port", "Vermilion Port", "Celadon City",
})

# ── Johto Headbutt encounter data ───────────────────────────────────────────
# Compiled from pokecrystal headbutt tree tables.
# Only Johto locations — Kanto headbutt trees are post-E4 (deferred).
# Includes both headbutt-only species AND common species that also appear in grass.

HEADBUTT_DATA: dict[str, list[str]] = {
    "Route 29":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 30":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 31":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 32":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 33":       ["Exeggcute", "Aipom", "Heracross", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Azalea Town":    ["Exeggcute", "Aipom", "Heracross", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Ilex Forest":    ["Exeggcute", "Heracross", "Butterfree", "Beedrill", "Pineco", "Hoothoot", "Noctowl"],
    "Route 34":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 35":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "National Park":  ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco", "Butterfree", "Beedrill"],
    "Route 36":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 37":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 38":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 39":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 42":       ["Exeggcute", "Aipom", "Heracross", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 43":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Lake of Rage":   ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 44":       ["Exeggcute", "Aipom", "Heracross", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 26":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
    "Route 27":       ["Exeggcute", "Hoothoot", "Ledyba", "Spinarak", "Pineco"],
}

# Notes to preserve from current encounters.json (manually curated)
NOTES: dict[str, str] = {
    "Route 29": "Sentret/Pidgey. Geodude excellent for early gyms.",
    "Dark Cave": "Violet entrance only. Geodude excellent for early gyms. Dunsparce rare.",
    "Dark Cave Blackthorn": "Blackthorn entrance. Requires Surf to reach from Violet side.",
    "Ruins of Alph Outside": "Grass area requires Surf to reach.",
    "Ruins of Alph": "Unown puzzle chambers. No Surf needed.",
    "Sprout Tower": "Rattata/Gastly at night. GhostType Gastly useful.",
    "Route 32": "First fishing spot (Old Rod). Mareep available.",
    "Union Cave": "1F and B1F. Onix and Geodude.",
    "Union Cave B2F": "Requires Surf. Lapras appears Friday.",
    "Ilex Forest": "Headbutt trees for Heracross/Pineco.",
    "Route 34": "Abra (rare) great utility. Drowzee common.",
    "National Park": "Bug Catching Contest Tuesdays/Thursdays/Saturdays.",
    "Burned Tower": "Koffing/Magmar. Releases legendary beasts.",
    "Ice Path": "Swinub/Jynx available. Strength required.",
    "Lake of Rage": "Red Gyarados guaranteed. Magikarp fishing.",
    "Mt. Mortar": "Tyrogue from Karate King (one-time gift battle).",
}


def _map_pret_name(pret_key: str) -> str | None:
    """Map a pret_encounters key to an encounters.json location name."""
    if pret_key in SKIP:
        return None
    if pret_key in RENAMES:
        return RENAMES[pret_key]
    for prefix, target in MULTI_FLOOR_PREFIXES.items():
        if pret_key.startswith(prefix):
            return target
    return pret_key


def _clean_species(species: list[str], location: str) -> list[str]:
    """Remove water-only, headbutt-only, event, and manual-override species."""
    if location in SURF_MISCLASSIFIED:
        return []  # All pret "pokemon" here are actually surf encounters
    cleaned = []
    seen = set()
    for sp in species:
        if sp in WATER_ONLY or sp in HEADBUTT_ONLY or sp in EVENTS:
            continue
        if sp == "Psyduck" and location in PSYDUCK_SURF_ONLY:
            continue
        if sp == "Golduck" and location in PSYDUCK_SURF_ONLY:
            continue
        if sp == "MrMime":
            sp = "Mr. Mime"
        if sp not in seen:
            seen.add(sp)
            cleaned.append(sp)
    return cleaned


def main() -> None:
    pret_raw = json.loads((DATA_DIR / "raw" / "pret_encounters.json").read_text(encoding="utf-8"))
    old_enc = json.loads((DATA_DIR / "encounters.json").read_text(encoding="utf-8"))
    route_prog = json.loads((DATA_DIR / "route_progression.json").read_text(encoding="utf-8"))

    # Gather all location names from route_progression
    all_locations: list[str] = []
    for _boss, routes in route_prog:
        all_locations.extend(routes)

    # Build merged pret data: target_name -> combined species set (preserving order)
    pret_merged: dict[str, list[str]] = {}
    for pret_key, pret_data in pret_raw.items():
        target = _map_pret_name(pret_key)
        if target is None:
            continue
        grass = pret_data.get("pokemon", [])
        if target not in pret_merged:
            pret_merged[target] = []
        # Add species preserving order, deduplicating
        existing = set(pret_merged[target])
        for sp in grass:
            if sp not in existing:
                pret_merged[target].append(sp)
                existing.add(sp)

    # Build output encounters.json
    output: dict = {}

    # Keep Starter entry from old
    if "Starter" in old_enc:
        output["Starter"] = old_enc["Starter"]

    for location in all_locations:
        if location == "Starter":
            continue
        if location == "Indigo Plateau" or location == "Rocket Hideout":
            # Special locations with no wild grass encounters
            if location in old_enc and old_enc[location].get("pokemon"):
                # Keep if there's non-water non-event data
                cleaned = _clean_species(old_enc[location]["pokemon"], location)
                if cleaned:
                    entry: dict = {"pokemon": cleaned}
                    if location in NOTES:
                        entry["notes"] = NOTES[location]
                    output[location] = entry
            continue

        # Get pret grass data
        pret_species = pret_merged.get(location, [])
        cleaned = _clean_species(pret_species, location)

        entry = {}

        if cleaned:
            entry["pokemon"] = cleaned
        else:
            entry["pokemon"] = []

        # Add headbutt data if available
        if location in HEADBUTT_DATA:
            entry["headbutt"] = HEADBUTT_DATA[location]

        # Add notes
        if location in NOTES:
            entry["notes"] = NOTES[location]

        output[location] = entry

    # Summary stats
    total_locs = len([k for k in output if k != "Starter"])
    locs_with_grass = len([k for k, v in output.items() if k != "Starter" and v.get("pokemon")])
    locs_with_headbutt = len([k for k, v in output.items() if v.get("headbutt")])
    empty_locs = [k for k, v in output.items() if k != "Starter" and not v.get("pokemon") and not v.get("headbutt")]

    print(f"Total locations:        {total_locs}")
    print(f"Locations with grass:   {locs_with_grass}")
    print(f"Locations with headbutt:{locs_with_headbutt}")
    print(f"Empty locations:        {len(empty_locs)}")
    if empty_locs:
        print(f"  → {empty_locs}")

    # Verify no WATER_ONLY or HEADBUTT_ONLY in "pokemon" arrays
    violations = []
    for loc, data in output.items():
        if loc == "Starter":
            continue
        for sp in data.get("pokemon", []):
            if sp in WATER_ONLY:
                violations.append(f"  WATER_ONLY '{sp}' in {loc}")
            if sp in HEADBUTT_ONLY:
                violations.append(f"  HEADBUTT_ONLY '{sp}' in {loc}")
    if violations:
        print(f"\n⚠ VIOLATIONS ({len(violations)}):")
        for v in violations:
            print(v)
    else:
        print("\n✓ No water-only or headbutt-only species in 'pokemon' arrays")

    # Check dual species preserved (Poliwag should be in Route 30 grass)
    r30 = output.get("Route 30", {}).get("pokemon", [])
    print(f"\n✓ Route 30 pokemon: {r30}")
    assert "Poliwag" in r30, "Poliwag should be in Route 30 grass!"

    # Write output
    out_path = DATA_DIR / "encounters.json"
    out_path.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\n✓ Written to {out_path} ({out_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
