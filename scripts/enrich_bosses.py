#!/usr/bin/env python3
"""Enrich bosses.json with pret_trainers.json data (IVs, held items, trainer items).

Cross-references bosses.json (movesets/abilities/types from nuzlocke.data-main)
with pret_trainers.json (exact species/IVs/held items/trainer items from pret decomp)
to produce enriched boss data for battle analysis.

Usage:
    python scripts/enrich_bosses.py [game ...]   (default: all supported games)
    python scripts/enrich_bosses.py emerald       (single game)
"""

import json
import re
import shutil
import sys
from collections import OrderedDict
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
HELPER = SCRIPT_DIR.parent
DATA = HELPER / "data"

SUPPORTED = ["emerald", "frlg", "rs", "platinum"]


# ═══════════════════════════════════════════════════════════════════════════════
#  Explicit boss_name → pret_trainer_id(s) mapping overrides per game.
#  str  → single trainer
#  list → multiple variants (rivals with starter splits, or double battles)
# ═══════════════════════════════════════════════════════════════════════════════

BOSS_MAP = {
    # ────────────────────────────── EMERALD ──────────────────────────────
    "emerald": {
        # Gym leaders with rematch variants (_1 = first fight)
        "Roxanne":              "TRAINER_ROXANNE_1",
        "Brawly":               "TRAINER_BRAWLY_1",
        "Wattson":              "TRAINER_WATTSON_1",
        "Flannery":             "TRAINER_FLANNERY_1",
        "Norman":               "TRAINER_NORMAN_1",
        "Winona":               "TRAINER_WINONA_1",
        "Tate & Liza":          "TRAINER_TATE_AND_LIZA_1",
        "Juan":                 "TRAINER_JUAN_1",
        # E4 + Champion
        "Sidney":               "TRAINER_SIDNEY",
        "Phoebe":               "TRAINER_PHOEBE",
        "Glacia":               "TRAINER_GLACIA",
        "Drake":                "TRAINER_DRAKE",
        "Wallace":              "TRAINER_WALLACE",
        # Evil team (location-specific IDs)
        "Tabitha - Mt. Chimney":          "TRAINER_TABITHA_MT_CHIMNEY",
        "Tabitha - Team Magma Hideout":   "TRAINER_TABITHA_MAGMA_HIDEOUT",
        "Maxie":                          "TRAINER_MAXIE_MAGMA_HIDEOUT",
        "Maxie & Tabitha":                ["TRAINER_MAXIE_MOSSDEEP", "TRAINER_TABITHA_MOSSDEEP"],
        "Shelly - Weather Institute":     "TRAINER_SHELLY_WEATHER_INSTITUTE",
        "Shelly - Seafloor Cavern":       "TRAINER_SHELLY_SEAFLOOR_CAVERN",
        "Matt":                 "TRAINER_MATT",
        "Archie":               "TRAINER_ARCHIE",
        "Wally - Mauville City":    "TRAINER_WALLY_MAUVILLE",
        "Wally - Victory Road":     "TRAINER_WALLY_VR_1",
        # Rivals — all starter variants
        "May - Route 103": [
            "TRAINER_MAY_ROUTE_103_MUDKIP", "TRAINER_MAY_ROUTE_103_TREECKO",
            "TRAINER_MAY_ROUTE_103_TORCHIC",
        ],
        "May - Rustboro city": [
            "TRAINER_MAY_RUSTBORO_MUDKIP", "TRAINER_MAY_RUSTBORO_TREECKO",
            "TRAINER_MAY_RUSTBORO_TORCHIC",
        ],
        "May - Rout 110": [
            "TRAINER_MAY_ROUTE_110_MUDKIP", "TRAINER_MAY_ROUTE_110_TREECKO",
            "TRAINER_MAY_ROUTE_110_TORCHIC",
        ],
        "May - Rout 119": [
            "TRAINER_MAY_ROUTE_119_MUDKIP", "TRAINER_MAY_ROUTE_119_TREECKO",
            "TRAINER_MAY_ROUTE_119_TORCHIC",
        ],
        "May - Lilycove": [
            "TRAINER_MAY_LILYCOVE_MUDKIP", "TRAINER_MAY_LILYCOVE_TREECKO",
            "TRAINER_MAY_LILYCOVE_TORCHIC",
        ],
    },

    # ──────────────────────────────── FRLG ──────────────────────────────────
    "frlg": {
        # Gym leaders
        "Brock":        "TRAINER_LEADER_BROCK",
        "Misty":        "TRAINER_LEADER_MISTY",
        "Lt. Surge":    "TRAINER_LEADER_LT_SURGE",
        "Erika":        "TRAINER_LEADER_ERIKA",
        "Koga":         "TRAINER_LEADER_KOGA",
        "Sabrina":      "TRAINER_LEADER_SABRINA",
        "Blaine":       "TRAINER_LEADER_BLAINE",
        # Giovanni (3 separate fights)
        "Giovanni - Rocket Hideout": "TRAINER_BOSS_GIOVANNI",
        "Giovanni - Silph Co.":      "TRAINER_BOSS_GIOVANNI_2",
        "Giovanni - Viridian Gym":   "TRAINER_LEADER_GIOVANNI",
        # E4
        "Lorelei":  "TRAINER_ELITE_FOUR_LORELEI",
        "Bruno":    "TRAINER_ELITE_FOUR_BRUNO",
        "Agatha":   "TRAINER_ELITE_FOUR_AGATHA",
        "Lance":    "TRAINER_ELITE_FOUR_LANCE",
        # Champion (rival, all starter variants)
        "Champion": [
            "TRAINER_CHAMPION_FIRST_SQUIRTLE",
            "TRAINER_CHAMPION_FIRST_BULBASAUR",
            "TRAINER_CHAMPION_FIRST_CHARMANDER",
        ],
        # Rival fights
        "Rival - Oak's Lab": [
            "TRAINER_RIVAL_OAKS_LAB_SQUIRTLE",
            "TRAINER_RIVAL_OAKS_LAB_BULBASAUR",
            "TRAINER_RIVAL_OAKS_LAB_CHARMANDER",
        ],
        "Rival - Route 22": [
            "TRAINER_RIVAL_ROUTE22_EARLY_SQUIRTLE",
            "TRAINER_RIVAL_ROUTE22_EARLY_BULBASAUR",
            "TRAINER_RIVAL_ROUTE22_EARLY_CHARMANDER",
        ],
        "Rival - Cerulean City": [
            "TRAINER_RIVAL_CERULEAN_SQUIRTLE",
            "TRAINER_RIVAL_CERULEAN_BULBASAUR",
            "TRAINER_RIVAL_CERULEAN_CHARMANDER",
        ],
        "Rival - S.S. Anne": [
            "TRAINER_RIVAL_SS_ANNE_SQUIRTLE",
            "TRAINER_RIVAL_SS_ANNE_BULBASAUR",
            "TRAINER_RIVAL_SS_ANNE_CHARMANDER",
        ],
        "Rival - Pokemon Tower": [
            "TRAINER_RIVAL_POKEMON_TOWER_SQUIRTLE",
            "TRAINER_RIVAL_POKEMON_TOWER_BULBASAUR",
            "TRAINER_RIVAL_POKEMON_TOWER_CHARMANDER",
        ],
        "Rival - Silph Co.": [
            "TRAINER_RIVAL_SILPH_SQUIRTLE",
            "TRAINER_RIVAL_SILPH_BULBASAUR",
            "TRAINER_RIVAL_SILPH_CHARMANDER",
        ],
        "Rival - Route 22 Rematch": [
            "TRAINER_RIVAL_ROUTE22_LATE_SQUIRTLE",
            "TRAINER_RIVAL_ROUTE22_LATE_BULBASAUR",
            "TRAINER_RIVAL_ROUTE22_LATE_CHARMANDER",
        ],
    },

    # ──────────────────────────────── RS ────────────────────────────────────
    "rs": {
        # Gym leaders (no rematch _1 suffix in RS)
        "Roxanne":      "TRAINER_ROXANNE",
        "Brawly":       "TRAINER_BRAWLY",
        "Wattson":      "TRAINER_WATTSON",
        "Flannery":     "TRAINER_FLANNERY",
        "Norman":       "TRAINER_NORMAN",
        "Winona":       "TRAINER_WINONA",
        "Tate & Liza":  "TRAINER_TATE_AND_LIZA",
        "Wallace":      "TRAINER_WALLACE",
        # E4 + Champion
        "Sidney":       "TRAINER_SIDNEY",
        "Phoebe":       "TRAINER_PHOEBE",
        "Glacia":       "TRAINER_GLACIA",
        "Drake":        "TRAINER_DRAKE",
        "Steven":       "TRAINER_STEVEN",
        # Evil team (numbered by chronological order: _3=Mt.Chimney, _2=Seafloor)
        "Archie - Mt. Chimney":         "TRAINER_ARCHIE_3",
        "Archie - Seafloor Cavern":     "TRAINER_ARCHIE_2",
        "Maxie - Mt. Chimney":          "TRAINER_MAXIE_3",
        "Maxie - Seafloor Cavern":      "TRAINER_MAXIE_2",
        "Matt - Mt. Chimney":           "TRAINER_MATT_2",
        "Matt - Team Magma Hideout":    "TRAINER_MATT_1",
        "Tabitha - Mt. Chimney":        "TRAINER_TABITHA_2",
        "Tabitha - Team Magma Hideout": "TRAINER_TABITHA_1",
        "Shelly - Weather Institute":   "TRAINER_SHELLY_1",
        "Shelly - Seafloor Cavern":     "TRAINER_SHELLY_2",
        "Courtney - Weather Institute": "TRAINER_COURTNEY_1",
        "Courtney - Seafloor Cavern":   "TRAINER_COURTNEY_2",
        "Wally - Mauville City":        "TRAINER_WALLY_2",
        "Wally - Victory Road":         "TRAINER_WALLY_1",
        # Rivals (numbered: 1/4/7=Route103, 2/5/8=Route110, 3/6/9=WeatherInst)
        "Rival - Route 103": [
            "TRAINER_MAY_1", "TRAINER_MAY_4", "TRAINER_MAY_7",
            "TRAINER_BRENDAN_1", "TRAINER_BRENDAN_4", "TRAINER_BRENDAN_7",
        ],
        "Rival - Route 110": [
            "TRAINER_MAY_2", "TRAINER_MAY_5", "TRAINER_MAY_8",
            "TRAINER_BRENDAN_2", "TRAINER_BRENDAN_5", "TRAINER_BRENDAN_8",
        ],
        "Rival - Weather Institute": [
            "TRAINER_MAY_3", "TRAINER_MAY_6", "TRAINER_MAY_9",
            "TRAINER_BRENDAN_3", "TRAINER_BRENDAN_6", "TRAINER_BRENDAN_9",
        ],
        "Rival - Lilycove City": [
            "TRAINER_MAY_LILYCOVE_MUDKIP", "TRAINER_MAY_LILYCOVE_TREECKO",
            "TRAINER_MAY_LILYCOVE_TORCHIC",
            "TRAINER_BRENDAN_LILYCOVE_MUDKIP", "TRAINER_BRENDAN_LILYCOVE_TREECKO",
            "TRAINER_BRENDAN_LILYCOVE_TORCHIC",
        ],
    },

    # ────────────────────────────── PLATINUM ────────────────────────────────
    "platinum": {
        # Gym leaders
        "Roark":            "leader_roark",
        "Gardenia":         "leader_gardenia",
        "Maylene":          "leader_maylene",
        "Crasher Wake":     "leader_wake",
        "Fantina":          "leader_fantina",
        "Byron":            "leader_byron",
        "Candice":          "leader_candice",
        "Volkner":          "leader_volkner",
        # E4 + Champion
        "Aaron":    "elite_four_aaron",
        "Bertha":   "elite_four_bertha",
        "Flint":    "elite_four_flint",
        "Lucian":   "elite_four_lucian",
        "Cynthia":  "champion_cynthia",
        # Evil team
        "Mars - valley windworks post":     "commander_mars_valley_windworks",
        "Jupiter":                          "commander_jupiter_team_galactic_eterna_building",
        "Cyrus - Galactic Headquarters":    "galactic_boss_cyrus_galactic_hq",
        "Saturn - Vallor Cavern":           "commander_saturn_valor_cavern",
        "Mars - Lake Verity":               "commander_mars_lake_verity",
        "Saturn - Galactic HQ":             "commander_saturn_galactic_hq",
        "Mars & Jupiter": [
            "commander_mars_spear_pillar", "commander_jupiter_spear_pillar",
        ],
        "Cyrus - Distortion World":         "galactic_boss_cyrus_distortion_world",
        # Barry (rival) — starter variant lists
        "Barry - Route 201": [
            "rival_route_201_chimchar", "rival_route_201_piplup", "rival_route_201_turtwig",
        ],
        "Barry - Route 203": [
            "rival_route_203_chimchar", "rival_route_203_piplup", "rival_route_203_turtwig",
        ],
        "Barry - Hearthome City": [
            "rival_route_209_chimchar", "rival_route_209_piplup", "rival_route_209_turtwig",
        ],
        "Barry - Pastoria City": [
            "rival_pastoria_city_chimchar", "rival_pastoria_city_piplup",
            "rival_pastoria_city_turtwig",
        ],
        "Barry - Canalave City": [
            "rival_canalave_city_chimchar", "rival_canalave_city_piplup",
            "rival_canalave_city_turtwig",
        ],
        "Barry - Victory Road": [
            "rival_pokemon_league_chimchar", "rival_pokemon_league_piplup",
            "rival_pokemon_league_turtwig",
        ],
    },
}


# ═══════════════════════════════════════════════════════════════════════════════
#  Helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _normalize(name: str) -> str:
    """Convert a boss name part to TRAINER_ID-like format."""
    name = name.replace("&", "And").replace(".", "").replace("'", "").replace(",", "")
    return re.sub(r'\s+', '_', name.strip()).upper()


def _sp_key(name: str) -> str:
    """Normalize species name for fuzzy comparison."""
    name = name.replace("♂", "m").replace("♀", "f")
    return re.sub(r'[^a-z0-9]', '', name.lower())


def find_pret_ids(boss_name: str, pret_data: dict, game_id: str) -> list:
    """Find matching pret trainer ID(s) for a boss name.
    Returns list of IDs found in pret_data (may be empty).
    """
    # 1. Check explicit overrides
    overrides = BOSS_MAP.get(game_id, {})
    if boss_name in overrides:
        val = overrides[boss_name]
        ids = [val] if isinstance(val, str) else list(val)
        return [i for i in ids if i in pret_data]

    # 2. Auto-match via normalized candidate patterns
    parts = boss_name.split(" - ", 1)
    name = parts[0].strip()
    loc = parts[1].strip() if len(parts) > 1 else ""

    norm_name = _normalize(name)
    norm_loc = _normalize(loc) if loc else ""
    gen4 = game_id in ("platinum", "dp", "hgss")

    candidates = []
    if gen4:
        ln = norm_name.lower()
        ll = norm_loc.lower() if norm_loc else ""
        if ll:
            candidates += [
                f"leader_{ln}_{ll}", f"commander_{ln}_{ll}",
                f"galactic_boss_{ln}_{ll}", f"rival_{ln}_{ll}", f"{ln}_{ll}",
            ]
        candidates += [
            f"leader_{ln}", f"elite_four_{ln}", f"champion_{ln}",
            f"galactic_boss_{ln}", f"commander_{ln}", f"rival_{ln}", ln,
        ]
    else:
        if norm_loc:
            combined = f"{norm_name}_{norm_loc}"
            candidates += [f"TRAINER_{combined}", f"TRAINER_{combined}_1"]
        candidates += [
            f"TRAINER_{norm_name}", f"TRAINER_{norm_name}_1",
            f"TRAINER_LEADER_{norm_name}", f"TRAINER_LEADER_{norm_name}_1",
            f"TRAINER_ELITE_FOUR_{norm_name}",
            f"TRAINER_BOSS_{norm_name}", f"TRAINER_BOSS_{norm_name}_1",
            f"TRAINER_CHAMPION_{norm_name}",
        ]

    for c in candidates:
        if c in pret_data:
            return [c]

    return []


# ═══════════════════════════════════════════════════════════════════════════════
#  Enrichment Logic
# ═══════════════════════════════════════════════════════════════════════════════

def enrich_boss(boss_entry: dict, pret_ids: list, pret_data: dict) -> dict:
    """Merge pret trainer data into a boss entry. Returns enrichment stats."""
    stats = {
        "pokemon_enriched": 0, "moves_updated": 0, "items_added": 0,
        "ivs_added": 0, "trainer_items_added": False, "species_mismatches": [],
    }

    # Pool all pret pokemon across variant entries
    pret_pool = []
    trainer_items = None
    for pid in pret_ids:
        trainer = pret_data[pid]
        if trainer.get("items") and not trainer_items:
            trainer_items = trainer["items"]
        for mon in trainer.get("party", []):
            pret_pool.append(mon)

    # Add trainer-level healing items (Full Restores, Potions, etc.)
    if trainer_items:
        useful = [i for i in trainer_items
                  if i and i.lower() not in ("none", "item_none")]
        if useful:
            boss_entry["trainer_items"] = useful
            stats["trainer_items_added"] = True

    # Match boss pokemon to pret pokemon by species name (+ level as tiebreak)
    used_pret = set()
    for boss_mon in boss_entry.get("pokemon", []):
        boss_sp = boss_mon.get("name", "")
        boss_sp_key = _sp_key(boss_sp)
        boss_lv = boss_mon.get("level", 0)

        # Find best match: prefer species+level, then species-only
        best_idx = None
        species_only_idx = None
        for i, pret_mon in enumerate(pret_pool):
            if i in used_pret:
                continue
            if _sp_key(pret_mon["species"]) == boss_sp_key:
                if pret_mon.get("level") == boss_lv:
                    best_idx = i
                    break
                elif species_only_idx is None:
                    species_only_idx = i

        match_idx = best_idx if best_idx is not None else species_only_idx
        if match_idx is None:
            continue

        used_pret.add(match_idx)
        pret_mon = pret_pool[match_idx]
        stats["pokemon_enriched"] += 1

        # Flag level mismatch
        if pret_mon.get("level") and pret_mon["level"] != boss_lv:
            stats["species_mismatches"].append(
                f"{boss_sp} lv{boss_lv}→lv{pret_mon['level']}"
            )

        # Add IV
        if "iv" in pret_mon:
            boss_mon["iv"] = pret_mon["iv"]
            stats["ivs_added"] += 1
        elif "iv_scale" in pret_mon:
            boss_mon["iv_scale"] = pret_mon["iv_scale"]
            stats["ivs_added"] += 1

        # Add held item
        if pret_mon.get("item"):
            boss_mon["item"] = pret_mon["item"]
            stats["items_added"] += 1

        # Update moves if pret has custom moves (ground-truth from source code)
        if pret_mon.get("moves"):
            boss_mon["moves"] = pret_mon["moves"]
            stats["moves_updated"] += 1

    return stats


# ═══════════════════════════════════════════════════════════════════════════════
#  Per-game processing
# ═══════════════════════════════════════════════════════════════════════════════

def enrich_game(game_id: str):
    """Enrich all bosses for a game. Returns (matched, total, details)."""
    boss_file = DATA / game_id / "bosses.json"
    pret_file = DATA / game_id / "pret_trainers.json"

    if not boss_file.exists():
        print(f"  ✗ {boss_file.name} not found")
        return 0, 0, []
    if not pret_file.exists():
        print(f"  ✗ {pret_file.name} not found")
        return 0, 0, []

    with open(boss_file, "r", encoding="utf-8") as f:
        bosses = json.load(f, object_pairs_hook=OrderedDict)
    with open(pret_file, "r", encoding="utf-8") as f:
        pret_data = json.load(f)

    # Backup original on first run
    backup = boss_file.with_name("bosses_original.json")
    if not backup.exists():
        shutil.copy2(boss_file, backup)
        print(f"  ✓ Backed up to {backup.name}")

    matched = 0
    details = []

    for boss_name, boss_entry in bosses.items():
        pret_ids = find_pret_ids(boss_name, pret_data, game_id)

        if pret_ids:
            stats = enrich_boss(boss_entry, pret_ids, pret_data)
            matched += 1
            details.append((boss_name, "✓", pret_ids, stats))
        else:
            # Check if override was defined but IDs not found
            override_val = BOSS_MAP.get(game_id, {}).get(boss_name)
            if override_val:
                ids = [override_val] if isinstance(override_val, str) else override_val
                details.append((boss_name, "✗ OVERRIDE MISS", ids, None))
            else:
                details.append((boss_name, "✗", [], None))

    # Write enriched file
    with open(boss_file, "w", encoding="utf-8") as f:
        json.dump(bosses, f, indent=2, ensure_ascii=False)

    return matched, len(bosses), details


# ═══════════════════════════════════════════════════════════════════════════════
#  Main
# ═══════════════════════════════════════════════════════════════════════════════

def main():
    games = sys.argv[1:] or SUPPORTED
    games = [g for g in games if g in SUPPORTED]

    if not games:
        print(f"Supported games: {', '.join(SUPPORTED)}")
        sys.exit(1)

    print("Enriching bosses with pret trainer data")
    print(f"Games: {', '.join(games)}")

    for game_id in games:
        print(f"\n{'='*60}")
        print(f"  {game_id}")
        print(f"{'='*60}")

        matched, total, details = enrich_game(game_id)

        for boss_name, status, pret_ids, stats in details:
            if status == "✓":
                ids_str = " + ".join(pret_ids)
                parts = []
                if stats["pokemon_enriched"]:
                    parts.append(f"{stats['pokemon_enriched']} mons")
                if stats["moves_updated"]:
                    parts.append(f"{stats['moves_updated']} moves")
                if stats["ivs_added"]:
                    parts.append(f"{stats['ivs_added']} IVs")
                if stats["items_added"]:
                    parts.append(f"{stats['items_added']} items")
                if stats["trainer_items_added"]:
                    parts.append("trainer items")
                enriched = ", ".join(parts) if parts else "matched but no addable fields"
                print(f"  ✓ {boss_name:<40} → {ids_str}")
                print(f"    enriched: {enriched}")
                if stats["species_mismatches"]:
                    print(f"    ⚠ level mismatches: {', '.join(stats['species_mismatches'])}")
            else:
                tried = f" (tried: {', '.join(pret_ids)})" if pret_ids else ""
                print(f"  ✗ {boss_name:<40} → NO MATCH{tried}")

        print(f"\n  Result: {matched}/{total} bosses matched")

    print(f"\n{'='*60}")
    print(f"  Done!")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
