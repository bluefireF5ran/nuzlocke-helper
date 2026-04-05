/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Coverage Analysis
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { spriteUrl, speciesNameToSprite } from "./utils.js";
import { api, safeApi } from "./api.js";
import { state } from "./state.js";

export async function loadCoverage() {
  const data = await api("/api/coverage");
  if (data.error) return;
  state.markLoaded("coverage");

  // Party summary
  const summary = $("#cov-party-summary");
  summary.textContent = `${(data.mons || []).length} Pokémon analyzed`;

  // Defensive coverage
  const defGrid = $("#cov-defensive");
  defGrid.innerHTML = "";
  const ALL_TYPES = ["Normal","Fire","Water","Electric","Grass","Ice","Fighting",
    "Poison","Ground","Flying","Psychic","Bug","Rock","Ghost","Dragon","Dark","Steel"];
  const defensive = data.defensive || {};
  const gaps = new Set(data.gaps_defensive || []);
  ALL_TYPES.forEach(t => {
    const cell = document.createElement("div");
    const resistors = defensive[t] || [];
    const isGap = gaps.has(t);
    cell.className = `cov-cell ${isGap ? "gap" : resistors.length ? "covered" : "neutral"}`;
    cell.innerHTML = `
      <div class="cov-type">${t}</div>
      <div class="cov-detail">${isGap ? "No resistor!" : resistors.length + " resist"}</div>
    `;
    defGrid.append(cell);
  });

  // Double weaknesses
  const dw = data.double_weaknesses || [];
  const dwCard = $("#cov-double-weak-card");
  if (dw.length) {
    dwCard.style.display = "block";
    const dwDiv = $("#cov-double-weaknesses");
    dwDiv.innerHTML = dw.map(d =>
      `<span class="type-badge type-${d.type || d}">${typeof d === "string" ? d : (d.type + ": " + (d.mons || []).join(", "))}</span>`
    ).join(" ");
  } else {
    dwCard.style.display = "none";
  }

  // Offensive coverage
  const offGrid = $("#cov-offensive");
  offGrid.innerHTML = "";
  const offensive = data.offensive || {};
  const uncovered = new Set(data.uncovered_offensive || []);
  ALL_TYPES.forEach(t => {
    const cell = document.createElement("div");
    const attackers = offensive[t] || [];
    const isGap = uncovered.has(t);
    cell.className = `cov-cell ${isGap ? "gap" : attackers.length ? "covered" : "neutral"}`;
    cell.innerHTML = `
      <div class="cov-type">${t}</div>
      <div class="cov-detail">${isGap ? "No SE moves!" : attackers.length + " can hit"}</div>
    `;
    offGrid.append(cell);
  });

  // Per-mon contribution with evolution coverage preview
  const perMon = $("#cov-per-mon");
  perMon.innerHTML = "";
  (data.mons || []).forEach(m => {
    const row = document.createElement("div");
    row.className = "cov-mon-row";
    row.dataset.species = m.species || "";
    const sprite = speciesNameToSprite(m.species || "");
    const resists = (m.resists || []).map(t => `<span class="type-badge type-${t}">${t}</span>`).join(" ");
    const attacks = (m.attacks || []).map(t => `<span class="type-badge type-${t}">${t}</span>`).join(" ");

    // Evolution toggle
    const evoHtml = m.evolved_form
      ? `<label class="evo-toggle"><input type="checkbox" data-base="${m.species}" data-evolved="${m.evolved_form}"> Evolved? → ${m.evolved_form}</label>`
      : "";

    row.innerHTML = `
      <img class="cov-mon-sprite" src="${spriteUrl(sprite+'.png')}" alt=""
           onerror="this.style.display='none'">
      <span class="cov-mon-name">${m.species}</span>
      ${evoHtml}
      <div class="cov-mon-resists">R: ${resists || "—"}</div>
      <div class="cov-mon-attacks">A: ${attacks || "—"}</div>
      <div class="cov-mon-evo-delta"></div>
    `;
    perMon.append(row);
  });

  // Evolution toggle handlers
  perMon.querySelectorAll(".evo-toggle input[type=checkbox]").forEach(cb => {
    cb.addEventListener("change", async function() {
      const row = this.closest(".cov-mon-row");
      const deltaDiv = row.querySelector(".cov-mon-evo-delta");
      const isChecked = this.checked;

      if (isChecked) {
        // Fetch coverage with evolved form
        const evoData = await safeApi(`/api/coverage?evolve=${encodeURIComponent(this.dataset.evolved)}`);
        if (evoData) {
          const evoMon = (evoData.mons || []).find(m => m.species === this.dataset.evolved);
          if (evoMon) {
            const baseResists = new Set((data.mons.find(m => m.species === this.dataset.base) || {}).resists || []);
            const evoResists = new Set(evoMon.resists || []);
            const gained = [...evoResists].filter(t => !baseResists.has(t));
            const lost = [...baseResists].filter(t => !evoResists.has(t));
            let html = "";
            if (gained.length) html += gained.map(t => `<span class="evo-delta positive">+${t}</span>`).join(" ");
            if (lost.length) html += lost.map(t => `<span class="evo-delta negative">-${t}</span>`).join(" ");
            deltaDiv.innerHTML = html || '<span class="evo-delta">No change</span>';
          }
        }
      } else {
        deltaDiv.innerHTML = "";
      }
    });
  });
}
