/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Items, Shops & Collection Tracking
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { api, showToast } from "./api.js";
import { state } from "./state.js";
import { restoreCollapse } from "./ui/index.js";

// ── Items Loader ────────────────────────────────────────────────────────────

export async function loadItems() {
  const data = await api("/api/items");
  state.markLoaded("items");
  state.markLoaded("resources");

  const heldDiv = $("#items-held");
  const stonesDiv = $("#items-stones");
  heldDiv.innerHTML = "";
  stonesDiv.innerHTML = "";

  const collected = data.collected_items || [];
  const collectedSet = new Set(collected);

  $("#items-title").textContent =
    `Item Recommendations (${data.badge_count || 0} badge${data.badge_count === 1 ? '' : 's'})`;

  // Progress bar for collected items
  const totalRecs = (data.held_items || []).length + (data.evolution_stones || []).length;
  const collectedRecs = (data.held_items || []).filter(i => collectedSet.has(i.key || i.name)).length
    + (data.evolution_stones || []).filter(s => collectedSet.has(s.stone)).length;
  const progressDiv = $("#items-progress");
  if (totalRecs > 0) {
    progressDiv.style.display = "flex";
    const pct = Math.round((collectedRecs / totalRecs) * 100);
    $("#items-progress-fill").style.width = pct + "%";
    $("#items-progress-text").textContent = `${collectedRecs}/${totalRecs} collected (${pct}%)`;
  } else {
    progressDiv.style.display = "none";
  }

  // Held items
  if (data.held_items && data.held_items.length) {
    data.held_items.forEach(item => {
      const key = item.key || item.name;
      const isCollected = collectedSet.has(key);
      const row = document.createElement("div");
      row.className = `item-row ${isCollected ? "collected-item" : ""}`;
      row.innerHTML = `
        <div class="item-header">
          <span class="item-name">${item.name}</span>
          <span class="item-effect">${item.effect}</span>
        </div>
        <div class="item-detail">
          <span class="item-location">📍 ${item.location}</span>
          <span class="item-reason">${item.reason}</span>
        </div>
        <button class="item-collect-btn ${isCollected ? 'done' : ''}"
                onclick="toggleCollect('${key.replace(/'/g,"\\'")}', this)">${isCollected ? "✓ Collected" : "Mark collected"}</button>
      `;
      heldDiv.append(row);
    });
  } else {
    heldDiv.innerHTML = '<div class="items-empty">No held item recommendations at this stage.</div>';
  }

  // Evolution stones
  if (data.evolution_stones && data.evolution_stones.length) {
    data.evolution_stones.forEach(stone => {
      const row = document.createElement("div");
      row.className = "item-row stone-row";

      let adviceHtml = "";
      if (stone.evo_advice && stone.evo_advice.length) {
        adviceHtml = stone.evo_advice.map(a => {
          const cls = a.verdict === "wait" ? "evo-wait" :
                      a.verdict === "evolve_now" ? "evo-now" : "evo-safe";
          let missedHtml = "";
          if (a.missed_moves && a.missed_moves.length) {
            const items = a.missed_moves.map(m => {
              const alt = a.tm_alternatives && a.tm_alternatives[m.move];
              return alt
                ? `<span class="evo-move covered">${m.move} Lv${m.level} → ${alt}</span>`
                : `<span class="evo-move missed">${m.move} Lv${m.level}</span>`;
            }).join(" ");
            missedHtml = `<div class="evo-moves">${items}</div>`;
          }
          return `<div class="evo-advice ${cls}">${a.summary}${missedHtml}</div>`;
        }).join("");
      }

      row.innerHTML = `
        <div class="item-header">
          <span class="item-name stone-name">${stone.stone}</span>
          <span class="item-effect">${stone.reason}</span>
        </div>
        <div class="item-detail">
          <span class="item-location">📍 ${stone.location}</span>
        </div>
        ${adviceHtml}
      `;
      stonesDiv.append(row);
    });
  } else {
    stonesDiv.innerHTML = '<div class="items-empty">No evolution stones relevant to your team at this stage.</div>';
  }

  // Shops
  const shops = data.shops || {};
  const shopEntries = Object.entries(shops);
  const shopsCard = $("#shops-card");
  const shopsList = $("#shops-list");
  if (shopEntries.length) {
    shopsCard.style.display = "";
    restoreCollapse("shops", shopsCard);
    renderShops(shopEntries, "");
    $("#shop-search").addEventListener("input", e => {
      renderShops(shopEntries, e.target.value.toLowerCase());
    });
  }

  // ── Shopping List
  const shopListCard = $("#shopping-list-card");
  const shopListContent = $("#shopping-list-content");
  if (shopEntries.length && data.held_items && data.held_items.length) {
    // Build item→locations map from all shops
    const itemShopMap = {};
    shopEntries.forEach(([loc, items]) => {
      (items || []).forEach(item => {
        const key = item.toLowerCase();
        if (!itemShopMap[key]) itemShopMap[key] = [];
        if (!itemShopMap[key].includes(loc)) itemShopMap[key].push(loc);
      });
    });

    // Find recommended items that are available in shops
    const shopRecs = data.held_items.filter(i => itemShopMap[(i.name || "").toLowerCase()]);
    const uncollected = shopRecs.filter(i => !collectedSet.has(i.key || i.name));

    if (shopRecs.length) {
      shopListCard.style.display = "";
      let html = `<div class="shopping-list-section"><h3>Recommended (${uncollected.length} remaining)</h3>`;
      shopRecs.forEach(item => {
        const isCollected = collectedSet.has(item.key || item.name);
        const locs = itemShopMap[(item.name || "").toLowerCase()] || [];
        html += `<div class="shopping-row priority-medium ${isCollected ? 'collected-item' : ''}">
          <span class="shopping-item-name">${item.name}</span>
          <span class="shopping-item-location">📍 ${locs.join(', ')}</span>
          <span class="shopping-item-reason" style="font-size:11px;color:var(--text-dim)">${item.reason || ''}</span>
        </div>`;
      });
      html += '</div>';
      shopListContent.innerHTML = html;
      restoreCollapse("shopping-list", shopListCard);
    } else {
      shopListCard.style.display = "none";
    }
  } else {
    shopListCard.style.display = "none";
  }
}

// ── Shop Rendering ──────────────────────────────────────────────────────────

function renderShops(shopEntries, filter) {
  const container = $("#shops-list");
  container.innerHTML = "";
  shopEntries.forEach(([loc, items]) => {
    const matchItems = filter
      ? items.filter(i => i.toLowerCase().includes(filter))
      : items;
    const matchLoc = loc.toLowerCase().includes(filter);
    if (!matchLoc && !matchItems.length) return;
    const el = document.createElement("div");
    el.className = "shop-row";
    const displayItems = matchLoc ? items : matchItems;
    el.innerHTML = `
      <div class="shop-location">${loc}</div>
      <div class="shop-items">${displayItems.join(", ")}</div>
    `;
    container.append(el);
  });
  if (!container.children.length) {
    container.innerHTML = '<div class="text-dim">No matches.</div>';
  }
}

// ── Toggle Collect (inline onclick handler) ─────────────────────────────────

export async function toggleCollect(itemKey, btn) {
  btn.disabled = true;
  await fetch("/api/collect", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({ item_key: itemKey }),
  });
  const row = btn.closest(".item-row");
  row.classList.toggle("collected-item");
  const isDone = row.classList.contains("collected-item");
  btn.textContent = isDone ? "✓ Collected" : "Mark collected";
  btn.classList.toggle("done", isDone);
  btn.disabled = false;
  showToast(isDone ? `${itemKey} marked as collected` : `${itemKey} unmarked`, "success");
}
