/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Entry Point
   Wires all ES modules together, populates TAB_LOADERS registry,
   exposes inline onclick handlers via window.*, and triggers initial load.
   ═══════════════════════════════════════════════════════════════════ */

// ── Foundation modules ──────────────────────────────────────────────────────
import { state, TAB_LOADERS, resetAndReloadAll } from "./modules/state.js";
import { switchTab, loadTeamTab, loadResourcesTab,
         initKeyboardShortcuts, initTabClickHandlers, initPanelButtons,
         initSubTabs, closePanel, closeAllPanels, toggleAdvancedAnalysis } from "./modules/ui/index.js";

// ── Feature modules ─────────────────────────────────────────────────────────
import { loadDashboard } from "./modules/dashboard.js";
import { loadBossList, runBossAnalysis, initBossButtons } from "./modules/boss/index.js";
import { loadTracker, claimRoute, skipRoute } from "./modules/tracker/index.js";
import { loadGraveyard, initDeathModal } from "./modules/graveyard.js";
import { loadItems, toggleCollect } from "./modules/items.js";
import { loadCoverage } from "./modules/coverage.js";
import { loadExp } from "./modules/exp.js";
import { loadValue } from "./modules/value.js";
import { initCatch, initCatchButton } from "./modules/catch.js";
import { initGauntlet, initGauntletButton } from "./modules/gauntlet.js";
import { loadE4Prep } from "./modules/e4-prep/index.js";
import { loadGameSelector, initGameSelectorEvents, initTheme, initLazyLoading } from "./modules/game-selector.js";
import { startSaveWatch } from "./modules/save-watch.js";
import { loadHistory } from "./modules/history.js";
import { loadTeamBuilder } from "./modules/team-builder.js";
import { loadRoutePlan } from "./modules/route-plan.js";
import { loadViability } from "./modules/viability.js";
import { loadHmPlanner, initHmPlanner } from "./modules/hm-planner.js";
import { loadGrinding, initGrinding } from "./modules/grinding.js";
import { loadEvolution } from "./modules/evolution.js";
import { initPrep } from "./modules/prep.js";
import { loadMovePlanner } from "./modules/move-planner/index.js";

// ── Populate TAB_LOADERS registry ───────────────────────────────────────────
// Used by state.js resetAndReloadAll() to reload all tabs after game switch.
Object.assign(TAB_LOADERS, {
  _loadDashboard: loadDashboard,
  _loadBossList: loadBossList,

  dashboard: loadDashboard,
  battle: loadBossList,
  routes: () => { loadRoutePlan(); return loadTracker(); },
  tracker: loadTracker,
  team: loadTeamTab,
  coverage: loadCoverage,
  expvalue: loadExp,
  value: loadValue,
  e4prep: loadE4Prep,
  teambuilder: loadTeamBuilder,
  moveplanner: loadMovePlanner,
  evolution: loadEvolution,
  hmplanner: loadHmPlanner,
  grinding: loadGrinding,
  resources: loadResourcesTab,
  items: loadItems,
  gauntlet: initGauntlet,
  catch: initCatch,
  graveyard: () => loadGraveyard(),
  history: () => { loadViability(); return loadHistory(); },
});

// ── Expose inline onclick handlers to window ────────────────────────────────
// These are called from dynamically generated HTML onclick attributes.
window.claimRoute = claimRoute;
window.skipRoute = skipRoute;
window.toggleCollect = toggleCollect;
window.runBossAnalysis = runBossAnalysis;
window.switchTab = switchTab;
window.closePanel = closePanel;
window.closeAllPanels = closeAllPanels;
window.toggleAdvancedAnalysis = toggleAdvancedAnalysis;

// ── Initialize UI event listeners ───────────────────────────────────────────
initKeyboardShortcuts();
initTabClickHandlers();
initPanelButtons();
initSubTabs();
initBossButtons();
initPrep();
initHmPlanner();
initGrinding();
// Both plans follow the boss chosen in the Battle tab
document.getElementById("boss-select").addEventListener("change", () => {
  state.loaded.delete("hmplanner");
  state.loaded.delete("grinding");
});
initDeathModal();
initCatchButton();
initGauntletButton();
initGameSelectorEvents();
initTheme();
initLazyLoading();

// ── Initial load ────────────────────────────────────────────────────────────
loadGameSelector();
loadDashboard();

// Restore persisted active tab
const savedTab = localStorage.getItem("nuzlocke_active_tab");
if (savedTab) switchTab(savedTab);

// Start save watch (polling every 5s)
startSaveWatch(5000);
