/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Graveyard & Death Recording
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { esc, spriteUrl } from "./utils.js";
import { api, showToast } from "./api.js";
import { state, resetAndReloadAll } from "./state.js";
import { loadRecovery } from "./recovery.js";

// ── Death Statistics Rendering ──────────────────────────────────────────────

function renderDeathStats(deaths) {
  const card = $("#death-stats-card");
  const grid = $("#death-stats-grid");
  const prevDiv = $("#death-prevention");
  if (!card || !grid) return;

  if (!deaths.length) { card.style.display = "none"; return; }
  card.style.display = "";
  grid.innerHTML = "";

  const totalDeaths = deaths.length;
  const avgLevel = Math.round(deaths.reduce((s, d) => s + (d.level || 0), 0) / totalDeaths);
  const maxLevel = Math.max(...deaths.map(d => d.level || 0));
  const minLevel = Math.min(...deaths.map(d => d.level || 0));

  // Count by cause
  const causeCounts = {};
  deaths.forEach(d => {
    const cause = d.cause || d.killed_by || "Unknown";
    causeCounts[cause] = (causeCounts[cause] || 0) + 1;
  });
  const topCause = Object.entries(causeCounts).sort((a, b) => b[1] - a[1])[0];

  const stats = [
    { label: "Total Deaths", value: totalDeaths },
    { label: "Avg Level", value: avgLevel },
    { label: "Highest Death", value: `Lv${maxLevel}` },
    { label: "Lowest Death", value: `Lv${minLevel}` },
    { label: "Deadliest Cause", value: topCause ? `${topCause[0]} (${topCause[1]})` : "—" },
  ];

  stats.forEach(s => {
    const el = document.createElement("div");
    el.className = "death-stat";
    el.innerHTML = `<div class="death-stat-value">${esc(s.value)}</div><div class="death-stat-label">${s.label}</div>`;
    grid.append(el);
  });

  // Prevention tips
  if (prevDiv) {
    const tips = [];
    // Check for repeated causes
    const repeatedCauses = Object.entries(causeCounts).filter(([, c]) => c >= 2);
    if (repeatedCauses.length) {
      repeatedCauses.forEach(([cause, count]) => {
        tips.push(`⚠️ ${count} deaths to "${esc(cause)}" — consider bringing a counter or resist.`);
      });
    }
    // Level-based tips
    if (avgLevel < 20) {
      tips.push("💡 Many early deaths — consider grinding a few levels before boss fights.");
    }

    if (tips.length) {
      prevDiv.style.display = "";
      prevDiv.innerHTML = `<h3>🛡 Prevention Tips</h3>` +
        tips.map(t => `<div class="death-prevention-tip">${t}</div>`).join("");
    } else {
      prevDiv.style.display = "none";
    }
  }
}

// ── Graveyard Loader ────────────────────────────────────────────────────────

export async function loadGraveyard(preferredRecovery) {
  if (!state.graveyardData) {
    const data = await api("/api/dashboard");
    state.graveyardData = data.graveyard || [];
    if (data.party) state.lastPartyData = data.party;
  }
  state.markLoaded("graveyard");

  const container = $("#graveyard-container");
  container.innerHTML = "";

  loadRecovery(preferredRecovery);

  // ── Death Statistics
  renderDeathStats(state.graveyardData);

  if (!state.graveyardData.length) {
    container.innerHTML = '<div class="no-deaths">No deaths yet — keep it up!</div>';
    return;
  }

  state.graveyardData.forEach(g => {
    const card = document.createElement("div");
    card.className = "grave-card";
    card.innerHTML = `
      <img class="sprite" src="${spriteUrl(g.sprite)}" alt="${g.species}"
           onerror="this.src='${spriteUrl("substitute.png")}'">
      <div class="species">${g.species}</div>
      <div class="cause">${esc(g.cause || g.killed_by)}</div>
      <div class="rip">REST IN PEACE</div>
    `;
    container.append(card);
  });
}

// ── Death Modal Handlers ────────────────────────────────────────────────────
// Called from entry point to wire up modal buttons.

export function initDeathModal() {
  $("#btn-record-death").addEventListener("click", async () => {
    // Populate party dropdown
    if (!state.lastPartyData.length) {
      const data = await api("/api/dashboard");
      state.lastPartyData = data.party || [];
    }
    const sel = $("#death-species");
    sel.innerHTML = "";
    state.lastPartyData.forEach(m => {
      const opt = document.createElement("option");
      opt.value = m.species;
      opt.textContent = `${m.species} (Lv ${m.level})`;
      opt.dataset.level = m.level;
      if (m.pid) opt.dataset.pid = m.pid;
      sel.append(opt);
    });
    state.missingMons.forEach((m, i) => {
      const opt = document.createElement("option");
      opt.value = m.species;
      opt.textContent = `${m.species} (Lv ${m.level}) — no longer in the save`;
      opt.dataset.level = m.level;
      opt.dataset.missing = i;
      if (m.pid) opt.dataset.pid = m.pid;
      sel.append(opt);
    });
    $("#death-cause").value = "";
    $("#death-modal").classList.add("active");
  });

  $("#btn-death-cancel").addEventListener("click", () => {
    $("#death-modal").classList.remove("active");
  });

  $("#btn-death-confirm").addEventListener("click", async () => {
    const select = $("#death-species");
    const species = select.value;
    if (!species) return;
    const level = select.selectedOptions[0]?.dataset.level;
    const pid = select.selectedOptions[0]?.dataset.pid;
    const missing = select.selectedOptions[0]?.dataset.missing;
    const cause = $("#death-cause").value.trim();

    $("#btn-death-confirm").disabled = true;
    const result = await api("/api/death", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({ species, cause, level: level ? parseInt(level) : null,
                             pid: pid ? parseInt(pid) : null,
                             missing: missing !== undefined,
                             met_location: state.missingMons[missing]?.met_location,
                             met_level: state.missingMons[missing]?.met_level }),
    });
    $("#btn-death-confirm").disabled = false;
    if (result.error) {
      showToast(result.error, "error");
      return;
    }
    $("#death-modal").classList.remove("active");
    showToast(`${species} recorded as deceased`, "warning");

    if (missing !== undefined) state.missingMons.splice(Number(missing), 1);
    // Every panel leaves dead mons out, so all of them are stale now
    resetAndReloadAll();
    loadGraveyard(`grave:${result.graveyard.length - 1}`);
  });
}
