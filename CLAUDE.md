# CLAUDE.md — AI Context for Nuzlocke Helper

> This file provides dense, actionable context for AI coding assistants working on this project.
> For full details see `docs/ARCHITECTURE.md`, `docs/API_REFERENCE.md`, `docs/DATA_FORMAT.md`.

## Quick Start

```bash
cd Nuzlocke_Helper
python3 app.py              # Web dashboard on :5000
python3 app.py --cli        # CLI REPL
python3 -m pytest tests/ -x # Run tests
```

**Dependencies**: `flask>=2.0` (only Python dependency). Node.js + `@smogon/calc` for damage bridge. .NET 10.0 for PKHeX bridge.

## Architecture in 30 Seconds

```
Save File (.sav) → PKHeX Bridge (C#) → core/save_parser.py → state dict
JSON Data Files  → core/data_loader.py → GameRegistry singleton
                                                    ↓
State + Data → analysis/ (battle plans, coverage, E4 prep, encounters)
                                                    ↓
Flask Web API (6 blueprints) → vanilla JS dashboard (9 tabs)
```

## Critical Singletons & Imports

```python
# ALWAYS use these — never import game-specific modules directly
from core.game_data import BOSSES, ENCOUNTERS, SPECIES_DATA, MOVE_DATA, TYPE_CHART
from core.game_registry import registry          # GameRegistry singleton
from core.gen_mechanics import GEN               # Generation-varying battle constants
from config import ACTIVE_GAME, SAVE_PATHS       # Runtime configuration
```

## Module Map

| Layer | Path | Purpose |
|-------|------|---------|
| Config | `config.py` | Active game, save paths, version control |
| Core | `core/game_registry.py` | Singleton: loads all data for a game ID |
| Core | `core/game_data.py` | Module-level aliases (BOSSES, ENCOUNTERS, etc.) |
| Core | `core/game_logic.py` | reload_game(), boss resolution, route access |
| Core | `core/gen_mechanics.py` | GEN singleton: gen-varying battle constants |
| Core | `core/run_state.py` | Nuzlocke state: TMs, deaths, encounters, undo |
| Core | `core/mechanics.py` | Pure functions: effectiveness, stats, damage |
| Core | `core/save_parser.py` | Routes to PKHeX bridge or Python gen2/gen3 |
| Analysis | `analysis/battle/` | Battle engine: state, planner, Monte Carlo, AI |
| Analysis | `analysis/encounter_evaluator.py` | Deep bridge-backed encounter scoring |
| Analysis | `analysis/encounter_tracker.py` | Route encounter tracking |
| Analysis | `analysis/e4_prep.py` | E4 team builder with moveset optimization |
| Analysis | `analysis/coverage.py` | Type coverage analysis |
| Analysis | `analysis/recommender.py` | Item/TM recommendations |
| Analysis | `analysis/capture_helper.py` | Catch probability calculations |
| Bridge | `bridge/smogon_bridge_client.py` | Node.js @smogon/calc wrapper |
| Bridge | `bridge/pkhex_bridge.py` | C# PKHeX save parser wrapper |
| Web | `web/api/dashboard.py` | `/`, `/api/dashboard`, `/api/export_report` |
| Web | `web/api/boss.py` | `/api/boss_analysis`, `/api/bosses`, `/api/boss_tiers` |
| Web | `web/api/tracker.py` | `/api/tracker`, `/api/progression`, `/api/best_encounters` |
| Web | `web/api/analysis.py` | `/api/coverage`, `/api/e4_prep`, `/api/boss_prep_stream` (SSE) |
| Web | `web/api/items.py` | `/api/items`, `/api/catch` |
| Web | `web/api/state.py` | `/api/games`, `/api/switch_game`, `/api/death`, `/api/undo` |
| Web | `web/helpers.py` | `api_error()`, `load_state_full()`, `enrich_mon()` |

## Data Locations

- **Game data**: `data/{game_id}/` — 25+ JSON files per game
- **Shared data**: `data/shared/` — type chart, move effects, abilities, natures
- **Run state**: Sidecar `.nuzlocke_state.json` next to the `.sav` file
- **Sprites**: `sprites/` directory (PNG files named by lowercase species)
- **Save files**: `Emulator/ROMs/` (configured in `config.py` SAVE_PATHS)

## Supported Games

| Game ID | Name | Gen | Status |
|---------|------|-----|--------|
| `frlg` | FireRed/LeafGreen | 3 | Full support + version exclusives |
| `emerald` | Emerald | 3 | Full support |
| `crystal` | Crystal | 2 | Full support (gen2 save parser) |
| `rs` | Ruby/Sapphire | 3 | Data only |
| `rse` | RSE shared | 3 | Shared data |
| `dp`, `platinum`, `hgss`, `bw`, `b2w2` | Gen 4-5 | 4-5 | Data only |

## Key Patterns to Follow

1. **Data-driven**: All game-specific behavior comes from JSON files. No hardcoded game logic.
2. **Generic aliases**: Use `BOSSES`, `ENCOUNTERS`, `SPECIES_DATA` — never `FRLG_BOSSES` etc.
3. **GEN singleton**: Use `GEN.abilities_enabled`, `GEN.crit_damage_mult` etc. for gen-aware mechanics.
4. **Game switching**: All features must work after `reload_game()`. Module-level dicts are mutated in-place.
5. **Graceful degradation**: Wrap optional features in try/except for games without full data.
6. **Error responses**: Always use `api_error()` from `web/helpers.py`.

## Common Tasks

### Add a new analysis feature
1. Add logic in `analysis/` module
2. Add API endpoint in `web/api/` (pick the right blueprint file)
3. Add JS handler in `web/static/js/app.js`
4. Test with multiple games

### Add a new API endpoint
1. Choose the right blueprint file in `web/api/`
2. Use `load_state_full()` to get state, run_state, boss data
3. Use `api_error()` for error responses
4. Enrich Pokemon with `enrich_mon()` and `species_to_sprite()`

### Fix a battle calculation bug
1. Check `analysis/battle/battle_state.py` for damage calc logic
2. Check `GEN` singleton for generation-specific values
3. Check `bridge/smogon_bridge_client.py` for bridge output
4. Verify no double-counting of modifiers (ability, item, weather)

### Add support for a new game
1. Create `data/{game_id}/` with JSON files (see `docs/DATA_FORMAT.md`)
2. Add to `config.py` SAVE_PATHS
3. Add to `_ENABLED_GAMES` in `web/routes.py`
4. Validate with `scripts/_validate_registry.py`

## Generation Differences

| Feature | Gen 2 | Gen 3 | Gen 4-5 |
|---------|-------|-------|---------|
| Abilities | No | Yes | Yes |
| Natures | No | Yes | Yes |
| Phys/Special split | By type | By type | Per-move |
| Crit rate | Speed-based | Fixed base | Fixed base |
| DVs vs IVs | DVs (0-15) | IVs (0-31) | IVs (0-31) |
| Sleep turns | 1-7 | 2-4 | 2-4 |

## File Naming Conventions

- Python: `snake_case.py`
- JSON data: `snake_case.json`
- Constants: `UPPER_SNAKE_CASE`
- Private helpers: `_leading_underscore`
- API endpoints: `/api/{resource}`
- Game IDs: lowercase (`frlg`, `emerald`, `crystal`)

## Documentation Index

| File | Content |
|------|---------|
| `docs/ARCHITECTURE.md` | Full system architecture, all layers, design patterns |
| `docs/API_REFERENCE.md` | All ~25 API endpoints with params and response schemas |
| `docs/DATA_FORMAT.md` | All 30+ JSON data file schemas |
| `TASKS.md` | Feature roadmap (phases 0-7) |
| `PROGRESS.md` | Current status, supported games, data gaps |
| `.clinerules` | Cline-specific project rules |
