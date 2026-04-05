/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Catch Calculator
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { typeBadges } from "./utils.js";
import { api } from "./api.js";
import { state } from "./state.js";

export async function initCatch() {
  // Populate species autocomplete list
  const species = await api("/api/species_list");
  const datalist = $("#species-list");
  if (datalist && Array.isArray(species)) {
    datalist.innerHTML = "";
    species.forEach(sp => {
      const opt = document.createElement("option");
      opt.value = sp;
      datalist.append(opt);
    });
  }
  state.markLoaded("catch");
}

export function initCatchButton() {
  $("#btn-catch").addEventListener("click", async () => {
    const species = $("#catch-species").value.trim();
    const level = parseInt($("#catch-level").value, 10);
    if (!species || !level) return;

    $("#catch-loading").style.display = "inline";
    $("#catch-results").style.display = "none";

    const turns = parseInt($("#catch-turns").value, 10) || 0;
    const data = await api(`/api/catch?species=${encodeURIComponent(species)}&level=${level}&turns=${turns}`);
    $("#catch-loading").style.display = "none";

    if (data.error) {
      $("#catch-results").style.display = "block";
      $("#catch-target-header").textContent = "Error: " + data.error;
      $("#catch-info").innerHTML = "";
      $("#catch-weaken").innerHTML = "";
      $("#catch-status").innerHTML = "";
      $("#catch-table").innerHTML = "";
      return;
    }

    $("#catch-results").style.display = "block";

    // Target info
    $("#catch-target-header").textContent = `${data.target} Lv${data.target_level}`;
    const hp = data.hp_range || {};
    $("#catch-info").innerHTML = `
      <div class="catch-info-grid">
        <div class="catch-stat">Types: <strong>${typeBadges(data.target_types || [])}</strong></div>
        <div class="catch-stat">Catch Rate: <strong>${data.catch_rate}</strong></div>
        <div class="catch-stat">HP Range: <strong>${hp.min || "?"}–${hp.max || "?"}</strong> (avg ${hp.avg || "?"})</div>
        ${data.timer_ball_multiplier && data.timer_ball_multiplier > 1 ? `<div class="catch-stat">Timer Ball: <strong>${data.timer_ball_multiplier}×</strong> (${data.turns} turns)</div>` : ""}
      </div>
    `;

    // Weaken options
    const weakenDiv = $("#catch-weaken");
    weakenDiv.innerHTML = "";
    (data.weaken_options || []).forEach(w => {
      const row = document.createElement("div");
      row.className = "weaken-row";
      const safeClass = w.safe ? "weaken-safe" : "weaken-unsafe";
      const safeLabel = w.safe ? "SAFE" : w.kills ? "KILLS" : "RISKY";
      row.innerHTML = `
        <span class="weaken-player">${w.player}</span>
        <span class="weaken-move">${w.move}</span>
        <span class="weaken-dmg">${w.desc || ""}</span>
        <span class="${safeClass}">${safeLabel}</span>
      `;
      weakenDiv.append(row);
    });
    if (!data.weaken_options || !data.weaken_options.length) {
      weakenDiv.innerHTML = '<div class="text-dim">No safe weaken options found.</div>';
    }

    // Status options
    const statusDiv = $("#catch-status");
    statusDiv.innerHTML = "";
    (data.status_options || []).forEach(s => {
      const row = document.createElement("div");
      row.className = "status-row";
      row.innerHTML = `
        <span class="status-player">${s.player}</span>
        <span class="status-move">${s.move}</span>
        <span class="status-effect">${s.status}</span>
        <span class="status-acc">${s.accuracy}% acc · ${s.catch_mod}x catch</span>
      `;
      statusDiv.append(row);
    });
    if (!data.status_options || !data.status_options.length) {
      statusDiv.innerHTML = '<div class="text-dim">No status moves available.</div>';
    }

    // Catch probability table
    const tableDiv = $("#catch-table");
    tableDiv.innerHTML = "";
    const catchTable = data.catch_table || [];
    if (catchTable.length) {
      let html = '<table class="catch-prob-table"><thead><tr><th>Scenario</th><th>HP</th>';
      // Collect ball names from first row
      const firstRow = catchTable[0];
      const ballNames = firstRow.balls ? Object.keys(firstRow.balls) : [];
      ballNames.forEach(b => { html += `<th>${b}</th>`; });
      html += '</tr></thead><tbody>';
      catchTable.forEach(row => {
        html += `<tr><td>${row.label}</td><td>${row.hp}</td>`;
        ballNames.forEach(b => {
          const info = (row.balls || {})[b] || {};
          const pct = info.per_throw != null
            ? (typeof info.per_throw === "object" ? info.per_throw["1"] : info.per_throw)
            : null;
          const cls = pct >= 50 ? "prob-high" : pct >= 20 ? "prob-mid" : "prob-low";
          html += `<td class="${cls}">${pct != null ? pct + "%" : "—"}</td>`;
        });
        html += '</tr>';
      });
      html += '</tbody></table>';
      tableDiv.innerHTML = html;
    }
  });
}
