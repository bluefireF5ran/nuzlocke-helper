# Data Format Reference — Nuzlocke Helper

This document describes every JSON data file used by the Nuzlocke Helper. Data files live in two locations:

- **Game-specific**: `data/{game_id}/` — one directory per supported game (e.g. `emerald`, `frlg`, `crystal`, `platinum`, `hgss`)
- **Shared**: `data/shared/` — cross-generation data used by all games

All files are loaded by [`core/data_loader.py`](../core/data_loader.py) via `load_game_file()` and `load_shared_file()`, then exposed through the [`GameRegistry`](../core/game_registry.py) singleton and the module-level facade in [`core/game_data.py`](../core/game_data.py).

---

## Table of Contents

1. [Core Game Files](#1-core-game-files) — Required for each game
2. [Nuzlocke-Specific Files](#2-nuzlocke-specific-files) — Encounter tracking, routing, items
3. [Cache / Precomputed Files](#3-cache--precomputed-files) — Boss matchup cache
4. [Shared Data Files](#4-shared-data-files) — Cross-generation reference data
5. [Run State File](#5-run-state-file) — Sidecar persistence
6. [Optional / Extra Files](#6-optional--extra-files) — Game-specific overlays

---

## 1. Core Game Files

These files must exist in every `data/{game_id}/` directory.

### `game.json` — Game Identity & Configuration

The entry point file. Loaded first by `GameRegistry.load()`.

```json
{
  "id": "emerald",
  "name": "Emerald",
  "generation": 3,
  "region": "Hoenn",
  "save_format": "gen3",
  "e4_sequence": ["Sidney", "Phoebe", "Glacia", "Drake", "Wallace"],
  "starter_met": {"location_id": 0, "level": 5},
  "gift_location_ids": [0, 2, 3, 6, 7, 8, 10, 11, 12, 13, 14, 15]
}
```

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | Unique game identifier (lowercase, matches directory name) |
| `name` | string | Display name |
| `generation` | int | Generation number (2–5). Controls mechanics via `GEN` singleton |
| `region` | string | Region name (e.g. "Hoenn", "Kanto", "Johto") |
| `save_format` | string | Save parser to use: `"gen3"`, `"gen2"`, or `"gen4"` |
| `e4_sequence` | string[] | Ordered Elite Four + champion boss names |
| `starter_met` | object | `{location_id, level}` — identifies the starter Pokemon in save data |
| `gift_location_ids` | int[] | Met location IDs that indicate gift/trade Pokemon |
| `water_gates` | object | Optional. Maps fishing/surf/headbutt method to the boss that unlocks it. The boss tier lists only include the methods listed here |
| `version_exclusives` | object | Optional. See [Version Exclusives](#version-exclusives) |
| `regional_dex_size` | int | Optional. Regional Pokedex size (e.g. 151 for FRLG) |

#### Version Exclusives (FRLG and HGSS)

```json
{
  "version_exclusives": {
    "versions": {
      "firered": ["fr_only"],
      "leafgreen": ["lg_only"]
    },
    "labels": {
      "fr_only": "FR",
      "lg_only": "LG"
    }
  }
}
```

The `versions` map tells the system which suffix keys to include for each version. The `labels` map provides display abbreviations. Controlled by `config.GAME_VERSION`.

---

### `species.json` — Pokemon Species Data

Maps species name to base stats, types, and abilities.

```json
{
  "Bulbasaur": {
    "types": ["Grass", "Poison"],
    "base_stats": {
      "hp": 45, "atk": 49, "def": 49,
      "spa": 65, "spd": 65, "spe": 45
    },
    "abilities": ["Overgrow"]
  }
}
```

| Field | Type | Description |
|-------|------|-------------|
| `types` | string[] | 1 or 2 type names |
| `base_stats` | object | Six base stats: `hp`, `atk`, `def`, `spa`, `spd`, `spe` |
| `abilities` | string[] | Ability names (Gen 3+). Gen 2 games may omit this |

Loaded as `SPECIES_DATA` via [`core/pokemon_data.py`](../core/pokemon_data.py). Internally stored as tuples: `(types_tuple, stats_tuple, abilities_list)`.

---

### `moves.json` — Move Data

Maps move name to properties.

```json
{
  "Flamethrower": {
    "type": "Fire",
    "power": 95,
    "accuracy": 100,
    "pp": 15,
    "category": "Special"
  },
  "Swords Dance": {
    "type": "Normal",
    "power": 0,
    "accuracy": 0,
    "pp": 30,
    "category": "Status"
  }
}
```

| Field | Type | Description |
|-------|------|-------------|
| `type` | string | Move type |
| `power` | int | Base power (0 for status moves) |
| `accuracy` | int | Accuracy percentage (0 = always hits) |
| `pp` | int | Base PP |
| `category` | string | `"Physical"`, `"Special"`, or `"Status"` |

For Gen 2 games, `category` is derived from the Gen 3 type split (see `shared/gen3_type_split.json`) since Gen 2 uses the physical/special split by type.

---

### `bosses.json` — Boss/Trainer Data

Maps boss name to their team and fight parameters. This is the largest and most critical data file.

```json
{
  "Roxanne": {
    "pokemon": [
      {
        "name": "Geodude",
        "level": 12,
        "types": ["Rock", "Ground"],
        "moves": ["Tackle", "Defense Curl"],
        "ability": "Rock Head",
        "iv": 0,
        "notes": "Physical attacker"
      },
      {
        "name": "Nosepass",
        "level": 15,
        "types": ["Rock"],
        "moves": ["Block", "Harden", "Rock Throw", "Tackle"],
        "ability": "Sturdy",
        "iv": 0
      }
    ],
    "level_cap": 14,
    "ai_flags": 1,
    "trainer_items": []
  },
  "Brawly": {
    "pokemon": [
      {"name": "Machop", "level": 16, "types": ["Fighting"], "moves": ["..."], "ability": "Guts"},
      {"name": "Meditite", "level": 16, "types": ["Fighting", "Psychic"], "moves": ["..."]},
      {"name": "Makuhita", "level": 19, "types": ["Fighting"], "moves": ["..."]}
    ],
    "level_cap": 18,
    "ai_flags": 1,
    "trainer_items": ["Super Potion"]
  },
  "Tate & Liza": {
    "pokemon": [
      {"name": "Lunatone", "level": 42, "types": ["Rock", "Psychic"], "moves": ["..."]},
      {"name": "Solrock", "level": 42, "types": ["Rock", "Psychic"], "moves": ["..."]},
      {"name": "Claydol", "level": 41, "types": ["Ground", "Psychic"], "moves": ["..."]},
      {"name": "Xatu", "level": 41, "types": ["Psychic", "Flying"], "moves": ["..."]}
    ],
    "level_cap": 42,
    "doubles": true,
    "ai_flags": 7,
    "trainer_items": ["Hyper Potion", "Hyper Potion", "Hyper Potion", "Hyper Potion"]
  }
}
```

| Field | Type | Description |
|-------|------|-------------|
| `pokemon` | array | Array of boss Pokemon (see below) |
| `level_cap` | int | Recommended level cap for this fight |
| `doubles` | bool | Optional. `true` for double battles |
| `first_trainer_mons` | int | Optional. Against two trainers, how many of the mons belong to the first |
| `partner_ai_flags` | int | Optional. AI flags of the second trainer, added to `ai_flags` |
| `partner` | object | Optional. Trainer who fights beside the player: `name` and `pokemon` (with `nature` and `evs`) |
| `team_size` | int | Optional. How many mons the player can bring to the fight |
| `if_girl` | object | Optional. Fields that replace these when the player is the girl (Emerald: Brendan instead of May) |
| `ai_flags_by_starter` | object | Optional. AI flags of the rival by the player's starter, when they differ |
| `ai_flags` | int | Optional. AI script flags from pret disassembly (controls move selection) |
| `trainer_items` | string[] | Optional. Items the trainer can use during battle |

**Boss Pokemon entry:**

| Field | Type | Description |
|-------|------|-------------|
| `name` | string | Species name |
| `level` | int | Pokemon level |
| `types` | string[] | Type(s) |
| `moves` | string[] | Known moves (up to 4) |
| `ability` | string | Optional. Ability name |
| `iv` | int | Optional. Individual value (usually 0 for bosses) |
| `notes` | string | Optional. Strategy notes |

---

### `encounters.json` — Wild Encounter Data

Maps route/location name to available wild Pokemon.

```json
{
  "Route 101": {
    "pokemon": ["Wurmple", "Poochyena", "Zigzagoon"]
  },
  "Berry Forest": {
    "pokemon": ["Drowzee", "Exeggcute", "Hypno", "Pidgeotto"],
    "fr_only": ["Gloom", "Oddish", "Psyduck"],
    "lg_only": ["Bellsprout", "Slowpoke", "Weepinbell"],
    "levels": "30-40"
  },
  "Route 101": {
    "pokemon": ["Pidgey", "Rattata"],
    "static": ["Pikachu"]
  },
  "Starter": {
    "pokemon": ["Treecko", "Torchic", "Mudkip"]
  }
}
```

| Field | Type | Description |
|-------|------|-------------|
| `pokemon` | string[] | Standard grass/cave encounter pool |
| `static` | string[] | Optional. Static encounter or gift Pokemon at this location |
| `fr_only` | string[] | Optional. FireRed-exclusive encounters |
| `lg_only` | string[] | Optional. LeafGreen-exclusive encounters |
| `hg_only`, `ss_only` | string[] | Optional. HeartGold / SoulSilver-exclusive encounters |
| `headbutt`, `honey`, `bug_contest` | string[] | Optional. Trees and the Bug-Catching Contest |
| `needs` | object | Optional. `{species: key item}` for species found only in the parts of the place that take that item (`"postgame"`: after the league) |
| `swarm`, `radar`, `dual_slot`, `radio` | string[] | Optional. Gen 4: species that need that extra; not part of the normal pool |
| `levels` | string | Optional. Level range string (informational) |
| `notes` | string | Optional. Strategy notes |

Version-exclusive suffixes are controlled by `game.json → version_excludes.versions` and filtered at runtime based on `config.GAME_VERSION`.

---

### `learnsets.json` — Level-Up Move Learnsets

Maps species name to array of `[level, move_name]` pairs.

```json
{
  "Bulbasaur": [
    [1, "Tackle"],
    [4, "Growl"],
    [7, "Leech Seed"],
    [10, "Vine Whip"],
    [15, "Sleep Powder"],
    [20, "Razor Leaf"]
  ],
  "Treecko": [
    [1, "Pound"],
    [6, "Absorb"],
    [11, "Quick Attack"],
    [16, "Mega Drain"],
    [21, "Agility"],
    [26, "Slam"],
    [31, "Detect"],
    [36, "Giga Drain"],
    [41, "Slam"],
    [46, "Energy Ball"]
  ]
}
```

Used by `project_upcoming_moves()` and `compute_learnset_projection()` in [`core/game_logic.py`](../core/game_logic.py) to show what moves a Pokemon will learn before the level cap.

---

### `evolutions.json` — Evolution Chains

Maps species name to evolution target and method.

```json
{
  "Bulbasaur": {"evolves_to": "Ivysaur", "level": 16},
  "Ivysaur": {"evolves_to": "Venusaur", "level": 32},
  "Nidoran F": {"evolves_to": "Nidorina", "level": 16},
  "Nidorina": {"evolves_to": "Nidoqueen", "item": "Moon Stone"},
  "Eevee": {"evolves_to": "Vaporeon", "item": "Water Stone"},
  "Eevee": {"evolves_to": "Jolteon", "item": "Thunder Stone"}
}
```

| Field | Type | Description |
|-------|------|-------------|
| `evolves_to` | string | Target species name |
| `level` | int | Level-up evolution (omit for other methods) |
| `item` | string | Evolution stone item name |
| `trade` | bool | Trade evolution |
| `friendship` | bool | Friendship evolution |
| `other` | string | Other evolution method description |
| `method` | string | Optional. Special method: `levelMove`, `levelExtra`... |
| `move` | string | Optional. Move it must know (`levelMove`) |
| `gender` | string | Optional. Only this gender evolves this way |
| `condition` | string | Optional. Place or condition, shown to the player |
| `unavailable` | bool | Optional. The evolution cannot happen in this game |

**Note**: For species with multiple evolution paths (e.g. Eevee), only one entry can exist per species in the current format. The system uses `evolution_stones.json` for stone-based branching.

---

### `tms.json` — TM/HM Data

Maps TM key (format: `"TM## MoveName"`) to move and acquisition info.

```json
{
  "TM01 Focus Punch": {
    "move": "Focus Punch",
    "location": "Route 115",
    "badge_req": 4,
    "renewable": false
  },
  "HM01 Cut": {
    "move": "Cut",
    "location": "Rustboro City",
    "badge_req": 1,
    "renewable": true
  }
}
```

| Field | Type | Description |
|-------|------|-------------|
| `move` | string | Move taught by this TM |
| `location` | string | Where the TM is found |
| `badge_req` | int | Minimum badge count to access |
| `renewable` | bool | `true` for HMs and reusable TMs |

---

### `items.json` — Held Item Data

Maps item name to effect and acquisition.

```json
{
  "Charcoal": {
    "effect": "1.1x Fire moves",
    "location": "Lavaridge Town (herb shop)",
    "badge_req": 4,
    "hold_effect": {
      "category": "type_boost",
      "boost_type": "Fire",
      "boost_value": 1.1
    }
  },
  "Leftovers": {
    "effect": "Heal 1/16 max HP per turn",
    "location": "S.S. Tidal (post-game)",
    "badge_req": 8
  }
}
```

| Field | Type | Description |
|-------|------|-------------|
| `effect` | string | Human-readable effect description |
| `location` | string | Where the item is found |
| `badge_req` | int | Minimum badge count |
| `hold_effect` | object | Optional. Structured effect data for battle calculations |

**`hold_effect` categories:**
- `"type_boost"` — `{boost_type, boost_value}` (e.g. Charcoal: 1.1x Fire)
- `"choice"` — Choice Band/Scarf/Specs lock
- `"status_heal"` — Mend status conditions
- `"stat_boost"` — Direct stat modifier

---

## 2. Nuzlocke-Specific Files

These files support nuzlocke-specific features: encounter tracking, routing, resource management.

### `route_progression.json` — Boss → Route Mapping

Ordered array of `[boss_name, route_list]` pairs. Defines which routes are available before each boss.

```json
[
  ["May - Route 103", ["Starter", "Littleroot Town", "Route 101", "Route 103"]],
  ["Roxanne", ["Route 102", "Petalburg City", "Route 104", "Petalburg Woods", "Rustboro City"]],
  ["Brawly", ["Route 105", "Route 116", "Rusturf Tunnel", "Granite Cave"]]
]
```

Used by `get_available_routes()` and `get_all_routes_up_to()` in [`core/game_logic.py`](../core/game_logic.py). The tracker and progression endpoints use this to determine which routes are accessible at each stage.

---

### `key_item_progression.json` — Item Unlock Order

Maps key item/HM name to the boss that unlocks it.

```json
{
  "cut": "Roxanne",
  "flash": "Roxanne",
  "rock_smash": "Brawly",
  "surf": "Norman",
  "fly": "Norman",
  "strength": "Flannery",
  "dive": "Tate & Liza",
  "waterfall": "Juan"
}
```

Used by the `/api/progression` endpoint to build the unlock chain.

---

### `route_access_requirements.json` — Route Access Gates

Maps route name to array of key items required to access it.

```json
{
  "Route 105": ["surf"],
  "Fiery Path": ["strength"],
  "Route 124": ["surf", "dive"],
  "Safari Zone": ["surf"],
  "Granite Cave B2F": ["flash"]
}
```

Routes with unmet requirements are shown as "locked" in the tracker UI.

---

### `water_encounters.json` — Fishing/Surfing Encounters

Maps route name to water encounter pools by method.

```json
{
  "Route 102": {
    "surf": ["Marill", "Goldeen"],
    "old_rod": ["Magikarp", "Goldeen"],
    "good_rod": ["Magikarp", "Goldeen", "Corphish"],
    "super_rod": ["Corphish"]
  }
}
```

Methods: `surf`, `old_rod`, `good_rod`, `super_rod`. Version exclusives carry the version in front (e.g. `fr_only_surf`, `hg_only_headbutt`).

---

### `surf_only_routes.json` — Surf-Only Route List

Array of route names that are ONLY accessible via Surf (no land encounters).

```json
["Route 105", "Route 106", "Route 107", "Route 124", "Shoal Cave"]
```

Used to mark routes as locked if the player doesn't have Surf.

---

### `encounters.json` — Encounter Pools

(Described above in Core Game Files. Included here as it's also critical for nuzlocke encounter tracking.)

---

### `gifts.json` — Gift & Trade Pokemon

Array of gift/trade Pokemon available in the game.

```json
[
  {
    "pokemon": "Starter",
    "location": "Littleroot Town",
    "when": "May - Route 103",
    "type": "gift",
    "notes": "Treecko = Roxanne sweep. Torchic -> Combusken at Lv.16..."
  },
  {
    "pokemon": "Wynaut",
    "location": "Lavaridge Town (egg from old lady)",
    "when": "Flannery",
    "type": "gift",
    "notes": "Hatches as Lv.5 Wynaut. Evolves to Wobbuffet at Lv.15."
  },
  {
    "pokemon": "Machop",
    "location": "Rustboro City",
    "when": "Roxanne",
    "type": "trade",
    "notes": "Trade for Abra. OT: KIRK."
  }
]
```

| Field | Type | Description |
|-------|------|-------------|
| `pokemon` | string | Species name (or "Starter") |
| `location` | string | Where the gift/trade is obtained |
| `when` | string | Boss stage when available |
| `type` | string | `"gift"` or `"trade"` |
| `notes` | string | Strategy notes |

---

### `catch_rates.json` — Pokemon Catch Rates

Maps species name to base catch rate (0–255).

```json
{
  "Bulbasaur": 45,
  "Caterpie": 255,
  "Metapod": 120,
  "Mewtwo": 3
}
```

Used by [`analysis/capture_helper.py`](../analysis/capture_helper.py) for catch probability calculations.

---

### `starter_families.json` — Starter Evolution Families

Maps starter species to their full evolution family.

```json
{
  "Treecko": ["Treecko", "Grovyle", "Sceptile"],
  "Torchic": ["Torchic", "Combusken", "Blaziken"],
  "Mudkip": ["Mudkip", "Marshtomp", "Swampert"]
}
```

Used for dupe clause checking and rival team resolution.

---

### `evolution_stones.json` — Stone Evolution Data

Maps stone name to locations and evolution targets.

```json
{
  "Fire Stone": {
    "locations": [
      {"source": "Fiery Path (hidden)", "badge_req": 4},
      {"source": "Trade Green Shard (Route 124)", "badge_req": 7}
    ],
    "evolves": {
      "Vulpix": "Ninetales",
      "Growlithe": "Arcanine",
      "Eevee": "Flareon"
    }
  }
}
```

Used by the item recommender and moveset optimizer.

---

### `growth_rates.json` — EXP Growth Rate Categories

Maps growth rate name to list of species with that rate.

```json
{
  "erratic": ["Altaria", "Anorith", "Nincada", "Zangoose"],
  "fast": ["Growlithe", "Arcanine"],
  "medium_fast": ["Bulbasaur", "Charmander", "Squirtle"],
  "medium_slow": ["Treecko", "Torchic", "Mudkip"],
  "slow": ["Larvitar", "Bagon", "Beldum"]
}
```

Used by [`analysis/exp_advisor.py`](../analysis/exp_advisor.py) for EXP projections.

---

### `move_tutors.json` — Move Tutor Data

Array of tutor moves with location and availability.

```json
[
  {
    "move": "Fury Cutter",
    "location": "Verdanturf Town",
    "badge_req": 2,
    "one_time": false
  },
  {
    "move": "DynamicPunch",
    "location": "Saffron City (Dojo)",
    "badge_req": 5,
    "one_time": true
  }
]
```

| Field | Type | Description |
|-------|------|-------------|
| `move` | string | Move taught |
| `location` | string | Tutor location |
| `badge_req` | int | Minimum badge count |
| `one_time` | bool | Whether the tutor can only be used once |

---

### `tm_compat.json` — TM Compatibility

Maps species name to array of compatible TM/HM move names.

```json
{
  "Bulbasaur": ["Attract", "Bullet Seed", "Cut", "Double Team", "Facade", "..."],
  "Charmander": ["Attract", "Brick Break", "Cut", "Dragon Claw", "..."]
}
```

Used by the moveset optimizer to determine which TMs a Pokemon can learn.

---

### `pret_tutor_compat.json` — Move Tutor Compatibility

Maps species name to array of compatible tutor move names.

```json
{
  "Bulbasaur": ["Body Slam", "Defense Curl", "Double Edge", "Endure", "Fury Cutter", "..."],
  "Ivysaur": ["Body Slam", "Defense Curl", "Double Edge", "..."]
}
```

Extracted from pret disassembly. Used alongside `tm_compat.json` for complete moveset generation.

---

### `met_locations.json` — Location ID → Name Mapping

Maps numeric location IDs (from save file) to location names.

```json
{
  "0": "Littleroot Town",
  "1": "Oldale Town",
  "16": "Route 101",
  "17": "Route 102",
  "18": "Route 103"
}
```

Used by the save parser to resolve a Pokemon's `met_location` field.

---

### `encounter_met_ids.json` — Location Name → ID Mapping

Reverse of `met_locations.json`. Maps location name to array of valid met location IDs.

```json
{
  "Littleroot Town": [0],
  "Route 101": [16],
  "Route 102": [17],
  "Petalburg Woods": [21, 22]
}
```

Used by [`analysis/encounter_tracker.py`](../analysis/encounter_tracker.py) to match save file Pokemon to encounter routes.

---

### `rival_fights.json` — Rival Battle Data

Array of rival fights with starter-dependent teams.

```json
[
  {
    "name": "May - Route 103",
    "before_boss": "Roxanne",
    "level_cap": 5,
    "teams": {
      "Treecko": {
        "pokemon": [
          {"name": "Torchic", "level": 5, "types": ["Fire"], "moves": ["Scratch", "Growl"], "ability": "Blaze"}
        ],
        "level_cap": 5
      },
      "Torchic": {
        "pokemon": [
          {"name": "Mudkip", "level": 5, "types": ["Water"], "moves": ["Tackle", "Growl"], "ability": "Torrent"}
        ],
        "level_cap": 5
      }
    }
  }
]
```

The `teams` object maps player starter species to the rival's corresponding team. Used by `get_rival_starter()` and `get_next_rival_fight()` in [`core/game_logic.py`](../core/game_logic.py).

---

### `gauntlets.json` — Route Section Gauntlet Data

Maps gauntlet key to route section data with consecutive trainer battles.

```json
{
  "petalburg-woods": {
    "name": "Petalburg Woods",
    "badge_req": 0,
    "trainers": [
      ["Team Aqua Grunt", [["Poochyena", 9]]]
    ],
    "notes": "Single Aqua Grunt. Easy with anything.",
    "from": "Petalburg City",
    "to": "Rustboro City"
  },
  "victory_road": {
    "name": "Victory Road",
    "badge_req": 8,
    "trainers": [
      ["Cooltrainer♂ Nicholas", [["Sandslash", 44], ["Vibrava", 44]]],
      ["Cooltrainer♀ Shannon", [["Claydol", 44], ["Lunatone", 44]]]
    ],
    "notes": "Many trainers with diverse teams.",
    "from": "Ever Grande City",
    "to": "Elite Four"
  }
}
```

| Field | Type | Description |
|-------|------|-------------|
| `name` | string | Display name |
| `badge_req` | int | Minimum badge count |
| `trainers` | array | Array of `[trainer_name, [[species, level], ...]]` |
| `notes` | string | Strategy notes |
| `from` | string | Starting location |
| `to` | string | Ending location |

---

### `gym_leaders.json` — Gym Leader Names

Simple array of gym leader names in order.

```json
["Roxanne", "Brawly", "Wattson", "Flannery", "Norman", "Winona", "Tate & Liza", "Juan"]
```

Used for badge ordering and progression tracking.

---

## 3. Cache / Precomputed Files

### `boss_matchup_cache.json` — Precomputed Boss Analysis

Large precomputed file containing tier rankings and matchup data for every species against every boss. Generated by `scripts/precompute_boss_matchups.py`.

```json
{
  "meta": {
    "game": "emerald",
    "generated": "2026-03-27",
    "version": 1
  },
  "bosses": {
    "May - Route 103": {
      "level_cap": 5,
      "species_count": 10,
      "rankings": [
        {
          "species": "Chikorita",
          "evolved": "Chikorita",
          "score": 58.0,
          "best_moveset": ["Giga Drain", "Return", "Light Screen", "Reflect"],
          "alt_movesets": [
            {"moves": ["Giga Drain", "Return", "Reflect", "Toxic"], "score": 58.0}
          ],
          "per_boss": {"May - Route 103": 58.0},
          "coverage": 0,
          "first_route": "Starter"
        }
      ],
      "team_cores": [],
      "future_values": {}
    },
    "E4 Gauntlet": {
      "level_cap": 55,
      "is_gauntlet": true,
      "e4_sequence": ["Sidney", "Phoebe", "Glacia", "Drake", "Wallace"],
      "rankings": ["..."]
    }
  }
}
```

**Ranking entry:**

| Field | Type | Description |
|-------|------|-------------|
| `species` | string | Base species name |
| `evolved` | string | Evolved form at level cap |
| `score` | float | Overall matchup score (0–100) |
| `tier` | string | Tier grade: S, A, B, C, D, E, F |
| `best_moveset` | string[] | Optimal 4-move set |
| `alt_movesets` | array | Alternative movesets with scores |
| `per_boss` | object | Score breakdown per boss (for gauntlets) |
| `coverage` | float | Coverage score |
| `first_route` | string | First route where this species is available |

Loaded by `_load_boss_matchup_cache()` in [`core/game_logic.py`](../core/game_logic.py). Stored in `BOSS_MATCHUP_CACHE` module variable.

---

## 4. Shared Data Files

Located in `data/shared/`. Used across all games.

### `type_chart.json` — Type Effectiveness Chart

Maps attacking type to defending type → effectiveness multiplier.

```json
{
  "Normal": {"Rock": 0.5, "Ghost": 0, "Steel": 0.5},
  "Fire": {"Fire": 0.5, "Water": 0.5, "Grass": 2, "Ice": 2, "Bug": 2, "Rock": 0.5, "Dragon": 0.5, "Steel": 2},
  "Water": {"Fire": 2, "Water": 0.5, "Grass": 0.5, "Ground": 2, "Rock": 2, "Dragon": 0.5}
}
```

Effectiveness values: `0` (immune), `0.5` (not very effective), `1` (neutral, omitted), `2` (super effective).

---

### `move_effects.json` — Move Effect Data

Maps move name to structured effect information.

```json
{
  "Calm Mind": {"category": "setup", "boosts": {"spa": 1, "spd": 1}},
  "Swords Dance": {"category": "setup", "boosts": {"atk": 2}},
  "Dragon Dance": {"category": "setup", "boosts": {"atk": 1, "spe": 1}},
  "Will-O-Wisp": {"category": "status", "status": "burn", "accuracy": 75},
  "Thunder Wave": {"category": "status", "status": "paralysis", "accuracy": 100},
  "Reflect": {"category": "screen", "stat": "def", "turns": 5},
  "Light Screen": {"category": "screen", "stat": "spd", "turns": 5}
}
```

Categories: `"setup"`, `"status"`, `"screen"`, `"healing"`, `"weather"`, `"trap"`, `"phazing"`.

---

### `ability_effects.json` — Ability Effect Data

Structured ability information for battle calculations.

```json
{
  "immunities": {
    "Levitate": "Ground",
    "Flash Fire": "Fire",
    "Volt Absorb": "Electric",
    "Water Absorb": "Water",
    "Wonder Guard": "*"
  },
  "atk_mods": {
    "Huge Power": 2.0,
    "Pure Power": 2.0,
    "Hustle": 1.5
  },
  "type_boosts": {
    "Blaze": {"type": "Fire", "multiplier": 1.5, "threshold": 0.33},
    "Overgrow": {"type": "Grass", "multiplier": 1.5, "threshold": 0.33},
    "Torrent": {"type": "Water", "multiplier": 1.5, "threshold": 0.33}
  }
}
```

Used by `get_ability_immunity()` in [`core/mechanics.py`](../core/mechanics.py) and the battle simulator.

---

### `nature_stat_mods.json` — Nature Stat Modifiers

Maps stat name to nature → modifier multiplier.

```json
{
  "Atk": {
    "Lonely": 1.1, "Brave": 1.1, "Adamant": 1.1, "Naughty": 1.1,
    "Bold": 0.9, "Timid": 0.9, "Modest": 0.9, "Calm": 0.9
  },
  "Def": {
    "Bold": 1.1, "Relaxed": 1.1, "Impish": 1.1, "Lax": 1.1,
    "Lonely": 0.9, "Hasty": 0.9, "Mild": 0.9, "Gentle": 0.9
  }
}
```

Natures not listed in any category (e.g. Hardy, Docile, Serious) are neutral (1.0x to all stats).

---

### `gen3_type_split.json` — Gen 3 Physical/Special Split

Defines which types are Physical vs Special in Gen 3 (and Gen 2).

```json
{
  "physical": ["Bug", "Fighting", "Flying", "Ghost", "Ground", "Normal", "Poison", "Rock", "Steel"],
  "special": ["Dark", "Dragon", "Electric", "Fire", "Grass", "Ice", "Psychic", "Water"]
}
```

Used by `get_move_category()` in [`core/mechanics.py`](../core/mechanics.py) when the move data doesn't include a `category` field (Gen 2 games).

---

### `multi_turn_moves.json` — Multi-Turn Move List

Array of move names that take multiple turns to execute.

```json
["Blast Burn", "Bounce", "Dig", "Dive", "Fly", "Frenzy Plant", "Hydro Cannon", "Hyper Beam", "Razor Wind", "Skull Bash", "Sky Attack", "Solar Beam"]
```

Used by the battle simulator for two-turn move handling.

---

### `gen3_met_locations_full.json` — Full Gen 3 Location Database

Comprehensive met location ID mapping for all Gen 3 games. Used as fallback when game-specific `met_locations.json` doesn't contain a location ID.

---

## 5. Run State File

Sidecar JSON file stored alongside the save file with `.nuzlocke_state.json` suffix. Managed by [`core/run_state.py`](../core/run_state.py).

**File location**: Same directory as the `.sav` file, e.g.:
- Save: `Emulator/ROMs/Pokemon - Emerald Version (USA, Europe).sav`
- State: `Emulator/ROMs/Pokemon - Emerald Version (USA, Europe).nuzlocke_state.json`

```json
{
  "used_tms": {
    "TM28": "Grovyle",
    "TM39": "Lombre"
  },
  "collected_items": ["Potion", "Super Potion", "Elixir"],
  "claimed_encounters": {
    "Route 101": "Zigzagoon",
    "Route 102": "Ralts",
    "Route 103": null,
    "Petalburg Woods": "Pikachu"
  },
  "defeated_trainers": ["Youngster Ben", "Lass Janice"],
  "graveyard": [
    {
      "species": "Zigzagoon",
      "level": 8,
      "types": ["Normal"],
      "cause": "vs Roxanne",
      "met_location": "Route 101",
      "met_level": 3,
      "timestamp": "2026-03-27T14:30:00"
    }
  ],
  "boss_notes": {
    "Roxanne": "Used Bullet Seed to OHKO Geodude",
    "Brawly": "Led with Grovyle, 0 deaths"
  },
  "undo_stack": [
    {
      "action": "death",
      "data": {"species": "Zigzagoon", "level": 8, "types": ["Normal"], "cause": "vs Roxanne"},
      "timestamp": "2026-03-27T14:30:00"
    }
  ],
  "team_history": [
    {
      "timestamp": "2026-03-27T12:00:00",
      "badges": 0,
      "party": [
        {"species": "Treecko", "level": 5},
        {"species": "Zigzagoon", "level": 3}
      ]
    },
    {
      "timestamp": "2026-03-27T14:00:00",
      "badges": 1,
      "party": [
        {"species": "Grovyle", "level": 14},
        {"species": "Ralts", "level": 10}
      ]
    }
  ]
}
```

| Field | Type | Description |
|-------|------|-------------|
| `used_tms` | object | Maps TM key to species it was used on |
| `collected_items` | string[] | List of collected item keys |
| `claimed_encounters` | object | Maps route name to species (or `null` if skipped) |
| `defeated_trainers` | string[] | List of defeated trainer names |
| `graveyard` | array | Death records with species, level, types, cause, timestamp |
| `boss_notes` | object | Maps boss name to free-text notes |
| `undo_stack` | array | Stack of undo-able mutations (death, claim, collect) |
| `team_history` | array | Snapshots of team composition at different points |

---

## 6. Optional / Extra Files

These files exist only for specific games and provide additional data overlays.

### `shops.json` — Shop Inventory (FRLG, Crystal)

Maps city name to array of items sold.

```json
{
  "Celadon City": ["Antidote", "Awakening", "Burn Heal", "Great Ball", "Super Potion", "Fire Stone", "Thunderstone", "Water Stone", "Leaf Stone"],
  "Pewter City": ["Antidote", "Parlyz Heal", "Potion", "Burn Heal", "Awakening", "Escape Rope"]
}
```

### `trainer_map.json` — Route Trainer Counts (FRLG)

Maps route name to trainer count and names.

```json
{
  "Bond Bridge": {
    "count": 6,
    "trainers": ["Aroma Lady Nikki", "Aroma Lady Violet", "Tuber Amira", "Tuber Alexis", "Swimmer Tisha", "Twins Joy & Meg"]
  }
}
```

### `encounters_extra.json` — Encounter Overlay (FRLG)

Manual encounter data overlay with strategy notes. Merged into `encounters.json` at load time.

```json
{
  "Route 1": {
    "pokemon": ["Pidgey", "Rattata"],
    "notes": "Both common. Rattata Guts is serviceable early."
  },
  "Route 22": {
    "pokemon": ["Rattata", "Spearow", "Nidoran M", "Nidoran F"],
    "notes": "Mankey solves Brock. Spearow for early offense."
  }
}
```

### `items_extra.json` — Item Data Overlay (FRLG)

Manual item data overlay for items not obtainable from wild Pokemon. Merged into `items.json` by the extraction pipeline.

```json
{
  "_comment": "Manual item data overlay: overworld pickups, shop items, NPC gifts...",
  "Charcoal": {
    "effect": "1.1x Fire moves",
    "location": "Celadon Game Corner Prize (1000 Coins)",
    "badge_req": 3
  }
}
```

### `ndex_to_name.json` — National Dex Mapping (Crystal)

Maps National Dex number to species name. Used for Gen 2 save parsing where species are identified by dex number.

### `tms_enriched.json` — Enriched TM Data (Crystal)

Extended TM data with additional fields for Gen 2 games.

---

## File Presence by Game

| File | Emerald | FRLG | Crystal | RSE (shared) | Platinum, HGSS |
|------|---------|------|---------|--------------|----------------|
| `game.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `species.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `moves.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `bosses.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `encounters.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `learnsets.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `evolutions.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `tms.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `items.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `route_progression.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `key_item_progression.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `route_access_requirements.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `water_encounters.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `surf_only_routes.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `gifts.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `catch_rates.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `starter_families.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `evolution_stones.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `growth_rates.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `move_tutors.json` | ✅ | ✅ | ✅ | — | ✅ |
| `tm_compat.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `pret_tutor_compat.json` | ✅ | ✅ | ✅ | — | ✅ |
| `met_locations.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `encounter_met_ids.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `rival_fights.json` | ✅ | ✅ | ✅ | — | ✅ |
| `gauntlets.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `gym_leaders.json` | ✅ | ✅ | ✅ | — | ✅ |
| `boss_matchup_cache.json` | ✅ | ✅ | ✅ | ✅ | ✅ |
| `shops.json` | — | ✅ | ✅ | — | ✅ |
| `trainer_map.json` | — | ✅ | — | — | — |
| `encounters_extra.json` | — | ✅ | — | — | — |
| `items_extra.json` | — | ✅ | — | — | — |
