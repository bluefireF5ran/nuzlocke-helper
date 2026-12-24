# API Reference — Nuzlocke Helper

All endpoints are served by the Flask web app (`python3 app.py`, default port 5000).
The API is organized into **6 blueprints** registered in [`routes.py`](../web/routes.py).

## Conventions

- **Base URL**: `http://localhost:5000`
- **Content-Type**: `application/json` (unless noted)
- **Error format**: `{"error": "<message>"}` with appropriate HTTP status code
- **Error helper**: All routes use [`api_error()`](../web/helpers.py) for consistent error responses
- **State loading**: Most endpoints call [`load_state_full()`](../web/helpers.py) which reads the save file, run state, and resolves the current boss

---

## 1. Dashboard Blueprint

**File**: [`web/api/dashboard.py`](../web/api/dashboard.py)
**Blueprint prefix**: (none — serves root)

### `GET /`

Serves the single-page HTML dashboard.

**Response**: `text/html` — [`index.html`](../web/templates/index.html)

---

### `GET /sprites/<path:filename>`

Serves Pokemon sprite images from the `sprites/` directory.

**Response**: Image file (PNG)

---

### `GET /api/dashboard`

Main dashboard data: party, PC, badges, current boss, run state overview, readiness checklist, and hardcore rule indicators.

**Query Parameters**: None

**Response** (JSON):

```json
{
  "game_id": "emerald",
  "game_name": "Pokemon Emerald",
  "game_version": null,
  "logo_sprite": "rayquaza",
  "region": "hoenn",
  "sprite_dir": "/sprites/emerald",
  "badge_dir": "/sprites/badges/emerald",
  "all_badges": ["Stone Badge", "Knuckle Badge", "..."],
  "trainer": "FRAN",
  "gender": "M",
  "playtime": "12:34",
  "badges": 3,
  "badge_list": ["Stone Badge", "Knuckle Badge", "Dynamo Badge"],
  "money": 12345,
  "party": [
    {
      "species": "Grovyle",
      "level": 28,
      "types": ["Grass"],
      "moves": ["Leaf Blade", "Pursuit", "..."],
      "stats": {"hp": 75, "atk": 45, "def": 35, "spa": 50, "spd": 40, "spe": 55},
      "nature": "Jolly",
      "ability": "Overgrow",
      "held_item": "",
      "sprite": "grovyle.png",
      "met_location": "Route 101",
      "met_level": 5
    }
  ],
  "pc": [ /* same format as party */ ],
  "boss_name": "Flannery",
  "boss_level_cap": 28,
  "boss_team": [
    {
      "name": "Slugma",
      "level": 26,
      "types": ["Fire"],
      "moves": ["Overheat", "Sunny Day", "..."],
      "sprite": "slugma.png"
    }
  ],
  "game_complete": false,
  "graveyard": [
    {
      "species": "Zigzagoon",
      "level": 8,
      "types": ["Normal"],
      "cause": "vs Roxanne",
      "sprite": "zigzagoon.png"
    }
  ],
  "used_tms": {"TM28": "Grovyle"},
  "starter": "Treecko",
  "max_level": 28,
  "readiness": [
    {"check": "Level parity", "status": "pass", "detail": "Team avg 27 vs cap 28"},
    {"check": "Type coverage", "status": "warn", "detail": "No Water move for Ground"}
  ],
  "boss_notes": {"Roxanne": "Used Bullet Seed"},
  "undo_count": 2,
  "hardcore": {
    "level_cap": 28,
    "max_level": 28,
    "over_level_cap": [],
    "death_count": 1,
    "boss_cycle_deaths": 0
  }
}
```

---

### `GET /api/export_report`

Generates a self-contained HTML run report for saving/sharing. Includes party, PC, graveyard, badges, claimed encounters, used TMs, boss notes, team history, and collected items.

**Query Parameters**: None

**Response**: `text/html` — Complete HTML document with inline CSS, dark theme styling. Content-Disposition header set to `inline; filename=nuzlocke_report.html`.

---

## 2. Boss Blueprint

**File**: [`web/api/boss.py`](../web/api/boss.py)
**Blueprint prefix**: (none)

### `GET /api/boss_analysis`

Full boss fight analysis with battle plans, matchup data, threats, TM recommendations, heatmap, and pre-computed tier data.

**Query Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `boss` | string | current boss | Boss name (supports partial/fuzzy match) |

**Special case**: If `boss=E4 Gauntlet`, returns only the pre-computed tier list from the boss matchup cache.

**Response** (JSON):

```json
{
  "boss_name": "Flannery",
  "level_cap": 28,
  "doubles": false,
  "party": [
    {"species": "Grovyle", "level": 28, "sprite": "grovyle.png"}
  ],
  "boss_team": [
    {
      "species": "Slugma",
      "name": "Slugma",
      "level": 26,
      "types": ["Fire"],
      "moves": ["Overheat", "Sunny Day", "Light Screen", "Rock Throw"],
      "sprite": "slugma.png"
    }
  ],
  "roster": [
    {
      "species": "Grovyle",
      "tier": "A",
      "tier_score": 85,
      "sprite": "grovyle.png"
    }
  ],
  "plans": [
    {
      "lead": "Grovyle",
      "deaths": 0,
      "steps": [
        {
          "player": "Grovyle",
          "boss": "Slugma Lv26",
          "action": "attack",
          "move": "Leaf Blade",
          "player_sprite": "grovyle.png",
          "boss_sprite": "slugma.png"
        }
      ]
    }
  ],
  "threats": ["Burn from Overheat"],
  "coverage_warnings": ["No super-effective move against Fire"],
  "tm_recommendations": {
    "hm_renewable": [],
    "single_use": [
      {"tm": "TM28", "move": "Dig", "target": "Grovyle", "reason": "2HKO Slugma"}
    ],
    "tutors": []
  },
  "tm_future_values": {
    "TM28": {"bosses": 5, "best_user": "Grovyle", "score": 85}
  },
  "resource_tradeoffs": [],
  "monte_carlo": {
    "win_rate": 0.87,
    "n_trials": 1000,
    "avg_deaths": 0.1
  },
  "heatmap": [
    {
      "species": "Grovyle",
      "cells": [
        {"boss": "Slugma", "off": 1.0, "def": 2.0}
      ]
    }
  ],
  "pre_computed_tiers": {
    "Grovyle": {
      "tier": "A",
      "score": 85,
      "evolved": "Sceptile",
      "best_moveset": ["Leaf Blade", "Dig", "Rock Tomb", "Aerial Ace"],
      "first_route": "Route 101"
    }
  },
  "team_cores": [],
  "cached_future_values": {},
  "speed_tiers": []
}
```

---

### `GET /api/bosses`

List all bosses with their full teams. Includes the virtual "E4 Gauntlet" if present in the matchup cache.

**Query Parameters**: None

**Response** (JSON array):

```json
[
  {
    "name": "Roxanne",
    "level_cap": 14,
    "doubles": false,
    "team": [
      {
        "species": "Geodude",
        "level": 12,
        "types": ["Rock", "Ground"],
        "moves": ["Tackle", "Defense Curl"],
        "sprite": "geodude.png"
      }
    ]
  },
  {
    "name": "E4 Gauntlet",
    "level_cap": 55,
    "doubles": false,
    "team": [],
    "is_gauntlet": true
  }
]
```

---

### `GET /api/boss_tiers`

Pre-computed tier list for a specific boss from the boss matchup cache. No save file needed.

**Query Parameters**:

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `boss` | string | Yes | Boss name (supports fuzzy match) |

**Response** (JSON):

```json
{
  "boss_name": "Flannery",
  "level_cap": 28,
  "species_count": 42,
  "rankings": [
    {
      "species": "Golem",
      "tier": "S",
      "score": 95,
      "evolved": "Golem",
      "best_moveset": ["Earthquake", "Rock Slide", "..."],
      "first_route": "Granite Cave",
      "sprite": "golem.png"
    }
  ],
  "team_cores": [],
  "future_values": {}
}
```

For E4 Gauntlet entries, additional fields `is_gauntlet: true` and `e4_sequence: [...]` are included.

---

## 3. Tracker Blueprint

**File**: [`web/api/tracker.py`](../web/api/tracker.py)
**Blueprint prefix**: (none)

### `GET /api/tracker`

Encounter tracker with route status, routing suggestions, gift/trade Pokemon, and progression data.

**Query Parameters**: None

**Response** (JSON):

```json
{
  "route_status": {
    "Route 101": {
      "status": "caught",
      "species": "Zigzagoon",
      "level": 3,
      "sprite": "zigzagoon.png"
    },
    "Route 102": {
      "status": "open",
      "pool": ["Surskit", "Ralts", "Seedot", "Lotad"],
      "grass": ["Surskit", "Ralts", "Seedot", "Lotad"],
      "water": {
        "surf": ["Marill", "Psyduck"],
        "old_rod": ["Magikarp"]
      },
      "access_requirements": [],
      "locked": false,
      "notes": ""
    },
    "Route 105": {
      "status": "open",
      "pool": ["Tentacool"],
      "grass": [],
      "water": {"surf": ["Tentacool"]},
      "access_requirements": ["surf"],
      "locked": true,
      "notes": "Surf required"
    },
    "Safari Zone": {
      "status": "duped",
      "pool": ["Oddish", "Rhyhorn"],
      "grass": ["Oddish", "Rhyhorn"],
      "water": {},
      "access_requirements": [],
      "locked": false,
      "notes": ""
    },
    "Route 104": {
      "status": "claimed",
      "species": "Taillow",
      "sprite": "taillow.png"
    },
    "Rusturf Tunnel": {
      "status": "skipped",
      "species": null,
      "sprite": null
    }
  },
  "route_progression": [
    {"boss": "Roxanne", "routes": ["Route 101", "Route 102", "..."]},
    {"boss": "Brawly", "routes": ["Route 106", "Granite Cave"]}
  ],
  "suggestions": [
    {
      "route": "Route 102",
      "species": ["Ralts", "Surskit"],
      "access_methods": ["walk"],
      "reason": "Best coverage for next boss"
    }
  ],
  "boss_name": "Flannery",
  "available_items": ["surf", "strength"],
  "best_encounters": {
    "badge": 3,
    "bosses": [
      {
        "boss": "Flannery",
        "picks": [
          {"species": "Geodude", "score": 90, "reason": "Resists Fire"}
        ]
      }
    ],
    "overall": []
  },
  "gift_mons": [
    {
      "species": "Castform",
      "level": 25,
      "gift_type": "gift",
      "gift_loc": "Weather Institute",
      "location": "Weather Institute",
      "sprite": "castform.png"
    }
  ],
  "trade_mons": [
    {
      "species": "Machop",
      "level": 5,
      "ot": "KIRK",
      "location": "Rustboro City",
      "sprite": "machop.png"
    }
  ]
}
```

---

### `GET /api/progression`

HM/key-item progression chain showing what unlocks at each boss stage.

**Query Parameters**: None

**Response** (JSON):

```json
{
  "progression": [
    {
      "boss": "Roxanne",
      "routes": ["Route 101", "Route 102"],
      "unlocks": ["flash"],
      "opens": ["Granite Cave 1F"],
      "passed": true
    },
    {
      "boss": "Brawly",
      "routes": ["Route 106", "Granite Cave"],
      "unlocks": ["rock_smash"],
      "opens": ["Rusturf Tunnel"],
      "passed": false,
      "current": true
    }
  ]
}
```

---

### `GET /api/best_encounters`

Deep encounter analysis — bridge-backed evaluation of all open catches against remaining bosses.

**Query Parameters**: None (uses current boss from save state)

**Response** (JSON):

```json
{
  "strategic_picks": [
    {
      "species": "Geodude",
      "projected_species": "Graveler",
      "pokemon": "Geodude → Graveler",
      "sprite": "graveler.png",
      "score": 92,
      "routes": ["Granite Cave", "Route 111"],
      "evo_method": "trade",
      "evo_detail": "Trade",
      "moveset": ["Earthquake", "Rock Slide", "Magnitude", "Self-Destruct"],
      "moveset_typed": [
        {"name": "Earthquake", "type": "Ground"},
        {"name": "Rock Slide", "type": "Rock"}
      ],
      "boss_scores": {"Flannery": 95, "Norman": 80}
    }
  ],
  "near_term": [],
  "long_term": [],
  "team_gaps": {
    "missing_types": ["Water", "Ice"],
    "weak_to": ["Fire", "Flying"]
  }
}
```

---

## 4. Analysis Blueprint

**File**: [`web/api/analysis.py`](../web/api/analysis.py)
**Blueprint prefix**: (none)

### `GET /api/coverage`

Team type coverage analysis — defensive weaknesses and offensive coverage gaps.

**Query Parameters**: None

**Response** (JSON):

```json
{
  "defensive": {
    "weak": ["Flying", "Bug"],
    "resist": ["Water", "Electric", "Grass"],
    "immune": [],
    "doubly_weak": [],
    "doubly_resist": []
  },
  "offensive": {
    "covered": ["Water", "Ground", "Normal"],
    "uncovered": ["Fire", "Flying", "Bug", "Grass"],
    "redundant": ["Water"]
  },
  "warnings": ["No super-effective move against Fire types"]
}
```

---

### `GET /api/e4_prep`

E4 team builder — optimal team selection, moveset optimization, item assignment, and fight plans for the entire Elite Four sequence.

**Query Parameters**: None

**Response** (JSON):

```json
{
  "team": [
    {
      "species": "Sceptile",
      "moves": ["Leaf Blade", "Dragon Claw", "Earthquake", "Rock Tomb"],
      "item": "Shell Bell",
      "sprite": "sceptile.png",
      "moveset_typed": [
        {"name": "Leaf Blade", "type": "Grass"},
        {"name": "Dragon Claw", "type": "Dragon"}
      ]
    }
  ],
  "fights": [
    {
      "boss_name": "Sidney",
      "boss_team": [
        {"species": "Mightyena", "level": 46, "sprite": "mightyena.png"}
      ],
      "plans": [
        {
          "lead": "Sceptile",
          "steps": [
            {
              "player": "Sceptile",
              "boss": "Mightyena Lv46",
              "action": "attack",
              "move": "Leaf Blade",
              "player_sprite": "sceptile.png",
              "boss_sprite": "mightyena.png"
            }
          ]
        }
      ],
      "mc_win_rate": 0.95
    }
  ],
  "conflicts": [
    {"move": "Earthquake", "species": ["Sceptile", "Gyarados"], "resolution": "Sceptile"}
  ]
}
```

---

### `GET /api/exp`

EXP progress analysis — how close each party member is to the level cap.

**Query Parameters**: None

**Response** (JSON):

```json
{
  "level_cap": 28,
  "data": [
    {
      "species": "Grovyle",
      "level": 27,
      "exp": 25000,
      "next_level_exp": 28000,
      "pct": 89.3,
      "battles_to_cap": 2,
      "growth_rate": "Medium Slow"
    }
  ]
}
```

---

### `GET /api/value`

Future value computation — each party/PC member's strategic value across all remaining bosses.

**Query Parameters**: None

**Response** (JSON):

```json
{
  "boss": "Flannery",
  "values": {
    "Grovyle": {
      "score": 85,
      "bosses_used": 6,
      "best_boss": "Winona",
      "worst_boss": "Flannery",
      "sprite": "grovyle.png"
    }
  }
}
```

---

### `GET /api/gauntlets`

List available gauntlet sections (route sections with consecutive trainer battles).

**Query Parameters**: None

**Response** (JSON):

```json
{
  "sections": [
    {
      "key": "victory_road",
      "name": "Victory Road",
      "trainers": 12
    }
  ]
}
```

---

### `GET /api/gauntlet`

Analyze a single gauntlet section — team scores and threat assessment.

**Query Parameters**:

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `section` | string | Yes | Gauntlet section key (from `/api/gauntlets`) |

**Response** (JSON):

```json
{
  "section": "victory_road",
  "threats": ["Machamp DynamicPunch", "Steelix Earthquake"],
  "team_scores": [
    {
      "species": "Sceptile",
      "score": 85,
      "counters": ["Machamp", "Steelix"],
      "weak_to": ["Skarmory"]
    }
  ],
  "pc_scores": [],
  "recommendations": ["Lead with Sceptile for Machamp"]
}
```

---

### `GET /api/boss_prep`

Team optimizer for any boss sequence — generalized E4 prep. Computes optimal team, movesets, items, and fight plans.

**Query Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `bosses` | string | — | Comma-separated boss names (explicit list) |
| `from` | string | — | Starting boss name (uses remaining progression) |
| `count` | int | all | Max number of bosses to include |

At least one of `bosses`, `from`, or current boss must be available.

**Response** (JSON): Same format as `/api/e4_prep` with additional `boss_names` field:

```json
{
  "boss_names": ["Flannery", "Norman", "Winona"],
  "team": [ /* same as e4_prep */ ],
  "fights": [ /* same as e4_prep */ ],
  "conflicts": []
}
```

---

### `GET /api/boss_prep_stream`

Server-Sent Events (SSE) endpoint — streams progress events then final result for boss_prep. Same parameters and result format as `/api/boss_prep`, but delivered incrementally.

**Query Parameters**:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `bosses` | string | — | Comma-separated boss names |
| `from` | string | — | Starting boss name |
| `count` | int | all | Max number of bosses |
| `e4_only` | string | `"0"` | Set to `"1"` to use the game's E4 sequence |

**Response**: `text/event-stream` (SSE)

Event types:
- **progress**: `{"type": "progress", "message": "Analyzing Flannery...", "pct": 45}`
- **error**: `{"type": "error", "message": "No party data"}`
- **done**: `{"type": "done", "pct": 100, "result": { /* same as boss_prep */ }}`

---

### `GET /api/boss_list`

Return all bosses in progression order for the UI selector.

**Query Parameters**: None

**Response** (JSON):

```json
{
  "bosses": [
    {"name": "Roxanne", "level_cap": 14},
    {"name": "Brawly", "level_cap": 18},
    {"name": "Wattson", "level_cap": 24}
  ]
}
```

---

## 5. Items Blueprint

**File**: [`web/api/items.py`](../web/api/items.py)
**Blueprint prefix**: (none)

### `GET /api/items`

Item recommendations — held items, evolution stones, and shop inventory.

**Query Parameters**: None

**Response** (JSON):

```json
{
  "held_items": [
    {"item": "Shell Bell", "pokemon": "Sceptile", "reason": "Heals 1/8 of damage dealt"}
  ],
  "evolution_stones": [
    {"stone": "Thunder Stone", "pokemon": "Pikachu", "result": "Raichu"}
  ],
  "badge_count": 3,
  "collected_items": ["Potion", "Super Potion"],
  "shops": {
    "Rustboro City": {"items": ["Potion", "Antidote", "..."], "badges": 0}
  }
}
```

---

### `GET /api/catch`

Catch probability analysis for a target species at a given level.

**Query Parameters**:

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `species` | string | Yes | Target Pokemon species name |
| `level` | int | Yes | Target Pokemon level |
| `turns` | int | No | Number of turns elapsed (default: 0) |

**Response** (JSON):

```json
{
  "species": "Ralts",
  "level": 5,
  "catch_rate": 200,
  "best_ball": "Poke Ball",
  "strategies": [
    {
      "method": "Weaken to 50% HP + Sleep",
      "ball": "Poke Ball",
      "probability": 0.85,
      "guaranteed": false,
      "balls": {
        "Poke Ball": {"probability": 0.85, "guaranteed": false},
        "Great Ball": {"probability": 0.95, "guaranteed": false}
      }
    }
  ]
}
```

---

## 6. State Blueprint

**File**: [`web/api/state.py`](../web/api/state.py)
**Blueprint prefix**: (none)

### `GET /api/games`

List available game IDs with metadata.

**Query Parameters**: None

**Response** (JSON):

```json
{
  "current": "emerald",
  "current_version": null,
  "games": [
    {
      "id": "frlg",
      "name": "Pokemon FireRed/LeafGreen",
      "region": "kanto",
      "generation": 3,
      "has_save": true,
      "versions": ["firered", "leafgreen"]
    },
    {
      "id": "emerald",
      "name": "Pokemon Emerald",
      "region": "hoenn",
      "generation": 3,
      "has_save": true,
      "versions": []
    }
  ]
}
```

---

### `POST /api/switch_game`

Switch the active game. Resets version to null.

**Request Body** (JSON):

```json
{"game_id": "emerald"}
```

**Response** (JSON):

```json
{
  "ok": true,
  "game_id": "emerald",
  "game_name": "Pokemon Emerald",
  "region": "hoenn",
  "has_save": true
}
```

---

### `POST /api/set_version`

Set the active game version (e.g. `firered`/`leafgreen` for FRLG).

**Request Body** (JSON):

```json
{"version": "firered"}
```

**Response** (JSON):

```json
{"ok": true, "version": "firered"}
```

---

### `POST /api/reload`

Force reload save data, detect changes, and snapshot team history.

**Request Body**: None

**Response** (JSON):

```json
{
  "ok": true,
  "trainer": "FRAN",
  "party_count": 5,
  "boss": "Flannery",
  "suggestions": {
    "potential_deaths": [
      {"species": "Zigzagoon", "level": 8, "met_location": "Route 101", "met_level": 5}
    ],
    "potential_encounters": [
      {"species": "Ralts", "level": 4, "met_location": "Route 102"}
    ]
  }
}
```

The `suggestions` field contains auto-detected changes between the last team history snapshot and the current save state. Empty arrays if no changes detected or no prior snapshot exists.

---

### `POST /api/auto_detect`

Detect changes between current and previous save state. Returns suggestions for potential deaths and new encounters.

**Request Body**: None

**Response** (JSON):

```json
{
  "suggestions": {
    "potential_deaths": [
      {"species": "Zigzagoon", "level": 8, "met_location": "Route 101", "met_level": 5}
    ],
    "potential_encounters": [
      {"species": "Ralts", "level": 4, "met_location": "Route 102"}
    ]
  }
}
```

Returns 400 if no save file is configured. Uses PID-based diffing for unique Pokemon identification. Only suggests encounters where the OT matches the player (filters traded Pokemon).

---

### `POST /api/death`

Record a Pokemon death. Adds to the graveyard and pushes an undo entry.

**Request Body** (JSON):

```json
{
  "species": "Zigzagoon",
  "level": 8,
  "cause": "vs Roxanne"
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `species` | string | Yes | Pokemon species name |
| `level` | int | No | Level at death (auto-detected from party if omitted) |
| `cause` | string | No | Cause of death (e.g. "vs Roxanne") |

**Response** (JSON):

```json
{
  "ok": true,
  "graveyard": [
    {
      "species": "Zigzagoon",
      "level": 8,
      "types": ["Normal"],
      "cause": "vs Roxanne",
      "sprite": "zigzagoon.png"
    }
  ]
}
```

---

### `POST /api/claim`

Claim or skip an encounter route. Pushes an undo entry.

**Request Body** (JSON):

```json
{"route": "Route 102", "species": "Ralts"}
```

To skip a route (dupes clause):

```json
{"route": "Route 102", "species": null}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `route` | string | Yes | Route/location name |
| `species` | string\|null | Yes | Caught species, or `null`/empty to skip |

**Response** (JSON):

```json
{"ok": true, "route": "Route 102", "status": "claimed", "species": "Ralts"}
```

---

### `POST /api/collect`

Mark an item as collected. Pushes an undo entry.

**Request Body** (JSON):

```json
{"item_key": "Elixir"}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `item_key` | string | Yes | Item identifier |

**Response** (JSON):

```json
{"ok": true, "item_key": "Elixir"}
```

---

### `POST /api/undo`

Undo the last mutating action (death, claim, or collect). Pops from the undo stack.

**Request Body**: None

**Response** (JSON):

```json
{
  "ok": true,
  "undone": "death record",
  "detail": {
    "action": "death",
    "data": {"species": "Zigzagoon", "level": 8}
  }
}
```

Returns 404 if nothing to undo.

---

### `POST /api/boss_note`

Save a free-text note for a boss fight.

**Request Body** (JSON):

```json
{"boss_name": "Roxanne", "note": "Used Bullet Seed to OHKO Geodude"}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `boss_name` | string | Yes | Boss name |
| `note` | string | Yes | Note text (empty string clears the note) |

**Response** (JSON):

```json
{"ok": true, "boss_name": "Roxanne", "note": "Used Bullet Seed to OHKO Geodude"}
```

---

### `GET /api/boss_notes`

Return all saved boss notes.

**Query Parameters**: None

**Response** (JSON):

```json
{
  "notes": {
    "Roxanne": "Used Bullet Seed to OHKO Geodude",
    "Brawly": "Led with Grovyle"
  }
}
```

---

### `GET /api/species_list`

Return alphabetically sorted list of all species names for autocomplete.

**Query Parameters**: None

**Response** (JSON):

```json
["Abra", "Aerodactyl", "Aggron", "..."]
```

---

## 7. Decision Tools

All of them use the next boss unless `boss=<name>` is given, and answer 404 without a save or boss and 503 if the damage calculator fails.

| Endpoint | File | Purpose |
|----------|------|---------|
| `GET /api/boss_queue?boss=` | `web/api/prep.py` | Ordered to-do list before a boss, with the score before and after |
| `GET /api/switch_in?boss=&levels=current&pc=1` | `web/api/prep.py` | Who can switch into each boss mon |
| `GET /api/evolution` | `web/api/evolution.py` | Evolve now or wait, per mon |
| `GET /api/recovery/options`, `GET /api/recovery?grave=` or `?species=&level=&pid=` | `web/api/recovery.py` | What a death leaves uncovered and who can cover it |
| `GET /api/routes/plan?boss=` | `web/api/routes_plan.py` | Which encounters to claim now, save or skip |
| `GET /api/hm_planner?boss=&ahead=3` | `web/api/training.py` | HMs needed ahead and who should carry them |
| `GET /api/grinding?boss=&pc=1` | `web/api/training.py` | EXP to the cap and where to get it |
| `GET /api/viability` | `web/api/viability.py` | Score of the run against every boss left (no `boss` parameter) |
| `GET /api/runs`, `POST /api/runs` `{outcome, note}` | `web/api/viability.py` | List past runs or archive the current one |

## Error Handling

All endpoints use [`api_error()`](../web/helpers.py:17) which returns:

```json
{"error": "<message>"}
```

Common HTTP status codes:
- **400** — Missing or invalid parameters
- **404** — Resource not found (no boss, no party, no save)
- **422** — Analysis failed (e.g. Smogon bridge error)

## State File Location

Run state is persisted as a sidecar JSON file alongside the save file:
- Save: `Emulator/ROMs/Pokemon - Emerald Version (USA, Europe).sav`
- State: `Emulator/ROMs/Pokemon - Emerald Version (USA, Europe).nuzlocke_state.json`
- Backup: `Emulator/ROMs/Pokemon - Emerald Version (USA, Europe).nuzlocke_state.json.bak`

State writes are atomic (temp file + `os.replace()`). If the main state file is corrupt, `load_state()` automatically recovers from the `.bak` file.

The state file is managed by [`core/run_state.py`](../core/run_state.py) and tracks:
- `used_tms` — TM usage records
- `claimed_encounters` — Route → species mapping
- `collected_items` — List of collected item keys
- `graveyard` — Death records with species, level, cause, types
- `boss_notes` — Boss → free-text notes
- `undo_stack` — Stack of undo-able mutations
- `team_history` — Snapshots of team composition over time (includes PID, OT, OTID per mon)
