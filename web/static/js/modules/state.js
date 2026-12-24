/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Centralized State Management
   ═══════════════════════════════════════════════════════════════════ */

import { $, $$ } from "./utils.js";

// ── Application state singleton ──────────────────────────────────────────────

export const state = {
  loaded: new Set(),
  currentBoss: null,
  graveyardData: null,
  lastPartyData: [],
  missingMons: [],  // left the save, not recorded as dead yet
  prepBossList: [],
  deepEncounterAbort: null,
  _partyTiers: null,
  _preComputedTiers: {},
  _showPartyTiers: false,
  _trackerFiltersReady: false,
  trackerRawData: null,

  markLoaded(tab) { this.loaded.add(tab); },
  isLoaded(tab) { return this.loaded.has(tab); },
  resetTab(tab) { this.loaded.delete(tab); },
  resetAll() {
    this.loaded.clear();
    this.currentBoss = null;
    this.graveyardData = null;
    this.prepBossList = [];
    this._partyTiers = null;
    this._preComputedTiers = {};
    this._showPartyTiers = false;
  },
};

// ── Tab loader registry ──────────────────────────────────────────────────────
// Populated by the entry point after all modules are loaded.
// Each key maps to a no-arg async function.

export const TAB_LOADERS = {};

export const TAB_MIGRATION = {
  boss: "battle", tracker: "routes", items: "resources",
  gauntlet: "resources", e4prep: "team", catch: "resources",
  coverage: "team", graveyard: null, history: null,
  expvalue: "team", teambuilder: "team",
};

// ── State reset helpers ──────────────────────────────────────────────────────

export function resetAndReloadAll() {
  state.resetAll();
  // These are set by the entry point to avoid circular imports
  if (TAB_LOADERS._loadDashboard) TAB_LOADERS._loadDashboard();
  const activeTab = $(".tab.active");
  if (activeTab) {
    const tab = activeTab.dataset.tab;
    const loader = TAB_LOADERS[tab];
    if (loader) loader();
  }
}

export function resetAndReloadCurrentTab() {
  const activeTab = $(".tab.active");
  if (!activeTab) return;
  const tab = activeTab.dataset.tab;
  state.resetTab(tab);
  const loader = TAB_LOADERS[tab];
  if (loader) loader();
}
