/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Dashboard Module
   ═══════════════════════════════════════════════════════════════════ */

import { paths } from "./config.js";
import { api } from "./api.js";
import { $, spriteUrl, badgeUrl, typeBadges, speciesNameToSprite } from "./utils.js";
import { state } from "./state.js";
import { monCard, showTooltip, hideTooltip } from "./ui/index.js";

export async function loadDashboard() {
  const data = await api("/api/dashboard");
  if (data.error) return;
  state.markLoaded("dashboard");
  state.currentBoss = data.boss_name;

  // Update dynamic paths from server
  if (data.sprite_dir) paths.spriteBase = `/sprites/pokemon/${data.sprite_dir}/normal/`;
  if (data.badge_dir) paths.badgeBase = `/sprites/badges/${data.badge_dir}/`;
  if (data.all_badges) paths.allBadges = data.all_badges;

  // Update header with game name and logo sprite
  const title = document.getElementById("app-title");
  if (title && data.game_name) title.textContent = data.game_name;
  const logoSprite = document.getElementById("logo-sprite");
  if (logoSprite && data.logo_sprite) {
    logoSprite.src = `${paths.spriteBase}${data.logo_sprite}.png`;
  }

  // Trainer info
  const genderIcon = data.gender === "Male" ? "♂" : data.gender === "Female" ? "♀" : "";
  const moneyStr = typeof data.money === "number" ? `₽${data.money.toLocaleString()}` : "";
  const infoParts = [
    `${data.trainer}${genderIcon ? " " + genderIcon : ""}`,
    `${data.badges} badges`,
    data.playtime,
    moneyStr,
  ].filter(Boolean);
  $("#trainer-info").textContent = infoParts.join("  \u00b7  ");

  // Badges
  const row = $("#badges-row");
  row.innerHTML = "";
  paths.allBadges.forEach(b => {
    const earned = (data.badge_list || []).map(x => x.toLowerCase()).includes(b);
    const slot = document.createElement("div");
    slot.className = `badge-slot ${earned ? "earned" : ""}`;
    slot.innerHTML = `<img src="${badgeUrl(b)}" alt="${b}"
                          onerror="this.style.display='none'">`;
    const label = document.createElement("div");
    label.className = "badge-name";
    label.textContent = b;
    const wrap = document.createElement("div");
    wrap.style.textAlign = "center";
    wrap.append(slot, label);
    row.append(wrap);
  });

  // Party
  const pg = $("#party-grid");
  pg.innerHTML = "";
  data.party.forEach(m => pg.append(monCard(m)));

  // Boss preview / game-complete
  if (data.game_complete) {
    $("#boss-header").textContent = "🏆 Champion Defeated — Run Complete!";
    $("#boss-team-row").innerHTML = "";
  } else if (data.boss_name) {
    $("#boss-header").textContent = `Next Boss: ${data.boss_name} (Cap ${data.boss_level_cap})`;
    const bt = $("#boss-team-row");
    bt.innerHTML = "";
    (data.boss_team || []).forEach(p => {
      const sp = p.name || p.species || "?";
      const card = document.createElement("div");
      card.className = "mon-card";
      const spriteName = speciesNameToSprite(sp);
      const moves = (p.moves || []).filter(m => m !== "(none)");
      const movesHtml = moves.length
        ? `<div class="boss-moves">${moves.join(", ")}</div>` : "";
      const itemHtml = p.item ? `<div class="boss-item">🎒 ${p.item}</div>` : "";
      card.innerHTML = `
        <img class="sprite" src="${spriteUrl(spriteName + '.png')}" alt="${sp}"
             onerror="this.src='${spriteUrl("substitute.png")}'">
        <div class="species">${sp}</div>
        <div class="level">Lv ${p.level || "?"}</div>
        <div class="types">${typeBadges(p.types || [])}</div>
        ${itemHtml}
        ${movesHtml}
      `;
      const monData = { species: sp, level: p.level, types: p.types || [], moves, nature: "Hardy", ability: p.ability || "", item: p.item || "" };
      card.addEventListener("mouseenter", e => showTooltip(e, monData));
      card.addEventListener("mouseleave", hideTooltip);
      bt.append(card);
    });
  }

  // PC
  const pcGrid = $("#pc-grid");
  pcGrid.innerHTML = "";
  if (data.pc.length === 0) {
    pcGrid.innerHTML = '<div class="empty-msg">No Pokémon in PC</div>';
  } else {
    data.pc.forEach(m => pcGrid.append(monCard(m, { tag: m.dead ? "DEAD" : "PC" })));
  }

  // Graveyard (cache for slide-out panel)
  if (data.graveyard && data.graveyard.length > 0) {
    state.graveyardData = data.graveyard;
  }

  // Level Cap Progress Bar
  renderLevelCap(data);

  // Run Summary
  await renderRunSummary(data);
}

function renderReadiness(checks) {
  const card = $("#readiness-card");
  const list = $("#readiness-list");
  if (!checks.length) { card.style.display = "none"; return; }
  card.style.display = "";
  list.innerHTML = "";
  const icons = { ok: "✅", warn: "⚠️", crit: "❌" };
  checks.forEach(c => {
    const row = document.createElement("div");
    row.className = `readiness-item readiness-${c.status}`;
    row.innerHTML = `
      <span class="readiness-icon">${icons[c.status] || "•"}</span>
      <span class="readiness-label">${c.label}</span>
      ${c.detail ? `<span class="readiness-detail">${c.detail}</span>` : ""}
    `;
    list.append(row);
  });
}

function renderLevelCap(data) {
  const card = $("#level-cap-card");
  if (!card) return;
  const cap = data.boss_level_cap;
  if (!cap) { card.style.display = "none"; return; }
  card.style.display = "";

  const party = data.party || [];
  const overCap = data.over_cap || [];
  const container = $("#level-cap-bar-container");
  if (!container) return;
  container.innerHTML = "";

  party.forEach(mon => {
    const lvl = mon.level || 1;
    const pct = Math.min((lvl / cap) * 100, 110);
    const isOver = lvl > cap;
    const cls = isOver ? "over" : pct >= 90 ? "close" : "under";
    const row = document.createElement("div");
    row.className = "level-cap-mon-row";
    row.innerHTML = `
      <span class="level-cap-mon-name">${mon.species || "?"}</span>
      <div class="level-cap-bar-wrap">
        <div class="level-cap-bar-fill ${cls}" style="width:${Math.min(pct, 100)}%"></div>
      </div>
      <span class="level-cap-mon-lvl ${isOver ? "over" : ""}">${lvl}/${cap}</span>
    `;
    container.append(row);
  });

  if (overCap.length) {
    const warn = document.createElement("div");
    warn.className = "level-cap-warning";
    warn.innerHTML = `⚠️ Over cap: ${overCap.map(m => `${m.species} (Lv${m.level})`).join(", ")}`;
    container.append(warn);
  }
}

async function renderMiniCoverage() {
  const card = $("#mini-coverage-card");
  const row = $("#mini-coverage-row");
  if (!card || !row) return;

  try {
    const data = await api("/api/coverage");
    if (data.error) { card.style.display = "none"; return; }

    const ALL_TYPES = ["Normal","Fire","Water","Electric","Grass","Ice","Fighting",
      "Poison","Ground","Flying","Psychic","Bug","Rock","Ghost","Dragon","Dark","Steel"];
    const gaps = new Set(data.gaps_defensive || []);
    const uncovered = new Set(data.uncovered_offensive || []);

    row.innerHTML = "";
    let hasContent = false;

    ALL_TYPES.forEach(t => {
      const isDefGap = gaps.has(t);
      const isOffGap = uncovered.has(t);
      if (isDefGap || isOffGap) {
        hasContent = true;
        const chip = document.createElement("span");
        chip.className = "mini-cov-chip gap";
        const reason = isDefGap ? "no resist" : "no SE";
        chip.innerHTML = `${t} <small>(${reason})</small>`;
        row.append(chip);
      }
    });

    if (hasContent) {
      card.style.display = "";
    } else {
      card.style.display = "";
      row.innerHTML = '<span class="mini-cov-chip covered">✅ All types covered!</span>';
    }
  } catch {
    card.style.display = "none";
  }
}

async function renderBossHistory(dashboardData) {
  const card = $("#boss-history-card");
  const timeline = $("#boss-history-timeline");
  if (!card || !timeline) return;

  try {
    const bosses = await api("/api/bosses");
    if (!bosses || !bosses.length) { card.style.display = "none"; return; }

    const currentBoss = dashboardData.boss_name;
    const badges = dashboardData.badges || 0;
    const regular = bosses.filter(b => !b.is_gauntlet);

    timeline.innerHTML = "";
    let foundCurrent = false;

    regular.forEach((b, i) => {
      const isDefeated = i < badges || (b.name === currentBoss ? false : i < badges);
      const isCurrent = b.name === currentBoss;
      foundCurrent = foundCurrent || isCurrent;

      let cls = "upcoming";
      if (isCurrent) cls = "current";
      else if (i < badges) cls = "defeated";

      const node = document.createElement("span");
      node.className = `boss-history-node ${cls}`;
      const icon = cls === "defeated" ? "✓" : cls === "current" ? "▶" : "○";
      node.innerHTML = `${icon} ${b.name}`;
      timeline.append(node);

      if (i < regular.length - 1) {
        const arrow = document.createElement("span");
        arrow.className = "boss-history-arrow";
        arrow.textContent = "→";
        timeline.append(arrow);
      }
    });

    card.style.display = regular.length ? "" : "none";
  } catch {
    card.style.display = "none";
  }
}

async function renderRunSummary(dashboardData) {
  const card = $("#run-summary-card");
  const grid = $("#run-summary-grid");
  if (!card || !grid) return;
  grid.innerHTML = "";

  const party = dashboardData.party || [];
  const pc = dashboardData.pc || [];
  const allMons = [...party, ...pc].filter(m => !m.dead);
  const deaths = dashboardData.graveyard || [];
  const badges = dashboardData.badge_count || dashboardData.badges || 0;

  const avgLevel = allMons.length
    ? Math.round(allMons.reduce((s, m) => s + (m.level || 0), 0) / allMons.length)
    : 0;
  const avgDeathLevel = deaths.length
    ? Math.round(deaths.reduce((s, d) => s + (d.level || 0), 0) / deaths.length)
    : 0;

  // Hardcore level cap compliance
  const hardcore = dashboardData.hardcore || {};
  const cap = dashboardData.boss_level_cap || hardcore.level_cap;
  const overCap = hardcore.over_level_cap || [];
  const capCompliance = overCap.length === 0;

  // Route completion from tracker data
  let routeInfo = null;
  try {
    const trackerData = await api("/api/tracker");
    if (trackerData && !trackerData.error) {
      const rs = trackerData.route_status || {};
      const total = Object.keys(rs).length;
      const caught = Object.values(rs).filter(r => r.status === "caught" || r.status === "claimed").length;
      routeInfo = { caught, total };
    }
  } catch (e) { /* ignore */ }

  // Team BST (average base stat total)
  let avgBST = 0;
  if (allMons.length) {
    // Use party BST if available (from species data)
    const bsts = party.map(m => m.bst || 0).filter(b => b > 0);
    if (bsts.length) avgBST = Math.round(bsts.reduce((a, b) => a + b, 0) / bsts.length);
  }

  // Cycle deaths (deaths since last boss — from hardcore data)
  const cycleDeaths = hardcore.boss_cycle_deaths ?? deaths.length;

  const stats = [
    { label: "Badges", value: badges, icon: "🏅", cls: badges >= 8 ? "stat-good" : "" },
    { label: "Current Boss", value: dashboardData.boss_name || "—", icon: "⚔", cls: "" },
    { label: "Level Cap", value: cap || "—", icon: "📈", cls: "" },
    { label: "Alive Pokémon", value: allMons.length, icon: "💚", cls: allMons.length >= 6 ? "stat-good" : allMons.length < 4 ? "stat-bad" : "stat-warn" },
    { label: "Deaths", value: deaths.length, icon: "☠", cls: deaths.length === 0 ? "stat-good" : deaths.length > 4 ? "stat-bad" : "stat-warn" },
    { label: "Cycle Deaths", value: cycleDeaths, icon: "💀", cls: cycleDeaths === 0 ? "stat-good" : cycleDeaths > 2 ? "stat-bad" : "stat-warn" },
    { label: "HC Compliant", value: capCompliance ? "✅" : `⚠ ${overCap.length} over`, icon: "📏", cls: capCompliance ? "stat-good" : "stat-bad" },
    { label: "Routes Caught", value: routeInfo ? `${routeInfo.caught}/${routeInfo.total}` : "—", icon: "🗺", cls: "" },
    { label: "Avg Level", value: avgLevel, icon: "⬆", cls: "" },
    { label: "Avg Death Lv", value: deaths.length ? avgDeathLevel : "—", icon: "📉", cls: "" },
    { label: "Avg BST", value: avgBST || "—", icon: "📊", cls: "" },
  ];

  stats.forEach(s => {
    const el = document.createElement("div");
    el.className = `run-summary-stat ${s.cls}`;
    el.innerHTML = `<div class="stat-icon">${s.icon}</div><div class="stat-value">${s.value}</div><div class="stat-label">${s.label}</div>`;
    grid.append(el);
  });

  card.style.display = allMons.length || deaths.length ? "" : "none";
}
