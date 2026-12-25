# Nuzlocke Helper — Feature Roadmap

## Completed Phases (Summary)

| Phase | Description | Key Deliverables |
|-------|-------------|-----------------|
| 0 | Quick Wins | Dead code removal |
| 1 | Save Parsing | Badges, bag, money from .sav |
| 2 | Static Data Layer | TMs, items, stones, tutors |
| 3 | Core Features | Coverage analyzer, item/TM recs, evolution tracker |
| 4 | Advanced Planning | Run state persistence, gauntlet planner, pivot/sack planner |
| 5 | Polish | Death log, EXP advisor |
| 6 | UX Overhaul | Planner V2 (DFS + chip-first), compact output, VERDICT system |
| 7 | Community Research | Crit survival, immunity pivots, encounter routing |
| 8 | Resource Economics | TM classification, future value engine, TM vs sack trade-offs |
| 9 | Multi-Game Data | Showdown + nuzlocke.data extraction for 9 games |
| 10 | Multi-Game Generalization | Generic aliases, boss enrichment, gen-aware mechanics |
| 11 | Multi-Game E2E | Game switcher UI, Emerald data, PKHeX bridge, doubles |
| 12 | Web Expansion | 9-tab dashboard, gauntlet, catch calc, run state actions |
| 13 | Battle System | Full combat engine, 10 AI scripts, Monte Carlo, 214 move effects |
| 14 | Smart Player AI | 7-level priority, strategy-aware plans |
| 15 | E4 Prep Optimizer | Full pipeline, MC coordinate descent, PokePaste export |
| 16 | ROM Data + Version Toggle | HexManiac bridge, FR/LG diff, version toggle UI |
| 17 | HMA Map Events | Map walker, hidden items, trainer associations, shops |
| 18 | Crystal Support | pret ASM parser, 28 data files, Gen 2 battle mechanics |
| 19 | Dashboard & Data Improvements | Data-driven HM set, matchup heatmap, shop inventories, gen abstraction |
| 20 | Save & State Engine | Gen 4/5 PKHeX, atomic saves, rolling backups, auto-detection |
| 21 | Calculation Accuracy | Crit-aware catch, False Swipe, IV-scenario ranges, Timer Ball |
| 22 | Hardcore Rules | Level cap enforcement, setup sweep detection, tactical move scoring |
| 23 | Weather & Abilities | Auto-weather, defensive immunities, STAB boost abilities |
| 24 | Battle System Polish | Dynamic ability MC, revealed moves, timer ball UI |

---

## Open Work

### DSPRE Bridge — Gen 4 ROM Data Extraction
- [x] `bridge/dspre_bridge.py` — standalone Python reader for DSPRE project folders
- [ ] Test with real DSPRE project folders (Platinum, HGSS)
- [ ] Integrate `dspre_bridge.py` as fallback data source for Gen 4 games
- [ ] DSPRE.Bridge C# project at `repos/DSPRE.Bridge/` (blocked by .NET SDK 10 + legacy Ekona incompatibility)

### Architecture Improvements
- [ ] **Config migration**: Replace module-level mutable globals in `frlg_data.py` with a proper dataclass-based config
- [ ] **Type hints**: Add full type annotations to core modules (enables better IDE support and static analysis)

### Battle System Improvements
- [ ] **Weather terrain**: Full weather system integration (rain, sun, sandstorm, hail) in Monte Carlo
- [ ] **Ability interactions**: Full ability lookup table (all Gen 3-5 abilities with battle effects)
- [ ] **Revealed moves**: Track boss moves seen in MC trials → narrow prediction in subsequent fights

### Live Integration
- [ ] **mGBA bridge**: Real-time memory reading via mGBA Lua scripting (eliminate save-reload cycle)
- [ ] **Pokelink integration**: Connect to existing Pokelink WebSocket for live tracker sync

### Data Quality
- [ ] **TM locations**: Black 2/White 2 TM locations + badge requirements (Black/White done)
- [ ] **Evolution stone locations**: Black 2/White 2 stone locations (Black/White done)
- [ ] **Encounter met IDs**: Non-FRLG encounter→met_location mappings (needed for save parsing)
- [ ] **Gym leader data**: `gym_leaders.json` enrichment for all games (boss badge grouping)
- [ ] `extract_pret_met_locations.py` — MAP_ labels from wild_encounters.json → met_locations.json

### Needs Serebii Scraping or Manual Curation
- [ ] TM locations + badge requirements per game (embedded in map scripts)
- [ ] Item physical locations per game
- [ ] Evolution stone locations per game
- [ ] Black 2/White 2 trainer data (Black/White is read from the ROM by `scripts/pret_gen5.py`)
