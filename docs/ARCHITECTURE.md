# Nuzlocke Helper — Architecture Guide

> **Audience**: AI models and developers who need to understand, modify, or extend the Nuzlocke Helper application.

---

## 1. System Overview

Hardcore Nuzlocke assistant for Pokémon challenge runs. Provides real-time save file analysis, battle planning with damage calculations, team optimization, encounter routing, and resource management. Supports 9 Pokémon games across Gen 2–5.

**Two interfaces**: Web dashboard (Flask + vanilla JS, 9 tabs) and CLI REPL.

```
┌─────────────────────────────────────────────────────────────────┐
│                        Entry Points                             │
│   app.py --web  (Flask server)    app.py --cli  (REPL)          │
└──────────┬──────────────────────────────┬───────────────────────┘
           │                              │
┌──────────▼──────────┐      ┌───────────▼──────────┐
│   web/routes.py     │      │   cli/repl.py         │
│   Flask app +       │      │   Terminal interface  │
│   6 API blueprints  │      │   + save watcher      │
└──────────┬──────────┘      └───────────┬──────────┘
           │                              │
┌──────────▼──────────────────────────────▼───────────────────────┐
│                     Analysis Layer                               │
│  battle/  encounter_tracker  e4_prep  coverage  gauntlet        │
│  recommender  pivot_sack  capture_helper  exp_advisor  readiness│
└──────────┬──────────────────────────────────────────────────────┘
           │
┌──────────▼──────────────────────────────────────────────────────┐
│                      Core Layer                                  │
│  game_registry  game_data  game_logic  pokemon_data  mechanics  │
│  gen_mechanics  run_state  save_parser  trainers  data_loader   │
└──────────┬──────────────────────────────────────────────────────┘
           │
┌──────────▼──────────────────────────────────────────────────────┐
│                      Bridge Layer                                │
│  pkhex_bridge (C# .NET)  smogon_bridge_client (Node.js)         │
│  smogon_bridge.js  hma_bridge  dspre_bridge                     │
└──────────┬──────────────────────────────────────────────────────┘
           │
┌──────────▼──────────────────────────────────────────────────────┐
│                      Data Layer                                  │
│  data/{game_id}/*.json    data/shared/*.json                    │
│  config.py  (ACTIVE_GAME, SAVE_PATHS, GAME_VERSION)             │
└─────────────────────────────────────────────────────────────────┘
```

---

## 2. Directory Structure

```
Nuzlocke_Helper/
├── app.py                  # Unified entry point (--web or --cli)
├── config.py               # Active game, save paths, version control
│
├── core/                   # Data loading, game state, mechanics
│   ├── game_registry.py    # GameRegistry singleton — loads all game data
│   ├── game_data.py        # Facade — re-exports from pokemon_data, game_logic, trainers
│   ├── game_logic.py       # Game-specific data + logic (BOSSES, ENCOUNTERS, etc.)
│   ├── pokemon_data.py     # Species/moves/effectiveness data proxies
│   ├── mechanics.py        # Pure functions: type effectiveness, damage, stats
│   ├── gen_mechanics.py    # GenMechanics singleton — generation-varying constants
│   ├── run_state.py        # Run state persistence (.nuzlocke_state.json)
│   ├── save_parser.py      # Routes to PKHeX bridge or Python parser
│   ├── data_loader.py      # JSON loader with caching
│   ├── trainers.py         # Gauntlet data loader
│   └── save/               # Save file parsers
│       ├── base.py         # Abstract base
│       ├── gen2.py         # Crystal (Gen 2) binary parser
│       ├── gen3.py         # FRLG/Emerald (Gen 3) binary parser
│       └── parse_save_binary.py  # Low-level binary helpers
│
├── analysis/               # All analysis and recommendation logic
│   ├── types.py            # TypedDict definitions for all return types
│   ├── battle/             # Battle system (largest subsystem)
│   │   ├── battle_state.py # Full combat state tracker (HP, status, weather, etc.)
│   │   ├── matchup.py      # Damage calculation, AI simulation, readiness checks
│   │   ├── planner.py      # DFS optimal plan search, tag-team strategies
│   │   ├── roster.py       # Boss fight orchestration, roster selection
│   │   ├── simulator.py    # BattleSimulator — greedy/monte_carlo/deep modes
│   │   ├── monte_carlo.py  # Stochastic battle simulation (N trials)
│   │   ├── player_ai.py    # Nuzlocke-optimized player move selection
│   │   └── ai_scripts.py   # Gen 3 AI scripts translated from pret assembly
│   ├── battle_analysis.py  # Backward-compat facade → delegates to battle/
│   ├── coverage.py         # Team type coverage analysis
│   ├── e4_prep.py          # E4 team builder with moveset optimization
│   ├── encounter_tracker.py# Route encounter tracking and routing
│   ├── encounter_evaluator.py # Deep bridge-backed encounter scoring
│   ├── capture_helper.py   # Catch probability calculator
│   ├── exp_advisor.py      # EXP/level cap awareness
│   ├── gauntlet.py         # Route section threat analysis
│   ├── moveset_utils.py    # Shared moveset generation/scoring utilities
│   ├── pivot_sack.py       # Future value, sack/pivot recommendations
│   ├── readiness.py        # Pre-boss readiness checklist
│   └── recommender.py      # Item, TM/tutor recommendation engine
│
├── bridge/                 # External tool bridges
│   ├── pkhex_bridge.py     # PKHeX.Bridge caller (C# save parser)
│   ├── smogon_bridge_client.py  # Node.js bridge caller + payload builders
│   ├── smogon_bridge.js    # @smogon/calc wrapper (Node.js)
│   ├── hma_bridge.py       # HexManiac Advanced bridge (ROM scraper)
│   └── dspre_bridge.py     # DS Pixel Map Editor bridge
│
├── web/                    # Flask web application
│   ├── routes.py           # Flask app creation, blueprint registration
│   ├── helpers.py          # Shared helpers (api_error, load_state_full, sprites)
│   ├── api/                # 6 API blueprints
│   │   ├── dashboard.py    # GET /, /api/dashboard, /api/readiness
│   │   ├── boss.py         # GET /api/boss_analysis, /api/bosses, /api/tiers
│   │   ├── tracker.py      # GET /api/tracker, /api/deep_encounters
│   │   ├── analysis.py     # GET /api/coverage, /api/e4_prep, /api/exp, /api/value, /api/gauntlets
│   │   ├── items.py        # GET /api/items, /api/catch
│   │   └── state.py        # Game switching, save reload, mutations
│   ├── templates/
│   │   └── index.html      # Single-page dashboard (9 tabs)
│   └── static/
│       ├── js/app.js       # All frontend logic (vanilla JS)
│       └── css/style.css   # Styles
│
├── cli/                    # CLI interface
│   ├── repl.py             # Interactive REPL with all commands
│   └── formatting.py       # Terminal output formatting
│
├── display/                # Shared display formatting
│   └── formatting.py       # Common formatting helpers
│
├── data/                   # Game data (JSON files)
│   ├── shared/             # Cross-game data
│   │   ├── type_chart.json
│   │   ├── move_effects.json
│   │   ├── ability_effects.json
│   │   ├── nature_stat_mods.json
│   │   ├── multi_turn_moves.json
│   │   └── gen3_type_split.json
│   ├── frlg/               # FireRed/LeafGreen (25+ files)
│   ├── emerald/            # Emerald (25+ files)
│   ├── crystal/            # Crystal (28 files)
│   ├── rs/                 # Ruby/Sapphire (data-only)
│   ├── hgss/               # HeartGold/SoulSilver (data-only)
│   ├── rse/                # Ruby/Sapphire/Emerald shared
│   ├── dppt/               # Diamond/Pearl/Platinum shared
│   └── {game}/cache/       # Pre-computed boss matchup caches
│
├── scripts/                # Data extraction and validation scripts
├── tests/                  # pytest test suite
├── sprites/                # Pokémon and badge sprite images
├── docs/                   # Documentation
│   ├── ARCHITECTURE.md     # This file
│   ├── API_REFERENCE.md    # All API endpoints
│   └── DATA_FORMAT.md      # JSON data file schemas
│
├── config.py               # Runtime configuration
├── TASKS.md                # Feature roadmap (phases 0–19)
└── PROGRESS.md             # Architecture overview, supported games, data gaps
```

---

## 3. Core Layer

### 3.1 Data Flow

```
config.py (ACTIVE_GAME)
    │
    ▼
GameRegistry.load(game_id)          ← core/game_registry.py
    │
    ├── data_loader.py              ← loads JSON from data/{game_id}/ and data/shared/
    │   └── JSON cache              ← in-memory dict cache, cleared on game switch
    │
    ├── pokemon_data.py             ← re-exports: SPECIES_DATA, MOVE_DATA, TYPE_CHART, etc.
    ├── game_logic.py               ← re-exports: BOSSES, ENCOUNTERS, TMS, ROUTE_PROGRESSION, etc.
    └── trainers.py                 ← re-exports: GAUNTLETS
            │
            ▼
    game_data.py                    ← unified facade (import from here in new code)
```

### 3.2 GameRegistry (`core/game_registry.py`)

**Singleton**: `registry = GameRegistry()` at module level.

**Purpose**: Loads and provides access to all game data. One active game at a time.

**Key method**: `registry.load(game_id)` — loads all shared + game-specific JSON files. Caches internally; skips reload if `game_id` unchanged.

**Data accessors** (all return dicts/lists from JSON):
| Accessor | Returns | Source File |
|----------|---------|-------------|
| `registry.bosses()` | `{boss_name: {pokemon, level_cap, ...}}` | `bosses.json` |
| `registry.species()` | `{name: {types, base_stats, abilities}}` | `species.json` |
| `registry.moves()` | `{name: {type, power, accuracy, category?}}` | `moves.json` |
| `registry.encounters()` | `{route: {pokemon: [...]}}` | `encounters.json` |
| `registry.type_chart()` | `{atk_type: {def_type: multiplier}}` | `shared/type_chart.json` |
| `registry.learnsets()` | `{species: [[level, move], ...]}` | `learnsets.json` |
| `registry.tms()` | `{tm_key: {move, location, ...}}` | `tms.json` |
| `registry.generation` | `int` (2, 3, 4, or 5) | `game.json` |
| `registry.region` | `str` ("Kanto", "Hoenn", etc.) | `game.json` |

**Convenience methods**:
- `registry.species_tuple(name)` → `(types, (hp,atk,def,spa,spd,spe), abilities)` — legacy tuple format
- `registry.move_tuple(name)` → `(type, power, accuracy)` — legacy tuple format
- `registry.move_category(move_name)` → `"Physical"` / `"Special"` / `"Status"`
- `registry.version_exclusive_config()` → version exclusive filtering config
- `registry.e4_sequence()` → ordered E4 boss names

### 3.3 Module-Level Facades

**`core/game_logic.py`** — The primary data facade. Exports module-level variables:

```python
BOSSES = registry.bosses()           # dict
ENCOUNTERS = registry.encounters()   # dict
TMS = registry.tms()                 # dict
LEARNSETS = {...}                    # dict: {species: [(level, move), ...]}
ROUTE_PROGRESSION = [...]            # list of (boss_name, [routes])
STARTER_FAMILIES = {...}             # dict: {starter: set(family)}
RIVAL_FIGHTS = [...]                 # list
GIFTS = [...]                        # list
# ... and more (see file for full list)
```

**`reload_game(game_id)`** — Switches the active game. Mutates all module-level dicts/lists **in-place** (via `.clear()` + `.update()`) so references held by other modules remain valid. Also updates `GEN` singleton and clears Smogon bridge cache.

**`core/pokemon_data.py`** — Re-exports species/move data and mechanics functions:
- `SPECIES_DATA` — `{name: (types, (hp,atk,def,spa,spd,spe), abilities)}`
- `MOVE_DATA` — `{name: (type, power, accuracy)}`
- `TYPE_CHART`, `CATCH_RATES`, `MOVE_EFFECTS`, `NATURE_STAT_MODS`
- Functions: `get_effectiveness()`, `get_move_info()`, `calc_stat()`, `calc_damage()`, etc.

**`core/game_data.py`** — Unified facade. Re-exports everything from `pokemon_data`, `game_logic`, and `trainers`. **New code should import from here.**

### 3.4 GenMechanics (`core/gen_mechanics.py`)

**Singleton**: `GEN = GenMechanics(3)` at module level. Updated on game switch.

**Purpose**: Encapsulates all mechanics that vary between Pokémon generations.

**Key properties**:
| Property | Gen 2 | Gen 3 | Gen 4+ |
|----------|-------|-------|--------|
| `has_abilities` | `False` | `True` | `True` |
| `has_natures` | `False` | `True` | `True` |
| `physical_special_split` | `"type"` | `"type"` | `"move"` |
| `sleep_turns` | (1,7) | (1,3) | (1,3) |
| `crit_damage_mult` | 2.0 | 2.0 | 2.0 (1.5 in Gen 6+) |
| `spikes_max_layers` | 1 | 3 | 3 |

**Key methods**:
- `GEN.crit_rate(base_speed, high_crit)` — Gen 2: speed-based; Gen 3+: flat rates
- `GEN.calc_stat(base, iv, ev, level, is_hp, nature_mod)` — Gen 2: DVs + stat exp; Gen 3+: modern formula
- `GEN.calc_damage(level, power, atk, def, stab, effectiveness)` → `(min_dmg, max_dmg)`
- `GEN.get_move_category(move_type, move_data)` — Gen 3: type-based; Gen 4+: per-move category
- `GEN.immune_to_status(status, types, ability)` — type + ability immunity checks

### 3.5 Run State (`core/run_state.py`)

**Purpose**: Tracks single-use resources and run progress in `.nuzlocke_state.json` (sidecar file next to `.sav`).

**State schema**:
```json
{
  "used_tms": {"TM24": "Gyarados"},
  "collected_items": ["Leftovers"],
  "claimed_encounters": {"Route 1": "Pidgey"},
  "defeated_trainers": ["Youngster Joey"],
  "graveyard": [{"species": "Charmander", "level": 12, "cause": "vs Brock"}],
  "boss_notes": {"Brock": "Use Water moves"},
  "_undo_stack": [{"action": "death", "data": {...}}],
  "team_history": [{"timestamp": "...", "badges": 2, "party": [...]}]
}
```

**Key functions**:
- `load_state(sav_path)` / `save_state(run_state, sav_path)` — load/persist
- `mark_tm_used()`, `mark_item_collected()`, `claim_encounter()`, `record_death()` — mutations with undo support
- `detect_tm_usage(old_bag, new_bag, new_party)` — auto-detect TM consumption between saves
- `snapshot_team(run_state, party, badges, sav_path)` — record team composition snapshot
- `undo_last(run_state, sav_path)` — undo last mutation (max 50)

### 3.6 Save Parsing (`core/save_parser.py`)

**Routing logic**:
1. Try PKHeX Bridge first (most accurate, handles Gen 2 + Gen 3)
2. Fall back to Python parser based on `game_id`:
   - `"crystal"` / `"gold"` / `"silver"` → `core/save/gen2.py`
   - Default → `core/save/gen3.py`

**Return format** (standardized game state dict):
```python
{
    "trainer": "FRAN",
    "gender": "M",
    "tid": 12345,
    "player_otid": 12345,
    "playtime": "12:34",
    "money": 54000,
    "badges": 8,
    "badge_list": ["boulder", "cascade", ...],
    "bag": {"items": [("Potion", 5)], "tm/hm": [("TM24", 1)]},
    "party": [{species, level, nature, ability, moves, ivs, evs, stats, ...}],
    "pc": [{species, level, ...}],
}
```

### 3.7 Mechanics (`core/mechanics.py`)

Pure functions that operate on registry data. No game-specific imports.

- `get_effectiveness(atk_type, def_types)` — type chart lookup
- `get_move_info(move_name)` → `(type, power, accuracy)` or `None`
- `get_move_category(type_or_name, move_name)` — Physical/Special/Status
- `calc_stat()`, `calc_damage()` — delegate to `GEN`
- `project_evolution(species, target_level)` — chain level-up evolutions
- `project_mon_to_cap(mon, level_cap)` — project party mon to cap with stats
- `level_from_exp(species, exp)`, `exp_for_level(species, level)` — EXP growth curves

---

## 4. Analysis Layer

### 4.1 Battle System (`analysis/battle/`)

The largest subsystem. Full Gen 3 combat engine with AI prediction.

**Flow for a boss fight analysis**:
```
analyze_boss_fight(party, boss_name, boss_data, starter, pc)
    │
    ├── build_smogon_party(party, level_cap)     ← project mons to cap
    ├── build_smogon_boss_team(boss_data, starter) ← build boss team
    ├── call_smogon_bridge({mode:"batch", ...})   ← all matchups via @smogon/calc
    │
    ├── recommend_roster()                        ← rank party by matchup scores
    ├── find_best_plan()                          ← DFS optimal plan search
    ├── find_status_threats()                     ← status move danger analysis
    │
    └── BattleSimulator.monte_carlo()             ← N-trial stochastic simulation
        ├── ai_scripts.predict_move()             ← boss AI move selection
        ├── player_ai.select_player_move()        ← optimal player move choice
        └── battle_state.BattleState              ← full combat state tracking
```

**Key modules**:

| Module | Lines | Purpose |
|--------|-------|---------|
| `battle_state.py` | ~1450 | `BattleState`, `FighterState`, `FieldSide` dataclasses. Tracks HP, status, stat stages, weather, screens, hazards, volatile effects. Processes toxic/burn/confusion/flinch. |
| `ai_scripts.py` | ~960 | 10 AI scripts from pokefirered assembly. Score-based move selection. `predict_move(state)` is the main entry point. |
| `player_ai.py` | ~750 | 7-level move priority: KO > desperation > status > setup > screens > damage > priority. Smart switching logic. |
| `planner.py` | ~2150 | DFS optimal plan search. Chip-first strategy. Tag-team plans. Returns top 5 plans with step-by-step instructions. |
| `monte_carlo.py` | ~830 | `simulate_battle()` — N probabilistic trials. Random damage rolls, crits, accuracy, status procs, trainer items. Returns `BattleResults` with win rate, death distribution, turn timeline. |
| `matchup.py` | ~400 | Core combat math. `combat_damage()`, `can_handle()`, `hp_after_fight()`. Operates on Smogon bridge matchup dicts. |
| `roster.py` | ~310 | `analyze_boss_fight()` — top-level orchestrator. `recommend_roster()` — rank by matchup score. |
| `simulator.py` | ~310 | `BattleSimulator` class with 3 modes: `greedy` (fast heuristic), `monte_carlo` (stochastic), `deep` (placeholder). |

### 4.2 Other Analysis Modules

| Module | Purpose |
|--------|---------|
| `coverage.py` | Team defensive/offensive type coverage. Gaps, double-weaknesses, uncovered types. |
| `e4_prep.py` | E4 team builder. Selects best 6 from party+PC, optimizes movesets/items, generates per-boss plans. |
| `encounter_tracker.py` | Matches party/PC mons to routes via met_location. Route status (caught/open/duped/locked). |
| `encounter_evaluator.py` | Deep bridge-backed scoring. Builds hypothetical mons, evaluates vs ALL remaining bosses. |
| `capture_helper.py` | Gen 3 catch probability. Ball modifiers, status bonuses, False Swipe analysis. |
| `exp_advisor.py` | EXP progress to level cap. Grinding guidance sorted by urgency. |
| `gauntlet.py` | Route section threat analysis between healing points. Trainer battle assessment. |
| `moveset_utils.py` | Shared moveset generation/scoring. Used by e4_prep and precompute scripts. |
| `pivot_sack.py` | Future value computation. Sack/pivot recommendations. TM trade-off analysis. |
| `readiness.py` | Pre-boss readiness checklist. Level cap, team size, coverage gaps, status threats. |
| `recommender.py` | Item, TM/tutor recommendations. Resource economics. Evolution tracking. |

### 4.3 Type Definitions (`analysis/types.py`)

TypedDict definitions for all analysis return values:
- `BossFightResult` — boss analysis output
- `EncounterTrackerResult` — route encounter status
- `DeepEncounterResult` — deep encounter evaluation
- `CoverageResult` — type coverage analysis
- `E4PrepResult` / `E4PrepSummary` — E4 team builder output
- `ExpEntry` — EXP advisor entry
- `FutureValueEntry` — future value scoring

---

## 5. Bridge Layer

### 5.1 PKHeX Bridge (`bridge/pkhex_bridge.py`)

**Purpose**: Parse save files via PKHeX.Bridge (C# .NET 10.0).

**Flow**: `read_save_pkhex(sav_path)` → subprocess call → JSON parse → standardized dict.

**Resolution order**:
1. `PKHeX.Bridge.exe` (Windows published binary)
2. `dotnet PKHeX.Bridge.dll` (Linux/macOS published)
3. `dotnet run --project PKHeX.Bridge.csproj` (SDK fallback)

**Also**: `get_met_locations(sav_path)` — extract Gen 3 met location string table.

### 5.2 Smogon Bridge (`bridge/smogon_bridge_client.py` + `bridge/smogon_bridge.js`)

**Purpose**: Damage calculations via @smogon/calc (Node.js).

**Client** (`smogon_bridge_client.py`):
- `call_smogon_bridge(input_data)` — subprocess call to Node.js, cached by input hash
- `build_smogon_party(party, level_cap)` — project party to cap, build payload
- `build_smogon_boss_team(boss_data, starter)` — build boss team payload
- `clear_bridge_cache()` — clear on game switch

**Bridge** (`smogon_bridge.js`):
- Input modes: `"batch"` (all matchups) or `"single"` (one attacker vs defender)
- Uses `@smogon/calc` from `repos/damage-calc/`
- Generation set per-request from input JSON

**Cache**: In-memory dict, max 500 entries, MD5 hash key. Cleared on game switch.

---

## 6. Web Layer

### 6.1 Flask App (`web/routes.py`)

Creates Flask app, registers 6 API blueprints, defines error handlers.

**Blueprints**:
| Blueprint | File | Prefix | Purpose |
|-----------|------|--------|---------|
| `dashboard` | `web/api/dashboard.py` | `/` | Page serving, main dashboard data |
| `boss` | `web/api/boss.py` | `/api/boss_*` | Boss analysis, tier lists |
| `tracker` | `web/api/tracker.py` | `/api/tracker` | Encounter tracking |
| `analysis` | `web/api/analysis.py` | `/api/*` | Coverage, E4, EXP, value, gauntlets |
| `items` | `web/api/items.py` | `/api/items`, `/api/catch` | Items and catch calc |
| `state` | `web/api/state.py` | `/api/*` | Game switching, mutations |

### 6.2 Helpers (`web/helpers.py`)

- `api_error(message, status, **extra)` — consistent JSON error responses
- `load_state_full()` — reload save + run state, returns `(state, run_state, max_level, boss_name, boss_data, starter)`
- `enrich_mon(mon, is_pc)` — add sprite path, types, BST to mon dict
- `filter_boss_team(pokemon_list, starter)` — remove conditional rival mons
- `species_to_sprite(species)` — name → sprite filename
- Sprite/badge directory mappings per region

### 6.3 Frontend (`web/static/js/app.js`)

Single vanilla JS file. 9-tab dashboard:
1. **Dashboard** — party, boss, readiness, graveyard
2. **Boss Analysis** — battle plans, matchups, Monte Carlo results
3. **Route Tracker** — encounter status, routing suggestions
4. **Coverage** — type coverage grid
5. **EXP & Value** — EXP advisor, future value rankings
6. **Catch Calc** — catch probability calculator
7. **Gauntlet** — route section threat analysis
8. **Items** — item recommendations, shops
9. **Graveyard** — death log with memorial

---

## 7. Configuration (`config.py`)

Runtime configuration. Modified by game switcher.

| Variable | Type | Purpose |
|----------|------|---------|
| `ACTIVE_GAME` | `str` | Current game ID (`"frlg"`, `"emerald"`, `"crystal"`) |
| `SAVE_PATHS` | `dict` | `{game_id: sav_path}` mapping |
| `SAV_PATH` | `str` | Current save path (alias) |
| `GAME_VERSION` | `str\|None` | Version for paired games (`"firered"`, `"leafgreen"`) |
| `PROJECT_ROOT` | `str` | Nuzlocke_Helper/ directory |
| `DATA_DIR` | `str` | data/ directory |

**Functions**:
- `detect_game_version()` — auto-detect from save filename
- `get_game_version()` — return active version (auto-detect if not set)
- `set_game_version(version)` — explicitly set version

---

## 8. Data Layer

### 8.1 Data Loading (`core/data_loader.py`)

Simple JSON loader with in-memory cache:
- `load_game_file(data_dir, game_id, filename)` — from `data/{game_id}/{filename}`
- `load_shared_file(data_dir, filename)` — from `data/shared/{filename}`
- `clear_cache()` — clear all cached data

### 8.2 Game Data Directory (`data/{game_id}/`)

Each game has 7–28 JSON files. See `docs/DATA_FORMAT.md` for full schemas.

**Core files (7)**: `game.json`, `species.json`, `moves.json`, `learnsets.json`, `evolutions.json`, `catch_rates.json`, `growth_rates.json`

**Nuzlocke files (6)**: `bosses.json`, `encounters.json`, `route_progression.json`, `rival_fights.json`, `starter_families.json`, `tm_compat.json`

**Full support extras (12+)**: `gauntlets.json`, `tms.json`, `items.json`, `evolution_stones.json`, `move_tutors.json`, `met_locations.json`, `gifts.json`, `encounter_met_ids.json`, `route_access_requirements.json`, `key_item_progression.json`, `surf_only_routes.json`, `water_encounters.json`, `gym_leaders.json`, `shops.json`

### 8.3 Shared Data (`data/shared/`)

Cross-game data:
- `type_chart.json` — type effectiveness multipliers
- `move_effects.json` — move effect constants and categories
- `ability_effects.json` — ability modifiers (immunities, atk mods, type boosts)
- `nature_stat_mods.json` — nature → stat multipliers
- `multi_turn_moves.json` — moves that take multiple turns
- `gen3_type_split.json` — physical/special type classification (Gen 1–3)

---

## 9. Key Design Patterns

### 9.1 GameRegistry Singleton
`core/game_registry.py` — single instance loads all data for one game. Access via `registry.load(game_id)`.

### 9.2 Module-Level Facade
`core/game_logic.py` exports module-level variables (`BOSSES`, `ENCOUNTERS`, etc.). `reload_game()` mutates them in-place so references stay valid.

### 9.3 Generic Aliases
`core/game_data.py` re-exports with unprefixed names. **New code must use** `BOSSES`, `ENCOUNTERS`, `SPECIES_DATA` (not `FRLG_` prefixed).

### 9.4 GenMechanics Singleton
`core/gen_mechanics.py` — `GEN` singleton. Updated on game switch. Battle system reads from this.

### 9.5 Data-Driven Design
All game-specific behavior from JSON data files in `data/{game}/`. No hardcoded game logic.

### 9.6 Run State Persistence
`core/run_state.py` — sidecar `.nuzlocke_state.json` file. Undo stack for mutations.

### 9.7 Version-Exclusive Handling
FR/LG use `fr_only`/`lg_only` suffixes in encounter data. `config.GAME_VERSION` controls filtering via `registry.get_version_include_suffixes()`.

---

## 10. Supported Games

| Game | ID | Gen | Region | Status |
|------|----|-----|--------|--------|
| FireRed / LeafGreen | `frlg` | 3 | Kanto | ✅ Full |
| Emerald | `emerald` | 3 | Hoenn | ✅ Full |
| Crystal | `crystal` | 2 | Johto | ✅ Full |
| Ruby / Sapphire | `rs` | 3 | Hoenn | ⚠️ Data only |
| Diamond / Pearl | `dp` | 4 | Sinnoh | ⚠️ Data only |
| Platinum | `platinum` | 4 | Sinnoh | ⚠️ Data only |
| HeartGold / SoulSilver | `hgss` | 4 | Johto | ⚠️ Data only |
| Black / White | `bw` | 5 | Unova | ⚠️ Data only |
| Black 2 / White 2 | `b2w2` | 5 | Unova | ⚠️ Data only |

---

## 11. Import Conventions

```python
# Data access — use generic aliases from game_data
from core.game_data import BOSSES, ENCOUNTERS, SPECIES_DATA

# Registry — for dynamic data access
from core.game_registry import registry

# Generation mechanics — for gen-aware calculations
from core.gen_mechanics import GEN

# Config — for active game, save paths, version
from config import ACTIVE_GAME, SAVE_PATHS
import config

# Error responses — use api_error helper
from web.helpers import api_error

# Analysis — import specific functions
from analysis.battle.roster import analyze_boss_fight
from analysis.coverage import analyze_team_coverage
```

---

## 12. Common Workflows

### Adding a new analysis feature
1. Add logic in `analysis/` module
2. Add API endpoint in `web/api/` (choose appropriate blueprint file)
3. Add JS handler in `app.js`
4. Ensure works with game switching

### Adding support for a new game
1. Create `data/{game_id}/` with minimum 13 JSON files (7 core + 6 nuzlocke)
2. Add game ID to `config.py` `SAVE_PATHS`
3. Add to `ENABLED_GAMES` in `web/helpers.py`
4. Run `scripts/generate_missing_game_data.py` for stub files
5. Run `scripts/_validate_registry.py`

### Fixing a battle calculation bug
1. Check `analysis/battle/battle_state.py` for damage calc logic
2. Check `GEN` singleton for generation-specific values
3. Check Smogon bridge output (`bridge/smogon_bridge_client.py`)
4. Verify no double-counting of modifiers (ability, item, weather)
5. Run relevant test files

### Switching games at runtime
```python
from core.game_logic import reload_game
reload_game("emerald")  # Updates all module-level data, GEN singleton, clears caches
```
