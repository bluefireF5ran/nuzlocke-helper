# Getting Started — Nuzlocke Helper

## Prerequisites

| Requirement | Version | Purpose |
|-------------|---------|---------|
| Python 3 | 3.10+ | Main application |
| Flask | 2.0+ | Web dashboard (`pip install flask`) |
| Node.js | 18+ | Smogon damage calculation bridge |
| @smogon/calc | latest | Damage formula engine (`npm install @smogon/calc`) |
| .NET | 10.0 | PKHeX save file bridge (optional) |
| PKHeX | latest | Save parsing C# library (in `repos/`) |

**Minimum for web dashboard**: Python 3.10+ and Flask. The app degrades gracefully without bridge tools.

## Installation

### 1. Python Dependencies

```bash
cd Nuzlocke_Helper
pip install flask
```

That's the only Python dependency. Everything else is stdlib.

### 2. Smogon Bridge (Damage Calculations)

Required for: battle analysis, boss plans, matchup data, E4 prep.

```bash
cd Nuzlocke_Helper/bridge
npm install @smogon/calc
```

The bridge is called via `node smogon_bridge.js` from Python. Results are cached in `data/{game}/cache/`.

### 3. PKHeX Bridge (Save File Parsing)

Required for: reading `.sav` files to get party, PC, bag, badges.

The PKHeX bridge is a C# console app in `repos/`. It requires .NET 10.0 SDK:

```bash
cd repos/PKHeX
dotnet build
```

**Fallback**: If the PKHeX bridge is unavailable, the app falls back to:
- Python Gen 3 parser (`core/save/gen3.py`) for FRLG/Emerald/RSE
- Python Gen 2 parser (`core/save/gen2.py`) for Crystal

### 4. Save File Configuration

Edit `config.py` to point to your save files:

```python
SAVE_PATHS = {
    "frlg": "../Emulator/ROMs/Pokemon - FireRed Version (USA).sav",
    "emerald": "../Emulator/ROMs/Pokemon - Emerald Version (USA, Europe).sav",
    "crystal": "../Emulator/ROMs/Pokemon - Crystal Version (USA, Europe) (Rev A).sav",
}
```

Paths are relative to the `Nuzlocke_Helper/` directory.

## Running

### Web Dashboard (Default)

```bash
cd Nuzlocke_Helper
python3 app.py
```

Opens on `http://localhost:5000`. The dashboard has 9 tabs:

| Tab | Content |
|-----|---------|
| Dashboard | Party, PC, badges, current boss, readiness checklist |
| Boss Analysis | Battle plans, matchup heatmap, TM recommendations |
| Boss Tiers | Pre-computed tier list for every species vs each boss |
| Tracker | Route encounter status, routing suggestions |
| Coverage | Team type coverage analysis |
| E4 Prep | Elite Four team optimizer |
| Items | Held item recommendations, evolution stones |
| EXP | Level cap progress analysis |
| Value | Future value of each team member across remaining bosses |

### CLI REPL

```bash
cd Nuzlocke_Helper
python3 app.py --cli
```

Commands: `status`, `team`, `pc`, `boss`, `plan`, `coverage`, `tracker`, `items`, `exp`, `value`, `reload`, `help`.

### Test Suite

```bash
cd Nuzlocke_Helper
python3 -m pytest tests/ -x
```

See `docs/TESTING.md` for details.

## Project Structure

```
Nuzlocke_Helper/
├── app.py                  # Entry point (web or CLI)
├── config.py               # Active game, save paths, version
├── requirements.txt        # Python dependencies (just flask)
├── CLAUDE.md               # AI-optimized project context
├── core/                   # Core data layer
│   ├── game_registry.py    # Singleton: loads all game data
│   ├── game_data.py        # Module-level aliases (BOSSES, ENCOUNTERS...)
│   ├── game_logic.py       # reload_game(), boss resolution
│   ├── gen_mechanics.py    # GEN singleton: gen-varying constants
│   ├── run_state.py        # Nuzlocke state persistence
│   ├── mechanics.py        # Pure battle math functions
│   ├── pokemon_data.py     # Legacy tuple-format re-exports
│   ├── save_parser.py      # Routes to PKHeX or Python parser
│   ├── data_loader.py      # JSON file loader with cache
│   ├── trainers.py         # Trainer data loading
│   └── save/               # Python save parsers (gen2, gen3)
├── analysis/               # Analysis & planning layer
│   ├── battle/             # Battle engine package
│   │   ├── battle_state.py # Full battle state tracker
│   │   ├── planner.py      # DFS optimal plan search
│   │   ├── monte_carlo.py  # Stochastic battle simulation
│   │   ├── player_ai.py    # Player move selection AI
│   │   ├── ai_scripts.py   # pret AI script translations
│   │   ├── matchup.py      # Matchup evaluation & damage
│   │   ├── roster.py       # Boss fight orchestration
│   │   └── simulator.py    # Unified BattleSimulator
│   ├── encounter_evaluator.py  # Deep encounter scoring
│   ├── encounter_tracker.py    # Route encounter tracking
│   ├── coverage.py         # Type coverage analysis
│   ├── e4_prep.py          # E4 team builder
│   ├── gauntlet.py         # Route section threat analysis
│   ├── readiness.py        # Pre-boss readiness checklist
│   ├── recommender.py      # Item/TM recommendations
│   ├── capture_helper.py   # Catch probability
│   ├── exp_advisor.py      # EXP progress analysis
│   ├── moveset_utils.py    # Shared moveset scoring
│   ├── pivot_sack.py       # Future value & sack analysis
│   └── types.py            # TypedDict definitions
├── bridge/                 # External tool bridges
│   ├── smogon_bridge_client.py  # Python caller
│   ├── smogon_bridge.js         # Node.js @smogon/calc wrapper
│   └── pkhex_bridge.py          # PKHeX C# bridge caller
├── web/                    # Flask web layer
│   ├── routes.py           # App factory, blueprint registration
│   ├── helpers.py          # Shared utilities
│   ├── api/                # 6 API blueprint files
│   ├── templates/          # index.html (single-page)
│   └── static/             # CSS + JS (app.js)
├── cli/                    # CLI REPL
│   └── repl.py
├── data/                   # Game data (JSON files)
│   ├── emerald/            # 25+ JSON files
│   ├── frlg/               # 30+ JSON files
│   ├── crystal/            # 25+ JSON files
│   ├── rs/                 # Ruby/Sapphire data
│   ├── rse/                # RSE shared data
│   └── shared/             # Cross-gen reference data
├── scripts/                # Data extraction & validation scripts
├── tests/                  # pytest test suite
└── docs/                   # Documentation
    ├── ARCHITECTURE.md     # Full system architecture
    ├── API_REFERENCE.md    # All API endpoints
    ├── DATA_FORMAT.md      # JSON data file schemas
    ├── TESTING.md          # Test conventions
    └── GETTING_STARTED.md  # This file
```

## Game Data Setup

Each supported game needs a directory under `data/` with JSON files. The minimum required files are:

**Core (7 files)**:
1. `game.json` — Game identity and configuration
2. `species.json` — Pokemon base stats, types, abilities
3. `moves.json` — Move data (type, power, accuracy, category)
4. `bosses.json` — Boss/trainer teams with level caps
5. `encounters.json` — Wild encounter pools per route
6. `learnsets.json` — Level-up move learnsets
7. `evolutions.json` — Evolution chains

**Nuzlocke (6 files)**:
1. `route_progression.json` — Boss → route mapping
2. `key_item_progression.json` — HM/item unlock order
3. `route_access_requirements.json` — Route access gates
4. `tms.json` — TM/HM data
5. `items.json` — Held item data
6. `water_encounters.json` — Fishing/surfing encounters

See `docs/DATA_FORMAT.md` for complete schemas of all 30+ files.

## Adding a New Game

1. Create `data/{game_id}/` with JSON files (start with the 13 minimum)
2. Add game ID to `config.py` `SAVE_PATHS`
3. Add to `_ENABLED_GAMES` in `web/routes.py`
4. Run `scripts/generate_missing_game_data.py` to create stub files
5. Run `scripts/_validate_registry.py` to verify data integrity
6. Test: `python3 -c "from core.game_registry import GameRegistry; r = GameRegistry(); r.load('new_game')"`

## Troubleshooting

### "No module named 'flask'"
```bash
pip install flask
```

### "Smogon bridge error" / damage calcs not working
```bash
cd Nuzlocke_Helper/bridge
npm install @smogon/calc
```

### "PKHeX bridge error" / save file not parsing
- Ensure .NET 10.0 SDK is installed
- Build the PKHeX bridge: `cd repos/PKHeX && dotnet build`
- The Python fallback parser will be used automatically if the bridge is unavailable

### "No save file found"
- Check `config.py` SAVE_PATHS matches your save file location
- Paths are relative to `Nuzlocke_Helper/`

### "No boss data" / empty dashboard
- Ensure the correct game is loaded (check `config.py` ACTIVE_GAME)
- Verify `data/{game_id}/bosses.json` exists and is valid JSON

### Web UI not updating after save
- Click the reload button in the dashboard, or
- Call `POST /api/reload` to force a refresh
- The CLI REPL has auto-detection via `SaveWatcher` (polls every 2 seconds)

## Documentation Index

| File | Content |
|------|---------|
| `CLAUDE.md` | AI-optimized project context (dense, actionable) |
| `docs/ARCHITECTURE.md` | Full system architecture, all layers, design patterns |
| `docs/API_REFERENCE.md` | All ~25 API endpoints with params and response schemas |
| `docs/DATA_FORMAT.md` | All 30+ JSON data file schemas |
| `docs/TESTING.md` | Test conventions, patterns, and writing guide |
| `docs/GETTING_STARTED.md` | This file — setup, run, troubleshoot |
| `TASKS.md` | Feature roadmap (phases 0-7) |
| `PROGRESS.md` | Current status, supported games, data gaps |
| `.clinerules` | Cline-specific project rules |
