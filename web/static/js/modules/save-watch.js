/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Save Watch (Polling-Based Auto-Reload)
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { api, showToast } from "./api.js";
import { resetAndReloadAll } from "./state.js";

let _saveWatchTimer = null;
let _lastSaveMtime = 0;

export function startSaveWatch(intervalMs = 5000) {
  const indicator = $("#save-watch-indicator");
  if (!indicator) return;
  indicator.style.display = "inline-flex";
  if (_saveWatchTimer) clearInterval(_saveWatchTimer);
  _saveWatchTimer = setInterval(async () => {
    try {
      const data = await api("/api/save_status");
      if (!data.exists) return;
      if (_lastSaveMtime > 0 && data.mtime > _lastSaveMtime) {
        indicator.classList.add("refreshing");
        showToast("💾 Save file updated — refreshing data…", "info");
        const reload = await api("/api/reload", { method: "POST" });
        showSuggestions(reload.suggestions);
        resetAndReloadAll();
        setTimeout(() => indicator.classList.remove("refreshing"), 1500);
      }
      _lastSaveMtime = data.mtime;
    } catch (e) { /* silently ignore polling errors */ }
  }, intervalMs);
}

// The server moves its baseline on every reload, so this is the only moment
// these changes can be shown.
function showSuggestions(suggestions = {}) {
  const names = list => (list || []).map(m => `${m.species} Lv ${m.level}`).join(", ");
  const gone = names(suggestions.potential_deaths);
  const caught = names(suggestions.potential_encounters);
  if (gone) showToast(`☠ No longer in the save: ${gone}. If it died, record it in the Graveyard.`, "warning", true);
  if (caught) showToast(`New Pokémon: ${caught}. Claim its route in Routes.`, "info", true);
}

export function stopSaveWatch() {
  if (_saveWatchTimer) {
    clearInterval(_saveWatchTimer);
    _saveWatchTimer = null;
  }
  const indicator = $("#save-watch-indicator");
  if (indicator) indicator.style.display = "none";
}
