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
    const pct = Math.min(100, Math.round(m.pct_to_next || 0));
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
}
