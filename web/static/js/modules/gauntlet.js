/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Gauntlet Planner
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { spriteUrl, speciesNameToSprite } from "./utils.js";
import { api } from "./api.js";
import { state } from "./state.js";

export async function initGauntlet() {
  const data = await api("/api/gauntlets");
  const sel = $("#gauntlet-select");
  sel.innerHTML = '<option value="">Select a section...</option>';
  if (data.error || !data.sections || !data.sections.length) {
    sel.innerHTML = '<option value="">No gauntlet data available</option>';
    state.markLoaded("gauntlet");
    return;
  }
  data.sections.forEach(s => {
    const opt = document.createElement("option");
    opt.value = s.key;
    opt.textContent = `${s.name} (${s.trainers} trainers)`;
    sel.append(opt);
  });
  state.markLoaded("gauntlet");
}

export function initGauntletButton() {
  $("#btn-gauntlet").addEventListener("click", async () => {
    const section = $("#gauntlet-select").value;
    if (!section) return;

    $("#gauntlet-loading").style.display = "inline";
    $("#gauntlet-results").style.display = "none";

    const data = await api(`/api/gauntlet?section=${encodeURIComponent(section)}`);
    $("#gauntlet-loading").style.display = "none";

    if (data.error) {
      $("#gauntlet-results").style.display = "block";
      $("#gauntlet-header").textContent = "Error: " + data.error;
      return;
    }

    $("#gauntlet-results").style.display = "block";

    // Overview
    const sec = data.section || {};
    $("#gauntlet-header").textContent = sec.name || section;
    const overview = $("#gauntlet-overview");
    const lr = data.level_range || [0, 0];
    overview.innerHTML = `
      <div class="gauntlet-overview-grid">
        <div class="gauntlet-stat"><div class="gauntlet-stat-val">${data.total_trainers || 0}</div><div class="gauntlet-stat-label">Trainers</div></div>
        <div class="gauntlet-stat"><div class="gauntlet-stat-val">${data.total_pokemon || 0}</div><div class="gauntlet-stat-label">Pokémon</div></div>
        <div class="gauntlet-stat"><div class="gauntlet-stat-val">${lr[0]}–${lr[1]}</div><div class="gauntlet-stat-label">Level Range</div></div>
      </div>
      <div class="gauntlet-type-bar">
        ${Object.entries(data.type_counts || {}).map(([t, n]) =>
          `<span class="type-badge type-${t}" title="${n}">${t} ×${n}</span>`
        ).join("")}
      </div>
    `;

    // Threats
    const threatDiv = $("#gauntlet-threats");
    threatDiv.innerHTML = "";
    (data.threats || []).forEach(t => {
      const row = document.createElement("div");
      row.className = "threat-row";
      const eff = t.effectiveness || 1;
      const effClass = eff >= 2 ? "super" : "neutral";
      row.innerHTML = `
        <span class="threat-trainer">${t.trainer}</span>
        <span class="threat-mon">${t.pokemon} Lv${t.level}</span>
        <span class="threat-move">→ ${t.target}</span>
        <span class="threat-eff ${effClass}">${eff}×</span>
      `;
      threatDiv.append(row);
    });
    if (!data.threats || !data.threats.length) {
      threatDiv.innerHTML = '<div class="text-dim">No significant threats found.</div>';
    }

    // Team fitness
    const teamDiv = $("#gauntlet-team");
    teamDiv.innerHTML = "";
    const maxScore = Math.max(...(data.team_scores || []).map(x => x.score || 0), 1);
    (data.team_scores || []).forEach(entry => {
      const sp = entry.species;
      const score = entry.score;
      const pct = Math.max(0, Math.round((score / maxScore) * 100));
      const row = document.createElement("div");
      row.className = "team-score-row" + (score < 0 ? " score-negative" : "");
      const sprite = speciesNameToSprite(sp) + ".png";

      const counters = (entry.counters || []);
      const weakTo = (entry.weak_to || []);
      let reasonHtml = "";
      if (counters.length || weakTo.length) {
        const parts = [];
        if (counters.length) parts.push(`<span class="gauntlet-good">Counters: ${counters.join(", ")}</span>`);
        if (weakTo.length) parts.push(`<span class="gauntlet-bad">Threatened by: ${weakTo.join(", ")}</span>`);
        reasonHtml = `<div class="gauntlet-reasoning">${parts.join(" · ")}</div>`;
      }

      row.innerHTML = `
        <img class="exp-sprite" src="${spriteUrl(sprite)}" alt="" style="width:32px;height:32px"
             onerror="this.style.display='none'">
        <span style="min-width:90px;font-weight:600">${sp}</span>
        <div class="team-score-bar-wrap"><div class="team-score-bar" style="width:${pct}%"></div></div>
        <span class="team-score-val">${score}</span>
      `;
      teamDiv.append(row);
      if (reasonHtml) {
        const detail = document.createElement("div");
        detail.className = "gauntlet-reason-row";
        detail.innerHTML = reasonHtml;
        teamDiv.append(detail);
      }
    });

    // PC swap options
    const pcCard = $("#gauntlet-pc-card");
    const pcDiv = $("#gauntlet-pc");
    const pcScores = data.pc_scores || [];
    if (pcScores.length) {
      pcCard.style.display = "";
      pcDiv.innerHTML = "";
      const pcMax = Math.max(...pcScores.map(x => x.score || 0), 1);
      pcScores.forEach(entry => {
        const pct = Math.max(0, Math.round((entry.score / pcMax) * 100));
        const sprite = speciesNameToSprite(entry.species) + ".png";

        const counters = entry.counters || [];
        const weakTo = entry.weak_to || [];
        let reasonHtml = "";
        if (counters.length || weakTo.length) {
          const parts = [];
          if (counters.length) parts.push(`<span class="gauntlet-good">Counters: ${counters.join(", ")}</span>`);
          if (weakTo.length) parts.push(`<span class="gauntlet-bad">Threatened by: ${weakTo.join(", ")}</span>`);
          reasonHtml = `<div class="gauntlet-reasoning">${parts.join(" · ")}</div>`;
        }

        const row = document.createElement("div");
        row.className = "team-score-row pc-score-row";
        row.innerHTML = `
          <img class="exp-sprite" src="${spriteUrl(sprite)}" alt="" style="width:32px;height:32px"
               onerror="this.style.display='none'">
          <span style="min-width:90px;font-weight:600">${entry.species}</span>
          <div class="team-score-bar-wrap"><div class="team-score-bar pc-bar" style="width:${pct}%"></div></div>
          <span class="team-score-val">${entry.score}</span>
        `;
        pcDiv.append(row);
        if (reasonHtml) {
          const detail = document.createElement("div");
          detail.className = "gauntlet-reason-row";
          detail.innerHTML = reasonHtml;
          pcDiv.append(detail);
        }
      });
    } else {
      pcCard.style.display = "none";
    }
  });
}
