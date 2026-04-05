"""
Generate items.json from decompiled pokefirered data + manual overlay.

Sources:
  - pokefirered/src/data/items.json             (hold effect descriptions)
  - pokefirered/src/data/pokemon/species_info.h  (wild held items)
  - data/frlg/encounters.json + water_encounters.json (catchable species)
  - data/frlg/route_progression.json             (badge_req by route)
  - data/frlg/items_extra.json                   (manual: overworld, shop, NPC items)

Output:
  - data/frlg/items.json
"""
import json
import os
import re

# ─── Paths ────────────────────────────────────────────────────────────────────
DECOMPILE_ROOT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "..", "repos", "pret", "pokefirered"
)
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "frlg")

SPECIES_INFO_H = os.path.join(DECOMPILE_ROOT, "src", "data", "pokemon", "species_info.h")
ITEMS_JSON     = os.path.join(DECOMPILE_ROOT, "src", "data", "items.json")


# ─── Effect description mapping ──────────────────────────────────────────────
# Map holdEffect constants to human-readable effect strings.
# param is holdEffectParam from items.json — for type boosters it's the % boost.
EFFECT_DESCRIPTIONS = {
    # Type boosters (param=10 means 10% = 1.1x)
    "HOLD_EFFECT_BUG_POWER":      lambda p: "1.1x Bug moves",
    "HOLD_EFFECT_DARK_POWER":     lambda p: "1.1x Dark moves",
    "HOLD_EFFECT_DRAGON_POWER":   lambda p: "1.1x Dragon moves",
    "HOLD_EFFECT_ELECTRIC_POWER": lambda p: "1.1x Electric moves",
    "HOLD_EFFECT_FIGHTING_POWER": lambda p: "1.1x Fighting moves",
    "HOLD_EFFECT_FIRE_POWER":     lambda p: "1.1x Fire moves",
    "HOLD_EFFECT_FLYING_POWER":   lambda p: "1.1x Flying moves",
    "HOLD_EFFECT_GHOST_POWER":    lambda p: "1.1x Ghost moves",
    "HOLD_EFFECT_GRASS_POWER":    lambda p: "1.1x Grass moves",
    "HOLD_EFFECT_GROUND_POWER":   lambda p: "1.1x Ground moves",
    "HOLD_EFFECT_ICE_POWER":      lambda p: "1.1x Ice moves",
    "HOLD_EFFECT_NORMAL_POWER":   lambda p: "1.1x Normal moves",
    "HOLD_EFFECT_POISON_POWER":   lambda p: "1.1x Poison moves",
    "HOLD_EFFECT_PSYCHIC_POWER":  lambda p: "1.1x Psychic moves",
    "HOLD_EFFECT_ROCK_POWER":     lambda p: "1.1x Rock moves",
    "HOLD_EFFECT_STEEL_POWER":    lambda p: "1.1x Steel moves",
    "HOLD_EFFECT_WATER_POWER":    lambda p: "1.1x Water moves",
    # Battle utility
    "HOLD_EFFECT_LEFTOVERS":      lambda p: f"Recover 1/16 HP each turn",
    "HOLD_EFFECT_QUICK_CLAW":     lambda p: f"{p}% chance to move first",
    "HOLD_EFFECT_FOCUS_BAND":     lambda p: f"{p}% chance to survive at 1 HP",
    "HOLD_EFFECT_SCOPE_LENS":     lambda p: "Boosts critical-hit ratio by 1 stage",
    "HOLD_EFFECT_SHELL_BELL":     lambda p: f"Recover 1/{p} of damage dealt",
    "HOLD_EFFECT_CHOICE_BAND":    lambda p: "1.5x Atk, locked to one move",
    "HOLD_EFFECT_FLINCH":         lambda p: f"{p}% flinch chance on contact moves",
    "HOLD_EFFECT_EVASION_UP":     lambda p: f"Opponent's accuracy lowered by {p}%",
    "HOLD_EFFECT_RESTORE_STATS":  lambda p: "Restores lowered stats once (consumed)",
    "HOLD_EFFECT_CURE_ATTRACT":   lambda p: "Cures Attract once (consumed)",
    # Species-specific
    "HOLD_EFFECT_LIGHT_BALL":     lambda p: "2x Pikachu SpA",
    "HOLD_EFFECT_THICK_CLUB":     lambda p: "2x Cubone/Marowak Atk",
    "HOLD_EFFECT_METAL_POWDER":   lambda p: "2x Ditto Defense (while transformed: no effect)",
    "HOLD_EFFECT_LUCKY_PUNCH":    lambda p: "Boosted critical-hit ratio for Chansey",
    "HOLD_EFFECT_STICK":          lambda p: "Boosted critical-hit ratio for Farfetch'd",
    "HOLD_EFFECT_DEEP_SEA_TOOTH": lambda p: "2x Clamperl SpA",
    "HOLD_EFFECT_DEEP_SEA_SCALE": lambda p: "2x Clamperl SpDef",
    "HOLD_EFFECT_SOUL_DEW":       lambda p: "1.5x Latios/Latias SpA and SpDef",
    # Evolution / trade items (hold effect is the evo trigger, param is type boost)
    "HOLD_EFFECT_DRAGON_SCALE":   lambda p: f"1.{p}x Dragon moves (Seadra evo item)",
    "HOLD_EFFECT_UP_GRADE":       lambda p: "Porygon -> Porygon2 trade evo",
    # Utility (non-combat but useful in Nuzlocke)
    "HOLD_EFFECT_MACHO_BRACE":    lambda p: "2x EVs gained, halves Speed in battle",
    "HOLD_EFFECT_DOUBLE_PRIZE":   lambda p: "2x money from trainer battles",
    "HOLD_EFFECT_FRIENDSHIP_UP":  lambda p: "Faster friendship gain",
    "HOLD_EFFECT_LUCKY_EGG":      lambda p: "1.5x EXP gained",
    "HOLD_EFFECT_EXP_SHARE":      lambda p: "Shares EXP without battling",
    "HOLD_EFFECT_CAN_ALWAYS_RUN": lambda p: "Always flee from wild battles",
    "HOLD_EFFECT_REPEL":          lambda p: "Reduces wild encounter rate",
    "HOLD_EFFECT_PREVENT_EVOLVE": lambda p: "Prevents evolution while held",
    # Berry effects - generally not tracked individually
    "HOLD_EFFECT_RESTORE_HP":     lambda p: f"Restores {p} HP when low (consumed)",
    "HOLD_EFFECT_RESTORE_PP":     lambda p: f"Restores {p} PP when depleted (consumed)",
    "HOLD_EFFECT_CURE_PAR":       lambda p: "Cures Paralysis (consumed)",
    "HOLD_EFFECT_CURE_SLP":       lambda p: "Cures Sleep (consumed)",
    "HOLD_EFFECT_CURE_PSN":       lambda p: "Cures Poison (consumed)",
    "HOLD_EFFECT_CURE_BRN":       lambda p: "Cures Burn (consumed)",
    "HOLD_EFFECT_CURE_FRZ":       lambda p: "Cures Freeze (consumed)",
    "HOLD_EFFECT_CURE_CONFUSION": lambda p: "Cures Confusion (consumed)",
    "HOLD_EFFECT_CURE_STATUS":    lambda p: "Cures any status (consumed)",
    "HOLD_EFFECT_CONFUSE_SPICY":  lambda p: f"Restores 1/{p} HP when low, may confuse (consumed)",
    "HOLD_EFFECT_CONFUSE_DRY":    lambda p: f"Restores 1/{p} HP when low, may confuse (consumed)",
    "HOLD_EFFECT_CONFUSE_SWEET":  lambda p: f"Restores 1/{p} HP when low, may confuse (consumed)",
    "HOLD_EFFECT_CONFUSE_BITTER": lambda p: f"Restores 1/{p} HP when low, may confuse (consumed)",
    "HOLD_EFFECT_CONFUSE_SOUR":   lambda p: f"Restores 1/{p} HP when low, may confuse (consumed)",
    # Pinch berries (stat boosts at low HP)
    "HOLD_EFFECT_ATTACK_UP":      lambda p: f"Raises Attack at 1/{p} HP (consumed)",
    "HOLD_EFFECT_DEFENSE_UP":     lambda p: f"Raises Defense at 1/{p} HP (consumed)",
    "HOLD_EFFECT_SPEED_UP":       lambda p: f"Raises Speed at 1/{p} HP (consumed)",
    "HOLD_EFFECT_SP_ATTACK_UP":   lambda p: f"Raises Sp.Atk at 1/{p} HP (consumed)",
    "HOLD_EFFECT_SP_DEFENSE_UP":  lambda p: f"Raises Sp.Def at 1/{p} HP (consumed)",
    "HOLD_EFFECT_CRITICAL_UP":    lambda p: f"Raises crit rate at 1/{p} HP (consumed)",
    "HOLD_EFFECT_RANDOM_STAT_UP": lambda p: f"Raises random stat at 1/{p} HP (consumed)",
}

# Items that are actually useful in a Nuzlocke context (skip cosmetic/trade-only stuff)
# This filters which items appear in the final output
NUZLOCKE_RELEVANT_EFFECTS = {
    # Type boosters — all relevant
    "HOLD_EFFECT_BUG_POWER", "HOLD_EFFECT_DARK_POWER", "HOLD_EFFECT_DRAGON_POWER",
    "HOLD_EFFECT_ELECTRIC_POWER", "HOLD_EFFECT_FIGHTING_POWER", "HOLD_EFFECT_FIRE_POWER",
    "HOLD_EFFECT_FLYING_POWER", "HOLD_EFFECT_GHOST_POWER", "HOLD_EFFECT_GRASS_POWER",
    "HOLD_EFFECT_GROUND_POWER", "HOLD_EFFECT_ICE_POWER", "HOLD_EFFECT_NORMAL_POWER",
    "HOLD_EFFECT_POISON_POWER", "HOLD_EFFECT_PSYCHIC_POWER", "HOLD_EFFECT_ROCK_POWER",
    "HOLD_EFFECT_STEEL_POWER", "HOLD_EFFECT_WATER_POWER",
    # Battle utility
    "HOLD_EFFECT_LEFTOVERS", "HOLD_EFFECT_QUICK_CLAW", "HOLD_EFFECT_FOCUS_BAND",
    "HOLD_EFFECT_SCOPE_LENS", "HOLD_EFFECT_SHELL_BELL", "HOLD_EFFECT_CHOICE_BAND",
    "HOLD_EFFECT_FLINCH", "HOLD_EFFECT_EVASION_UP", "HOLD_EFFECT_RESTORE_STATS",
    # Species-specific
    "HOLD_EFFECT_LIGHT_BALL", "HOLD_EFFECT_THICK_CLUB",
    "HOLD_EFFECT_DEEP_SEA_TOOTH", "HOLD_EFFECT_DEEP_SEA_SCALE", "HOLD_EFFECT_SOUL_DEW",
    # Dragon Scale has a type boost too
    "HOLD_EFFECT_DRAGON_SCALE",
    # Utility
    "HOLD_EFFECT_MACHO_BRACE", "HOLD_EFFECT_DOUBLE_PRIZE", "HOLD_EFFECT_FRIENDSHIP_UP",
    "HOLD_EFFECT_LUCKY_EGG",
    # Note: Consumable berries (Oran, Sitrus, Lum, Berry Juice) excluded —
    # not worth tracking as "item pickups" in a Nuzlocke guide.
}


# ─── Parse decompiled items.json ─────────────────────────────────────────────

def parse_item_effects():
    """Parse items.json from decompile. Returns {item_id: {nice_name, effect, holdEffect, param}}."""
    with open(ITEMS_JSON, "r", encoding="utf-8") as f:
        items = json.load(f)["items"]

    result = {}
    for item in items:
        item_id = item.get("itemId", "")
        he = item.get("holdEffect", "HOLD_EFFECT_NONE")
        if he == "HOLD_EFFECT_NONE":
            continue

        name_raw = item_id.replace("ITEM_", "")
        nice_name = " ".join(w.capitalize() for w in name_raw.split("_"))
        # Fix known name mismatches with our data files
        nice_name = _fix_item_name(nice_name)

        param = item.get("holdEffectParam", 0)
        desc_fn = EFFECT_DESCRIPTIONS.get(he)
        effect = desc_fn(param) if desc_fn else f"{he} (param={param})"

        result[item_id] = {
            "nice_name": nice_name,
            "effect": effect,
            "holdEffect": he,
            "param": param,
        }
    return result


def _fix_item_name(name):
    """Fix item name mismatches between decompile constants and display names."""
    fixes = {
        "Never Melt Ice": "Never-Melt Ice",
        "Kings Rock": "King's Rock",
        "Bright Powder": "BrightPowder",
    }
    return fixes.get(name, name)


# ─── Parse wild held items from species_info.h ───────────────────────────────

def parse_wild_held_items():
    """Parse species_info.h for itemCommon and itemRare fields.

    Returns: {species_name: [(item_id, chance_str), ...]}
      e.g. {"Abra": [("ITEM_TWISTED_SPOON", "5% held (rare)")]}
    """
    result = {}
    current_species = None

    with open(SPECIES_INFO_H, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            # Match species block start: [SPECIES_BULBASAUR] =
            m = re.match(r'\[SPECIES_(\w+)\]\s*=', line)
            if m:
                raw = m.group(1)
                current_species = _species_display_name(raw)
                continue

            if current_species is None:
                continue

            # Match .itemCommon or .itemRare
            m = re.match(r'\.item(Common|Rare)\s*=\s*(ITEM_\w+)', line)
            if m:
                rarity = m.group(1)
                item_id = m.group(2)
                if item_id == "ITEM_NONE":
                    continue
                chance = "50% held" if rarity == "Common" else "5% held"
                if current_species not in result:
                    result[current_species] = []
                result[current_species].append((item_id, chance))

    return result


def _species_display_name(raw):
    """Convert SPECIES_FOO_BAR to display name Foo Bar."""
    # Handle Nidoran special cases
    specials = {
        "NIDORAN_F": "Nidoran♀",
        "NIDORAN_M": "Nidoran♂",
        "MR_MIME": "Mr. Mime",
        "HO_OH": "Ho-Oh",
        "FARFETCHD": "Farfetch'd",
    }
    if raw in specials:
        return specials[raw]
    return raw.replace("_", " ").title()


# ─── Cross-reference with FRLG encounter tables ─────────────────────────────

def load_catchable_species():
    """Load all species catchable in FRLG from encounters + water_encounters.

    Returns: {species_name: [(route, badge_req), ...]}
    """
    species_routes = {}

    # Load route → badge_req mapping from route_progression
    route_badge = _build_route_badge_map()

    # Land encounters
    enc_path = os.path.join(DATA_DIR, "encounters.json")
    if os.path.exists(enc_path):
        with open(enc_path, "r", encoding="utf-8") as f:
            encounters = json.load(f)
        for route, data in encounters.items():
            badge = route_badge.get(route, 8)  # default to 8 if unknown
            for field in ("pokemon", "fr_only", "lg_only"):
                for sp in data.get(field, []):
                    species_routes.setdefault(sp, []).append((route, badge))

    # Water encounters (surf, fishing, rock smash)
    water_path = os.path.join(DATA_DIR, "water_encounters.json")
    if os.path.exists(water_path):
        with open(water_path, "r", encoding="utf-8") as f:
            water = json.load(f)
        for route, data in water.items():
            badge = route_badge.get(route, 8)  # default to 8 if unknown
            for field in data:
                if field in ("notes",):
                    continue
                species_list = data[field]
                if isinstance(species_list, list):
                    for sp in species_list:
                        species_routes.setdefault(sp, []).append((route, badge))

    return species_routes


def _build_route_badge_map():
    """Build a mapping of route name → minimum badge count to access it.

    Badge count increments only after gym leader bosses.
    Routes listed in entry [i] are accessible after beating boss [i-1].
    Areas not in route_progression get fallback badge requirements.
    """
    prog_path = os.path.join(DATA_DIR, "route_progression.json")
    if not os.path.exists(prog_path):
        return {}

    with open(prog_path, "r", encoding="utf-8") as f:
        progression = json.load(f)

    GYM_LEADERS = {
        "Brock", "Misty", "Lt. Surge", "Erika", "Koga",
        "Sabrina", "Blaine", "Giovanni - Viridian Gym",
    }

    route_badge = {}
    badges = 0
    for i, (boss_name, routes) in enumerate(progression):
        for route in routes:
            if route not in route_badge:
                route_badge[route] = badges
        if boss_name in GYM_LEADERS:
            badges += 1

    # Fallback badge requirements for areas not in route_progression
    FALLBACK_BADGES = {
        # City water routes (Surf access)
        "Pallet Town": 5, "Viridian City": 5, "Cerulean City": 5,
        "Vermilion City": 5, "Celadon City": 5, "Fuchsia City": 5,
        "Cinnabar Island": 6,
        # Dungeons
        "S.S. Anne": 2, "Pokemon Mansion": 6, "Cerulean Cave": 8,
        # Sevii Islands - all post-7th badge
        "Kindle Road": 7, "Treasure Beach": 7, "Mt. Ember": 7,
        "Cape Brink": 7, "Bond Bridge": 7, "Berry Forest": 7,
        "Three Island Port": 7, "One Island": 7,
        # Post-E4 Sevii
        "Four Island": 8, "Five Island": 8, "Five Island Meadow": 8,
        "Memorial Pillar": 8, "Water Labyrinth": 8, "Resort Gorgeous": 8,
        "Lost Cave": 8, "Water Path": 8, "Green Path": 8,
        "Outcast Island": 8, "Ruin Valley": 8, "Trainer Tower": 8,
        "Sevault Canyon": 8, "Pattern Bush": 8, "Tanoby Ruins": 8,
        "Icefall Cave": 8, "Altering Cave": 8,
    }
    for route, badge in FALLBACK_BADGES.items():
        if route not in route_badge:
            route_badge[route] = badge

    return route_badge


def _find_earliest_badge(species_name, catchable):
    """Find the earliest badge count at which a species can be caught."""
    if species_name not in catchable:
        return None
    routes = catchable[species_name]
    return min(badge for _, badge in routes)


def _find_best_route(species_name, catchable):
    """Find the earliest-available route for catching a species."""
    if species_name not in catchable:
        return None
    routes = catchable[species_name]
    best = min(routes, key=lambda x: x[1])
    return best[0]


# ─── Generate items.json ─────────────────────────────────────────────────────

def generate_items():
    """Generate the full items.json combining decompile data + manual overlay."""

    print("Parsing hold effects from decompile...")
    item_effects = parse_item_effects()
    print(f"  Found {len(item_effects)} items with hold effects")

    print("Parsing wild held items from species_info.h...")
    wild_items = parse_wild_held_items()
    total_species_with_items = len(wild_items)
    total_entries = sum(len(v) for v in wild_items.values())
    print(f"  Found {total_entries} held-item entries across {total_species_with_items} species")

    print("Loading FRLG encounter tables...")
    catchable = load_catchable_species()
    print(f"  Found {len(catchable)} catchable species")

    # Build wild-source items: for each item with a hold effect, find if any
    # FRLG-catchable species holds it
    wild_sources = {}  # item_id -> [(species, chance, route, badge)]
    for species, held_list in wild_items.items():
        if species not in catchable:
            continue
        badge = _find_earliest_badge(species, catchable)
        route = _find_best_route(species, catchable)
        if badge is None:
            continue
        for item_id, chance in held_list:
            if item_id not in item_effects:
                continue
            wild_sources.setdefault(item_id, []).append({
                "species": species,
                "chance": chance,
                "route": route,
                "badge": badge,
            })

    print(f"  Found {len(wild_sources)} items obtainable from wild FRLG Pokemon")

    # Now build items.json
    result = {}

    # 1) Add wild-source items that pass the relevance filter
    for item_id, sources in wild_sources.items():
        info = item_effects[item_id]
        if info["holdEffect"] not in NUZLOCKE_RELEVANT_EFFECTS:
            continue

        nice_name = info["nice_name"]
        # Pick the earliest-available source
        best = min(sources, key=lambda s: s["badge"])

        # Build location string
        loc_parts = []
        for src in sorted(sources, key=lambda s: s["badge"]):
            loc_parts.append(f"Wild {src['species']} ({src['chance']}, {src['route']})")

        result[nice_name] = {
            "effect": info["effect"],
            "location": loc_parts[0] if len(loc_parts) == 1 else loc_parts,
            "badge_req": best["badge"],
            "source": "wild",
        }

    # 2) Load and merge manual overlay (overworld items, shops, NPC gifts)
    extra_path = os.path.join(DATA_DIR, "items_extra.json")
    if os.path.exists(extra_path):
        with open(extra_path, "r", encoding="utf-8") as f:
            manual = json.load(f)
        print(f"  Merging {len(manual)} manual item entries from items_extra.json")

        for item_name, info in manual.items():
            if not isinstance(info, dict):
                continue  # skip _comment etc.
            if item_name in result:
                # Merge: manual entry adds/overrides non-wild location
                existing = result[item_name]
                # If manual has a different location, add it as an alternative
                manual_loc = info.get("location", "")
                if manual_loc:
                    wild_loc = existing["location"]
                    if isinstance(wild_loc, list):
                        locations = wild_loc + ([manual_loc] if isinstance(manual_loc, str) else manual_loc)
                    else:
                        locations = [wild_loc] + ([manual_loc] if isinstance(manual_loc, str) else manual_loc)
                    existing["location"] = locations
                # Manual badge_req might be earlier (e.g., overworld pickup before wild encounter)
                if "badge_req" in info:
                    existing["badge_req"] = min(existing["badge_req"], info["badge_req"])
                # Copy any extra fields from manual
                for key in info:
                    if key not in ("location", "badge_req"):
                        existing[key] = info[key]
            else:
                # Pure manual entry (not available from wild)
                result[item_name] = info

    # 3) Remove the "source" field from output (internal tracking only)
    #    Also remove items with badge_req >= 99 (unobtainable)
    to_remove = []
    for item_name, item_data in result.items():
        item_data.pop("source", None)
        if item_data.get("badge_req", 0) >= 99:
            to_remove.append(item_name)
    for name in to_remove:
        del result[name]

    # Sort by badge_req then name
    sorted_result = dict(sorted(result.items(), key=lambda kv: (kv[1]["badge_req"], kv[0])))

    return sorted_result


def main():
    result = generate_items()

    out_path = os.path.join(DATA_DIR, "items.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    print(f"\nWrote {len(result)} items to {out_path}")
    print("\nItems by badge requirement:")
    for name, info in result.items():
        loc = info["location"]
        if isinstance(loc, list):
            loc = loc[0] + f" (+{len(loc)-1} more)"
        print(f"  [{info['badge_req']}] {name:25s} — {info['effect']:35s} — {loc}")


if __name__ == "__main__":
    main()
