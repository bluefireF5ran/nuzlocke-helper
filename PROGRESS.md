# Nuzlocke Helper — Project Progress

> **Hardcore Nuzlocke assistant**: real-time save analysis, encounter routing, battle planning, team optimization.
> Reads `.sav` files via PKHeX bridge, loads game data from curated JSON, runs damage calcs through Smogon bridge.

---

## Architecture Overview

```
Save File (.sav)
  → save_parser.py → PKHeX Bridge (C#) or fallback Gen 3 Python parser
  → GameRegistry.load(game_id) → data/{game}/ JSON files
  → pokemon_data.py facade → analysis modules
  → Web UI (Flask + vanilla JS) or CLI REPL
```

### Key Components
| Layer | Files | Purpose |
|-------|-------|---------|
| **Bridge** | `bridge/pkhex_bridge.py`, `smogon_bridge.js` | PKHeX save reading, @smogon/calc damage calcs |
| **Core** | `game_registry.py`, `game_logic.py`, `game_data.py` | Game data loading, version handling, encounter logic |
| **Analysis** | `battle/`, `encounter_tracker.py`, `e4_prep.py`, etc. | Battle plans, encounter routing, team optimization |
| **Web** | `web/routes.py`, `static/js/app.js` | 9-tab dashboard, real-time analysis |
| **CLI** | `cli/repl.py`, `formatting.py` | Terminal interface with all commands |
| **Scripts** | `scripts/*.py`, `scripts/*.js` | Data extraction from Showdown, pret, PKHeX, HexManiac |
| **Data** | `data/{game}/` | Per-game JSON files (encounters, bosses, items, etc.) |

---

## Supported Games

| Game | ID | Gen | Region | Status | Data Files | Save Parsing |
|------|----|-----|--------|--------|------------|--------------|
| **FireRed / LeafGreen** | `frlg` | 3 | Kanto | ✅ Full | 25+ | ✅ PKHeX + Python |
| **Emerald** | `emerald` | 3 | Hoenn | ✅ Full | 25+ | ✅ PKHeX |
| **Crystal** | `crystal` | 2 | Johto | ✅ Full | 28 | ✅ PKHeX |
| Ruby / Sapphire | `rs` | 3 | Hoenn | ⚠️ Data only | 17 | ❌ |
| Diamond / Pearl | `dp` | 4 | Sinnoh | ⚠️ Data only | 13 | ❌ |
| Platinum | `platinum` | 4 | Sinnoh | ⚠️ Data only | 18 | ❌ |
| HeartGold / SoulSilver | `hgss` | 4 | Johto | ⚠️ Data only | 13 | ❌ |
| Black / White | `bw` | 5 | Unova | ⚠️ Data only | 13 | ❌ |
| Black 2 / White 2 | `b2w2` | 5 | Unova | ⚠️ Data only | 13 | ❌ |

### Data Files Per Game
- **Core (7)**: game.json, species.json, moves.json, learnsets.json, evolutions.json, catch_rates.json, growth_rates.json
- **Nuzlocke-specific (6)**: bosses.json, encounters.json, route_progression.json, rival_fights.json, starter_families.json, tm_compat.json
- **Full support extras (12+)**: gauntlets, tms, items, evolution_stones, move_tutors, met_locations, gifts, encounter_met_ids, route_access_requirements, key_item_progression, surf_only_routes, water_encounters, gym_leaders, items_extra

---

## Feature Status

### Phase 0 · Quick Cleanup ✅
- [x] Removed dead code (`battle_sim.py`, duplicate data, unused functions)

### Phase 1 · Save Parsing ✅
- [x] Gen 3 binary `.sav` parser (badges, bag, money, party, PC)
- [x] PKHeX Bridge (C# .NET 10.0) — primary parser for Gen 2 + Gen 3
- [x] Gen 2 Crystal support (DVs, no natures/abilities, mGBA RTC-padded saves)
- [x] `/status` command showing badges, money, full inventory

### Phase 2 · Static Data Layer ✅
- [x] TM data (50 TMs per game, locations, badge requirements, renewable flags)
- [x] Key items / battle-relevant held items (by badge availability)
- [x] Evolution stones (per-game sources: shops, NPCs, wild held items)
- [x] Move tutors (per-game: 15 FRLG one-time, 30 Emerald renewable, 3 Crystal Game Corner)

### Phase 3 · Core Features ✅
- [x] **Team Coverage Analyzer** — defensive gaps, uncovered types, double-weaknesses
- [x] **Item Recommendations** — bag-aware, badge-gated, held item suggestions
- [x] **TM & Move Tutor Recommendations** — boss-specific, future-value aware
- [x] **Evolution Tracker** — pending evolutions with stone/TM timing advice

### Phase 4 · Advanced Planning ✅
- [x] **Run State Persistence** — `.nuzlocke_state.json` (used TMs, claimed encounters, collected items, defeated trainers)
- [x] **Trainer Gauntlet Planner** — section analysis between Pokemon Centers
- [x] **Pivot / Sack Planner** — future value rankings, sack recommendations when plans have deaths

### Phase 5 · Polish ✅
- [x] Death log / graveyard display
- [x] EXP advisor — progress to cap, grinding guidance

### Phase 6 · UX Overhaul ✅
- [x] Compact output formatting (strips Smogon calc noise)
- [x] Battle summary with VERDICT system (DEATHLESS / WINNABLE / DANGEROUS)
- [x] Planner V2 — DFS optimal search, chip-first strategy, AI boss ordering, 6-mon limit

### Phase 7 · Community Research ✅
- [x] **Crit Survival Checks** — Gen 3 crit = 2× damage, [CRIT KO] markers
- [x] **Smart Pivot Chains** — immunity-based free switches, `(IMMUNE - free pivot)` annotations
- [x] **Encounter Routing Optimizer** — route scoring by boss matchup, type gaps, BST, Dupes Clause

### Phase 8 · Resource Economics ✅
- [x] TM classification (renewable vs single-use) with future value engine
- [x] Strategic TM recommender (immediate boss need + future value + renewable priority)
- [x] TM vs Sack trade-off evaluator (USE_TM / ACCEPT_SACK / CLOSE_CALL verdicts)
- [x] Web dashboard with resource economics badges and trade-off cards

### Phase 9 · Multi-Game Data Extraction ✅
- [x] Showdown TypeScript → cached JSON → per-game data files (7 core files × 8 games)
- [x] nuzlocke.data-main parser — bosses, encounters, route progression, rival fights (6 files × 8 games)
- [x] TM compatibility extraction from Pokemon-Learnsets-master
- [x] Game registry with validation across all 8 game IDs

### Phase 10 · Multi-Game Generalization ✅
- [x] Generic aliases (BOSSES, ENCOUNTERS, etc.) replacing all FRLG_ prefixes
- [x] Boss data enrichment via pret cross-reference (IVs, held items, trainer items, custom moves)
- [x] Generation-aware mechanics (Gen 4+ physical/special split, bridge generation param)
- [x] Encounter tracker fully generalized (dynamic badge groups, evo families, met location logic)

### Phase 11 · Multi-Game End-to-End ✅
- [x] Graceful degradation (empty state handling, try/except around optional features)
- [x] Game switcher UI (web dropdown + CLI `/game` command + runtime `reload_game()`)
- [x] Emerald full data (12+ extra files: water, gifts, TMs, tutors, items, stones, access reqs)
- [x] PKHeX Bridge integration (C# console app, Python subprocess caller)
- [x] Double battle support (Emerald Tate & Liza — field param, pair lead selection, greedy turns)
- [x] End-to-end validation (FRLG + Emerald save parsing, battle analysis, game switching)

### Phase 12 · Web App Expansion ✅
- [x] **9-tab layout**: Dashboard | Boss Analysis | Route Tracker | Coverage | EXP & Value | Catch Calc | Gauntlet | Items | Graveyard
- [x] Gauntlet planner tab (section dropdown, threats, team fitness)
- [x] Catch calculator tab (species autocomplete, probability tables, status bonuses)
- [x] Run state actions (death recording, route claiming, item collection)
- [x] Mon card enhancements (natures, abilities, held items, IVs)

### Phase 13 · Battle System Overhaul ✅
- [x] Full Gen 3 combat engine (`battle_state.py` — status, weather, stat stages, screens, abilities)
- [x] 10 AI scripts translated from pret assembly (CHECK_BAD_MOVE, CHECK_VIABILITY, TRY_TO_FAINT, etc.)
- [x] Monte Carlo simulator (1000 trials, AI move prediction, damage rolls, crits, status procs)
- [x] 214 move effects + 354 moves extracted from decompile
- [x] Boss AI enrichment (ai_flags, trainer_items, doubles) for FRLG (22) + Emerald (29)
- [x] Web UI: win gauge, death distribution bars, move frequency tags, HP timeline canvas

### Phase 14 · Smart Player AI ✅
- [x] 7-level move priority with smart switching logic
- [x] Monte Carlo uses all player moves (including status)
- [x] Strategy-aware plan generation (status-lead, screen-lead, setup-sweep)

### Phase 15 · E4 Prep Optimizer ✅
- [x] Full pipeline: pool → moveset → conflicts → bridge eval → team → items → MC optimization → upgrade → stress-test
- [x] Greedy 4-move selection maximizing cross-boss coverage
- [x] Shared resource conflict resolution (single-use TMs, one-time tutors)
- [x] MC coordinate descent (200 trials/boss × 5 bosses × 4 candidates/mon)
- [x] Status move variants (Toxic, Thunder Wave, Yawn, Calm Mind, etc.)
- [x] Item assignment (Leftovers → highest HP, type boosters → strongest STAB)
- [x] Final MC stress-test (1000 trials/boss), PokePaste export
- [x] **Validated**: user ran deathless E4 gauntlet with recommended team

### Phase 16 · ROM Data Extraction & Version Toggle ✅
- [x] HexManiac Bridge (C# ROM scraper) — 12 extractors, 13 JSON files per ROM
- [x] FR vs LG diff analysis (5 differing files: encounters, water, gifts, learnsets, trainers)
- [x] Data merge into single `data/frlg/` with `fr_only`/`lg_only` suffixes
- [x] Version toggle UI (FR/LG buttons, per-version encounter filtering, version-specific sprites)

### Phase 17 · HMA Map Event Extraction ✅
- [x] Map walker: 43 banks → 425 maps → events (objects + signposts)
- [x] Hidden items (171), item balls (211), trainer-map associations (432), shops (94)
- [x] Gym leader TM reward detection via continuation script scanning
- [x] Python enrichment: TM sources (38/50), item locations (7) added to data files

### Phase 18 · Pokemon Crystal Support ✅
- [x] pret/pokecrystal ASM parser — species (251), moves (251), learnsets (251), evolutions (113), TMs (57), encounters (114)
- [x] nuzlocke.data-main extraction — bosses (35), encounters (83), route progression (35)
- [x] 28 data files total (full parity with FRLG): game.json, gym_leaders, gauntlets, gifts, items, water_encounters, evolution_stones, move_tutors, key_item_progression, surf_only_routes, route_access_requirements, items_extra
- [x] PKHeX Bridge extended for Gen 2 saves (DVs, no natures, mGBA RTC padding)

### Route Tracker Overhaul (Latest) ✅
- [x] Structured encounter display — grass (🌿) and water (🌊/🎣) shown separately with method badges
- [x] Access requirements — locked routes show 🔒 with missing HM/item names
- [x] Fishing rod encounters — old rod, good rod, super rod species displayed per route
- [x] Surf-only routes gated until surf HM available
- [x] Combined pool for autocomplete (grass + water merged) and dupe detection
- [x] Works for both FRLG and Crystal with version-exclusive water encounter support

### Phase 19 · Dashboard & Data Improvements ✅
**Quick Wins (Batch 1):**
- [x] **Data-driven HM set** — `HM_MOVES` derived from TMS keys, replaces all hardcoded `_HM_MOVES` (Items 1+13)
- [x] **Encounter notes** — `📝 notes` displayed in tracker for routes with strategic notes (Item 9)
- [x] **Trainer info** — dashboard shows Name ♂ · 8 badges · 12:34 · ₽54,000 (Item 10)
- [x] **Game-complete detection** — "🏆 Champion Defeated — Run Complete!" banner (Item 5)
- [x] **Boss team sprites** — boss Pokémon sprites shown in verdict card
- [x] **Matchup heatmap** — party × boss type effectiveness grid with color-coded cells (Item 4)
- [x] **Gauntlet reasoning** — counters (green) and threatened-by (red) under each team score bar (Item 5)

**Medium Features (Batch 2):**
- [x] **Gauntlet PC options** — boxed Pokémon scored and displayed as swap candidates (Item 5.1)
- [x] **Progression chain** — collapsible HM unlock → boss → route access flowchart in tracker tab (Item 6)
- [x] **Shop inventories** — searchable shop data in Items tab: FRLG (16 locations), Crystal (34 locations) (Item 7)
- [x] **Trainer counts** — ⚔N badges on route rows showing trainer count per map (Item 8, FRLG only)
- [x] **Emerald gauntlets** — 10 gauntlet sections created from pret trainer data (villain battle sequences) (Item 12)
- [x] **Crystal encounter notes** — 14 strategic route notes added (Item 11)

**Generation Abstraction (Batch 3):**
- [x] **Generation abstraction layer** — `GenMechanics` singleton (`core/gen_mechanics.py`) with all gen-varying constants and formulas (Item 14)
- [x] **Gen 2 battle mechanics** — sleep 1-7 turns, speed-based crits, DV stat formula, no abilities, 1 spikes layer (Item 2)
- [x] **E4 prep gen-awareness** — stat-match scoring (Atk/SpA × category), ability/nature guards, gen-aware descriptions (Item 3)
- [x] **Battle system wired** — `battle_state.py`, `ai_scripts.py`, `mechanics.py`, `matchup.py`, `planner.py`, `roster.py`, `monte_carlo.py` all use GEN
- [x] **Validated** — GenMechanics tests pass for Gen 2/3/4, smoke tests pass, game switching updates GEN singleton

---

## Data Extraction Pipelines

### Pipeline 1: Showdown → Core Data
```
node scripts/extract_showdown_json.js     → cached JSON from TypeScript
python scripts/extract_showdown_data.py   → data/{game}/ (7 core files × 8 games)
```

### Pipeline 2: nuzlocke.data-main → Nuzlocke Data
```
python scripts/extract_nuzlocke_data.py   → data/{game}/ (6 nuzlocke files × 8 games)
```

### Pipeline 3: pret Decompiles → Rich Data
```
python scripts/extract_pret_data.py       → pret_encounters/trainers/tms/items/gifts for frlg/emerald/rs/platinum
python scripts/extract_pret_crystal.py    → Crystal-specific ASM extraction (251 species, 251 moves)
python scripts/enrich_bosses.py {game}    → Cross-refs bosses with pret trainers (IVs, items, AI flags)
```

### Pipeline 4: HexManiac Bridge → ROM Scraping
```
HexManiac.Bridge.exe <rom> --all          → 13 JSON files directly from GBA ROM
python scripts/enrich_from_hma.py         → Adds map item/trainer sources to tms.json + items.json
python scripts/merge_rom_data.py          → Merges FR + LG data with version-exclusive suffixes
```

### Pipeline 5: PKHeX Bridge → Save Parsing
```
PKHeX.Bridge.exe <save_path>              → JSON (party, PC, badges, bag, trainer, met locations)
PKHeX.Bridge.exe <save_path> --met-locations → Location string table
```

---

## External Tools & Repos

| Tool | Location | Purpose |
|------|----------|---------|
| **PKHeX Bridge** | `repos/PKHeX-source/PKHeX.Bridge/` | .NET 10.0 C# save parser |
| **HexManiac Bridge** | `repos/HexManiac.Bridge/` | .NET 6.0 C# ROM data scraper |
| **Smogon Bridge** | `bridge/smogon_bridge.js` | Node.js @smogon/calc wrapper |
| **damage-calc** | `repos/damage-calc-master/` | Smogon damage calculator |
| **pokemon-showdown** | `repos/pokemon-showdown-master/` | Species/moves/learnset source data |
| **pret decompiles** | `repos/pret/` | pokefirered, pokeemerald, pokeruby, pokeplatinum, pokecrystal |
| **nuzlocke.data-main** | `data/nuzlocke.data-main/` | Boss teams + route encounter pools |
| **PKHeX** | `tools/PKHeX/` | Official save editor |
| **mGBA** | `Emulator/mGBA-0.10.5-win32/` | GBA emulator |

---

## Known Limitations & Pending Work

### Deferred Features
- [ ] Crit multiplier: Gen 2–5 = 2×, Gen 6+ = 1.5× (currently hardcoded 2×)
- [ ] Speed tier overlay in boss analysis tab
- [ ] Pre-boss readiness checklist on dashboard
- [ ] TM locations + badge requirements for non-FRLG/Emerald/Crystal games (embedded in map scripts)
- [ ] Save parsing for Gen 4/5 (consider PKHeX bridge extension)
- [ ] Gen 5 trainer data (no pret decomp — would need Serebii scraping)
- [ ] `encounters_extra.json` for Crystal (strategic notes per route — ✅ basic notes added, could expand)
- [x] `gauntlets.json` for Emerald (10 villain battle sequences from pret data)
- [ ] Emerald route-trainer gauntlets (regular trainers lack location data in pret IDs)
- [ ] Python HMA bridge wrapper (`bridge/hma_bridge.py`)
- [ ] Move tutor learnset extraction (`extract_pret_tutors.py`)

### Data Gaps by Game
| Game | Missing Data |
|------|-------------|
| RS | No gifts (unparseable trades), no items/stones/tutors/gauntlets |
| DP | No pret extraction, no extras |
| Platinum | Has pret trainers/encounters, missing items/stones/tutors/gauntlets |
| HGSS | No pret extraction (71% ASM), no extras |
| BW / B2W2 | No pret decomp exists, data-only |

---

## Project Stats

- **Languages**: Python (backend + scripts), JavaScript (frontend + bridges), C# (PKHeX + HMA bridges)
- **Games supported**: 9 (3 fully featured, 6 data-only)
- **Data files**: 150+ across all games
- **Analysis modules**: 12+ (battle, coverage, encounters, E4 prep, exp, gauntlet, items, etc.)
- **Web tabs**: 9 (Dashboard, Boss Analysis, Route Tracker, Coverage, EXP & Value, Catch Calc, Gauntlet, Items, Graveyard)
- **Phases completed**: 18 + ongoing improvements
