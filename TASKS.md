# Nuzlocke Helper — Feature Roadmap

## Phase 0 · Quick Wins
- [x] Delete `analysis/battle_sim.py` (dead code — unused alternative to Smogon bridge)
- [x] Remove duplicate `Lovely Kiss` entry in `pokemon_data.py`
- [x] Remove unused functions: `get_defensive_weaknesses()`, `apply_ability_atk_mod()`, `apply_intimidate()`

## Phase 1 · Save Parsing Expansion (Foundation)
Everything below depends on reading more data from the `.sav` file.
- [x] Parse **badges** from save section 0/2 (event flag byte)
- [x] Parse **bag/inventory** from save section 1 (item IDs + encrypted quantities)
- [x] Parse **money** from save section 1 (encrypted with security key)
- [x] Add `/status` REPL command showing badges, money, and full inventory

## Phase 2 · Static Data Layer
FRLG-specific data needed for recommendations.
- [x] **TM data** — All 50 TMs: move taught, location, badge requirement
- [x] **Key item locations** — 29 battle-relevant held items (type boosters, Leftovers, Choice Band, etc.) by badge availability
- [x] **Evolution stones** — 6 stones with locations and all FRLG-obtainable evolution targets
- [x] **Move tutor data** — 15 FRLG move tutors: location, move taught, all one-time

## Phase 3 · Core Features
### Team Coverage Analyzer
- [x] Compute team's combined defensive type coverage (weaknesses, resistances, immunities)
- [x] Flag uncovered types ("nobody resists Water") and double-weaknesses
- [x] `/coverage` REPL command showing team defensive profile
- [x] Integrate coverage warnings into `/next` and `/boss` output

### Item Recommendations
- [x] Cross-reference bag contents vs available uncollected items (by badge count)
- [x] Recommend useful items not yet picked up
- [x] `/items` REPL command showing recommendations

### TM & Move Tutor Recommendations
Constraints: only recommend when (1) it turns a risky boss fight into a safe one, or (2) for E4+ gauntlet.
- [x] During `/boss` or `/next`, if a mon would go from risky→safe with a TM move, suggest the TM
- [x] Track used TMs in run state (single-use) — deferred to Phase 4 run state
- [ ] During E4+ analysis, recommend optimal TM/tutor allocation across the team — deferred to Phase 4
- [x] Show TM/tutor suggestions in boss analysis output

### Evolution Tracker
- [x] Check party for pending evolutions (level, stone, trade)
- [x] Flag "Eevee has a Thunder Stone available" type recommendations
- [x] Integrate into `/team` display

## Phase 4 · Advanced Planning
### Run State Persistence
A `.nuzlocke_state.json` file tracking:
- [x] Used TMs (single-use tracking)
- [x] Claimed encounters per route
- [x] Collected items (for "uncollected" recommendations)
- [x] Defeated trainers (for gauntlet tracking)
- [x] Auto-save on each `/reload`

### Trainer Gauntlet Planner
Section planner between Pokemon Centers.
- [x] Data: trainer teams per route section (between heal points)
- [x] Given current team + HP state, recommend best team for the section
- [x] Flag threats that need specific answers
- [x] `/gauntlet ROUTE` REPL command

### Pivot / Sack Planner
- [x] Compute "future value" of each mon based on upcoming boss matchups
- [x] `/value` REPL command showing future value rankings
- [x] During boss analysis, if a fight requires sacrificing a mon:
  - Identify which mon is the best sack (least future value)
  - Show sack analysis with warnings when high-value mons are being sacrificed
  - Integrated into `/next` and `/boss` output (auto-shown when plan has deaths)

## Phase 5 · Polish (Later)
- [x] Death log / graveyard display (enhanced with types, met location, memorial-style output)
- [x] EXP advisor — `/exp` shows EXP to next level, EXP to cap, grinding guidance
- [ ] Web UI (if CLI becomes limiting)

## Phase 6 · UX Overhaul & Planner V2
### Output Compaction
- [x] Shorten Smogon calc descriptions — strip Lvl/EV/IV noise, show `Mon Move → Target: Verdict (range%)`
- [x] Battle Summary at top — VERDICT (DEATHLESS/WINNABLE/DANGEROUS), WATCH OUT threats, QUICK PLAN
- [x] YOUR TEAM hidden by default — `-team` flag to show
- [x] SPEED TIERS hidden by default — `-st` flag to show (filters to roster + boss only)
- [x] Concise plan steps — `Mon vs Boss [RISK]: HP range` with `→`/`←` calc lines
- [x] Roster display — 6 mons + 2 ALTs, safe/risky counts, [PC] SWAP IN tags, no DROP list

### Planner V2 (DFS + Chip-First)
- [x] DFS optimal search across all available mons (party + PC)
- [x] 6-mon-per-plan limit enforcement
- [x] Chip-first strategy — current mon chips boss safely, then switch to finisher
- [x] AI boss ordering (`_ai_next_boss`) based on type advantage
- [x] Greedy + DFS deduplication, top 5 plans returned
- [x] Champion: 2→1 deaths (remaining death = genuine team weakness vs Exeggutor)

## Phase 7 · Community Research Improvements
Based on Nuzlocke community research (NuzlockeU, Reddit wiki, pChal strategies).

### Crit Survival Checks
- [x] Post-processing `_annotate_plans()` — walks all plan steps to flag crit KOs
- [x] Gen 3 crit = 2x damage. Flag steps where crit kills but normal hit doesn't
- [x] Plan-level `has_crit_risk` flag for verdict/safety label changes
- [x] Formatting: "CRIT RISK" safety label, [CRIT KO] step markers, crit-aware verdict

### Smart Pivot Chains (Immunity Pivots)
- [x] `_is_immune_to_boss()` helper — checks if all boss moves do 0 damage
- [x] DFS: immune candidates sorted first within safe handlers
- [x] Greedy simulator: immune pivots preferred over HP-based selection
- [x] `_annotate_plans()` sets `immune_pivot` flag on switch steps
- [x] Formatting: "(IMMUNE - free pivot)" on immune switch steps

### Encounter Routing Optimizer
- [x] `_build_evo_families()` — traces LEVEL_EVOLUTIONS to group species by base form
- [x] `suggest_route_order()` — scores open routes by boss type advantage, team gaps, BST
- [x] Dupes Clause filtering — excludes species whose family is already owned
- [x] `format_route_suggestions()` — PRIORITY/FILLER/DUPED categorization
- [x] `/route` REPL command wired into nuzlocke_app.py

## Phase 8 · Resource Economics & Enhanced Planning

### TM Classification (Renewable vs Single-Use)
- [x] Added `"renewable": True/False` field to all 50 TMs in `FRLG_TMS`
- [x] 10 renewable TMs (Game Corner + Dept Store): Ice Beam, Hyper Beam, Light Screen, Safeguard, Iron Tail, Thunderbolt, Shadow Ball, Brick Break, Reflect, Flamethrower, Secret Power
- [x] 40 single-use TMs (overworld/gym/NPC gifts)

### TM Future Value Engine
- [x] `compute_tm_future_value()` — scores each available TM across ALL remaining bosses
- [x] Per-boss breakdown: type effectiveness × team learnability × ace weighting
- [x] Coverage gap bonus (+0.5) when mon has no existing SE coverage for boss mon
- [x] Recommendation tiers: RENEWABLE / USE_NOW / SAVE / LOW_VALUE
- [x] Peak boss identification (which future boss benefits most from this TM)

### Strategic TM Recommender
- [x] `recommend_tms_strategic()` — enhanced wrapper combining immediate boss recs + future value
- [x] Enriches each recommendation with renewable status, future value, recommendation tier, peak boss
- [x] Sort priority: renewable/USE_NOW first, SAVE last

### TM vs Sack Trade-off Evaluator
- [x] `evaluate_tm_vs_sack()` — compares TM future value vs sacked mon's future value
- [x] Deducts current-boss TM value (consumed portion) from remaining future value
- [x] Verdicts: USE_TM (margin > 3), ACCEPT_SACK (margin < -3), CLOSE_CALL (within ±3)

### Resource Trade-off Integration
- [x] `analyze_resource_tradeoffs()` in pivot_sack.py — when plans have deaths, auto-check TM options
- [x] For each dead mon in top plans: evaluate all recommended TMs as potential alternatives
- [x] Best advice generation: prioritizes renewable TMs, then USE_TM verdicts, then ACCEPT_SACK
- [x] Web API: `/api/boss_analysis` now returns `tm_future_values` and `resource_tradeoffs`

### Web Dashboard — Resource Economics UI
- [x] TM recommendations enhanced with resource economics badges (RENEWABLE, USE NOW, SAVE, LOW VALUE)
- [x] Future value scores shown for single-use TMs
- [x] Resource trade-off cards: shown when plans have deaths, displaying sack vs TM decisions
- [x] Trade-off verdicts with color-coded styling (USE TM / ACCEPT SACK / CLOSE CALL)

---

## Phase 9 · Multi-Game Data Extraction
Extend the app from FRLG-only to 8 supported games.

### Core Data Extraction (Showdown)
- [x] `scripts/extract_showdown_json.js` — Node.js parser: Showdown TypeScript → cached JSON
- [x] `scripts/extract_showdown_data.py` — Python: cached JSON → `data/{game}/` (7 core files)
- [x] 7 core files per game: game.json, species.json, moves.json, learnsets.json, evolutions.json, catch_rates.json, growth_rates.json
- [x] Multi-evolution support (Eevee, Poliwag, etc.)
- [x] Generation-filtered move/learnset extraction

### Nuzlocke-Specific Data (nuzlocke.data-main)
- [x] `scripts/extract_nuzlocke_data.py` — comprehensive parser (~800 lines)
- [x] Leagues file parser: boss teams with moves, abilities, held items, doubles flag
- [x] Routes file parser: encounter pools + boss progression interleaving
- [x] Version-specific boss ordering — `_merge_boss_order()` interleaves secondary route bosses
- [x] Version-exclusive encounter tagging (ruby_only, sapphire_only, hg_only, etc.)
- [x] `==double:true` metadata directive for double battle bosses
- [x] Rival fight extraction with starter-conditional team structure
- [x] Starter family tracing from evolutions.json
- [x] 6 nuzlocke files per game: bosses.json, encounters.json, route_progression.json, rival_fights.json, starter_families.json, tm_compat.json

### TM Compatibility Extraction
- [x] `build_tm_compat()` — reads Pokemon-Learnsets-master `tm` field per generation
- [x] Resolves Showdown move IDs → display names via moves.json
- [x] Per-game species coverage: RS/Emerald=372, DP/Plat/HGSS=476, BW/B2W2=631

### Game Registry & Validation
- [x] `core/game_registry.py` — singleton GameRegistry loads any `data/{game_id}/`
- [x] `core/data_loader.py` — JSON loader with caching, missing-file tolerant
- [x] `scripts/_validate_extraction.py` — JSON quality checks (boss ordering, unresolved names)
- [x] `scripts/_validate_registry.py` — validates all games load via GameRegistry
- [x] All 8 games validated: frlg, rs, emerald, dp, platinum, hgss, bw, b2w2

### Supported Games (13 files each, except FRLG with 25)
| Game ID    | Region  | Gen | Bosses | Encounters | Rivals | TM Species |
|------------|---------|-----|--------|------------|--------|------------|
| frlg       | Kanto   | 3   | 22     | 35         | 5      | 153        |
| rs         | Hoenn   | 3   | 31     | 67         | 4      | 372        |
| emerald    | Hoenn   | 3   | 29     | 68         | 5      | 372        |
| dp         | Sinnoh  | 4   | 26     | 54         | 5      | 476        |
| platinum   | Sinnoh  | 4   | 27     | 52         | 7      | 476        |
| hgss       | Johto   | 4   | 38     | 93         | 6      | 476        |
| bw         | Unova   | 5   | 36     | 47         | 13     | 631        |
| b2w2       | Unova   | 5   | 50     | 48         | 5      | 631        |

## Phase 10 · Multi-Game Facade Generalization

### Generic Aliases & Config
- [x] `core/frlg_data.py` — added 17 unprefixed aliases (BOSSES, ENCOUNTERS, TM_COMPAT, etc.)
- [x] `core/game_data.py` — star-import picks up both legacy and generic names
- [x] `config.py` — ACTIVE_GAME with documented game IDs, SAVE_PATHS dict, legacy SAV_PATH alias

### Boss Data Enrichment (pret cross-reference)
- [x] `scripts/enrich_bosses.py` — cross-references bosses.json with pret_trainers.json
- [x] Explicit BOSS_MAP dictionaries for all 4 games (boss name → pret trainer ID(s))
- [x] Rival variant handling — multiple pret IDs per boss for starter splits
- [x] Additive enrichment: IVs (`iv`/`iv_scale`), held items (`item`), trainer healing items (`trainer_items`)
- [x] Move updates only when pret has custom moves (non-null)
- [x] Auto-backup of original bosses.json → bosses_original.json
- [x] Emerald: 29/29 bosses matched (IV range 0–255, held items like Oran Berry/Sitrus Berry, trainer Full Restores)
- [x] FRLG: 22/22 bosses matched
- [x] RS: 31/31 bosses matched (fixed Matt/Tabitha _1/_2 numbering)
- [x] Platinum: 27/27 bosses matched (moves + iv_scale + items)

### Generation-Aware Mechanics
- [x] Gen 4+ physical/special split per move — `get_move_category()` reads `category` from moves.json for Gen 4+, falls back to type-based for Gen 3
- [x] `registry.move_category()` convenience method added to GameRegistry
- [x] Crit multiplier: Gen 2–5 = 2×, Gen 6+ = 1.5× (now uses `GEN.crit_damage_mult` in planner.py + battle_state.py)

### Generalize FRLG-Specific Code
- [x] `get_rival_starter()` — now uses starter_families.json + species types for generic support (with FRLG fallback)
- [x] `build_smogon_boss_team()` — generic starter note filtering ("If player chose X" + "Rival starter: X") using starter_families data
- [x] Smogon bridge: `smogon_bridge.js` accepts `generation` from input JSON, `smogon_bridge_client.py` injects `registry.generation`
- [x] Boss IVs from enriched data — pret `iv`/`iv_scale` (0-255) → Smogon IVs (0-31) in boss team builder
- [x] Boss held items from enriched data — passed through to Smogon calc
- [x] Encounter routing: all `FRLG_*` imports → generic aliases (ENCOUNTERS, ROUTE_PROGRESSION, BOSSES, etc.)
- [x] `encounter_tracker.py` — fully generalized:
  - [x] All `FRLG_*` references replaced with generic aliases
  - [x] `_build_evo_families()` rewritten to use full evolutions.json (level + stone + trade + friendship)
  - [x] `BOSS_BADGE_GROUP` replaced with dynamic `_build_boss_badge_groups()` from route_progression + gym_leaders.json
  - [x] FRLG-specific met location logic (mid 88, range 88-99) guarded with `is_frlg` check
  - [x] `project_evolution()` fixed to handle non-level evolution entries (stone, trade, friendship)
  - [x] `gym_leaders.json` created for all 8 games
- [x] Encounter routing: `suggest_route_order()` already generic — uses registry-loaded data (ROUTE_ACCESS_REQUIREMENTS, KEY_ITEM_PROGRESSION, etc.)

### Data Gaps — Source Mapping & Extraction Plan

**Source repos** (in `pret_pokemon_decompile/`):
- `pokefirered/` — Gen 3 FRLG (complete C decomp, monolithic .h/.json)
- `pokeemerald/` — Gen 3 Emerald (complete, same format as pokefirered)
- `pokeruby/` — Gen 3 RS (complete, same format)
- `pokeplatinum/` — Gen 4 Platinum (complete, individual JSON files per trainer/encounter)
- No pret decomp exists for Gen 5 (BW/B2W2) — use Showdown + pokedex-master CSVs + Serebii

#### Extractable from pret repos (unified `extract_pret_data.py`)
- [x] Encounters — wild_encounters.json (Gen 3) / per-location encounter JSONs (Gen 4) → pret_encounters.json + pret_water_encounters.json
  - FRLG: 105 land + 61 water locations (FR/LG version-split merged per map)
  - Emerald: 88 land + 59 water
  - RS: 68 land + 57 water
  - Platinum: 171 land + 54 water (with day/night/swarm/radar variants)
- [x] Trainers — trainers.h + trainer_parties.h (Gen 3) / individual trainer JSONs (Gen 4) → pret_trainers.json
  - FRLG: 638 trainers (1648 mons, 118 with custom moves)
  - Emerald: 853 trainers (1824 mons, 151 with custom moves)
  - RS: 692 trainers (1482 mons, 95 with custom moves)
  - Platinum: 927 trainers (1878 mons, 252 with custom moves)
- [x] TMs — items.json/items.h/tms_hms.h/sTMHMMoves[] → pret_tms.json
  - All games: 58 Gen 3 TMs/HMs, 100 Platinum TMs/HMs
- [x] Items — items.json/items.h/pl_item_data.csv → pret_items.json
  - FRLG: 308, Emerald: 309, RS: 281, Platinum: 445
- [x] Gifts & Trades — ingame_trades.h/trade.h/trades/*.json → pret_gifts.json
  - FRLG: 9, Emerald: 4, Platinum: 4 (Ruby: no parseable trades file)
- [x] `extract_pret_tutors.py` — tutor_learnsets.h → pret_tutor_compat.json (which mon learns what)
  - FRLG: 372 species, 15 tutor moves (Mega Punch, Swords Dance, etc.)
  - Emerald: 372 species, 30 tutor moves (all renewable in Emerald)
- [ ] `extract_pret_met_locations.py` — MAP_ labels from wild_encounters.json → met_locations.json

#### Need Serebii scraping or manual curation
- [ ] TM locations + badge requirements per game (not in pret data files — embedded in complex map scripts)
- [ ] Item physical locations per game (same issue — in map scripts)
- [ ] Evolution stone locations per game
- [ ] key_item_progression.json — HM/key item by badge (game-specific progression logic)

#### Deferred
- [ ] Save parsing for Gen 4/5 binary formats (currently Gen 3 only) — consider PKHeX bridge
- [ ] Gen 5 trainer data (no pret decomp) — Serebii scraping or manual
- [ ] encounter_met_ids.json for non-FRLG games (need save parser first)

---

## Implementation Order
1. **Phase 0** — Quick cleanup (minutes)
2. **Phase 1** — Badge + bag parsing (unlocks everything)
3. **Phase 2** — TM/item/stone data tables
4. **Phase 3** — Coverage analyzer first, then TM/item recs, then evolution tracker
5. **Phase 4** — Run state, gauntlet planner, pivot planner
6. **Phase 5** — Only if needed
7. **Phase 9** — Multi-game data extraction (Showdown + nuzlocke.data-main)
8. **Phase 10** — Generalize facades for game-switching

## Design Constraints
- **TMs are single-use** — never recommend unless (a) risky→safe for a specific boss or (b) E4+ gauntlet
- **Move tutors** — same constraints as TMs
- **Items by badge** — only recommend items accessible with current badge count
- **Game switching** — change `ACTIVE_GAME` in config.py; all facades auto-reload via GameRegistry
- **Version exclusives** — encounters tagged with `ruby_only`/`sapphire_only` etc., bosses tagged with `version` field
- **Backward compat** — all `FRLG_` prefixed exports still work; generic aliases added alongside

---

## Phase 11 · Multi-Game End-to-End Support

### Part A: Code Resilience & Game Display (Foundation)

#### A1. Graceful Degradation
- [x] `web/routes.py` — try/except around TM recommender calls in `/api/boss_analysis` and `/api/items`
- [x] `_load_state()` — returns empty state when save file missing (no crash)
- [x] Empty-state handling for all data-dependent endpoints

#### A2. Game Name Display
- [x] `game_registry.py` — `game_name` and `region` properties from game.json
- [x] `cli/repl.py` — game name and region in startup banner
- [x] `web/routes.py` — game_id, game_name, region, sprite_dir, badge_dir, all_badges in `/api/dashboard`
- [x] `web/templates/index.html` — dynamic logo sprite and title
- [x] `config.py` — Emerald save path added to SAVE_PATHS

### Part B: Game Switcher UI

#### B1. Runtime Switching
- [x] `core/frlg_data.py` — `reload_game(game_id)` mutates all 20+ module-level variables in place
- [x] In-place mutation via `.clear()` + `.update()`/`.extend()` to preserve held references
- [x] Type safety: list-type variables (move tutors, rival fights, route progression, gym leaders) checked with `isinstance()` before `.extend()`

#### B2. CLI
- [x] `cli/repl.py` — `/game` command shows available games with save status
- [x] `/game <id>` switches game, reloads save if available, or runs data-only mode
- [x] Dynamic save path from config, game name in banner

#### B3. Web
- [x] `web/routes.py` — `GET /api/games` lists all games with save file status
- [x] `web/routes.py` — `POST /api/switch_game` switches active game via `reload_game()`
- [x] `web/templates/index.html` — game selector dropdown in top bar
- [x] `web/static/js/app.js` — `loadGameSelector()`, dynamic SPRITE_BASE/BADGE_BASE/ALL_BADGES
- [x] `web/static/css/style.css` — `.game-select` styling
- [x] Region-based sprite/badge mappings for all 5 regions (Kanto, Hoenn, Sinnoh, Johto, Unova)

### Part C: Emerald Data Extraction
- [x] `water_encounters.json` — 59 locations, direct from pret_water_encounters.json (includes rock_smash)
- [x] `gifts.json` — 10 entries: Starter, Wynaut egg, Castform, Beldum, Lileep, Anorith, 4 trades
- [x] `tms.json` — All 50 TMs with Emerald-specific locations, 14 renewable (Game Corner + Dept Store)
- [x] `surf_only_routes.json` — 21 water-only routes (105-109, 124-134, underwater, Shoal Cave, Seafloor)
- [x] `move_tutors.json` — 30 tutors, ALL renewable (unique to Emerald)
- [x] `route_access_requirements.json` — HM gating per route (~45 entries)
- [x] `key_item_progression.json` — HM→gym leader mapping (8 entries)
- [x] `items.json` — 30 battle-relevant held items with locations and badge requirements
- [x] `evolution_stones.json` — 6 stones (Fire/Water/Thunder/Leaf/Moon/Sun) with shard trading
- [x] `met_locations.json` — 108 Hoenn + Emerald-specific locations (from PKHeX string tables)
- [x] `encounter_met_ids.json` — 67 encounter→met location ID mappings
- [x] `gauntlets.json` — 10 sections from Emerald data
- [x] `pret_tutor_compat.json` — 372 species × 30 tutor moves (extracted from pokeemerald)

### Part C2: RS Data Generation (`scripts/generate_rs_data.py`)
- [x] `water_encounters.json` — 57 locations from pret_water_encounters.json
- [x] `gifts.json` — 7 entries: 3 starters, Wynaut egg, Castform, 2 fossils
- [x] `tms.json` — 50 TMs (locations from Emerald, same Hoenn region)
- [x] `move_tutors.json` — empty (RS has no tutors, those are Emerald-exclusive)
- [x] `key_item_progression.json` — 11 entries (shared Hoenn HM gating)
- [x] `surf_only_routes.json` — 21 routes (shared Hoenn water)
- [x] `route_access_requirements.json` — 45 entries (shared Hoenn HM gating)
- [x] `items.json` — 31 battle-relevant items (shared Hoenn item pool)
- [x] `evolution_stones.json` — 6 stones (shared Hoenn stone locations)
- [x] `met_locations.json` — 108 entries (shared Gen 3 Hoenn locations)
- [x] `encounter_met_ids.json` — 67 entries (shared Hoenn encounter IDs)
- [x] `gauntlets.json` — 10 sections (shared Hoenn gauntlet data)
- [x] RS validated: species=386, bosses=31, encounters=67, water=57, all 26 files present

### Part C3: Stub Data for All Games (`scripts/generate_missing_game_data.py`)
- [x] Generates empty stub files for any missing extended data files
- [x] All 9 games validated via GameRegistry — every game loads without error
- [x] DP: 28 files (species=493, bosses=26, encounters=54)
- [x] Platinum: 35 files (species=493, bosses=27, encounters=52)
- [x] HGSS: 28 files (species=493, bosses=38, encounters=93)
- [x] BW: 28 files (species=649, bosses=36, encounters=47)
- [x] B2W2: 28 files (species=649, bosses=50, encounters=48)
- [x] Crystal: 30 files (species=251, bosses=35, encounters=85)

### Part D: PKHeX Bridge
- [x] C# console app: `PKHeX-master/PKHeX.Bridge/` — .NET 10.0, references PKHeX.Core
  - CLI: `PKHeXBridge.exe <save_path>` outputs JSON (party, PC, badges, bag, trainer, met locations)
  - `--met-locations` flag dumps Gen3 location string table (216 entries)
  - Proper Gen3 item name resolution via `GetItemStrings(EntityContext.Gen3)`
  - Badge names per game (Kanto for FRLG, Hoenn for RSE/Emerald)
  - OT name/ID per pokemon for trade detection
- [x] Python integration: `bridge/pkhex_bridge.py` subprocess caller
  - IV/EV/stat key format normalized to `HP/Atk/Def/SpA/SpD/Spd` (matching existing parser)
  - `met_location` kept as int ID (backward compat), `met_location_name` added as string
  - `get_met_locations()` function for string table extraction
- [x] `core/save_parser.py` — tries PKHeX bridge first, falls back to Python Gen3 parser
- [x] Met location extraction for Emerald (108 locations) and encounter ID mapping (67 entries)

### Part E: Double Battle Support
- [x] E1: Emerald `bosses.json` already has `"doubles": true` on Tate & Liza and Maxie & Tabitha
- [x] E2: `bridge/smogon_bridge.js` — `calcSingle()` accepts `field` param, `processSingle()` and `processBatch()` build `Field({gameType: 'Doubles'})` when `input.doubles` is true
- [x] E3: Matchup damage values already account for doubles via bridge's Field parameter
- [x] E4: `analysis/battle/planner.py` — `_plan_doubles()` with lead pair selection and greedy turn simulation; `find_best_plan()` routes to doubles when flag set
- [x] E5: Display formatting — DOUBLES tag in CLI header and web verdict, doubles action types in CLI plan steps and web `formatAction()`
- [x] `analysis/battle/roster.py` — passes `doubles` flag from boss_data through bridge call and into return dict

### Part F: End-to-End Validation
- [x] FRLG: Save parsing via PKHeX bridge — trainer, party (6), PC (6), badges, bag all correct
- [x] FRLG: Battle analysis (Rival - Cerulean City) — damage calcs, plan generation, verdict all working
- [x] FRLG: test_run.py, test_progression.py, test_stages.py, test_access.py, test_met.py pass
- [x] Emerald: All 12+ data files load via registry (species=386, bosses=29, encounters=68, TMs=50, etc.)
- [x] Game switching: FRLG→Emerald→FRLG round-trip preserves correct data counts
- [x] Bug fix: `_refresh_dict` self-aliasing cleared data when reloading same game — fixed with copy-first
- [x] Bug fix: `FRLG_GIFTS` used `_refresh_dict` on a list — fixed to use `_refresh_list`
- [ ] Doubles: Tate & Liza plan generation test (requires Emerald save file)

## Phase 12 · Web App Feature Expansion

### Phase A: Navigation & Scaffolding
- [x] 9-tab layout: Dashboard | Boss Analysis | Route Tracker | Coverage | EXP & Value | Catch Calc | Gauntlet | Items | Graveyard
- [x] CSS tab bar with horizontal scroll for narrow screens
- [x] Lazy-load flags + reset on reload/game-switch for all new tabs

### Phase B: Wire Existing API Endpoints
- [x] Coverage tab — defensive gaps grid, double weaknesses, offensive coverage, per-mon contribution
- [x] EXP Advisor — per-mon progress bars with color-coded headroom (green/yellow/red)
- [x] Future Value — ranked list with expandable per-boss breakdown, sack recommendation
- [x] EXP & Value combined tab with sub-toggle pattern

### Phase C: New API Endpoints
- [x] `GET /api/gauntlets` — list gauntlet sections from game data
- [x] `GET /api/gauntlet?section=<key>` — analyze one gauntlet (threats, type distribution, team scores)
- [x] `GET /api/catch?species=<name>&level=<int>` — catch probability with weaken/status options
- [x] `POST /api/death` — record a death (species, cause, level)
- [x] `POST /api/claim` — claim/skip route encounter
- [x] `POST /api/collect` — mark item collected
- [x] `GET /api/species_list` — sorted species names for autocomplete

### Phase D: New Tab JavaScript
- [x] Gauntlet Planner — section dropdown, overview stats, threats, team fitness bars
- [x] Catch Calculator — species autocomplete via datalist, catch probability table, weaken/status options

### Phase E: Run State Actions
- [x] Death recording — modal with party dropdown + cause input, POST /api/death, auto-refresh graveyard
- [x] Route claiming — inline species input + Claim/Skip buttons on open routes
- [x] Item collection — toggle "Mark collected" / "✓ Collected" buttons, POST /api/collect
- [x] `/api/items` response includes `collected_items` from run_state

### Phase F: Mon Card Enhancements
- [x] Nature display with colored +stat/-stat indicators (green/red)
- [x] Ability name display
- [x] Held item display (gold text)
- [x] Compact IV display (6 stats, color-coded: green ≥30, red ≤5)
- [x] JS-side `NATURE_MODS` map for all 20 stat-modifying natures

### Phase G: Stretch Goals (deferred)
- [x] Speed tier overlay in boss analysis
- [x] Pre-boss readiness checklist on dashboard

## Phase 13 · Battle System Overhaul (COMPLETE)
- [x] `battle_state.py` — Full Gen 3 combat engine (status, weather, stat stages, screens, spikes, abilities, terrain)
- [x] `ai_scripts.py` — 10 AI scripts translated from pret assembly (CHECK_BAD_MOVE, CHECK_VIABILITY, TRY_TO_FAINT, SETUP_FIRST_TURN, etc.)
- [x] `monte_carlo.py` — 1000-trial probabilistic simulator with AI move prediction, damage rolls, crits, status procs
- [x] `data/move_effects.json` — 214 effects + 354 moves extracted from decompile
- [x] `bosses.json` enriched with `ai_flags`, `trainer_items`, `doubles` for FRLG (22) and Emerald (29)
- [x] `roster.py` calls Monte Carlo after plan generation, results flow to web API
- [x] Web UI: win gauge, death distribution bars, move frequency tags, HP timeline canvas

## Phase 14 · Smart Player AI (COMPLETE)
- [x] `player_ai.py` — 7-level move priority + smart switching logic
- [x] Monte Carlo uses all player moves (including status)
- [x] Planner generates status-lead / screen-lead / setup-sweep plans
- [x] Strategy-aware plan scoring
- [x] Web UI with strategy labels per plan

## Phase 15 · E4 Prep Tab (COMPLETE — FRLG Feature Complete)

### Core Pipeline
- [x] `analysis/e4_prep.py` — full E4 team optimizer
- [x] Pipeline: pool assembly → moveset optimisation → conflict resolution → bridge evaluation → team selection → item assignment → MC moveset optimization → strictly-better upgrade → final evaluation → plan generation → MC stress-test
- [x] Projects all party + PC mons to Champion's level cap
- [x] Greedy 4-move selection maximising cross-boss coverage (STAB, type effectiveness, accuracy weighting)
- [x] TM/tutor conflict resolution with accumulated per-mon exclusions (fixes infinite oscillation bug)

### Shared Resource Management
- [x] Auto-detection of consumed single-use TMs + one-time tutors from party/PC current moves
- [x] Conflict resolution: when multiple mons want the same single-use TM, awards to highest-scoring user
- [x] `_classify_source()` — determines if a move is learnable innately vs requires shared resource

### Team Selection
- [x] Pure effectiveness scoring (individual score with ace bonus) — no coverage penalty
- [x] Picks top 6 by per-boss matchup scores across all 5 E4 fights

### Item Assignment
- [x] **Leftovers assigned first** to highest-HP mon (critical for 5-fight gauntlet sustain)
- [x] Type boosters → strongest STAB attackers (pass 1)
- [x] Shell Bell / Scope Lens → remaining unassigned mons (pass 2)

### MC Moveset Optimization (Coordinate Descent)
- [x] `_generate_moveset_candidates()` — top-10 moves → C(10,4) combos → filter + rank → top 4 candidates per mon
- [x] **Status-move variant injection** — one candidate slot reserved for best status move (swaps weakest offensive move)
- [x] `_STATUS_WHITELIST` — 16 status moves: Toxic, Thunder Wave, Yawn, Calm Mind, Swords Dance, Dragon Dance, Reflect, Light Screen, Spore, Sleep Powder, Stun Spore, etc.
- [x] `_STATUS_SCORES` — per-move heuristic values (60–95) so status moves compete in top-10 pool on merit
- [x] **Outclassed-move combo filter** — rejects any combo with a strictly inferior same-type pair (e.g. Psybeam + Psychic)
- [x] **Max 2 moves per type** — prevents triple-STAB combos (e.g. Surf + Hydro Pump + Waterfall)
- [x] Type diversity bonus (up to +40% for 4 distinct types)
- [x] MC coordinate descent: 200 trials/boss × 5 bosses per candidate
- [x] Composite MC score: `total_win_rate × 5.0 - expected_deaths` (maximise wins, deaths as tiebreaker)

### Post-MC Cleanup
- [x] `_upgrade_inferior_moves()` — two-pass deterministic cleanup:
  - **Pass A**: strictly-better same-type upgrade (higher power AND ≥ accuracy)
  - **Pass B**: redundant same-type replacement (if dominated by another move in the set, swap for uncovered-type or status move)
- [x] Accuracy normalized with `min(acc, 100)` — fixes Shock Wave (acc=999) vs Thunderbolt (acc=100) comparison
- [x] Shared resource tracking across both passes

### Accuracy Scoring Fix
- [x] All scoring formulas use `(min(acc, 100) / 100)^1.5` — prevents never-miss moves (acc=999) from getting inflated 31× multiplier
- [x] Applied in `_optimize_moveset()`, `_generate_moveset_candidates()`, `encounter_evaluator.py`

### MC Stress-Test & Frontend
- [x] Final MC stress-test: 1000 trials per E4 boss fight
- [x] Gauntlet win rate: product of individual fight win rates
- [x] Frontend: gauntlet win % badge, per-fight MC win rate in header, compact MC panel with win rate bar + death distribution chart + avg deaths/turns
- [x] PokePaste export button
- [x] Move change checklist with TM/HM/Tutor source annotations

### Data Fixes
- [x] `moves.json` — Mega Kick type corrected from "Fighting" to "Normal"
- [x] Learnsets regenerated from pret decomp (85 → 386 species coverage)
- [x] Dream Eater added to `_UNUSABLE_MOVES` (requires target asleep)
- [x] HM moves included in candidate pool

### Validated Result
- [x] User tested recommended team on FRLG E4 — **deathless gauntlet run**
- [x] Final team featured status moves picked by MC (Yawn on Snorlax, Calm Mind on Mr. Mime, Toxic on Lapras)
- [x] Leftovers on Snorlax (277 HP + Yawn stalling = sustained recovery)

## Phase 16 · ROM Data Extraction & Version Toggle

### Part A: HexManiac Bridge (ROM Scraper)
- [x] `repos/HexManiac.Bridge/Program.cs` — .NET 6.0 console app, references HexManiac.Core
- [x] 12 extractors: species, moves, learnsets, evolutions, catch_rates, growth_rates, tms, tm_compat, items, trainers, encounters (land + water), gifts
- [x] Manual ModelArrayElement iteration for items/mapNames/types (bypasses HexManiac's broken generic loop)
- [x] TitleCase conversion for species/move/type names
- [x] Hardcoded `gen3Types` array (works around HexManiac type table issues)
- [x] FRLG map name offset fix: regionSectionID − 0x58 (88) for map names table indexing
- [x] FireRed (BPRE) scraped → 13 JSON files in `data/fr_scraped/`
- [x] LeafGreen (BPGE) scraped → 13 JSON files in `data/lg_scraped/`

### Part B: FR vs LG Diff Analysis
- [x] File hash comparison: 8 of 13 files identical (species, moves, catch_rates, evolutions, growth_rates, tms, tm_compat, items)
- [x] 5 files differ: encounters (land), water_encounters, gifts, learnsets, trainers
- [x] Land encounters: 31 locations with version exclusives (Oddish/Bellsprout, Ekans/Sandshrew, Growlithe/Vulpix, Psyduck/Slowpoke, Murkrow/Misdreavus, Wooper/Marill)
- [x] Water encounters: Massive surf/fishing diffs (Horsea/Krabby, Psyduck/Slowpoke, Shellder/Staryu, Qwilfish/Remoraid)
- [x] Gifts: 2 of 9 trades differ (Nidoran♀↔Nidoran♂, Nidorina↔Nidorino)
- [x] Learnsets: Only Deoxys (forme) and Dugtrio (cosmetic level-1 order) differ

### Part C: Data Merge
- [x] `scripts/merge_rom_data.py` — comprehensive merge script
- [x] Single `data/frlg/` folder strategy with `fr_only`/`lg_only` suffixes
- [x] 7 identical files upgraded (species 386, moves 354+pp, growth_rates 6 groups, etc.)
- [x] Land encounters merged: 66 locations, 34 with FR exclusives, 32 with LG exclusives
- [x] Water encounters merged: per-method version keys (`surf_fr_only`, `super_rod_lg_only`, etc.)
- [x] Gifts merged: `pokemon_lg`/`nickname_lg` fields for version-variant trades
- [x] Manual notes preserved from original dataset during merge
- [x] Backup at `data/frlg_backup/`, raw pret files at `data/frlg/raw/`

### Part D: Version Toggle (Web UI)
- [x] `config.py` — `set_game_version(v)` for explicit version control
- [x] `POST /api/set_version` — validates against game.json `version_exclusives.versions`
- [x] `/api/games` — returns `current_version` + per-game `versions` list, deduped by id
- [x] `/api/dashboard` — returns version-specific `game_name` and `logo_sprite`
- [x] FR/LG toggle buttons in top bar (between game selector and trainer info)
- [x] LG button uses green color (`--safe`), FR uses red (`--accent`)
- [x] Logo sprite: Charizard (FR) / Venusaur (LG) / Rayquaza (Emerald)
- [x] Title: "Pokemon Fire Red" / "Pokemon Leaf Green" / "Emerald"
- [x] Version resets to auto-detect on game switch
- [x] All tabs reset on version change (same cache-clearing pattern as game switch)
- [x] Toggle auto-hides for games without paired versions

### Part E: Version-Exclusive Encounter Filtering
- [x] Water encounter suffix order fix: `{method}_{suffix}` not `{suffix}_{method}` in `game_logic.py`
- [x] `_gift_pokemon_name(gift, version)` helper resolves per-version trade species
- [x] `format_encounter_context()` now uses version-aware gift names
- [x] Game selector filtered to only enabled games (`frlg`, `emerald`) — other games commented out

### Pending
- [x] Python bridge wrapper: `bridge/hma_bridge.py` (subprocess caller for HexManiac.Bridge)
- [x] Comparison script: `scripts/compare_game_data.py` (diff any two game datasets)
- [ ] Cleanup: optionally remove `data/fr_scraped/` and `data/lg_scraped/` temp folders
- [ ] Scrape Emerald ROM data via HexManiac.Bridge (extend to Gen 3 Hoenn)

## Phase 17 · HMA Map Event Extraction

### Part A: C# Map Walker (HexManiac.Bridge)
- [x] Walk `data.maps.banks` → 43 banks → 425 maps → events → objects/signposts
- [x] `BuildMapNameLookup()` — shared (bank,map)→display name from regionSectionID − 0x58
- [x] ROM byte helpers: `RomU16()`, `RomI32()`, `GbaToRom()`, `ScriptRomAddr()`
- [x] CLI flags: `--map-items`, `--map-trainers`, `--shops`, `--map-all`

### Part B: Item Extraction
- [x] **Hidden items** (171): Signposts with kind ≥ 5, arg & 0xFFFF = item_id
- [x] **Item balls** (211): Non-trainer objects with `1A 00 80` script pattern (giveitem via callstd)
- [x] Item name lookup via `BuildItemNameLookup()` (ModelArrayElement workaround for Count=1 bug)
- [x] Output: `data/frlg/raw/hma_map_items.json` with hidden_items + item_balls arrays

### Part C: Trainer-Map Associations
- [x] **432 trainers** mapped to locations (deduped by trainer_id globally)
- [x] `ScanForTrainerBattle()` — finds `0x5C` opcode, extracts battle type + trainer_id + continuation ptr
- [x] FRLG 14-byte base command (extra 2-byte localObjectId vs RSE 12-byte)
- [x] Trainer name/class lookup from trainer table
- [x] **Gym leader TM rewards** detected via continuation script scanning (types 1/2/5 only):
  - Brock→TM39, Misty→TM03, Lt.Surge→TM34, Erika→TM19, Koga→TM06, Sabrina→TM04, Blaine→TM38, Giovanni→TM26
- [x] Also catches: Rocket Grunt→Lift Key, Gideon→Sapphire
- [x] Output: `data/frlg/raw/hma_map_trainers.json`

### Part D: Shop Extraction
- [x] **94 shops** found via `0x86` (pokemart) opcode → follows pointer to item list
- [x] Celadon TM shop validated: TM05, TM15, TM28, TM31, TM43, TM45
- [x] Output: `data/frlg/raw/hma_shops.json`

### Part E: Python Enrichment
- [x] `scripts/enrich_from_hma.py` — cross-references HMA data with existing files
- [x] tms.json enriched: `hma_sources` field added to 38/50 TMs (item_ball, trainer_reward, shop)
- [x] items.json enriched: `hma_locations` for 7 battle-relevant items (Leftovers, Quick Claw, etc.)
- [x] Auto-marks TMs as `renewable: true` when found in shops

### Key Technical Decisions
- **HMA-only approach**: No pret decompile dependency for map data — works with any GBA ROM hack
- **Continuation script only**: Item reward scanning limited to trainerbattle types 1/2/5 (explicit continuation pointer), avoids false positives from byte 0x06 in command parameters
- **No XSE terminator check**: Byte 0x02 can appear as data within `setvar` commands, so scan fixed 150-byte window instead
- **Global trainer_id dedup**: Rematch variants create multiple map objects for same trainer; first occurrence kept

## Phase 18 · Pokemon Crystal Support (Gen 2)

### Part A: Game Shell Registration
- [x] `data/crystal/game.json` — id=crystal, gen=2, region=Johto, E4 sequence, starter_met
- [x] Added "crystal" to `_ENABLED_GAMES` in web/routes.py
- [x] Logo sprite: suicune (in `_game_logos` dict)
- [x] Crystal save path in config.py
- [x] Added "crystal" to extract_showdown_data.py GAMES dict (gen=2, dex_max=251)
- [x] Added "crystal" to extract_nuzlocke_data.py GAMES dict (league=gsc.txt, routes=crys.txt)

### Part B: pret/pokecrystal ASM Parser (`scripts/extract_pret_crystal.py`)
- [x] **Species** (251): Parsed from `data/pokemon/base_stats/*.asm` — types, stats, catch rate, growth rate
- [x] **Moves** (251): Parsed from `data/moves/moves.asm` — `move` macro → power, type, accuracy, PP
- [x] **Learnsets** (251): Parsed from `data/pokemon/evos_attacks.asm` — level-up moves
- [x] **Evolutions** (113): Same file — EVOLVE_LEVEL/ITEM/TRADE/HAPPINESS/STAT
- [x] **TM/HM/Tutors**: 50 TMs + 7 HMs + 3 tutors from `constants/item_constants.asm`
- [x] **TM Compatibility** (242): From `tmhm` lines in each base_stats/*.asm file
- [x] **Encounters** (114): Grass (johto+kanto, 3 time-of-day slots × 7 entries) + Water (3 entries)
- [x] **Catch Rates** (251) + **Growth Rates** (4 groups): From base_stats/*.asm
- [x] **Shops** (34): Parsed from `data/items/marts.asm`

### Part C: nuzlocke.data-main Extraction
- [x] **Bosses** (35): From gsc.txt — all 8 Johto gyms, E4+Lance, 8 Kanto gyms, Red
- [x] **Encounters** (83 routes): From crys.txt — Crystal-specific route encounters
- [x] **Route Progression** (35 steps): Boss ordering from route file
- [x] **Rival Fights** (6): Starter-conditional Silver battles
- [x] **Starter Families** (3): Chikorita/Cyndaquil/Totodile chains

### Key Technical Decisions
- **Separate script**: Gen 2 RGBDS ASM format is completely different from Gen 3 C (pret_data.py); needs dedicated parser
- **No abilities**: Gen 2 has no abilities; species.json has `abilities: []`
- **No gen2 learnset repo**: Showdown learnset pipeline found no gen2.json; pret is the authoritative learnset source
- **Time-of-day encounters**: Grass encounters have morn/day/nite slots; parser extracts unique species across all slots
- **Game ID "crystal"**: Separate from Gold/Silver (Crystal has unique encounters, Suicune storyline)

## Phase 19 · Battle Engine Accuracy & UI Polish

### Bug Fixes
- [x] **Double-counting fix**: `calc_damage()` was applying ability/item modifiers on top of Smogon bridge output that already included them (Huge Power 4x instead of 2x, Choice Band 2.25x instead of 1.5x, Thick Fat 0.25x instead of 0.5x, etc.). Removed duplicate ability/item modifiers; only Guts (status-dependent) kept since bridge doesn't model status.
- [x] **move_type ordering fix**: `move_type` variable was used in ability section before being defined (in weather section). Would cause NameError if Adaptability/Thick Fat/Filter triggered.

### Battle Mechanics
- [x] **Taunt enforcement**: `predict_move()` in ai_scripts.py and `select_player_move()` in player_ai.py now filter out power==0 moves when `taunt_turns > 0`
- [x] **Encore enforcement**: Both AI functions force `last_move` when `encore_turns > 0`; `last_move` field now set after each move execution in Monte Carlo simulation loop
- [x] **DFS plan search expansion**: Limit increased from 80 → 200 results in `planner.py` for better plan quality

### UI Improvements
- [x] **Boss held items**: Dashboard boss preview and verdict card now show held items with 🎒 icon (gold italic text). CSS classes: `.boss-item`, `.verdict-item`

---

## Phase 20 · Future Improvements & Roadmap

### DSPRE Bridge — Gen 4 ROM Data Extraction
- [x] `bridge/dspre_bridge.py` — standalone Python reader for DSPRE project folders (no .NET dependency)
  - Reads unpacked NARC directories: personal_, moves_, learnsets_, evolutions_, encounters_, trainer_prop_, trainer_party_, items_, text_
  - Species base stats (56-byte Gen 4 format), move data (44-byte format), learnsets, 7-slot evolutions
  - Wild encounters with morning/day/night land slots + water slots
  - Trainer properties + party data (4 battle types: basic/moves/held_item/full)
  - Text archive reader (Gen 4 text bank format with u16 char encoding)
  - Auto game detection from header.yaml or header.bin
- [ ] Test with real DSPRE project folders (Platinum, HGSS)
- [ ] Integrate `dspre_bridge.py` as fallback data source for Gen 4 games
- [ ] DSPRE.Bridge C# project at `repos/DSPRE.Bridge/` (blocked by .NET SDK 10 + legacy Ekona project incompatibility)

### Architecture Improvements
- [ ] **Config migration**: Replace module-level mutable globals in `frlg_data.py` with a proper dataclass-based config
- [x] **Test coverage**: `tests/test_core.py` — 34 pytest tests across 6 test classes:
  - `TestGameRegistry` (15 tests): load, reload, switch, species/move tuples, move category, type chart, E4 sequence, starter families, gym leaders, boss fields, encounters, version config, graceful degradation
  - `TestDataLoader` (3 tests): file loading, missing file, shared file
  - `TestDataConsistency` (4 tests): boss species/moves in data, learnset species match, encounter species
  - `TestConfig` (3 tests): active game, save paths, version setter
  - `TestDSPREBridge` (9 tests): type names, game versions, growth rates, personal/move/learnset/evolution/text binary parsing
  - All 9 games load tested, FRLG cross-reference validated
- [x] **Error handling**: Standardized error responses across web API — `api_error()` helper in `web/helpers.py` with consistent `{"error": msg, "status": "error"}` JSON format + proper HTTP status codes (400/404/422). All 5 API route files updated. Global Flask error handlers for 404/405/500 in `web/routes.py`.
- [x] **Caching layer**: `bridge/smogon_bridge_client.py` — MD5-keyed in-memory cache (500 entries, bulk eviction), auto-cleared on game switch via `clear_bridge_cache()` in `reload_game()`
- [ ] **Type hints**: Add full type annotations to core modules (enables better IDE support and static analysis)

### Battle System Improvements
- [ ] **Weather terrain**: Full weather system integration (rain, sun, sandstorm, hail) in Monte Carlo
- [x] **Item triggers**: Focus Sash (survive at 1 HP from full), Sturdy (Gen 5+ same effect), Air Balloon (Ground immunity, pops on hit) — `apply_damage()` centralizes HP deduction with item checks in `battle_state.py`; Monte Carlo updated to use `apply_damage()` for all 5 damage sites
- [x] **Multi-turn moves**: Fly/Dig/Dive/Bounce semi-invulnerable turns, Solar Beam/Skull Bash charging turns, Hyper Beam/Blast Burn recharge turns — differentiated penalties (0.65×/0.50×/0.40×) in `moveset_utils.py` scoring; Monte Carlo handles charge/semi-invuln/recharge states
- [x] **Secondary effects**: Move secondary effect scoring in E4 prep (`_secondary_effect_bonus()` in `moveset_utils.py`) — 25 effect constants mapped to value percentages (burn 12%, para 10%, flinch 8%, drain 10%, stat-down 3–8%); proc chance read from `data/move_effects.json`; integrated into all 3 moveset scoring functions
- [ ] **Ability interactions**: Full ability lookup table (all Gen 3-5 abilities with battle effects)
- [ ] **Revealed moves**: Track boss moves seen in MC trials → narrow prediction in subsequent fights

### Save Parsing Expansion
- [ ] **Gen 4 save parser**: DP/Plat/HGSS binary format (different section structure from Gen 3)
- [ ] **Gen 2 save parser**: Crystal save format for live team tracking
- [ ] **mGBA bridge**: Real-time memory reading via mGBA Lua scripting (eliminate save-reload cycle)
- [ ] **Pokelink integration**: Connect to existing Pokelink WebSocket for live tracker sync

### Data Quality
- [ ] **TM locations**: Gen 4/5 TM locations + badge requirements (currently missing for non-FRLG games)
- [ ] **Evolution stone locations**: Gen 4/5 stone locations by game
- [ ] **Encounter met IDs**: Non-FRLG encounter→met_location mappings (needed for save parsing)
- [ ] **Gym leader data**: `gym_leaders.json` enrichment for all games (boss badge grouping)

### UX Improvements
- [x] **Mobile-responsive web UI**: Two responsive breakpoints — tablet (≤768px) with wrapped grids, stacked verdict, full-width forms; phone (≤480px) with compact cards, hidden speed sprites, single-column layouts
- [x] **Dark/light mode**: CSS theme toggle with `data-theme="light"` attribute, 🌙/☀️ button in top bar, localStorage persistence
- [x] **Export run report**: Self-contained HTML report with inline CSS — `/api/export_report` endpoint + 📄 Export Report button in top bar. Includes: trainer info, badges, party/PC tables with types, graveyard, route encounters, used TMs, boss notes, collected items. Dark-themed, saveable/sharable.
- [x] **Undo actions**: Undo stack in `run_state.py` (capped at 50) with `POST /api/undo` endpoint — supports death, encounter claim, and item collection reversals; undo count in dashboard API
- [x] **Boss notes**: Free-text notes per boss fight — `set_boss_note()` / `get_boss_notes()` in `run_state.py`, `POST /api/boss_note` + `GET /api/boss_notes` endpoints, included in dashboard API response
- [x] **Team history**: Track team composition changes over time (evolutions, deaths, catches) — `snapshot_team()` / `get_team_history()` in `run_state.py`, auto-snapshots on every reload, included in export report

## Phase 21 · Calculation Accuracy Improvements

### Capture Helper Accuracy
- [x] **Crit-aware weakening**: Weakening moves now check if a critical hit (2× damage in Gen 3) could kill the wild mon. New `crit_can_kill` flag on each move option — warns "CRIT CAN KILL (X% on crit)" instead of incorrectly marking as "SAFE"
- [x] **False Swipe auto-detection**: Moves in `FALSE_SWIPE_MOVES` set (`False Swipe`, `Hold Back`, `Nature's Madness`) are auto-detected and promoted to top of weakening list with "CANNOT KILL" safety guarantee
- [x] **IV-scenario HP ranges**: Wild mon HP computed for IV=0, IV=15, IV=31 — `hp_after` ranges now span both min-IV and max-IV scenarios, plus `catch_table_avg` for realistic average-IV catch probabilities
- [x] **Timer Ball fix**: `timer_ball_mod(turns)` function added — Gen 3 Timer Ball scales +1× per 10 turns, caps at 4× after 40 turns (was hardcoded at 1.0)
- [x] **Dive Ball added**: `BALL_DATA` now includes Dive Ball (3.5× when surfing/diving), Luxury Ball, Premier Ball, Master Ball
- [x] **Smart sort order**: False Swipe → Safe (even crits won't kill) → Crit-unsafe → Can kill → Always kills

### Battle Engine Accuracy
- [x] **Base stat auto-lookup**: `_estimate_base_stat()` now auto-looks up from `SPECIES_DATA` if cache is empty — eliminates the `level * 2.2 + 10` fallback that produced wildly inaccurate stat estimates (Lv50 Alakazam: estimated 120 vs actual 205 SpA). Warns on fallback via `warnings.warn()`
- [x] **Stat index mapping**: `_STAT_INDEX` dict maps stat names to SPECIES_DATA tuple positions for direct lookup

### Remaining (Future)
- [x] **Doubles screen fix**: Reflect/Light Screen reduce damage by 2/3 (not 1/2) in doubles — affects Tate & Liza, Maxie & Tabitha fights. `BattleState.doubles` flag + conditional reduction in `calc_damage()`
- [x] **Secondary effect scoring**: Burn/flinch/secondary chances factored into moveset value in E4 prep — `_secondary_effect_bonus()` helper with 25-effect value table, proc chance from `move_effects.json`, 0–15% additive bonus in `moveset_utils.py`
- [x] **Timer Ball UI**: Web catch calc accepts turn count parameter for Timer Ball accuracy

## Phase 22 · Hardcore Rules & Strategy Precision

### Level Cap Enforcement (pChal §3)
- [x] **Over-level warnings**: `readiness.py` — flags party mons exceeding next boss's ace level as `crit` status with Hardcore Rule reference (pChal §3.2). Separate from under-level warnings; both shown independently.
- [x] **Hardcore rule indicators in dashboard**: `/api/dashboard` returns `hardcore` object with `level_cap`, `max_level`, `over_level_cap` (list of violators), `death_count`, `boss_cycle_deaths` (deaths since last boss)

### Setup Sweep Detection (Knowledge Base §9, §15)
- [x] **Strategy identification**: `readiness.py` checks party moves for:
  - SETUP SWEEP: setup move (Dragon Dance, Swords Dance, etc.) + SE STAB vs boss types
  - STALL: Toxic + stall tool (Leech Seed, Substitute, Protect)
  - PIVOT: U-turn / Volt Switch / Flip Turn / Parting Shot
  - Facade users tracked for self-status combos

### Tactical Move Scoring (Knowledge Base §8, §10, §14)
- [x] **Pivot move bonuses**: `_PIVOT_MOVES` set (U-turn, Volt Switch, Flip Turn, Parting Shot) gets 1.08× multiplier in `optimize_moveset()`
- [x] **Tactical move bonuses**: `_TACTICAL_BONUSES` dict in `moveset_utils.py` — 12 moves with flat score bonuses:
  - Substitute (+12): Breaks AI targeting, shields from crits
  - Encore (+10): Locks AI into bad move, free turns
  - Protect (+8): Scouts moves, stalls weather
  - Taunt (+8): Shuts down setup/status/stall
  - Fake Out (+8): Free flinch turn 1
  - Recovery moves (Roost/Recover/Soft-Boiled/Slack Off): +7–8
  - Baton Pass (+8): Passes stat boosts
  - Endure (+6): Enables Flail/Reversal
  - Rest (+5): Full heal but 2-turn sleep

## Phase 23 · Weather System & Key Abilities (Battle Engine Accuracy)

### Auto-Weather Abilities on Switch-In
- [x] `battle_state.py` — `apply_hazards_on_switch()` now triggers weather from abilities:
  - Drizzle → Rain, Drought → Sun, Sand Stream → Sandstorm, Snow Warning → Hail
  - Weather is permanent (weather_turns=0) when set by ability
- [x] Trace ability: copies opponent's ability on switch-in

### Defensive Ability Immunities
- [x] `apply_damage()` now checks defender abilities before applying damage:
  - Levitate: immune to Ground
  - Flash Fire: immune to Fire, +1 SpA to attacker
  - Water Absorb / Dry Skin: immune to Water, heals 25% HP
  - Volt Absorb: immune to Electric, heals 25% HP
  - Motor Drive: immune to Electric, +1 Spe
  - Sap Sipper: immune to Grass, +1 Atk (Gen 5+)
  - Lightning Rod: immune to Electric, +1 SpA
  - Storm Drain: immune to Water, +1 SpA (Gen 5+)
- [x] New `attacker` parameter on `apply_damage()` for ability interactions
- [x] All Monte Carlo `apply_damage` calls updated with attacker param

### Low-HP STAB Boost Abilities
- [x] `calc_damage()` checks for Overgrow/Blaze/Torrent/Swarm (1.5× boost when HP ≤ 33%)
- [x] Uses `attacker.hp_fraction` for threshold check

## Phase 24 · Battle System Polish (Completed)
- [x] Dynamic ability interactions in MC simulation (Intimidate, Trace, Flash Fire, etc.)
- [x] Weather system polish — initial boss weather from ability (Drizzle/Drought/Sand Stream/Snow Warning)
- [x] Timer Ball UI — add turn count input to catch calculator
- [x] Boss analysis — show TM/tutor allocation recommendations (already implemented)
- [x] Revealed moves — track which boss moves the MC sim predicts per boss mon (percentage breakdown)
