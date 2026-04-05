/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Run History / Timeline
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { speciesNameToSprite } from "./utils.js";
import { safeApi } from "./api.js";

export async function loadHistory() {
  const container = $("#history-timeline");
  const emptyEl = $("#history-empty");
  const statsCard = $("#history-stats-card");
  const statsGrid = $("#history-stats-grid");
  const eventsCard = $("#history-events-card");
  const eventsList = $("#history-events-list");

  container.innerHTML = "";
  emptyEl.style.display = "none";
  statsCard.style.display = "none";
  eventsCard.style.display = "none";

  const data = await safeApi("/api/run_history");
  if (!data) return;

  const milestones = data.milestones || [];
  const graveyard = data.graveyard || [];

  if (milestones.length === 0) {
    emptyEl.style.display = "";
    return;
  }

  // Build timeline entries — interleave milestones and deaths
  const events = [];
  for (const m of milestones) {
    events.push({ type: "milestone", ...m });
  }
  for (const g of graveyard) {
    events.push({ type: "death", timestamp: g.timestamp || "", ...g });
  }
  // Sort by timestamp (best effort)
  events.sort((a, b) => (a.timestamp || "").localeCompare(b.timestamp || ""));

  for (const evt of events) {
    const entry = document.createElement("div");
    if (evt.type === "death") {
      entry.className = "history-entry history-death";
      const timeStr = evt.timestamp ? new Date(evt.timestamp).toLocaleString() : "";
      entry.innerHTML = `
        <div class="history-entry-header">
          <strong>☠ ${evt.species || "Unknown"}</strong>
          <span class="history-entry-time">${timeStr}</span>
        </div>
        <div style="font-size:12px;color:var(--text-dim)">
          ${evt.level ? `Lv.${evt.level}` : ""} ${evt.cause ? "— " + evt.cause : ""}
        </div>`;
    } else {
      entry.className = "history-entry";
      const timeStr = evt.timestamp ? new Date(evt.timestamp).toLocaleString() : "";
      const partyHTML = (evt.party || []).map(m => {
        const sp = speciesNameToSprite(m.species || "?");
        return `<span class="history-entry-mon">
          <img src="/sprites/pokemon/firered-leafgreen/normal/${sp}.png" alt="${m.species}" loading="lazy"
               onerror="this.style.display='none'">
          ${m.species} Lv.${m.level}
        </span>`;
      }).join("");
      entry.innerHTML = `
        <div class="history-entry-header">
          <strong>Snapshot</strong>
          <span class="history-entry-time">${timeStr}</span>
          <span class="history-entry-badges">${evt.badges || 0} badges</span>
        </div>
        <div class="history-entry-party">${partyHTML}</div>`;
    }
    container.append(entry);
  }

  // Run statistics
  if (milestones.length > 1) {
    statsCard.style.display = "";
    const first = milestones[0];
    const last = milestones[milestones.length - 1];
    const totalDeaths = graveyard.length;
    const avgLvl = last.party && last.party.length > 0
      ? Math.round(last.party.reduce((s, m) => s + (m.level || 0), 0) / last.party.length)
      : 0;
    const uniqueSpecies = new Set();
    milestones.forEach(m => (m.party || []).forEach(p => uniqueSpecies.add(p.species)));

    statsGrid.innerHTML = `
      <div class="death-stat"><div class="death-stat-value">${milestones.length}</div><div class="death-stat-label">Snapshots</div></div>
      <div class="death-stat"><div class="death-stat-value">${totalDeaths}</div><div class="death-stat-label">Deaths</div></div>
      <div class="death-stat"><div class="death-stat-value">${uniqueSpecies.size}</div><div class="death-stat-label">Unique Species</div></div>
      <div class="death-stat"><div class="death-stat-value">${avgLvl}</div><div class="death-stat-label">Avg Level (latest)</div></div>
      <div class="death-stat"><div class="death-stat-value">${last.badges || 0}</div><div class="death-stat-label">Badges</div></div>
      <div class="death-stat"><div class="death-stat-value">${(last.party || []).length}</div><div class="death-stat-label">Party Size</div></div>`;
  }

  // Key events
  if (graveyard.length > 0) {
    eventsCard.style.display = "";
    eventsList.innerHTML = "";
    for (const g of graveyard) {
      const el = document.createElement("div");
      el.className = "history-event";
      el.innerHTML = `
        <span class="history-event-icon">☠</span>
        <span class="history-event-desc"><strong>${g.species || "?"}</strong>${g.level ? ` Lv.${g.level}` : ""}${g.cause ? ` — ${g.cause}` : ""}</span>
        <span class="history-event-time">${g.timestamp ? new Date(g.timestamp).toLocaleDateString() : ""}</span>`;
      eventsList.append(el);
    }
  }
}
