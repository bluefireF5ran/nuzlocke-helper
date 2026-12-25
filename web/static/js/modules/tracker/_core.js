/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Encounter Tracker & Route Management
   ═══════════════════════════════════════════════════════════════════ */

import { loadRoutePlan } from "../route-plan.js";
import { $ } from "../utils.js";
import { spriteUrl, speciesNameToSprite } from "../utils.js";
import { api, showToast } from "../api.js";
import { state } from "../state.js";
import { restoreCollapse } from "../ui/index.js";
import { loadDeepEncounters, buildBestSection } from "../deep-encounters.js";

// "after_x" marks a point of the story, not an item
const keyItemNames = (items) =>
  (items || []).filter(i => !i.startsWith("after_")).map(i => i.replace(/_/g, " ")).join(", ");

// ── Tracker Card Builder ────────────────────────────────────────────────────

function buildTrackerCard(route, info, status) {
  const card = document.createElement("div");
  card.className = `tracker-card tracker-card-${status}`;

  // Header
  const header = document.createElement("div");
  header.className = "tracker-card-header";
  const trainerBadge = info.trainer_count
    ? `<span class="trainer-count-badge" title="${info.trainer_count} trainers">⚔${info.trainer_count}</span>`
    : "";
  header.innerHTML = `<span class="tracker-card-title">${route}${trainerBadge}</span><span class="tracker-status ${status}">${status}</span>`;
  card.append(header);

  // Body
  const body = document.createElement("div");
  body.className = "tracker-card-body";

  if (status === "caught" || status === "claimed") {
    const spriteHtml = info.sprite
      ? `<img class="tracker-sprite-lg" src="${spriteUrl(info.sprite)}" alt="" onerror="this.style.display='none'">`
      : "";
    body.innerHTML = `
      <div class="tracker-caught-info">
        ${spriteHtml}
        <div class="tracker-caught-detail">
          <span class="tracker-caught-name">${info.species || ""}</span>
          <span class="tracker-caught-level">${info.level ? "Lv" + info.level : ""}</span>
        </div>
      </div>
    `;
  } else {
    // Open/duped — mini sprites
    if (status === "duped") {
      const dh = document.createElement("div");
      dh.className = "duped-hint";
      dh.textContent = "all dupes";
      body.append(dh);
    }
    if (info.locked) {
      const lb = document.createElement("span");
      lb.className = "locked-badge";
      const reqs = (info.access_requirements || []).map(r => r.replace('_', ' ')).join(', ');
      lb.textContent = `🔒 needs ${reqs}`;
      body.append(lb);
    }

    // Grass sprites + optional rate bars
    const grass = info.grass || [];
    const grassRates = info.grass_rates || null;
    if (grass.length) {
      if (grassRates) {
        // Rate bar mode: show each species with a probability bar
        const rateSection = document.createElement("div");
        rateSection.className = "encounter-rate-section";
        const lbl = document.createElement("span");
        lbl.className = "encounter-rate-label";
        lbl.textContent = "🌿";
        rateSection.append(lbl);
        grass.forEach(sp => {
          const pct = grassRates[sp] || 0;
          const row = document.createElement("div");
          row.className = "encounter-rate-row";
          row.innerHTML = `
            <img class="encounter-rate-sprite" src="${spriteUrl(speciesNameToSprite(sp) + '.png')}"
                 alt="${sp}" title="${sp}" onerror="this.style.display='none'">
            <span class="encounter-rate-name">${sp}</span>
            <div class="encounter-rate-bar-bg">
              <div class="encounter-rate-bar" style="width:${pct}%"></div>
            </div>
            <span class="encounter-rate-pct">${pct}%</span>
          `;
          rateSection.append(row);
        });
        body.append(rateSection);
        const note = document.createElement("div");
        note.className = "encounter-rate-note";
        note.textContent = info.rates_vary
          ? "Average over this area's floors or times of day"
          : "Chance per encounter";
        body.append(note);
      } else {
        // No rates: original sprite-only mode
        const grassGroup = document.createElement("div");
        grassGroup.className = "tracker-sprite-group";
        const lbl = document.createElement("span");
        lbl.className = "sprite-group-label";
        lbl.textContent = "🌿";
        grassGroup.append(lbl);
        const maxShow = 8;
        grass.slice(0, maxShow).forEach(sp => {
          const img = document.createElement("img");
          img.className = "tracker-mini-sprite";
          img.src = spriteUrl(speciesNameToSprite(sp) + '.png');
          img.alt = sp;
          img.title = sp;
          img.onerror = function() { this.style.display = 'none'; };
          grassGroup.append(img);
        });
        if (grass.length > maxShow) {
          const more = document.createElement("span");
          more.className = "tracker-sprite-more";
          more.textContent = `+${grass.length - maxShow}`;
          grassGroup.append(more);
        }
        body.append(grassGroup);
      }
    }

    // Water sprites by method + optional rate bars
    // Fixed order: old_rod → good_rod → super_rod → surf (matches in-game progression)
    const METHOD_ORDER = { dark_grass: -2, shaking: -1, old_rod: 0, good_rod: 1, super_rod: 2, surf: 3 };
    const water = info.water || {};
    const waterRates = info.water_rates || {};
    const methodLabels = {
      surf: "🌊", old_rod: "🎣", good_rod: "🎣", super_rod: "🎣",
      dark_grass: "🌿", shaking: "🍃", rippling: "🌊", rippling_rod: "🎣",
    };
    const sortedWaterEntries = Object.entries(water).sort(
      (a, b) => (METHOD_ORDER[a[0]] ?? 99) - (METHOD_ORDER[b[0]] ?? 99)
    );
    for (const [method, species] of sortedWaterEntries) {
      const methodRates = waterRates[method] || null;
      if (methodRates) {
        // Rate bar mode for this water method
        const rateSection = document.createElement("div");
        rateSection.className = "encounter-rate-section";
        const lbl = document.createElement("span");
        lbl.className = "encounter-rate-label";
        const label = methodLabels[method] || method;
        lbl.innerHTML = `<span class="method-badge method-${method}">${label} ${method.replace('_', ' ')}</span>`;
        rateSection.append(lbl);
        species.forEach(sp => {
          const pct = methodRates[sp] || 0;
          const row = document.createElement("div");
          row.className = "encounter-rate-row";
          row.innerHTML = `
            <img class="encounter-rate-sprite" src="${spriteUrl(speciesNameToSprite(sp) + '.png')}"
                 alt="${sp}" title="${sp}" onerror="this.style.display='none'">
            <span class="encounter-rate-name">${sp}</span>
            <div class="encounter-rate-bar-bg">
              <div class="encounter-rate-bar encounter-rate-bar-water" style="width:${pct}%"></div>
            </div>
            <span class="encounter-rate-pct">${pct}%</span>
          `;
          rateSection.append(row);
        });
        body.append(rateSection);
      } else {
        // No rates: original sprite-only mode
        const wGroup = document.createElement("div");
        wGroup.className = "tracker-sprite-group";
        const wLbl = document.createElement("span");
        wLbl.className = "sprite-group-label";
        const label = methodLabels[method] || method;
        wLbl.innerHTML = `<span class="method-badge method-${method}">${label} ${method.replace('_', ' ')}</span>`;
        wGroup.append(wLbl);
        const maxShow = 6;
        species.slice(0, maxShow).forEach(sp => {
          const img = document.createElement("img");
          img.className = "tracker-mini-sprite";
          img.src = spriteUrl(speciesNameToSprite(sp) + '.png');
          img.alt = sp;
          img.title = sp;
          img.onerror = function() { this.style.display = 'none'; };
          wGroup.append(img);
        });
        if (species.length > maxShow) {
          const more = document.createElement("span");
          more.className = "tracker-sprite-more";
          more.textContent = `+${species.length - maxShow}`;
          wGroup.append(more);
        }
        body.append(wGroup);
      }
    }

    // Boss relevance tags (I1: boss-driven prioritization)
    const bossTags = info.boss_tags || [];
    if (bossTags.length) {
      const relevant = bossTags
        .filter(t => t.relevance !== "neutral")
        .sort((a, b) => (a.relevance === "counter" ? 0 : 1) - (b.relevance === "counter" ? 0 : 1))
        .slice(0, 3);
      if (relevant.length) {
        const tagDiv = document.createElement("div");
        tagDiv.className = "boss-relevance-tags";
        relevant.forEach(t => {
          const tag = document.createElement("span");
          const cls = t.relevance === "counter" ? "boss-tag-counter" : "boss-tag-resist";
          const gapIcon = t.fills_coverage_gap ? " ◆" : "";
          tag.className = `boss-relevance-tag ${cls}`;
          const shortName = t.boss.split(" - ").pop().split(" ").slice(0, 2).join(" ");
          tag.textContent = `${shortName}${gapIcon}`;
          tag.title = `${t.relevance} vs ${t.boss}${t.fills_coverage_gap ? " (fills coverage gap)" : ""}`;
          tagDiv.append(tag);
        });
        body.append(tagDiv);
      }
    }

    // Coverage gap fills (I2: coverage-driven strategy)
    const gapFills = info.fills_gaps || [];
    if (gapFills.length) {
      const gapDiv = document.createElement("div");
      gapDiv.className = "coverage-gap-tags";
      gapFills.forEach(t => {
        const chip = document.createElement("span");
        chip.className = "coverage-gap-chip";
        chip.setAttribute("data-type", t);
        chip.textContent = `+${t}`;
        chip.title = `Catches here can cover your team's ${t} weakness`;
        gapDiv.append(chip);
      });
      body.append(gapDiv);
    }

    // Set card data-relevance for CSS border glow
    if (info.best_relevance && info.best_relevance !== "neutral") {
      card.dataset.relevance = info.best_relevance;
    }

    if (info.notes) {
      const notes = document.createElement("div");
      notes.className = "enc-notes";
      notes.textContent = `📝 ${info.notes}`;
      body.append(notes);
    }
  }

  card.append(body);

  // Footer: actions for open routes
  if (status === "open") {
    const footer = document.createElement("div");
    footer.className = "tracker-card-actions";
    footer.innerHTML = `
      <input type="text" class="input-text claim-input" placeholder="Species..." data-route="${route}"
             list="pool-${route.replace(/[^a-zA-Z0-9]/g,'')}">
      <datalist id="pool-${route.replace(/[^a-zA-Z0-9]/g,'')}">
        ${(info.pool || []).map(p => `<option value="${p}">`).join("")}
      </datalist>
      <button class="action-btn claim" onclick="claimRoute('${route.replace(/'/g,"\\'")}', this)">Claim</button>
      <button class="action-btn skip" onclick="skipRoute('${route.replace(/'/g,"\\'")}', this)">Skip</button>
    `;
    card.append(footer);
  }

  return card;
}

// ── Main Tracker Loader ─────────────────────────────────────────────────────

export async function loadTracker() {
  const data = await api("/api/tracker");
  state.markLoaded("tracker");
  state.markLoaded("routes");

  // Fire deep encounter analysis in background (doesn't block tracker render)
  loadDeepEncounters();

  // Suggestions
  const sugList = $("#route-suggest-list");
  const sugCard = $("#route-suggest");
  sugList.innerHTML = "";
  if (data.suggestions && data.suggestions.length) {
    sugCard.style.display = "block";
    const keyItems = keyItemNames(data.available_items);
    const itemsHtml = keyItems
      ? `<span class="key-items-badge" title="Available: ${keyItems}">🔑 ${keyItems}</span>`
      : '';
    $("#route-suggest-title").textContent =
      `Priority Catches (vs ${data.boss_name || "?"})`;
    if (itemsHtml) {
      $("#route-suggest-title").innerHTML =
        `Priority Catches (vs ${data.boss_name || "?"}) ${itemsHtml}`;
    }
    // Split accessible vs inaccessible vs duped
    const accessible = data.suggestions.filter(s => s.score >= 0);
    const duped = data.suggestions.filter(s => s.score === -1);
    const inaccessible = data.suggestions.filter(s => s.score < -1);

    const sugGrid = document.createElement("div");
    sugGrid.className = "suggestion-grid";
    accessible.forEach(s => {
      const row = document.createElement("div");
      const scoreCls = (s.score || 0) >= 4 ? "high" : "";
      row.className = `suggestion-card ${scoreCls}`;
      const best = s.best_pokemon || s.best || "?";
      const methodBadges = (s.access_methods || [])
        .map(m => `<span class="method-badge method-${m}">${m.replace('_', ' ')}</span>`)
        .join('');
      row.innerHTML = `
        <div class="suggestion-card-header">
          <img class="tracker-sprite" src="${spriteUrl(speciesNameToSprite(best)+'.png')}"
               alt="" onerror="this.style.display='none'">
          <span class="suggestion-score">${s.score || 0}</span>
        </div>
        <div class="suggestion-card-body">
          <div class="suggestion-route">${s.route || "?"} ${methodBadges}</div>
          <div class="suggestion-best">${best}</div>
          <div class="suggestion-why">${Array.isArray(s.reason) ? s.reason.join(", ") : (s.reason || "")}</div>
          ${s.best_boss ? `<div class="suggestion-enrichment"><span class="suggestion-boss-tag suggestion-boss-${s.best_relevance || 'neutral'}">${s.best_boss.split(" - ").pop()}</span></div>` : ""}
          ${(s.fills_gaps || []).length ? `<div class="suggestion-enrichment">${s.fills_gaps.map(t => `<span class="suggestion-gap-badge">+${t}</span>`).join("")}</div>` : ""}
        </div>
      `;
      sugGrid.append(row);
    });
    sugList.append(sugGrid);

    if (duped.length) {
      const hdr = document.createElement("div");
      hdr.className = "suggestion-duped-header";
      hdr.textContent = `${duped.length} route(s) fully duped`;
      sugList.append(hdr);
    }

    if (inaccessible.length) {
      const hdr = document.createElement("div");
      hdr.className = "suggestion-locked-header";
      hdr.textContent = `🔒 ${inaccessible.length} route(s) inaccessible (missing key items)`;
      sugList.append(hdr);
      inaccessible.forEach(s => {
        const row = document.createElement("div");
        row.className = "suggestion-row locked";
        row.innerHTML = `
          <span class="suggestion-score locked">🔒</span>
          <div class="suggestion-info">
            <div class="suggestion-route">${s.route || "?"}</div>
            <div class="suggestion-why">${s.reason || "needs items"}</div>
          </div>
        `;
        sugList.append(row);
      });
    }
  } else {
    sugCard.style.display = "none";
  }

  // Best encounters per badge stage
  const beCard = $("#best-encounters");
  const beSections = $("#best-encounters-sections");
  beSections.innerHTML = "";
  const be = data.best_encounters;
  if (be && (be.overall.length || (be.bosses && be.bosses.some(b => b.picks.length)))) {
    beCard.style.display = "block";
    $("#best-encounters-title").textContent =
      `Best Encounters — Badge ${be.badge}`;

    // Overall section
    if (be.overall.length) {
      beSections.append(buildBestSection("Overall (all bosses)", be.overall));
    }
    // Per-boss sections
    (be.bosses || []).forEach(bs => {
      if (bs.picks.length) {
        const label = `${bs.boss_name} (cap Lv${bs.level_cap})`;
        beSections.append(buildBestSection(label, bs.picks));
      }
    });
  } else {
    beCard.style.display = "none";
  }

  // Full tracker — card grid grouped by boss progression
  const list = $("#tracker-list");
  list.innerHTML = "";
  const routes = data.route_status || {};
  const progression = data.route_progression || [];
  state.trackerRawData = data; // keep for filter re-application

  // Build a set of all routes that appear in progression
  const progressionRoutes = new Set();
  progression.forEach(p => (p.routes || []).forEach(r => progressionRoutes.add(r)));

  // Status sort within each section: open first, then caught/claimed/duped, then skipped
  const statusOrder = { open: 0, caught: 1, claimed: 2, duped: 3, skipped: 4 };
  const sortByStatus = arr => arr.sort((a, b) =>
    (statusOrder[routes[a]?.status] || 9) - (statusOrder[routes[b]?.status] || 9)
  );

  // Build card grid
  const grid = document.createElement("div");
  grid.className = "tracker-grid";

  // Track which boss we've passed (to highlight current section)
  const currentBoss = data.boss_name;
  let passedCurrent = false;

  progression.forEach(prog => {
    const bossName = prog.boss;
    const bossRoutes = (prog.routes || []).filter(r => routes[r]);
    if (!bossRoutes.length) return;

    const isCurrent = (bossName === currentBoss);
    if (isCurrent) passedCurrent = true;

    // Separate locked vs unlocked within this boss group
    const unlocked = [];
    const locked = [];
    bossRoutes.forEach(r => {
      const info = routes[r];
      if (info.locked && (info.status === "open" || info.status === "duped")) {
        locked.push(r);
      } else {
        unlocked.push(r);
      }
    });
    sortByStatus(unlocked);
    sortByStatus(locked);

    // Boss section header
    const hdr = document.createElement("div");
    hdr.className = "tracker-group-header tracker-boss-header" +
      (isCurrent ? " tracker-boss-current" : "") +
      (passedCurrent && !isCurrent ? " tracker-boss-future" : "");
    hdr.innerHTML = `<span class="boss-progression-label">${passedCurrent && !isCurrent ? "⬜" : isCurrent ? "▶" : "✔"} ${bossName}</span>`;
    hdr.dataset.boss = bossName;
    grid.append(hdr);

    unlocked.forEach(route => {
      const card = buildTrackerCard(route, routes[route], routes[route].status || "open");
      card.dataset.status = routes[route].status || "open";
      card.dataset.boss = bossName;
      card.dataset.route = route;
      grid.append(card);
    });

    if (locked.length) {
      locked.forEach(route => {
        const card = buildTrackerCard(route, routes[route], routes[route].status || "open");
        card.dataset.status = routes[route].status || "open";
        card.dataset.boss = bossName;
        card.dataset.route = route;
        grid.append(card);
      });
    }
  });

  // Post-game / orphan routes are hidden — they follow progression only

  list.append(grid);

  // ── Tracker filter setup ──────────────────────────────────────────
  const bossFilter = $("#tracker-boss-filter");
  bossFilter.innerHTML = '<option value="all">All Bosses</option>';
  progression.forEach(prog => {
    if ((prog.routes || []).some(r => routes[r])) {
      const opt = document.createElement("option");
      opt.value = prog.boss;
      opt.textContent = prog.boss;
      bossFilter.append(opt);
    }
  });

  // Attach filter listeners once
  if (!state._trackerFiltersReady) {
    state._trackerFiltersReady = true;
    $("#tracker-status-filter").addEventListener("change", applyTrackerFilters);
    $("#tracker-boss-filter").addEventListener("change", applyTrackerFilters);
    $("#tracker-search").addEventListener("input", applyTrackerFilters);
  }
  applyTrackerFilters();

  // Gift Pokemon
  const gifts = data.gift_mons || [];
  if (gifts.length) {
    const hdr = document.createElement("div");
    hdr.className = "tracker-group-header";
    hdr.textContent = "GIFTS";
    list.append(hdr);
    const giftGrid = document.createElement("div");
    giftGrid.className = "tracker-grid";
    gifts.forEach(g => {
      const card = document.createElement("div");
      card.className = "tracker-card tracker-card-caught";
      card.innerHTML = `
        <div class="tracker-card-header">
          <span class="tracker-card-title">${g.gift_loc || "?"}</span>
          <span class="tracker-status caught">gift</span>
        </div>
        <div class="tracker-card-body">
          <div class="tracker-caught-info">
            <img class="tracker-sprite-lg" src="${spriteUrl(g.sprite)}" alt="" onerror="this.style.display='none'">
            <div class="tracker-caught-detail">
              <span class="tracker-caught-name">${g.species}</span>
              <span class="tracker-caught-level">Lv${g.level} — ${g.gift_type}</span>
            </div>
          </div>
        </div>
      `;
      giftGrid.append(card);
    });
    list.append(giftGrid);
  }

  // Trade Pokemon
  const trades = data.trade_mons || [];
  if (trades.length) {
    const hdr = document.createElement("div");
    hdr.className = "tracker-group-header";
    hdr.textContent = "TRADES";
    list.append(hdr);
    const tradeGrid = document.createElement("div");
    tradeGrid.className = "tracker-grid";
    trades.forEach(t => {
      const card = document.createElement("div");
      card.className = "tracker-card tracker-card-claimed";
      card.innerHTML = `
        <div class="tracker-card-header">
          <span class="tracker-card-title">OT: ${t.ot}</span>
          <span class="tracker-status claimed">trade</span>
        </div>
        <div class="tracker-card-body">
          <div class="tracker-caught-info">
            <img class="tracker-sprite-lg" src="${spriteUrl(t.sprite)}" alt="" onerror="this.style.display='none'">
            <div class="tracker-caught-detail">
              <span class="tracker-caught-name">${t.species}</span>
              <span class="tracker-caught-level">Lv${t.level}</span>
            </div>
          </div>
        </div>
      `;
      tradeGrid.append(card);
    });
    list.append(tradeGrid);
  }

  // Load progression chain in background
  loadProgression();
}

// ── Tracker Filtering ───────────────────────────────────────────────────────

export function applyTrackerFilters() {
  const statusFilter = $("#tracker-status-filter").value;
  const bossFilter = $("#tracker-boss-filter").value;
  const search = ($("#tracker-search").value || "").toLowerCase().trim();
  const grid = document.querySelector("#tracker-list .tracker-grid");
  if (!grid) return;

  let visible = 0, total = 0;
  const visibleBosses = new Set();

  Array.from(grid.children).forEach(child => {
    if (!child.classList.contains("tracker-card")) return;
    total++;
    const s = child.dataset.status || "open";
    const b = child.dataset.boss || "";
    const r = (child.dataset.route || "").toLowerCase();
    const text = child.textContent.toLowerCase();

    let show = true;
    if (statusFilter !== "all" && s !== statusFilter) show = false;
    if (bossFilter !== "all" && b !== bossFilter) show = false;
    if (search && !r.includes(search) && !text.includes(search)) show = false;

    child.style.display = show ? "" : "none";
    if (show) { visible++; visibleBosses.add(b); }
  });

  // Show/hide boss headers based on visible cards
  Array.from(grid.children).forEach(child => {
    if (!child.classList.contains("tracker-boss-header")) return;
    child.style.display = visibleBosses.has(child.dataset.boss || "") ? "" : "none";
  });

  // Update count badge
  const countEl = $("#tracker-filter-count");
  if (countEl) {
    countEl.textContent = (statusFilter !== "all" || bossFilter !== "all" || search)
      ? `${visible}/${total} routes` : "";
  }
}

// ── Progression Chain ───────────────────────────────────────────────────────

async function loadProgression() {
  const data = await api("/api/progression");
  const card = $("#progression-card");
  const container = $("#progression-chain");
  const chain = data.progression || [];
  if (!chain.length) { card.style.display = "none"; return; }

  card.style.display = "";
  restoreCollapse("progression", card);
  container.innerHTML = "";
  chain.forEach(step => {
    const el = document.createElement("div");
    const cls = step.current ? "prog-step prog-current"
      : step.passed ? "prog-step prog-passed" : "prog-step";
    el.className = cls;

    let details = "";
    if (step.routes.length) {
      details += `<div class="prog-routes">Routes: ${step.routes.join(", ")}</div>`;
    }
    const unlocks = keyItemNames(step.unlocks);
    if (unlocks) {
      details += `<div class="prog-unlocks">🔑 Unlocks: ${unlocks}</div>`;
    }
    if (step.opens.length) {
      details += `<div class="prog-opens">🗺️ Opens: ${step.opens.join(", ")}</div>`;
    }

    el.innerHTML = `
      <div class="prog-boss">${step.current ? "▸ " : ""}${step.boss}</div>
      ${details}
    `;
    container.append(el);
  });
}

// ── Route Claiming Actions ──────────────────────────────────────────────────
// These are attached to window in the entry point for inline onclick handlers.

function refreshAfterClaim() {
  state.resetTab("tracker");
  state.resetTab("history");  // viability counts the encounters left
  loadTracker();
  loadRoutePlan($("#route-plan-boss")?.value);
}

export async function claimRoute(route, btn) {
  const input = btn.parentElement.querySelector(".claim-input");
  const species = (input && input.value.trim()) || null;
  if (!species) { input.focus(); return; }
  btn.disabled = true;
  await fetch("/api/claim", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({ route, species }),
  });
  showToast(`Route claimed: ${species} on ${route}`, "success");
  refreshAfterClaim();
}

export async function skipRoute(route, btn) {
  btn.disabled = true;
  await fetch("/api/claim", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({ route, species: null }),
  });
  showToast(`Route skipped: ${route}`, "warning");
  refreshAfterClaim();
}
