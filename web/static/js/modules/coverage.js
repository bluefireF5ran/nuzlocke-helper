/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Coverage Analysis
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { spriteUrl, speciesNameToSprite } from "./utils.js";
import { api, safeApi } from "./api.js";
import { state } from "./state.js";
import { TYPE_COLORS } from "./config.js";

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
    const d = defensive[t] || {};
    // Backend returns {resists: [...], immunes: [...], weak: [...]}
    const resistCount = (d.resists || []).length + (d.immunes || []).length;
    const weakCount = (d.weak || []).length;
    const isGap = gaps.has(t);
    const tc = TYPE_COLORS[t] || "#888";
    cell.className = `cov-cell ${isGap ? "gap" : resistCount ? "covered" : "neutral"}`;
    cell.innerHTML = `
      <div class="cov-type" style="color:${tc}">${t}</div>
      <div class="cov-detail">${isGap ? "No resistor!" : weakCount ? `${weakCount} weak, ${resistCount} resist` : `${resistCount} resist`}</div>
    `;
    defGrid.append(cell);
  });

  // Double weaknesses — backend returns [type, count, [mons...]] arrays
  const dw = data.double_weaknesses || [];
  const dwCard = $("#cov-double-weak-card");
  if (dw.length) {
    dwCard.style.display = "block";
    const dwDiv = $("#cov-double-weaknesses");
    dwDiv.innerHTML = dw.map(d => {
      const type = Array.isArray(d) ? d[0] : (d.type || d);
      const count = Array.isArray(d) ? d[1] : (d.count || 0);
      const mons = Array.isArray(d) ? d[2] : (d.mons || []);
      const tc = TYPE_COLORS[type] || "#888";
      return `<div class="dw-row">
        <span class="type-badge dw-type-badge" style="border-color:${tc};color:${tc}">${type}</span>
        <span class="dw-count">${count}/${data.team_size || 6} weak</span>
        <span class="dw-mons">${mons.join(", ")}</span>
      </div>`;
    }).join("");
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
    const tc = TYPE_COLORS[t] || "#888";
    cell.className = `cov-cell ${isGap ? "gap" : attackers.length ? "covered" : "neutral"}`;
    cell.innerHTML = `
      <div class="cov-type" style="color:${tc}">${t}</div>
      <div class="cov-detail">${isGap ? "No SE moves!" : attackers.length + " can hit"}</div>
    `;
    offGrid.append(cell);
  });

  // Per-mon contribution with evolution coverage preview
  const perMon = $("#cov-per-mon");
  perMon.innerHTML = "";

  // Build a map of which types each mon can hit SE (from offensive data)
  const monAttackTypes = {};
  for (const [defType, hitters] of Object.entries(offensive)) {
    hitters.forEach(sp => {
      if (!monAttackTypes[sp]) monAttackTypes[sp] = new Set();
      monAttackTypes[sp].add(defType);
    });
  }

  (data.mons || []).forEach(m => {
    const row = document.createElement("div");
    row.className = "cov-mon-row";
    row.dataset.species = m.species || "";
    const sprite = speciesNameToSprite(m.species || "");

    // Backend: resistances = [...], weaknesses = [[type, eff], ...], immunities = [...]
    const resists = [...(m.resistances || []), ...(m.immunities || [])].map(t => {
      const tc = TYPE_COLORS[t] || "#888";
      return `<span class="type-badge" style="border-color:${tc};color:${tc}">${t}</span>`;
    }).join(" ");
    const attackTypes = monAttackTypes[m.species] ? [...monAttackTypes[m.species]].map(t => {
      const tc = TYPE_COLORS[t] || "#888";
      return `<span class="type-badge" style="border-color:${tc};color:${tc}">${t}</span>`;
    }).join(" ") : "";
    // Weaknesses are [type, eff] tuples
    const weakTo = (m.weaknesses || []).map(w => {
      const t = Array.isArray(w) ? w[0] : w;
      const eff = Array.isArray(w) ? w[1] : null;
      const tc = TYPE_COLORS[t] || "#888";
      const label = eff && eff >= 4 ? `${t} (4×)` : t;
      return `<span class="type-badge type-badge-weak" style="border-color:${tc};color:${tc}">${label}</span>`;
    }).join(" ");

    // Evolution toggle
    const evoHtml = m.evolved_form
      ? `<label class="evo-toggle"><input type="checkbox" data-base="${m.species}" data-evolved="${m.evolved_form}"> Evolved? → ${m.evolved_form}</label>`
      : "";

    row.innerHTML = `
      <img class="cov-mon-sprite" src="${spriteUrl(sprite+'.png')}" alt=""
           onerror="this.style.display='none'">
      <span class="cov-mon-name">${m.species}</span>
      ${evoHtml}
      <div class="cov-mon-section">
        <span class="cov-mon-label cov-label-resist">Defends:</span>
        <span class="cov-mon-types">${resists || '<span class="text-dim">—</span>'}</span>
      </div>
      <div class="cov-mon-section">
        <span class="cov-mon-label cov-label-attack">Attacks:</span>
        <span class="cov-mon-types">${attackTypes || '<span class="text-dim">—</span>'}</span>
      </div>
      ${weakTo ? `<div class="cov-mon-section">
        <span class="cov-mon-label cov-label-weak">Weak to:</span>
        <span class="cov-mon-types">${weakTo}</span>
      </div>` : ""}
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
        deltaDiv.innerHTML = '<span class="text-dim" style="font-size:11px">Loading...</span>';
        try {
          const evoData = await safeApi(`/api/coverage?evolve=${encodeURIComponent(this.dataset.evolved)}`);
          if (evoData && !evoData.error && evoData.mons) {
            const evoMon = (evoData.mons || []).find(m => m.species === this.dataset.evolved);
            if (evoMon) {
              const baseMon = data.mons.find(m => m.species === this.dataset.base) || {};
              const baseResists = new Set([...(baseMon.resistances || []), ...(baseMon.immunities || [])]);
              const evoResists = new Set([...(evoMon.resistances || []), ...(evoMon.immunities || [])]);
              const gained = [...evoResists].filter(t => !baseResists.has(t));
              const lost = [...baseResists].filter(t => !evoResists.has(t));
              let html = "";
              if (gained.length) html += gained.map(t => `<span class="evo-delta positive">+${t}</span>`).join(" ");
              if (lost.length) html += lost.map(t => `<span class="evo-delta negative">-${t}</span>`).join(" ");
              deltaDiv.innerHTML = html || '<span class="evo-delta">No change</span>';
            } else {
              deltaDiv.innerHTML = '<span class="text-dim" style="font-size:11px">Evolution data not found</span>';
            }
          } else {
            deltaDiv.innerHTML = '<span class="text-dim" style="font-size:11px">Evolution preview unavailable</span>';
          }
        } catch (e) {
          deltaDiv.innerHTML = '<span class="text-dim" style="font-size:11px">Evolution preview unavailable</span>';
        }
      } else {
        deltaDiv.innerHTML = "";
      }
    });
  });
}
