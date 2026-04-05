/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — EXP Advisor & Grinding Routes
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { spriteUrl, speciesNameToSprite } from "./utils.js";
import { api } from "./api.js";
import { state } from "./state.js";

export async function loadExp() {
  const data = await api("/api/exp");
  if (data.error) {
    $("#exp-header").textContent = "EXP Advisor — No data";
    return;
  }
  state.markLoaded("expvalue");

  const cap = data.level_cap;
  $("#exp-header").textContent = `EXP Advisor — Level Cap: ${cap}`;

  const list = $("#exp-list");
  list.innerHTML = "";
  (data.data || []).forEach(m => {
    const headroom = m.headroom != null ? m.headroom : (cap - m.level);
    const colorClass = headroom >= 3 ? "green" : headroom >= 1 ? "yellow" : "red";
    const pct = Math.min(100, Math.round((m.pct_to_next || 0) * 100));
    const sprite = speciesNameToSprite(m.species || "");

    const row = document.createElement("div");
    row.className = "exp-row";
    row.innerHTML = `
      <img class="exp-sprite" src="${spriteUrl(sprite+'.png')}" alt=""
           onerror="this.style.display='none'">
      <div class="exp-info">
        <div class="exp-species">${m.species} <span class="exp-level">Lv ${m.level}</span></div>
        <div class="exp-bar-wrap">
          <div class="exp-bar-fill ${colorClass}" style="width:${pct}%"></div>
        </div>
        <div style="font-size:10px;color:var(--text-dim);margin-top:2px">
          ${m.exp_to_next != null ? m.exp_to_next + " EXP to next level" : ""}
          ${m.exp_to_cap != null ? " · " + m.exp_to_cap + " EXP to cap" : ""}
        </div>
      </div>
      <div class="exp-headroom ${colorClass}">
        ${m.at_cap ? "AT CAP" : m.over_cap ? "OVER!" : "+" + headroom}
      </div>
    `;
    list.append(row);
  });

  // ── Grinding Route Recommendations
  renderGrindingRoutes(data);
}

async function renderGrindingRoutes(expData) {
  const card = $("#grinding-card");
  const list = $("#grinding-list");
  if (!card || !list) return;

  // Use tracker data to find accessible routes with encounter info
  const trackerData = state.trackerRawData;
  if (!trackerData) { card.style.display = "none"; return; }

  const routes = trackerData.route_status || {};
  const progression = trackerData.route_progression || [];
  const currentBoss = trackerData.boss_name || "";

  // Find routes that are accessible and have encounters
  const grindingSpots = [];
  let passedBoss = false;
  for (const prog of progression) {
    if (prog.boss === currentBoss) { passedBoss = true; continue; }
    if (passedBoss) continue; // Only current and past sections

    for (const r of (prog.routes || [])) {
      const info = routes[r];
      if (!info || info.locked || info.status === "skipped") continue;

      const species = [...(info.grass || []), ...Object.values(info.water || {}).flat()];
      if (!species.length) continue;

      // Estimate EXP yield based on average level of encounters
      const avgLevel = info.level || Math.round((expData.level_cap || 50) * 0.7);
      const baseExp = Math.round(avgLevel * 3 + 10); // rough Gen 3 formula
      const safety = (info.trainer_count || 0) > 0 ? "risky" : "safe";

      grindingSpots.push({
        route: r,
        species: [...new Set(species)],
        avgLevel,
        estExp: baseExp,
        safety,
        trainerCount: info.trainer_count || 0,
      });
    }
  }

  // Sort by estimated EXP descending
  grindingSpots.sort((a, b) => b.estExp - a.estExp);

  if (!grindingSpots.length) { card.style.display = "none"; return; }

  card.style.display = "";
  list.innerHTML = "";

  grindingSpots.slice(0, 8).forEach(spot => {
    const row = document.createElement("div");
    row.className = "grinding-row";
    const topSpecies = spot.species.slice(0, 4).map(sp => {
      return `<img class="tracker-mini-sprite" src="${spriteUrl(speciesNameToSprite(sp)+'.png')}" alt="${sp}" title="${sp}" onerror="this.style.display='none'">`;
    }).join("");

    row.innerHTML = `
      <span class="grinding-route-name">${spot.route}</span>
      <div class="grinding-detail">
        ${topSpecies}
        ${spot.species.length > 4 ? `<span style="font-size:10px;color:var(--text-dim)"> +${spot.species.length - 4} more</span>` : ""}
      </div>
      <span class="grinding-exp">~${spot.estExp} EXP</span>
      <span class="grinding-safety ${spot.safety}">${spot.safety === "safe" ? "✓ Safe" : "⚔ Trainers"}</span>
    `;
    list.append(row);
  });
}
