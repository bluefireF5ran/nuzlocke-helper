# CLAUDE.md — Nuzlocke Helper

> Dense, actionable context for AI coding assistants.
> Full details: `docs/ARCHITECTURE.md`, `docs/API_REFERENCE.md`, `docs/DATA_FORMAT.md`.

## Quick Start

```bash
python app.py              # Web dashboard on :5000
python app.py --cli        # CLI REPL
python -m pytest tests/ -x # Run tests
```

## Architecture

```
Save File (.sav) → PKHeX Bridge (C#, Gen 2-5) → core/save_parser.py → state dict
JSON Data Files  → core/data_loader.py → GameRegistry singleton
                                                    ↓
State + Data → analysis/ (battle plans, coverage, E4 prep, encounters)
                                                    ↓
Flask Web API (6 blueprints) → vanilla JS dashboard (9 tabs)
```

## Critical Imports

```python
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
| Core | `core/run_state/` | Nuzlocke state: TMs, deaths, encounters, undo, auto-detection |
| Core | `core/save_parser.py` | Routes to PKHeX bridge (Gen 2-5) or Python gen2/gen3 fallback |
| Core | `core/save/save_writer.py` | Save injection with rolling backups |
| Analysis | `analysis/battle/` | Battle engine: state, planner, Monte Carlo, AI |
| Analysis | `analysis/e4_prep.py` | E4 team builder with moveset optimization |
| Analysis | `analysis/encounter_tracker.py` | Route encounter tracking |
| Bridge | `bridge/pkhex_bridge.py` | C# PKHeX save parser (Gen 2-5) |
| Bridge | `bridge/smogon_bridge_client.py` | Node.js @smogon/calc wrapper |
| Web | `web/api/` | 6 blueprints: dashboard, boss, tracker, analysis, items, state |

## Key Patterns

1. **Data-driven**: All game-specific behavior from JSON files. No hardcoded game logic.
2. **Generic aliases**: Use `BOSSES`, `ENCOUNTERS`, `SPECIES_DATA` — never `FRLG_BOSSES` etc.
3. **GEN singleton**: `GEN.abilities_enabled`, `GEN.crit_damage_mult` for gen-aware mechanics.
4. **Game switching**: All features must work after `reload_game()`. Module-level dicts mutated in-place.
5. **Graceful degradation**: Wrap optional features in try/except for games without full data.
6. **Error responses**: Always use `api_error()` from `web/helpers.py`.
7. **Atomic state writes**: `save_state()` writes temp + `os.replace()`. `load_state()` recovers from `.bak`.
8. **Save backups**: `backup_save()` creates rolling `.sav.bak` before any injection.

## Common Tasks

### Add a new analysis feature
1. Add logic in `analysis/` module
2. Add API endpoint in `web/api/` (pick the right blueprint)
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
3. Add to `_ENABLED_GAMES` in `web/helpers.py`
4. Validate with `scripts/_validate_registry.py`

The simulations run in helper processes (`analysis/battle/monte_carlo/pool.py`, `config.SIMULATION_WORKERS`);
each chunk of trials has its own seed, so the result is the same with any number of them.

## Supported Games

| Game ID | Name | Gen | Status |
|---------|------|-----|--------|
| `frlg` | FireRed/LeafGreen | 3 | Full support + version exclusives |
| `emerald` | Emerald | 3 | Full support |
| `crystal` | Crystal | 2 | Full support (gen2 save parser) |
| `rs` | Ruby/Sapphire | 3 | Data only |
| `platinum` | Platinum | 4 | Full support (PKHeX save parsing) |
| `hgss` | HeartGold/SoulSilver | 4 | Full support + version exclusives (PKHeX save parsing) |
| `dp` | Diamond/Pearl | 4 | Full support + version exclusives (PKHeX save parsing) |
| `bw` | Black/White | 5 | Full support + version exclusives (PKHeX save parsing); the enemy AI is Platinum's |
| `b2w2` | Black 2/White 2 | 5 | Data only + PKHeX save parsing |

## Generation Differences

| Feature | Gen 2 | Gen 3 | Gen 4-5 |
|---------|-------|-------|---------|
| Abilities | No | Yes | Yes |
| Natures | No | Yes | Yes |
| Phys/Special split | By type | By type | Per-move |
| Crit rate | Speed-based | Fixed base | Fixed base |
| DVs vs IVs | DVs (0-15) | IVs (0-31) | IVs (0-31) |
| Sleep turns | 1-7 | 2-4 | 2-4 (Gen 5: 1-3, starts again on switching out) |

## Documentation

| File | Content |
|------|---------|
| `docs/ARCHITECTURE.md` | Full system architecture, all layers, design patterns |
| `docs/API_REFERENCE.md` | All ~25 API endpoints with params and response schemas |
| `docs/DATA_FORMAT.md` | All 30+ JSON data file schemas |
| `PROGRESS.md` | Current status, supported games, data gaps |
| `TASKS.md` | Feature roadmap with remaining work |
| `plans/ROADMAP.md` | 8-sprint decision-utility roadmap |
