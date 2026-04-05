# Boss Analysis Enhancement Ideas

> Comprehensive brainstorm for the **Boss Analysis** tab — the core feature of Nuzlocke Helper.
> Based on deep reading of all UI code (`app.js` 830–2500, `index.html` 107–238), CSS (`style.css`),
> backend API (`web/api/boss.py`), and battle system (`analysis/battle/` package: 9 modules, ~6000 lines).

---

## Current State Summary

The Boss Analysis tab already has **13 major sections**:

| # | Section | Backend | JS Renderer | Description |
|---|---------|---------|-------------|-------------|
| 1 | Boss Selector | `/api/bosses` | `loadBossList()` | Dropdown with regular + gauntlet bosses |
| 2 | Boss Difficulty Comparison | `/api/bosses` | `renderBossComparison()` | Horizontal bars comparing all bosses |
| 3 | Verdict Card | `/api/boss_analysis` | `renderVerdict()` | Player roster vs boss team, verdict badge, threats |
| 4 | Monte Carlo Simulation | `monte_carlo.py` | `renderMonteCarlo()` | Win gauge, death dist, move freq, HP timeline canvas |
| 5 | Recommended Roster | `roster.py` | `renderRoster()` | Mon cards for recommended team |
| 6 | Battle Plans | `planner.py` | `renderPlanCards()` | Expandable step-by-step plans with damage details |
| 7 | Pre-computed Tier List | `boss_matchup_cache.json` | `renderTierList()` | S/A/B/C/F tiers with sprites and scores |
| 8 | Speed Tiers | Smogon bridge | `renderSpeedTiers()` | Horizontal speed bars for all mons |
| 9 | Coverage Warnings | `coverage.py` | `renderCovWarnings()` | List of type coverage gaps |
| 10 | Matchup Heatmap | `boss.py` inline | `renderHeatmap()` | Party × boss mons effectiveness grid |
| 11 | TM Recommendations | `recommender.py` | `renderTmRecs()` | HM/single-use/tutor with USE NOW/SAVE badges |
| 12 | Resource Trade-offs | `pivot_sack.py` | `renderResourceTradeoffs()` | Sack vs TM decision cards |
| 13 | Battle Replay | Plan data | `renderReplayUI()` | Step-by-step replay with HP bars and log |

**Backend pipeline:** Save → PKHeX bridge → Smogon bridge (damage calcs) → roster selection → DFS+greedy plan search → Monte Carlo (1000 trials) → API response.

---

## Tier 1 — Quick Wins (1–3 hours each)

### 1.1 Verdict Card Enhancement — Key Matchup Highlights
**Problem:** The verdict card shows sprites and a verdict badge but doesn't explain *why* the verdict is what it is.
**Idea:** Add 2–3 bullet points under the verdict explaining the key factors:
- "Your Gyarados outspeeds and 2HKOs everything"
- "⚠️ Alakazam outspeeds your entire team"
- "No safe switch into Giga Drain Venusaur"

**Files:** `renderVerdict()` in `app.js`, add `key_factors` field to `/api/boss_analysis` response from `boss.py`.

### 1.2 Boss Team Stat Bars
**Problem:** Boss mons show only sprite + name + level. No sense of how tanky/fast they are.
**Idea:** Add mini stat bars (HP/Atk/Def/SpA/SpD/Spe) to each boss mon in the verdict card, using base stats from `SPECIES_DATA`. Color-code the highest stat.

**Files:** `renderVerdict()` in `app.js`, add `base_stats` to boss_team entries in `boss.py`.

### 1.3 Plan Confidence Indicator
**Problem:** Plans show safety (SAFE/CRIT RISK/DEATHS) but not *how reliable* the plan is.
**Idea:** Add a confidence bar to each plan card based on MC win rate for that plan:
- Green: >90% win rate
- Yellow: 70–90%
- Red: <70%

**Files:** `renderPlanCards()` in `app.js`. Plans already have `mc_win_rate` and `mc_expected_deaths` attached by `_run_monte_carlo()`.

### 1.4 Heatmap Cell Hover Detail
**Problem:** Heatmap cells show emoji symbols (⚔️⚠️🛡️) but the tooltip is basic "ATK 2× / DEF 0.5×".
**Idea:** Rich hover popup showing:
- Best move player can use vs this boss mon (name + damage range)
- Most dangerous boss move vs this player mon (name + damage range)
- Speed comparison (who goes first)

**Files:** `renderHeatmap()` in `app.js`, enrich `heatmap` data in `boss.py` with `best_move` and `worst_incoming` per cell.

### 1.5 Speed Tier Speed-Tie Highlighting
**Problem:** Speed tiers show bars but don't call out speed ties (same speed = 50/50 coin flip).
**Idea:** Highlight speed ties with a special "TIE" badge and dashed line grouping. Speed ties are critical in Nuzlockes (who goes first matters).

**Files:** `renderSpeedTiers()` in `app.js`. Group mons with same speed value, add tie indicator.

### 1.6 Boss Defeated State in Selector
**Problem:** The boss dropdown shows all bosses equally — no indication of which are already beaten.
**Idea:** Add ✓ prefix for defeated bosses (based on badge count), gray out their text. Auto-select the next undefeated boss.

**Files:** `loadBossList()` in `app.js`, pass badge count to boss list rendering.

### 1.7 Analysis Loading Skeleton
**Problem:** When analysis is computing, only a small "Computing matchups..." text appears. The whole tab is blank.
**Idea:** Show skeleton placeholders for each section (verdict, MC gauge, plans, heatmap) while loading. Gives visual feedback that content is coming.

**Files:** Add skeleton CSS classes in `style.css`, show/hide in `runBossAnalysis()`.

---

## Tier 2 — Medium Effort (3–8 hours each)

### 2.1 Interactive What-If Move Planner
**Problem:** Analysis uses current movesets. Players often want to know "what if I teach X to Y?"
**Idea:** Add a "What-If" mode where you can:
1. Click a mon in the roster
2. Swap one of its moves for any TM/tutor move
3. Re-run the analysis with the modified moveset
4. See the verdict change in real-time

**Backend:** New endpoint `/api/boss_analysis_custom` accepting modified party data, or extend existing endpoint with `override_moves` parameter.
**Files:** New JS UI component, `boss.py` endpoint, `roster.py` override path.

### 2.2 Counter-Pick Suggestions
**Problem:** The tier list shows which species are good, but doesn't tell you *where to get them* or *how soon*.
**Idea:** For each boss, show a "Top Counter-Picks" card:
- Species name + sprite
- Where to catch (route name)
- How many badges needed to access
- What moveset makes it good
- Future value (is it useful later?)

**Files:** Cross-reference `boss_matchup_cache.json` rankings with `encounters.json` data. New `renderCounterPicks()` in `app.js`.

### 2.3 Damage Range Visualization per Plan Step
**Problem:** Plan steps show damage as "45%–52%" text. Hard to intuitively grasp.
**Idea:** Visual damage range bars for each step:
- Horizontal bar showing min-max damage range
- Color gradient from green (low) to red (high)
- Boss HP bar showing how much of total HP it removes
- KO probability indicator

**Files:** `renderPlanCards()` in `app.js`. Damage data already available in `step.damage_min`/`step.damage_max`.

### 2.4 Boss AI Behavior Preview
**Problem:** The "Boss AI Move Prediction" section shows move frequency but doesn't explain *why* the AI picks those moves.
**Idea:** Expand the AI prediction section to show:
- AI flags for this trainer (from `ai_flags` in boss data)
- What each flag means in plain English
- Predicted first-turn move (most likely)
- "Exploitable patterns" — e.g., "AI always uses setup on turn 1, you get a free hit"

**Files:** `renderMonteCarlo()` in `app.js`, add `ai_analysis` field from `ai_scripts.py` data.

### 2.5 Dynamic Tier List (Party-Aware)
**Problem:** The current tier list is pre-computed with 0IV/0EV worst case. Your actual party mons may perform differently.
**Idea:** Add a "Your Tiers" toggle that shows tier rankings using your *actual* party data (IVs, EVs, nature, item, current moveset). Highlight mons that over/under-perform vs the pre-computed baseline.

**Files:** New endpoint or parameter in `/api/boss_analysis`, compute tiers from actual matchup data in `roster.py`.

### 2.6 Plan Diff Comparison
**Problem:** When multiple plans exist, it's hard to compare them side by side.
**Idea:** Add a "Compare Plans" mode:
- Select 2 plans via checkboxes
- Show side-by-side step comparison
- Highlight differences (different lead, different switch points)
- Show which plan is safer at each step

**Files:** New `renderPlanComparison()` in `app.js`, CSS grid layout for side-by-side.

### 2.7 Boss Team Synergy Analysis
**Problem:** Boss mons are analyzed individually. But some bosses have team synergy (e.g., double battle partners, or type coverage that punishes a single counter).
**Idea:** Add a "Team Synergy" section that identifies:
- Shared type weaknesses across boss team (your one mon sweeps all)
- Type coverage the boss team collectively hits (no safe switch-in)
- Doubles-specific combos (Earthquake + Flying partner, etc.)

**Files:** New analysis in `boss.py`, cross-reference boss mon types/moves.

### 2.8 Item Optimization for Boss
**Problem:** Analysis uses current held items. Players could benefit from item swap suggestions.
**Idea:** "Item Optimization" section:
- Suggest best held item for each roster mon vs this boss
- "Equip X with Y Berry to survive Z's attack"
- "Give Choice Band to your lead for guaranteed OHKO"
- Show which items are available (from items tab inventory)

**Files:** Cross-reference `items_extra.json` effects with damage calcs. New `renderItemOptimization()`.

### 2.9 Evolution Timing Advisor
**Problem:** Some mons have evolution moves or stat boosts that change the analysis significantly.
**Idea:** For each roster mon, show:
- Current evolution stage
- Next evolution level requirement
- Moves gained/lost on evolution
- "Wait to evolve until LvX for [Move]" or "Evolve now for stat boost"

**Files:** Cross-reference `learnsets.json` + `evolutions.json` with current levels.

### 2.10 Boss Comparison with Real MC Data
**Problem:** `renderBossComparison()` uses a simple heuristic (team size + level cap). Not accurate.
**Idea:** Cache MC win rates from previous analyses. Show actual win rates in the comparison bar chart instead of the heuristic. Bosses you haven't analyzed yet keep the heuristic.

**Files:** Store MC results in `run_state`, new endpoint `/api/boss_comparison_stats`.

---

## Tier 3 — Major Features (1–3 days each)

### 3.1 Full Battle Replay Engine
**Problem:** Current replay is a basic step-through with approximate HP changes. Not visually compelling.
**Idea:** Pokemon Showdown-style replay:
- Animated HP bars with smooth transitions
- Move effect animations (screen flash for SE, shake for NVE)
- Status condition icons (🔥 burn, ⚡ para, 💤 sleep)
- Stat stage change indicators (+1, +2 badges)
- Turn counter with weather/terrain indicator
- "Critical moment" highlights (turns where death risk was high)

**Files:** Major rewrite of `renderReplayUI()`, new CSS animations, canvas-based or DOM-based animation system.

### 3.2 Multi-Boss Gauntlet Planner (Non-E4)
**Problem:** The gauntlet planner only works for E4. But many runs have multi-boss sequences (e.g., rival battles before E4, or consecutive gym leaders in a session).
**Idea:** Let users select multiple bosses and see:
- Combined resource drain across all fights
- Optimal team ordering for the sequence
- Which mons to save for later bosses
- "Can your team handle all 3 in a row without healing?"

**Files:** Extend gauntlet planner, new multi-boss simulation mode in `monte_carlo.py`.

### 3.3 Scenario Analysis — "Can I Win If..."
**Problem:** Analysis is binary — it shows what *will* happen with current team. Players want to explore alternatives.
**Idea:** Scenario builder:
- "What if I grind to level cap?" — re-run with projected levels
- "What if I catch X from route Y?" — add hypothetical mon
- "What if boss gets crit on turn 2?" — worst-case simulation
- "What if I lead with Z instead?" — quick plan comparison

**Files:** New `/api/scenario_analysis` endpoint, new UI panel with scenario controls.

### 3.4 Boss Analysis History & Progress Tracking
**Problem:** Each analysis is stateless — no memory of past analyses for the same boss.
**Idea:** Store analysis results per boss in run state:
- Show how your win rate changed as team improved
- "Last analysis: 45% win rate. Now: 78%!"
- Track which bosses you analyzed but didn't fight yet
- Post-boss comparison: "Plan said deathless, you lost 1 mon"

**Files:** New `boss_analysis_history` in `run_state.py`, new history section in UI.

### 3.5 Interactive Team Builder for Boss
**Problem:** The roster is auto-selected. Players may want to manually choose which mons to bring.
**Idea:** Drag-and-drop team builder:
- Show all available mons (party + PC)
- Drag 6 into a "boss team" slots
- Re-run analysis with custom team
- Compare auto-roster vs custom team win rates

**Files:** New drag-and-drop UI, extend `/api/boss_analysis` with `custom_roster` parameter.

### 3.6 Weather/Terrain Analysis
**Problem:** Weather moves (Rain Dance, Sunny Day) and terrain aren't factored into analysis.
**Idea:** Weather scenario panel:
- Show if any boss mon has weather-setting ability/move
- "If Drizzle Politoed sets rain: your Fire moves lose 50% power"
- Suggest weather counter-strategies
- Factor weather into MC simulation

**Files:** Weather already tracked in `battle_state.py` (`Weather` enum). Extend `monte_carlo.py` to report weather impact, add UI section.

---

## Tier 4 — Polish & Visual Enhancements

### 4.1 Verdict Card Animations
Animate the verdict badge appearance (scale-in + color flash). Animate the VS divider. Add particle effects for DEATHLESS verdict.

### 4.2 MC Gauge Animation
Animate the SVG gauge fill on load (stroke-dasharray transition from 0 to value). Animate the win % counter.

### 4.3 Plan Step Transitions
Add smooth expand/collapse animation for plan steps. Currently it's instant `display: none/block`.

### 4.4 Heatmap Color Scale
Replace the discrete 5-class system (great/good/neutral/risky/bad) with a continuous color gradient. Add a legend.

### 4.5 Tier List Sprites with Type Badges
Add small type badge overlays on tier list sprites so you can see type coverage at a glance.

### 4.6 Collapsible Sections with Memory
Add collapse/expand toggles to each section (Verdict, MC, Plans, etc.) and persist state in localStorage.

### 4.7 Per-Game Theme Accents
FRLG → red accent, Emerald → green accent, Crystal → blue/ice accent. Subtle but adds personality.

### 4.8 Plan Step Tooltips on Sprites
Hovering a plan step sprite should show the full mon tooltip (stats, moves, ability) using the existing `showTooltip()` system.

### 4.9 Boss Sprite Animations
Subtle CSS animation on boss sprites (gentle bounce or glow) to make the page feel alive.

### 4.10 Print-Friendly Plan View
Add a "Print Plan" button that renders the plan in a clean, printer-friendly layout. Useful for playing on a separate device.

---

## Tier 5 — Architecture & Backend Improvements

### 5.1 Incremental Analysis Cache
**Problem:** Every boss analysis re-computes everything from scratch (Smogon bridge calls, MC simulation).
**Idea:** Cache matchup data per boss. Only recompute when save file changes or team composition changes. Store in `run_state` or a separate cache file.

**Files:** New `analysis_cache.py`, modify `roster.py` to check cache first.

### 5.2 Streaming MC Results via SSE
**Problem:** MC simulation (1000 trials) takes several seconds. User sees nothing until complete.
**Idea:** Stream MC results via Server-Sent Events:
- First 100 trials → initial gauge (may change)
- Progressive refinement as more trials complete
- Final result when all 1000 done

**Files:** New SSE endpoint, modify `renderMonteCarlo()` to accept progressive updates.

### 5.3 Plan Quality Scoring
**Problem:** Plans are sorted by (deaths, risk, HP lost) but there's no overall quality score.
**Idea:** Composite plan quality score:
- Win rate weight: 40%
- Death risk weight: 30%
- HP preserved weight: 20%
- Simplicity (fewer switches) weight: 10%

**Files:** New scoring in `planner.py`, display as letter grade (A+ through D) on plan cards.

### 5.4 Revealed Moves Tracking
**Problem:** Boss moves are fully known in analysis. In actual gameplay, you discover moves during battle.
**Idea:** Track which boss moves have been "revealed" through previous fights. Analysis can show:
- Known moves (from previous encounters)
- Unknown moves (predicted from learnset)
- Confidence level per move

**Files:** `revealed_moves` already tracked in `BattleResults.revealed_moves`. Expose in API, add UI toggle.

### 5.5 Ability Interaction Modeling
**Problem:** Key abilities (Levitate, Intimidate, Sturdy, Focus Sash) aren't fully modeled in analysis.
**Idea:** Add ability interaction layer:
- Levitate → immune to Ground
- Intimidate → -1 Atk on switch-in (affects damage calcs)
- Sturdy → survives one hit at 1 HP (changes death predictions)
- Flash Fire → immune to Fire, boosts Fire moves

**Files:** Extend `battle_state.py` ability handling, `matchup.py` ability checks.

### 5.6 Deep Analysis Mode (Deterministic)
**Problem:** MC is stochastic — different results each run. For precise planning, deterministic analysis is better.
**Idea:** Implement the "deep" mode placeholder in `simulator.py`:
- Model exploitable AI patterns (setup turns, predictable switches)
- Find optimal play sequence with guaranteed outcomes
- Show "exploit window" turns where player has advantage

**Files:** `simulator.py` already has `deep` mode stub. Implement full deterministic analysis.

---

## Prioritized Implementation Order

| Priority | Idea | Impact | Effort | Dependencies |
|----------|------|--------|--------|-------------|
| 1 | 1.1 Verdict Key Factors | High | Low | None |
| 2 | 1.3 Plan Confidence Indicator | High | Low | None (data exists) |
| 3 | 1.6 Boss Defeated State | Medium | Low | None |
| 4 | 2.3 Damage Range Visualization | High | Medium | None |
| 5 | 1.2 Boss Team Stat Bars | Medium | Low | SPECIES_DATA lookup |
| 6 | 2.1 What-If Move Planner | Very High | Medium | New endpoint |
| 7 | 1.4 Heatmap Cell Hover Detail | Medium | Low | Enrich API data |
| 8 | 2.5 Dynamic Tier List | High | Medium | New computation |
| 9 | 2.2 Counter-Pick Suggestions | High | Medium | Encounter data cross-ref |
| 10 | 5.2 Streaming MC via SSE | High | Medium | New endpoint |
| 11 | 2.8 Item Optimization | High | Medium | Items data |
| 12 | 3.1 Full Battle Replay | Very High | High | Major UI work |
| 13 | 2.6 Plan Diff Comparison | Medium | Medium | UI work |
| 14 | 5.1 Incremental Cache | High | Medium | New cache layer |
| 15 | 3.3 Scenario Analysis | Very High | High | New endpoint + UI |
| 16 | 2.10 Real MC Boss Comparison | Medium | Medium | Run state storage |
| 17 | 5.5 Ability Interactions | Very High | High | Core battle system |
| 18 | 3.5 Interactive Team Builder | High | High | Drag-and-drop UI |

---

## Ready-to-Use AI Prompts

### Prompt 1: Quick Verdict & Plan Enhancements
```
Enhance the Boss Analysis tab in the Nuzlocke Helper web app with 4 improvements:

1. **Verdict Key Factors** — In renderVerdict() (app.js ~line 876), add a "key_factors" section
   below the threats row. The backend (web/api/boss.py api_boss_analysis) should compute 2-4
   bullet points explaining the verdict (e.g., "Gyarados outspeeds and 2HKOs everything",
   "No safe switch into Venusaur's Giga Drain"). Add a "key_factors" field to the API response.

2. **Plan Confidence Bars** — In renderPlanCards() (app.js ~line 1233), add a confidence bar
   below each plan's safety badge. Plans already have mc_win_rate attached by _run_monte_carlo()
   in roster.py. Show a colored bar: green >90%, yellow 70-90%, red <70%.

3. **Boss Defeated State** — In loadBossList() (app.js ~line 784), prefix defeated bosses
   with ✓ (based on badge count from dashboard data) and gray out their option text.
   Auto-select the next undefeated boss.

4. **Damage Range Bars** — In renderPlanCards(), replace the text-only "45%–52%" damage display
   with a visual horizontal bar showing the min-max range, colored by severity.

Files to modify: web/static/js/app.js, web/api/boss.py, web/static/css/style.css
Follow existing patterns: use api() helper, monCard() style, CSS variables for colors.
```

### Prompt 2: What-If Move Planner
```
Add an interactive "What-If Move Planner" to the Boss Analysis tab in the Nuzlocke Helper.

When a user clicks a mon in the Recommended Roster section, show a popup/modal with:
- The mon's current 4 moves
- A dropdown to replace each move with available TM/tutor/level-up moves
- A "Re-analyze" button that re-runs the boss analysis with the modified moveset
- Show the old vs new verdict side by side

Backend changes (web/api/boss.py):
- Add optional "move_overrides" parameter to /api/boss_analysis
- Format: {"species": "Charizard", "moves": ["Flamethrower", "Dragon Claw", "Earthquake", "Overheat"]}
- In analyze_boss_fight() (analysis/battle/roster.py), apply overrides before Smogon bridge call

Frontend changes (web/static/js/app.js):
- Add click handler on roster mon cards
- Build modal with move dropdowns (fetch available moves from /api/moves_for_species?species=X)
- Re-call /api/boss_analysis with overrides
- Show comparison toast: "Win rate: 72% → 89%!"

Files: web/api/boss.py, analysis/battle/roster.py, web/static/js/app.js, web/static/css/style.css
```

### Prompt 3: Counter-Pick & Encounter Integration
```
Add a "Top Counter-Picks" section to the Boss Analysis tab in Nuzlocke Helper.

For the selected boss, show 5-8 species that counter the boss well, with:
- Species sprite + name
- Tier rating (from boss_matchup_cache.json rankings)
- Where to catch it (route name from encounters.json)
- Badge requirement to access the route
- Best moveset vs this boss
- Future value score (how useful in later bosses)

Implementation:
1. New function in web/api/boss.py: cross-reference boss_matchup_cache rankings with
   encounters data to find obtainable counter-picks
2. Filter to only show species the player doesn't already have
3. Sort by tier score (S > A > B) then by accessibility (fewer badges needed first)
4. New renderCounterPicks() function in app.js
5. Add section in index.html after the tier list

Data sources: boss_matchup_cache.json (rankings), encounters.json (routes),
learnsets.json (moves), species.json (evolutions for level requirements)
```

### Prompt 4: Streaming Monte Carlo & Analysis Cache
```
Improve Boss Analysis performance with two backend enhancements:

1. **Streaming MC Results via SSE** — Convert the Monte Carlo simulation to stream results
   progressively via Server-Sent Events:
   - New endpoint: /api/boss_analysis_stream (SSE)
   - Send partial results after every 100 trials
   - Frontend updates the MC gauge/bars in real-time
   - Final event includes complete analysis (plans, heatmap, etc.)
   - Keep /api/boss_analysis as fallback for non-SSE clients

2. **Matchup Data Cache** — Cache Smogon bridge results per boss:
   - Cache key: (boss_name, party_species_hash, level_cap)
   - Store in a .mc_cache file next to the save state
   - Invalidate when save file changes (compare mtime)
   - Skip bridge call on cache hit, go straight to plan search + MC

Files: web/api/boss.py (new SSE endpoint), analysis/battle/roster.py (cache check),
bridge/smogon_bridge_client.py (cache storage), web/static/js/app.js (EventSource handling)
```

### Prompt 5: Full Battle Replay Engine
```
Rebuild the Battle Replay feature in the Boss Analysis tab as a Pokemon Showdown-style
visual replay engine.

Current state: Basic step-through with approximate HP changes (app.js renderReplayUI ~line 4215).
The replay uses plan step data which includes damage_min/damage_max, action, player/boss sprites.

New replay should include:
1. **Animated HP bars** — smooth CSS transitions when HP changes
2. **Move effect text** — "Super effective!", "Not very effective...", "Critical hit!"
3. **Status condition icons** — Show burn/para/poison/sleep icons when inflicted
4. **Stat stage badges** — +1, +2, -1 badges next to mon sprites
5. **Turn counter** with weather indicator
6. **Auto-play mode** — Play through steps automatically with 1.5s delay
7. **Speed control** — 0.5x, 1x, 2x playback speed
8. **Critical moment highlights** — Flash the border red on turns where death risk > 30%

The replay data source is the plan's steps array. Each step has: action, player, boss,
move, damage_min, damage_max, hp_after, crit_kills, death, immune_pivot.

Files: web/static/js/app.js (rewrite renderReplayUI + related functions),
web/static/css/style.css (new replay animations), web/templates/index.html (replay container)
```

---

## Summary

The Boss Analysis tab is already the most feature-rich part of the app with 13 sections backed by a sophisticated battle simulation engine. The highest-impact enhancements fall into three categories:

1. **Making existing data more visible** (verdict factors, plan confidence, damage bars, heatmap details) — low effort, high reward
2. **Adding interactivity** (what-if planner, team builder, scenario analysis) — medium effort, transforms the feature from passive viewer to active planning tool
3. **Improving the engine** (ability interactions, deterministic analysis, streaming MC) — high effort but makes every other feature more accurate
