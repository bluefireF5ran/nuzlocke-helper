/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Future Value Analysis
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { spriteUrl, speciesNameToSprite, statColor } from "./utils.js";
import { api } from "./api.js";
import { state } from "./state.js";

export async function loadValue() {
  const data = await api("/api/value");
  if (data.error) {
    $("#value-header").textContent = "Future Value — No data";
    return;
  }
  state.markLoaded("value");

  $("#value-header").textContent = `Future Value — vs ${data.boss || "?"}+`;

  const list = $("#value-list");
  list.innerHTML = "";

  // Sort by total descending
  const entries = Object.entries(data.values || {});
  entries.sort((a, b) => (b[1].total || 0) - (a[1].total || 0));

  let lowestSp = null, lowestScore = Infinity;

  entries.forEach(([sp, info]) => {
    const total = info.total || 0;
    if (total < lowestScore) { lowestScore = total; lowestSp = sp; }

    const row = document.createElement("div");
    row.className = "value-row";
    const sprite = info.sprite || (speciesNameToSprite(sp) + ".png");
    const bosses = info.bosses || {};

    let bossHtml = "";
    Object.entries(bosses).forEach(([bn, sc]) => {
      bossHtml += `<div class="value-boss-row"><span>${bn}</span><span>${sc.toFixed(1)}</span></div>`;
    });

    row.innerHTML = `
      <img class="value-sprite" src="${spriteUrl(sprite)}" alt=""
           onerror="this.style.display='none'">
      <div class="value-info">
        <div class="value-name">${sp}</div>
        <div class="value-bosses">${bossHtml}</div>
      </div>
      <div class="value-score" style="color:${statColor(total * 10)}">${total.toFixed(1)}</div>
    `;
    row.addEventListener("click", () => row.classList.toggle("expanded"));
    list.append(row);
  });

  // Sack recommendation
  const sackCard = $("#sack-card");
  if (lowestSp) {
    sackCard.style.display = "block";
    const sackSprite = speciesNameToSprite(lowestSp) + ".png";
    $("#sack-rec").innerHTML = `
      <div class="sack-rec">
        <img class="sack-sprite" src="${spriteUrl(sackSprite)}" alt=""
             onerror="this.style.display='none'">
        <div class="sack-info">
          <div class="sack-name">${lowestSp}</div>
          <div class="sack-reason">Lowest future value (${lowestScore.toFixed(1)}) — safest sacrifice if needed</div>
        </div>
      </div>
    `;
  } else {
    sackCard.style.display = "none";
  }
}
