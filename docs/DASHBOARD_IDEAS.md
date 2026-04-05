# Dashboard Enhancement Brainstorm

> **Purpose**: Comprehensive idea storm for the Nuzlocke Helper web dashboard.
> Each idea is rated by **Impact** (how much it improves the user experience) and
> **Effort** (implementation complexity) to help prioritize next steps.
>
> **Current state**: 9 tabs, 3075 lines of vanilla JS, 2092 lines of CSS, 463 lines
> of HTML. Flask backend with 6 API blueprints. No build tools or frameworks.

---

## Quick Reference: Current Tabs

| # | Tab | Key Features |
|---|-----|-------------|
| 1 | Dashboard | Badges, party grid, next boss preview, readiness checklist, PC box |
| 2 | Boss Analysis | Verdict, Monte Carlo (gauge/death dist/move freq/HP timeline), roster, battle plans, tier list, speed tiers, coverage warnings, heatmap, TM recs, resource tradeoffs |
| 3 | Route Tracker | Deep encounter analysis, best encounters, priority catches, full tracker grid, progression chain, gifts, trades |
| 4 | Coverage | Defensive grid, double weaknesses, offensive coverage, per-mon contribution |
| 5 | EXP & Value | EXP advisor (sub-tab), future value rankings (sub-tab), sack recommendation |
| 6 | Catch Calc | Species autocomplete, catch probability table, weaken/status options |
| 7 | Gauntlet | Section selector, overview stats, threats, team fitness, PC swap options |
| 8 | Team Prep (E4) | Boss range selector, SSE streaming, optimal team, fight-by-fight plans, prep checklist |
| 9 | Items | Held item recommendations, evolution stones, shop inventories |
| 10 | Graveyard | Death log, record death modal |

---

## Tier 1 — High Impact, Low Effort (Quick Wins)

### 1.1 Toast Notifications for Actions
**Impact: ★★★★★ | Effort: ★☆☆☆☆**

Currently, actions like claiming a route, recording a death, or marking an item collected
silently update the UI. Add a toast notification system:

- Slide-in toast at bottom-right: "✓ Route 3 claimed: Pidgey"
- Auto-dismiss after 3 seconds, manual dismiss on click
- Color-coded: green (success), yellow (warning), red (error)
- Stack multiple toasts vertically

**Implementation**: Add a `showToast(message, type)` function + CSS animation. Wrap existing
action handlers (`claimRoute`, `skipRoute`, `toggleCollect`, death confirm) to call it.

---

### 1.2 Keyboard Shortcuts
**Impact: ★★★★☆ | Effort: ★☆☆☆☆**

Power users navigating between tabs repeatedly would benefit from keyboard shortcuts:

- `1`–`9` — Switch to tab N
- `R` — Reload save
- `B` — Jump to boss analysis for current boss
- `Escape` — Close any open modal
- `?` — Show shortcut help overlay

**Implementation**: Single `keydown` event listener on `document`. A small help overlay
modal showing available shortcuts.

---

### 1.3 Persistent Active Tab
**Impact: ★★★★☆ | Effort: ★☆☆☆☆**

When the user reloads the page or switches games, they're always dumped back to the
Dashboard tab. Save the active tab to `localStorage` and restore it on load.

**Implementation**: 3 lines — save `tab.dataset.tab` to `localStorage` on click, restore
in initial load section.

---

### 1.4 Level Cap Progress Bar on Dashboard
**Impact: ★★★★☆ | Effort: ★☆☆☆☆**

Show a visual progress bar comparing team levels to the next boss's level cap:

```
Level Cap: 36
[████████████░░░░] 30/36 (Snorlax highest)
⚠ Charizard Lv38 — OVER CAP!
```

Color-code: green (under cap), yellow (within 2), red (over cap). Show over-level
warnings from the `hardcore` data already returned by `/api/dashboard`.

**Implementation**: Add a `level-cap-bar` div to dashboard section. Render from existing
`data.boss_level_cap` and party level data.

---

### 1.5 Mini Coverage Summary on Dashboard
**Impact: ★★★★☆ | Effort: ★★☆☆☆**

Add a compact type coverage row to the dashboard showing defensive gaps at a glance:

```
🛡️ Coverage: ✅ 14 types covered  ⚠️ No Ice resist  ⚠️ No Dark resist
```

This saves a trip to the Coverage tab for a quick check.

**Implementation**: Add a `/api/coverage_summary` endpoint (or compute client-side from
existing coverage data). Render as a single row of type badge pills with gap indicators.

---

### 1.6 Boss History / Defeated Bosses Tracker
**Impact: ★★★★☆ | Effort: ★★☆☆☆**

Show which bosses are already defeated on the Dashboard and Boss Analysis tabs:

- Dashboard: "✓ Brock, ✓ Misty, ▶ Lt. Surge (next), ○ Erika, ..."
- Boss Analysis: Gray out defeated bosses in the dropdown
- Use existing badge count + boss progression data to determine

**Implementation**: The `/api/dashboard` already returns `boss_name` (next boss). Add a
`defeated_bosses` list. Render as a horizontal boss timeline on dashboard.

---

### 1.7 Empty State Improvements
**Impact: ★★★☆☆ | Effort: ★☆☆☆☆**

Several tabs show unhelpful empty states. Improve them:

- **Coverage** (no party): "Load a save file to see team coverage analysis"
- **EXP Advisor** (no data): "EXP data requires a save file with party Pokémon"
- **Items** (no recommendations): "All recommended items collected! 🎉"
- **Graveyard** (no deaths): Already good — "No deaths yet — keep it up!"

Add helpful icons and action buttons (e.g., "Reload Save" if no data).

---

## Tier 2 — High Impact, Medium Effort

### 2.1 Interactive Plan Steps (Expandable Damage Calcs)
**Impact: ★★★★★ | Effort: ★★★☆☆**

Battle plan steps currently show a one-line summary. Make each step expandable to reveal
the full damage calculation:

```
▸ Step 3: Snorlax use Body Slam vs Exeggutor
  [Expand] → Min: 42% (148 HP) — Max: 52% (184 HP) — Avg: 47%
             Crit: 94% (2HKO) — Effect: 30% paralyze chance
```

This gives hardcore players the exact numbers they need without cluttering the default view.

**Implementation**: Add a `detail` field to plan steps from the backend. Toggle visibility
on click. Style as a nested detail panel.

---

### 2.2 Run Summary / Statistics Panel
**Impact: ★★★★★ | Effort: ★★★☆☆**

Add a new section (or dedicated tab) showing overall run statistics:

- **Run time**: Total playtime from save file
- **Bosses defeated**: X/Y with timeline
- **Deaths**: Total count, deaths per boss section, most dangerous boss
- **Encounters**: Routes claimed/skipped/remaining, dupe count
- **Team composition**: Type distribution pie chart, average level
- **Coverage score**: Overall defensive/offensive coverage percentage
- **Items collected**: X/Y available items

This gives a "run health" overview that's currently scattered across tabs.

**Implementation**: New `/api/run_summary` endpoint aggregating data from existing sources.
Render as a dashboard card or new "Stats" tab.

---

### 2.3 Route Tracker Filtering & Search
**Impact: ★★★★☆ | Effort: ★★☆☆☆**

The route tracker can show 30+ routes. Add filtering controls:

- **Status filter**: All / Open / Caught / Skipped / Duped
- **Boss section filter**: Show routes for specific boss section
- **Text search**: Search route names or species
- **Sort options**: By route name, by status, by boss progression

**Implementation**: Add a filter bar above the tracker grid. Filter the existing
`route_status` data client-side (no API changes needed).

---

### 2.4 What-If Move Planner
**Impact: ★★★★★ | Effort: ★★★★☆**

Allow users to explore "what if I teach X move to Y mon?" scenarios:

- Select a Pokémon from party/PC
- Select a move (from learnset + available TMs/tutors)
- See how it changes the boss analysis verdict, coverage, tier ranking

This is the single most-requested feature for nuzlocke planning tools.

**Implementation**: New `/api/what_if` endpoint that accepts `{species, moves, boss}`
and returns modified analysis. UI: modal or side panel with dropdowns.

---

### 2.5 Damage Range Visualization Bars
**Impact: ★★★★☆ | Effort: ★★☆☆☆**

Instead of text-only damage ranges, show visual damage bars in plan steps:

```
Body Slam → Exeggutor: [██████████░░░░░░░░] 42-52%
Shadow Ball → Exeggutor: [████████████████░░] 85-98%
```

Color-code: green (safe), yellow (risky), red (lethal). Show crit range separately.

**Implementation**: Add `damage_min`/`damage_max` to plan step data. Render as CSS bars
alongside existing HP bars.

---

### 2.6 Evolution Coverage Preview
**Impact: ★★★★☆ | Effort: ★★★☆☆**

In the Coverage tab, show a "If evolved" toggle for each Pokémon:

```
☐ Eevee → Vaporeon: +Water resist, +Ice coverage
☐ Eevee → Jolteon: +Electric resist, +Electric coverage
☐ Eevee → Flareon: +Fire resist, +Fire coverage
```

Clicking a toggle updates the coverage grid in real-time.

**Implementation**: Use existing `evolutions.json` data. Compute coverage deltas
client-side from type data. Toggle buttons per mon with evolution targets.

---

### 2.7 Grinding Route Recommendations
**Impact: ★★★★☆ | Effort: ★★★☆☆**

In the EXP Advisor, add a "Best Grinding Spots" section:

- Show routes with highest average EXP yield
- Factor in type advantage (can your mon kill the wilds safely?)
- Show EXP/hour estimate based on average battle length
- Highlight routes accessible with current HMs

**Implementation**: New `/api/grinding_routes` endpoint. Cross-reference encounter
data (species, levels) with EXP yield formula and team matchup data.

---

### 2.8 Boss Difficulty Comparison View
**Impact: ★★★★☆ | Effort: ★★★☆☆**

In Boss Analysis, add a "Compare All" mode showing all remaining bosses ranked by difficulty:

```
Difficulty Ranking (based on current team):
🔴 Erika — DANGEROUS (2 deaths) — 23% win rate
🟡 Koga — WINNABLE (1 death) — 67% win rate
🟢 Sabrina — DEATHLESS — 94% win rate
```

Quick-scan view to identify which bosses need preparation.

**Implementation**: Use existing pre-computed tier list data. Add a summary view mode
that shows all bosses in a compact ranked list.

---

### 2.9 Death Statistics & Prevention Tips
**Impact: ★★★★☆ | Effort: ★★☆☆☆**

Enhance the Graveyard tab with analytics:

- **Death by type chart**: Which types killed most mons?
- **Death by boss**: Which boss is the deadliest?
- **Average death level**: At what level do most deaths occur?
- **Prevention tips**: "3 deaths to Water moves — consider a Water resist"
- **Death timeline**: Visual timeline with boss markers

**Implementation**: Compute stats from existing `graveyard` data (species, cause, level).
Add a statistics card above the graveyard grid.

---

### 2.10 Shopping List & Item Priority
**Impact: ★★★★☆ | Effort: ★★☆☆☆**

Enhance the Items tab with:

- **Priority ranking**: Sort items by impact on next boss (already partially done)
- **Shopping list**: Compile all affordable items from shops into one list
- **Budget tracker**: Show current money vs total cost of recommended purchases
- **Collected progress bar**: "12/30 recommended items collected"

**Implementation**: Use existing `/api/items` data + money from dashboard. Add computed
priority scores and a summary card.

---

## Tier 3 — High Impact, Higher Effort (Major Features)

### 3.1 Visual Route Map
**Impact: ★★★★★ | Effort: ★★★★★**

Replace the text-based route tracker with an interactive map:

- SVG/Canvas map of the game region
- Routes colored by status (green=caught, yellow=open, gray=skipped, red=locked)
- Click a route to see encounter pool and claim/skip
- Boss locations marked with icons
- Current position highlighted
- HM-gated routes show lock icons with requirements

This would be the single biggest UX improvement but requires game-specific map assets.

**Implementation**: Create SVG maps for each region (Kanto, Hoenn, Johto, Sinnoh, Unova).
Overlay route polygons with click handlers. Significant asset creation effort.

---

### 3.2 Real-Time Save Watch (Auto-Reload)
**Impact: ★★★★★ | Effort: ★★★☆☆**

Instead of manually clicking "Reload", watch the save file for changes:

- Use `watchdog` (Python) or `inotify` to detect save file modifications
- WebSocket push to browser when save changes
- Auto-refresh all tabs with new data
- Show a subtle "Save updated — data refreshed" notification

This eliminates the reload cycle entirely when playing on an emulator.

**Implementation**: Flask-SocketIO for WebSocket. `watchdog` for file watching.
Background thread in Flask app.

---

### 3.3 Team Builder / Sandbox Mode
**Impact: ★★★★★ | Effort: ★★★★★**

A dedicated tab for experimenting with team compositions:

- Drag-and-drop party arrangement
- Add/remove mons from PC
- Simulate moveset changes
- See real-time impact on coverage, boss matchups, tier rankings
- "Optimize" button that runs E4 prep algorithm
- Save/load team configurations

This turns the app from an analyzer into a planning tool.

**Implementation**: New tab with drag-and-drop UI. Backend endpoints for team
evaluation. Significant frontend work (drag-drop, real-time updates).

---

### 3.4 Battle Replay / Step-Through Mode
**Impact: ★★★★☆ | Effort: ★★★★☆**

Make Monte Carlo battle plans interactive:

- Step through a plan turn-by-turn
- See HP bars animate at each step
- Branch at any point: "What if the boss uses X instead?"
- Show AI reasoning: "Boss chose Crunch because it's super effective"
- Replay critical moments in slow motion

**Implementation**: Store full MC simulation state per turn. New UI mode with
play/pause/step controls. Animate sprites and HP bars.

---

### 3.5 Run Comparison / History
**Impact: ★★★★☆ | Effort: ★★★★☆**

Track run progress over time and compare:

- Save snapshots of team state at each reload
- Show team evolution timeline (catches, deaths, evolutions)
- Compare current run to previous runs (same game)
- "Run pace" indicator: ahead/behind typical progression
- Milestone tracking: deathless gym streaks, level pace

**Implementation**: `team_history` already exists in run_state. Add visualization
and comparison logic. Store historical run data.

---

### 3.6 Mobile-First Redesign
**Impact: ★★★★★ | Effort: ★★★★★**

While responsive breakpoints exist, the dashboard is designed for desktop. A mobile-first
redesign would include:

- Bottom navigation bar (tab bar at bottom on mobile)
- Swipe between tabs
- Collapsible cards default to collapsed on mobile
- Touch-friendly action buttons (larger hit targets)
- Simplified views: compact mon cards, summary-only plans
- Pull-to-refresh for save reload
- Add to homescreen (PWA manifest)

**Implementation**: Significant CSS rework. Consider a separate mobile layout.
Add `manifest.json` and service worker for PWA.

---

## Tier 4 — Polish & Micro-Interactions

### 4.1 Loading Skeletons
**Impact: ★★★☆☆ | Effort: ★★☆☆☆**

Replace "Loading..." text with animated skeleton cards that match the final layout:

- Mon card skeletons (gray pulsing rectangles)
- Plan step skeletons
- Coverage grid skeletons

Gives perceived performance improvement.

---

### 4.2 Animated Tab Transitions
**Impact: ★★★☆☆ | Effort: ★★☆☆☆**

Add fade or slide transitions when switching tabs:

```css
.tab-content { animation: fadeIn 0.2s ease-out; }
@keyframes fadeIn { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
```

---

### 4.3 Sprite Lazy Loading
**Impact: ★★★☆☆ | Effort: ★☆☆☆☆**

Add `loading="lazy"` to all sprite images. For the tracker with 100+ sprites, this
significantly reduces initial load time.

---

### 4.4 Plan Export as Image/Text
**Impact: ★★★★☆ | Effort: ★★☆☆☆**

Add a "Copy Plan" button on each battle plan that formats it as shareable text:

```
Boss: Misty (Cap 18)
Verdict: WINNABLE (1 death risk) · 73% win rate

Plan 1: Lead Ivysaur [CHIP_FIRST]
1. Ivysaur Razor Leaf → Staryu (42-52%)
2. Ivysaur Razor Leaf → Staryu KO ✓
3. Ivysaur vs Starmie — SWITCH → Pikachu
4. Pikachu Thunderbolt → Starmie (85-98%)
```

Also support copying as Discord-formatted markdown.

---

### 4.5 Boss AI Move Prediction Display
**Impact: ★★★★☆ | Effort: ★★☆☆☆**

The Monte Carlo already tracks boss move frequency. Show it more prominently:

- In the verdict card, show "Boss predicted moves: Crunch 60%, Ice Beam 25%, Surf 15%"
- Color-code by danger level to your team
- Show which of your mons are vulnerable to each predicted move

---

### 4.6 Encounter Probability Display
**Impact: ★★★☆☆ | Effort: ★★☆☆☆**

In the route tracker, show encounter rates:

```
Route 3: 🌿 Grass
  Spearow 30% ■■■■■■░░░░
  Nidoran♀ 20% ■■■■░░░░░░
  Nidoran♂ 20% ■■■■░░░░░░
  Mankey 15% ■■■░░░░░░░░
  Jigglypuff 5% ■░░░░░░░░░
```

Helps players decide which encounters are worth pursuing.

---

### 4.7 Collapsible Sections Memory
**Impact: ★★☆☆☆ | Effort: ★☆☆☆☆**

Remember which sections the user has collapsed/expanded in `localStorage`:
- Tracker boss sections
- Shop inventories
- Plan cards
- Deep encounter analysis sections

---

### 4.8 Dark Theme Color Variants per Game
**Impact: ★★★☆☆ | Effort: ★★☆☆☆**

Subtle theme color shifts based on the active game:

- FRLG: Red accent (current)
- Emerald: Green accent
- Crystal: Blue/ice accent
- Platinum: Silver/platinum accent
- HGSS: Gold accent

Changes `--accent` CSS variable based on game selection.

---

## Tier 5 — Architecture & Technical Debt

### 5.1 JavaScript Module Split
**Impact: ★★★★☆ | Effort: ★★★☆☆**

Split `app.js` (3075 lines) into logical modules:

```
js/
  app.js          — Entry point, tab switching, initialization
  api.js          — API helpers, endpoints
  sprites.js      — Sprite URL builders, species mapping
  dashboard.js    — Dashboard tab
  boss.js         — Boss analysis tab
  tracker.js      — Route tracker tab
  coverage.js     — Coverage tab
  exp.js          — EXP & value tab
  catch.js        — Catch calculator tab
  gauntlet.js     — Gauntlet tab
  e4prep.js       — E4 prep tab
  items.js        — Items tab
  graveyard.js    — Graveyard tab
  components.js   — Shared components (monCard, tooltip, toast)
```

Use ES modules (`<script type="module">`) — no build tool needed.

---

### 5.2 CSS Architecture Cleanup
**Impact: ★★★☆☆ | Effort: ★★☆☆☆**

Split `style.css` (2092 lines) into logical files:

```
css/
  base.css        — Variables, reset, typography
  layout.css      — Top bar, tabs, cards, grid
  components.css  — Mon cards, badges, buttons, modals
  boss.css        — Boss analysis specific styles
  tracker.css     — Route tracker specific styles
  coverage.css    — Coverage grid styles
  battle.css      — Plan cards, MC gauge, timeline
  themes.css      — Dark/light theme overrides
```

---

### 5.3 State Management Pattern
**Impact: ★★★★☆ | Effort: ★★★☆☆**

Replace the 12+ `XxxLoaded` boolean flags with a simple state object:

```javascript
const state = {
  activeTab: 'dashboard',
  loaded: new Set(),
  currentBoss: null,
  partyData: [],
  graveyardData: null,
  // ...
};

function markLoaded(tab) { state.loaded.add(tab); }
function isLoaded(tab) { return state.loaded.has(tab); }
function resetAll() { state.loaded.clear(); /* ... */ }
```

---

### 5.4 Error Boundary Pattern
**Impact: ★★★☆☆ | Effort: ★★☆☆☆**

Add consistent error handling for API calls:

```javascript
async function safeApi(path, opts) {
  try {
    const data = await api(path, opts);
    if (data.error) {
      showToast(data.error, 'error');
      return null;
    }
    return data;
  } catch (e) {
    showToast('Network error — is the server running?', 'error');
    return null;
  }
}
```

Replace all raw `api()` calls in tab loaders.

---

## Suggested Implementation Order

Based on impact-to-effort ratio and dependencies:

| Priority | Feature | Tier | Rationale |
|----------|---------|------|-----------|
| 1 | Toast notifications | 1.1 | Immediate UX improvement, tiny effort |
| 2 | Persistent active tab | 1.3 | 3-line change, eliminates constant frustration |
| 3 | Keyboard shortcuts | 1.2 | Power user favorite, minimal code |
| 4 | Level cap progress bar | 1.4 | Uses existing data, high visual impact |
| 5 | Empty state improvements | 1.7 | Polish pass, helps new users |
| 6 | Plan export as text | 4.4 | Sharing plans is a common need |
| 7 | Mini coverage on dashboard | 1.5 | Saves tab switching |
| 8 | Boss defeated tracker | 1.6 | Visual progress indicator |
| 9 | Route tracker filtering | 2.3 | Essential when tracker gets long |
| 10 | Damage range bars | 2.5 | Visual improvement to most-used feature |
| 11 | JS module split | 5.1 | Enables faster development going forward |
| 12 | Run summary panel | 2.1 | "Health check" view for the entire run |
| 13 | What-if move planner | 2.4 | Killer feature for planning |
| 14 | Boss difficulty comparison | 2.8 | Quick-scan for preparation priorities |
| 15 | Death statistics | 2.9 | Enhanced graveyard analytics |
| 16 | Real-time save watch | 3.2 | Eliminates manual reload cycle |
| 17 | Visual route map | 3.1 | Biggest UX improvement, biggest effort |
| 18 | Team builder sandbox | 3.3 | Full planning mode |

---

## Prompts for AI Implementation

### Prompt 1: "Start with Quick Wins"
> Implement the following dashboard enhancements in order:
> 1. Toast notification system (showToast function + CSS)
> 2. Persistent active tab (localStorage save/restore)
> 3. Keyboard shortcuts (1-9 for tabs, R for reload, Escape for modals)
> 4. Level cap progress bar on dashboard
> 5. Empty state improvements for all tabs
>
> Follow existing code patterns in app.js and style.css. No new dependencies.

### Prompt 2: "Enhance Boss Analysis"
> Add these features to the Boss Analysis tab:
> 1. Expandable damage calc details in plan steps
> 2. Visual damage range bars (min-max as colored CSS bars)
> 3. Boss AI move prediction display (from MC move_frequency data)
> 4. Plan export as formatted text (copy to clipboard)
> 5. Boss difficulty comparison view (all bosses ranked)
>
> Use existing API data. Add new backend endpoints only if needed.

### Prompt 3: "Improve Route Tracker"
> Enhance the Route Tracker tab with:
> 1. Filter bar (status filter, boss section filter, text search)
> 2. Encounter probability bars (show % chance per species)
> 3. Dupe clause visual indicators (family already owned badges)
> 4. Batch skip action (select multiple routes → skip all)
> 5. Collapsible section memory (localStorage)
>
> Filter/search should be client-side only (no API changes).

### Prompt 4: "Add Run Summary"
> Create a new "Stats" tab or dashboard section showing:
> 1. Run overview (playtime, bosses defeated X/Y, deaths, encounters claimed)
> 2. Team composition (type distribution, average level, coverage score)
> 3. Death analytics (by type, by boss, average death level, prevention tips)
> 4. Item collection progress (X/Y collected, shopping list with budget)
> 5. Boss timeline (defeated → current → upcoming with difficulty indicators)
>
> Add a `/api/run_summary` endpoint that aggregates data from existing sources.

### Prompt 5: "Refactor JavaScript Architecture"
> Split app.js (3075 lines) into ES modules without adding build tools:
> 1. Create js/modules/ directory with one file per tab
> 2. Extract shared components (monCard, tooltip, toast) to components.js
> 3. Use ES module import/export syntax
> 4. Update index.html to use `<script type="module">`
> 5. Replace 12+ XxxLoaded flags with a state management object
> 6. Add consistent error handling via safeApi() wrapper
>
> Maintain all existing functionality. Test with all 9 tabs.

---

## Notes

- All ideas maintain the project's vanilla JS + Flask architecture (no React/Vue/etc.)
- Backend changes follow existing patterns (Flask blueprints in `web/api/`, `api_error()` helper)
- New features should work with game switcher (not just FRLG)
- Consider graceful degradation for games without full data
- Mobile responsiveness should be tested for all new features
