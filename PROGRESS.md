# Nuzlocke Helper — Project Progress

> Hardcore Nuzlocke assistant: real-time save analysis, encounter routing, battle planning, team optimization.
> Reads `.sav` files via PKHeX bridge (Gen 2-5), loads game data from curated JSON, runs damage calcs through Smogon bridge.

---

## Architecture Overview

```
Save File (.sav)
  → save_parser.py → PKHeX Bridge (C#, Gen 2-5) or fallback Python parser (Gen 2-3)
  → GameRegistry.load(game_id) → data/{game}/ JSON files
  → pokemon_data.py facade → analysis modules
  → Web UI (Flask + vanilla JS, 9 tabs) or CLI REPL
```

### Key Components
| Layer | Files | Purpose |
|-------|-------|---------|
| **Bridge** | `bridge/pkhex_bridge.py`, `smogon_bridge_client.py` | PKHeX save reading (Gen 2-5), @smogon/calc damage calcs |
| **Core** | `game_registry.py`, `game_logic.py`, `game_data.py` | Game data loading, version handling, encounter logic |
| **Core** | `run_state/`, `save_parser.py`, `save/save_writer.py` | State persistence (atomic), save parsing, rolling backups |
| **Analysis** | `battle/`, `encounter_tracker.py`, `e4_prep.py`, etc. | Battle plans, encounter routing, team optimization |
| **Web** | `web/routes.py`, `static/js/app.js` | 9-tab dashboard, real-time analysis |
| **Scripts** | `scripts/*.py`, `scripts/*.js` | Data extraction from Showdown, pret, PKHeX, HexManiac |

---

## Supported Games

| Game | ID | Gen | Region | Status | Save Parsing |
|------|----|-----|--------|--------|--------------|
| **FireRed / LeafGreen** | `frlg` | 3 | Kanto | Full | PKHeX + Python |
| **Emerald** | `emerald` | 3 | Hoenn | Full | PKHeX |
| **Crystal** | `crystal` | 2 | Johto | Full | PKHeX |
| Ruby / Sapphire | `rs` | 3 | Hoenn | Data only | - |
| **Diamond / Pearl** | `dp` | 4 | Sinnoh | Full (tested with generated saves) | PKHeX Bridge |
| **Platinum** | `platinum` | 4 | Sinnoh | Full (tested with generated saves) | PKHeX Bridge |
| **HeartGold / SoulSilver** | `hgss` | 4 | Johto | Full (tested with generated saves) | PKHeX Bridge |
| Black / White | `bw` | 5 | Unova | Full support | PKHeX Bridge |
| Black 2 / White 2 | `b2w2` | 5 | Unova | Data only | PKHeX Bridge |

### Data Files Per Game
- **Core (7)**: game.json, species.json, moves.json, learnsets.json, evolutions.json, catch_rates.json, growth_rates.json
- **Nuzlocke-specific (6)**: bosses.json, encounters.json, route_progression.json, rival_fights.json, starter_families.json, tm_compat.json
- **Full support extras (12+)**: gauntlets, tms, items, evolution_stones, move_tutors, met_locations, gifts, encounter_met_ids, route_access_requirements, key_item_progression, surf_only_routes, water_encounters, gym_leaders, items_extra

---

## Completed Phases

Phases 0-24 completed. See `TASKS.md` for full summary table. Key milestones:

- **Phase 0-5**: Foundation — save parsing, static data, core features, run state, polish
- **Phase 6-8**: UX overhaul, planner V2, resource economics (TM future value engine)
- **Phase 9-11**: Multi-game — 9 games with data extraction, game switching, PKHeX bridge
- **Phase 12-15**: Web expansion, full battle engine (Monte Carlo + 10 AI scripts), E4 prep optimizer
- **Phase 16-18**: ROM data extraction (HexManiac bridge), Crystal support (Gen 2)
- **Phase 19-20**: Dashboard improvements, save & state engine (Gen 4/5, atomic saves, auto-detection)
- **Phase 21-24**: Calculation accuracy, hardcore rules, weather system, battle polish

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
PKHeX.Bridge.exe <save_path> --met-locations → Location string table (Gen 2-5)
```

---

## External Tools & Repos

| Tool | Location | Purpose |
|------|----------|---------|
| **PKHeX Bridge** | `repos/PKHeX-source/PKHeX.Bridge/` | .NET 10.0 C# save parser |
| **HexManiac Bridge** | `repos/HexManiac.Bridge/` | .NET 6.0 C# ROM data scraper |
| **Smogon Bridge** | `bridge/smogon_bridge.js` | Node.js @smogon/calc wrapper |
| **DSPRE Bridge** | `bridge/dspre_bridge.py` | Python reader for Gen 4 NARC data |
| **damage-calc** | `repos/damage-calc-master/` | Smogon damage calculator |
| **pokemon-showdown** | `repos/pokemon-showdown-master/` | Species/moves/learnset source data |
| **pret decompiles** | `repos/pret/` | pokefirered, pokeemerald, pokeruby, pokeplatinum, pokecrystal |
| **mGBA** | `Emulator/mGBA-0.10.5-win32/` | GBA emulator |

---

## Open Work & Data Gaps

### Data Gaps by Game
| Game | Missing Data |
|------|-------------|
| RS | No gifts (unparseable trades), no items/stones/tutors/gauntlets |
| DP | No pret extraction, no extras |
| Platinum | Has pret trainers/encounters, missing items/stones/tutors/gauntlets |
| HGSS | No pret extraction (71% ASM), no extras |
| BW | Read from the ROM. Missing: White Forest wild Pokemon, roaming Tornadus/Thundurus, move tutors, own AI scripts (Platinum's are used), triple and rotation battles |
| B2W2 | Data only |

### Pending Features (see `TASKS.md` for details)
- DSPRE Bridge testing and integration
- mGBA bridge (real-time memory reading)
- Gen 4/5 TM locations, stone locations, encounter met IDs
- Full ability lookup table for battle system
- Weather terrain integration in Monte Carlo

---

## Project Stats

- **Languages**: Python (backend + scripts), JavaScript (frontend + bridges), C# (PKHeX + HMA bridges)
- **Games supported**: 9 (3 fully featured, 6 data-only)
- **Data files**: 150+ across all games
- **Analysis modules**: 12+ (battle, coverage, encounters, E4 prep, exp, gauntlet, items, etc.)
- **Web tabs**: 9 (Dashboard, Boss Analysis, Route Tracker, Coverage, EXP & Value, Catch Calc, Gauntlet, Items, Graveyard)
- **Phases completed**: 24
