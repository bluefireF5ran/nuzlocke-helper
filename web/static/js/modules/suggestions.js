/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Changes detected when the save is reloaded
   ═══════════════════════════════════════════════════════════════════ */

import { showToast } from "./api.js";
import { state } from "./state.js";

// The server moves its baseline on every reload, so the reply to that reload is
// the only chance to show these changes. Lost mons stay in state.missingMons
// until they are recorded, because the save no longer lists them.
export function showSuggestions(suggestions) {
  const { potential_deaths: gone = [], potential_encounters: caught = [] } = suggestions || {};
  const names = list => list.map(m => `${m.species} Lv ${m.level}`).join(", ");
  if (gone.length) {
    state.missingMons.push(...gone);
    showToast(`☠ No longer in the save: ${names(gone)}. If it died, record it in the Graveyard.`, "warning", true);
  }
  if (caught.length) {
    showToast(`New Pokémon: ${names(caught)}. Claim its route in Routes.`, "info", true);
  }
}
