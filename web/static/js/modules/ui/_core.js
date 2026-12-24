/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — UI Components (tooltips, mon cards, panels, tabs)
   ═══════════════════════════════════════════════════════════════════ */

import { NATURE_MODS } from "../config.js";
import { $, $$, spriteUrl, typeBadges } from "../utils.js";
import { state, TAB_LOADERS, TAB_MIGRATION } from "../state.js";

// ── Tooltip ─────────────────────────────────────────────────────────────────

const tooltip = $("#tooltip");
let tooltipTarget = null;

export function showTooltip(e, mon) {
  if (!mon) return;
  const statNames = ["hp","atk","def","spa","spd","spe"];
  const stats = mon.stats || {};
  let html = `<div class="tt-name">${mon.species} Lv${mon.level}</div>`;
  html += `<div style="color:#999;font-size:11px">${mon.nature || ""} / ${mon.ability || ""}</div>`;
  html += `<div style="margin-top:4px">${typeBadges(mon.types)}</div>`;
  if (Object.keys(stats).length) {
    html += '<div style="margin-top:6px">';
    for (const s of statNames) {
      const val = stats[s] || 0;
      html += `<div class="tt-stat-row"><span class="tt-stat-label">${s.toUpperCase()}</span><span>${val}</span></div>`;
    }
    html += '</div>';
  }
  if (mon.moves && mon.moves.length) {
    html += `<div class="tt-moves">${mon.moves.filter(m=>m!=="(none)").join(", ")}</div>`;
  }
  tooltip.innerHTML = html;
  tooltip.style.display = "block";
  positionTooltip(e);
}

function positionTooltip(e) {
  const pad = 12;
  let x = e.clientX + pad, y = e.clientY + pad;
  const rect = tooltip.getBoundingClientRect();
  if (x + rect.width > window.innerWidth) x = e.clientX - rect.width - pad;
  if (y + rect.height > window.innerHeight) y = e.clientY - rect.height - pad;
  tooltip.style.left = x + "px";
  tooltip.style.top  = y + "px";
}

export function hideTooltip() {
  tooltip.style.display = "none";
  tooltipTarget = null;
}

document.addEventListener("mousemove", e => {
  if (tooltip.style.display === "block") positionTooltip(e);
});

// ── Mon card rendering ──────────────────────────────────────────────────────

export function natureHTML(nature) {
  if (!nature) return "";
  const mod = NATURE_MODS[nature];
  if (!mod) return `<span class="mon-nature">${nature}</span>`;
  const m = mod.match(/\+(\w+)\/-(\w+)/);
  return `<span class="mon-nature">${nature} <span class="mon-nature-plus">+${m[1]}</span><span class="mon-nature-minus">-${m[2]}</span></span>`;
}

export function monCard(mon, opts = {}) {
  const sprite = spriteUrl(mon.sprite);
  const types  = typeBadges(mon.types);
  const extra  = opts.tag ? `<span class="pc-tag">${opts.tag}</span>` : "";
  const cls    = opts.extraClass || "";

  // Tier badge from pre-computed cache
  let tierBadge = "";
  if (mon.tier) {
    tierBadge = `<span class="tier-badge tier-${mon.tier}">${mon.tier}</span>`;
  }

  let meta = "";
  const nat = natureHTML(mon.nature);
  if (nat) meta += nat;
  if (mon.ability) meta += `<span class="mon-ability">${mon.ability}</span>`;
  if (mon.held_item) meta += `<span class="mon-item">${mon.held_item}</span>`;

  const ivs = mon.ivs || {};
  let ivLine = "";
  if (Object.keys(ivs).length) {
    const order = ["HP","Atk","Def","SpA","SpD","Spd"];
    const labels = ["HP","Atk","Def","SpA","SpD","Spe"];
    ivLine = '<div class="mon-ivs">' + order.map((k,i) => {
      const v = ivs[k] ?? "?";
      const cls = v >= 30 ? "iv-high" : v <= 5 ? "iv-low" : "";
      return `<span class="iv ${cls}">${labels[i]}:${v}</span>`;
    }).join("") + "</div>";
  }

  const card = document.createElement("div");
  card.className = `mon-card ${cls}`;
  card.innerHTML = `
    ${extra}
    ${tierBadge}
    <img class="sprite" src="${sprite}" alt="${mon.species}"
         onerror="this.src='${spriteUrl("substitute.png")}'">
    <div class="species">${mon.species}</div>
    <div class="level">Lv ${mon.level}</div>
    <div class="types">${types}</div>
    ${meta ? `<div class="mon-meta">${meta}</div>` : ""}
    ${ivLine}
  `;
  card.addEventListener("mouseenter", e => showTooltip(e, mon));
  card.addEventListener("mouseleave", hideTooltip);
  return card;
}

// ── Tab switching ────────────────────────────────────────────────────────────

export function switchTab(target) {
  // Migrate legacy tab names to new structure
  if (TAB_MIGRATION[target] !== undefined) {
    target = TAB_MIGRATION[target] || target;
  }
  $$(".tab").forEach(t => t.classList.remove("active"));
  $$(".tab-content").forEach(s => s.classList.remove("active"));
  const tabBtn = $(`.tab[data-tab="${target}"]`);
  if (tabBtn) tabBtn.classList.add("active");
  const section = $(`#tab-${target}`);
  if (section) section.classList.add("active");
  localStorage.setItem("nuzlocke_active_tab", target);

  // Load tab data on first visit
  if (target === "dashboard" && !state.isLoaded("dashboard")) TAB_LOADERS.dashboard?.();
  if (target === "battle"    && !state.isLoaded("battle"))     TAB_LOADERS.battle?.();
  if (target === "routes"    && !state.isLoaded("routes"))     TAB_LOADERS.routes?.();
  if (target === "team") {
    if (state.isLoaded("team")) loadSubTab($(".sub-tab.active")?.dataset.sub);
    else TAB_LOADERS.team?.();
  }
  if (target === "resources" && !state.isLoaded("resources"))  TAB_LOADERS.resources?.();
}

// ── Composite tab loaders ───────────────────────────────────────────────────

export async function loadTeamTab() {
  state.markLoaded("team");
  TAB_LOADERS.teambuilder?.();
  loadSubTab($(".sub-tab.active")?.dataset.sub);
}

export async function loadResourcesTab() {
  state.markLoaded("resources");
  TAB_LOADERS.items?.();
  TAB_LOADERS.gauntlet?.();
  TAB_LOADERS.catch?.();
}

// ── Slide-out Panels ────────────────────────────────────────────────────────

export function openPanel(panelId) {
  const panel = $(`#${panelId}`);
  const backdrop = $("#panel-backdrop");
  if (panel) panel.classList.add("open");
  if (backdrop) backdrop.classList.add("open");
  if (panelId === "graveyard-panel" && !state.isLoaded("graveyard")) TAB_LOADERS.graveyard?.();
  if (panelId === "history-panel" && !state.isLoaded("history")) TAB_LOADERS.history?.();
}

export function closePanel(panelId) {
  const panel = $(`#${panelId}`);
  const backdrop = $("#panel-backdrop");
  if (panel) panel.classList.remove("open");
  const anyOpen = $$(".slide-panel.open").length > 0;
  if (!anyOpen && backdrop) backdrop.classList.remove("open");
}

export function closeAllPanels() {
  $$(".slide-panel").forEach(p => p.classList.remove("open"));
  $("#panel-backdrop")?.classList.remove("open");
}

// ── Collapsible Section Memory ──────────────────────────────────────────────

export function toggleCollapse(id, element) {
  element.classList.toggle("collapsed");
  const isCollapsed = element.classList.contains("collapsed");
  try { localStorage.setItem(`nuzlocke_collapse_${id}`, isCollapsed ? "1" : "0"); } catch(e) {}
}

export function restoreCollapse(id, element) {
  if (!element) return;
  try {
    const val = localStorage.getItem(`nuzlocke_collapse_${id}`);
    if (val === "1") element.classList.add("collapsed");
    else element.classList.remove("collapsed");
  } catch(e) {}
}

// ── Collapsible Sections (boss analysis) ────────────────────────────────────

export function restoreCollapsible(el) {
  const id = el.dataset.collapseId;
  if (!id) return;
  const saved = localStorage.getItem(`nuzlocke_collapse_${id}`);
  if (saved === "collapsed") {
    el.classList.add("collapsed");
    const body = el.querySelector(".collapsible-body");
    if (body) body.style.display = "none";
  }
}

export function toggleCollapsible(el) {
  const id = el.dataset.collapseId;
  const body = el.querySelector(".collapsible-body");
  if (!body) return;
  const isCollapsed = el.classList.toggle("collapsed");
  body.style.display = isCollapsed ? "none" : "";
  if (id) localStorage.setItem(`nuzlocke_collapse_${id}`, isCollapsed ? "collapsed" : "expanded");
}

// ── Advanced Analysis Toggle ────────────────────────────────────────────────

export function toggleAdvancedAnalysis() {
  const sections = $("#advanced-sections");
  const toggle = $("#advanced-toggle");
  const icon = $(".advanced-toggle-icon");
  if (!sections) return;
  const isOpen = sections.style.display !== "none";
  sections.style.display = isOpen ? "none" : "block";
  if (icon) icon.textContent = isOpen ? "▸" : "▾";
  if (toggle) toggle.classList.toggle("expanded", !isOpen);
  // Dispatch event so modules can re-render deferred content
  if (!isOpen) {
    document.dispatchEvent(new CustomEvent("advanced-opened"));
  }
}

// ── Empty State Helper ──────────────────────────────────────────────────────

export function emptyState(icon, title, desc) {
  const el = document.createElement("div");
  el.className = "empty-state";
  el.innerHTML = `
    <div class="empty-state-icon">${icon}</div>
    <div class="empty-state-title">${title}</div>
    <div class="empty-state-desc">${desc}</div>
  `;
  return el;
}

// ── Keyboard Shortcuts ──────────────────────────────────────────────────────

export function initKeyboardShortcuts() {
  document.addEventListener("keydown", e => {
    const tag = e.target.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;

    if (e.key === "Escape") {
      $$(".modal-overlay.active").forEach(m => m.classList.remove("active"));
      closeAllPanels();
      return;
    }
    if (e.key === "?") {
      const modal = $("#shortcuts-modal");
      if (modal) modal.classList.toggle("active");
      return;
    }
    if (e.key === "r" || e.key === "R") {
      $("#btn-reload")?.click();
      return;
    }
    if (e.key === "b" || e.key === "B") {
      switchTab("battle");
      return;
    }
    if (e.key === "g" || e.key === "G") {
      openPanel("graveyard-panel");
      return;
    }
    if (e.key === "h" || e.key === "H") {
      openPanel("history-panel");
      return;
    }
    if (e.key === "a" || e.key === "A") {
      const activeTab = $(".tab.active");
      if (activeTab && activeTab.dataset.tab === "battle") {
        toggleAdvancedAnalysis();
      }
      return;
    }
    const num = parseInt(e.key);
    if (num >= 1 && num <= 5) {
      const tabs = $$(".tab");
      if (num <= tabs.length) {
        switchTab(tabs[num - 1].dataset.tab);
      }
      return;
    }
  });

  $("#btn-shortcuts-close")?.addEventListener("click", () => {
    $("#shortcuts-modal").classList.remove("active");
  });
}

// ── Tab click handlers ──────────────────────────────────────────────────────

export function initTabClickHandlers() {
  $$(".tab").forEach(tab => {
    tab.addEventListener("click", () => switchTab(tab.dataset.tab));
  });
}

// ── Panel trigger buttons ───────────────────────────────────────────────────

export function initPanelButtons() {
  $("#btn-graveyard-panel")?.addEventListener("click", () => openPanel("graveyard-panel"));
  $("#btn-history-panel")?.addEventListener("click", () => openPanel("history-panel"));
}

// ── Sub-toggle (Team tab sub-tabs) ──────────────────────────────────────────

/** Load the data of a Team sub-tab unless it is already up to date. */
function loadSubTab(sub) {
  if (sub === "team-coverage" && !state.isLoaded("coverage")) TAB_LOADERS.coverage?.();
  if (sub === "team-evolution" && !state.isLoaded("evolution")) TAB_LOADERS.evolution?.();
  if (sub === "team-hm" && !state.isLoaded("hmplanner")) TAB_LOADERS.hmplanner?.();
  if (sub === "team-exp" && !state.isLoaded("grinding")) TAB_LOADERS.grinding?.();
  if (sub === "team-exp" && !state.isLoaded("expvalue")) { TAB_LOADERS.expvalue?.(); TAB_LOADERS.value?.(); }
  if (sub === "team-e4prep" && !state.isLoaded("e4prep")) TAB_LOADERS.e4prep?.();
  if (sub === "team-planner" && !state.isLoaded("moveplanner")) TAB_LOADERS.moveplanner?.();
  if (sub === "value" && !state.isLoaded("value")) TAB_LOADERS.value?.();
}

export function initSubTabs() {
  $$(".sub-tab").forEach(btn => {
    btn.addEventListener("click", () => {
      $$(".sub-tab").forEach(b => b.classList.remove("active"));
      $$(".sub-content").forEach(s => s.classList.remove("active"));
      btn.classList.add("active");
      const sub = btn.dataset.sub;
      $(`#sub-${sub}`).classList.add("active");
      loadSubTab(sub);
    });
  });
}
