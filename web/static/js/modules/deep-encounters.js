/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Deep Encounter Analysis
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { spriteUrl, speciesNameToSprite } from "./utils.js";
import { api } from "./api.js";
import { state } from "./state.js";

// ── Best Encounter Section Builder ──────────────────────────────────────────

export function buildBestSection(title, picks) {
  const section = document.createElement("div");
  section.className = "best-enc-section";
  const hdr = document.createElement("h3");
  hdr.className = "best-enc-header";
  hdr.textContent = title;
  hdr.addEventListener("click", () => {
    section.classList.toggle("collapsed");
  });
  section.append(hdr);
  const body = document.createElement("div");
  body.className = "best-enc-body suggestion-grid";
  picks.forEach(p => {
    const card = document.createElement("div");
    const scoreCls = (p.score || 0) >= 4 ? "high" : "";
    card.className = `suggestion-card ${scoreCls}`;
    const name = p.pokemon || "?";
    const base = name.split(/\s*(?:->|\u2192)\s*/).pop().split(" ")[0];
    const methodBadges = (p.access_methods || [])
      .map(m => `<span class="method-badge method-${m}">${m.replace('_', ' ')}</span>`)
      .join('');
    card.innerHTML = `
      <div class="suggestion-card-header">
        <img class="tracker-sprite" src="${spriteUrl(speciesNameToSprite(base)+'.png')}"
             alt="" onerror="this.style.display='none'">
        <span class="suggestion-score">${p.score || 0}</span>
      </div>
      <div class="suggestion-card-body">
        <div class="suggestion-route">${p.route || "?"} ${methodBadges}</div>
        <div class="suggestion-best">${name}</div>
        <div class="suggestion-why">${p.reason || ""}</div>
      </div>
    `;
    body.append(card);
  });
  section.append(body);
  return section;
}

// ── Deep Encounter Analysis (bridge-backed) ─────────────────────────────────

export async function loadDeepEncounters() {
  const card = $("#deep-encounters");
  const loading = $("#deep-encounters-loading");
  const progress = $("#deep-encounters-progress");
  const gapsDiv = $("#deep-encounters-gaps");
  const sections = $("#deep-encounters-sections");

  // Cancel any in-flight request
  if (state.deepEncounterAbort) state.deepEncounterAbort.abort();
  state.deepEncounterAbort = new AbortController();

  card.style.display = "block";
  loading.style.display = "flex";
  progress.textContent = "Computing deep encounter analysis...";
  gapsDiv.innerHTML = "";
  sections.innerHTML = "";

  try {
    const data = await api("/api/best_encounters", {signal: state.deepEncounterAbort.signal});
    loading.style.display = "none";

    if (data.error) {
      sections.innerHTML = `<p class="muted">${data.error}</p>`;
      return;
    }

    renderDeepEncounters(data, gapsDiv, sections);

    // Hide the fast-fallback card since deep analysis is now shown
    $("#best-encounters").style.display = "none";
  } catch (e) {
    if (e.name === "AbortError") return;
    loading.style.display = "none";
    sections.innerHTML = `<p class="muted">Deep analysis unavailable</p>`;
  }
}

function renderDeepEncounters(data, gapsDiv, sectionsDiv) {
  // Team Gaps summary
  const gaps = data.team_gaps || [];
  if (gaps.length) {
    const bar = document.createElement("div");
    bar.className = "team-gaps-bar";
    gaps.forEach(g => {
      const badge = document.createElement("span");
      badge.className = `gap-badge gap-${g.difficulty}`;
      badge.title = `${g.boss_name}: ${g.deaths} death(s) — Lv${g.level_cap}`;
      badge.textContent = g.boss_name.split(" - ").pop().split(" ").slice(0,2).join(" ");
      bar.append(badge);
    });
    gapsDiv.append(bar);
  }

  // Render sections
  const sectionData = [
    {key: "strategic_picks", title: "Strategic Picks", desc: "Best gap-fillers across all remaining bosses"},
    {key: "near_term", title: "Near-Term Value", desc: "Best for the next 3 bosses"},
    {key: "long_term", title: "Long-Term (E4 + Champion)", desc: "Best for endgame battles"},
  ];

  sectionData.forEach(({key, title, desc}) => {
    const picks = data[key] || [];
    if (!picks.length) return;

    const section = document.createElement("div");
    section.className = "deep-enc-section";
    const hdr = document.createElement("h3");
    hdr.className = "deep-enc-header";
    hdr.innerHTML = `${title} <span class="deep-enc-desc">${desc}</span>`;
    hdr.addEventListener("click", () => section.classList.toggle("collapsed"));
    section.append(hdr);

    const body = document.createElement("div");
    body.className = "deep-enc-body";

    // Compute max per-boss score across all picks in this section
    // for normalized bar widths
    const maxPerBoss = {};
    picks.forEach(p => {
      Object.entries(p.per_boss || {}).forEach(([bn, bd]) => {
        const s = bd.score || 0;
        if (!maxPerBoss[bn] || s > maxPerBoss[bn]) maxPerBoss[bn] = s;
      });
    });

    picks.forEach(p => {
      body.append(buildDeepPickCard(p, data.team_gaps || [], maxPerBoss));
    });

    section.append(body);
    sectionsDiv.append(section);
  });
}

function buildDeepPickCard(pick, gapsList, maxPerBoss) {
  const card = document.createElement("div");
  const scoreVal = pick.total_score || 0;
  const scoreCls = scoreVal >= 20 ? "high" : scoreVal >= 8 ? "med" : "";
  card.className = `deep-pick-card ${scoreCls}`;

  const name = pick.pokemon || pick.species || "?";
  const base = (pick.projected_species || pick.species || "?").split(" ").pop();
  const methodBadges = (pick.access_methods || [])
    .map(m => `<span class="method-badge method-${m}">${m.replace('_', ' ')}</span>`)
    .join('');
  const exclusiveBadge = pick.is_exclusive
    ? '<span class="exclusive-badge">EXCLUSIVE</span>' : '';
  const routeCountBadge = !pick.is_exclusive && pick.route_count > 1
    ? `<span class="route-count-badge">${pick.route_count} routes</span>` : '';
  const gapFills = pick.fills_coverage_gaps || [];
  const gapBadgesHtml = gapFills.length
    ? gapFills.map(t => `<span class="coverage-gap-pill">+${t}</span>`).join('')
    : '';

  // Moveset pills (use typed data from API if available)
  const movesetHtml = (pick.moveset_typed || []).map(m => {
    const mtype = (m.type || "Normal").toLowerCase();
    return `<span class="move-pill move-type-${mtype}">${m.name}</span>`;
  }).join('') || (pick.moveset || []).map(m => {
    return `<span class="move-pill move-type-normal">${m}</span>`;
  }).join('');

  // Score display
  const scoreDisplay = scoreVal.toFixed(1);

  // Per-boss impact bars (collapsible)
  const perBoss = pick.per_boss || {};
  let bossImpactHtml = '';
  const bossEntries = Object.entries(perBoss);
  if (bossEntries.length) {
    const bars = bossEntries.map(([bn, bd]) => {
      const gap = gapsList.find(g => g.boss_name === bn) || {};
      const diff = gap.difficulty || "moderate";
      const w = maxPerBoss[bn] > 0
        ? Math.min(100, Math.max(5, ((bd.score || 0) / maxPerBoss[bn]) * 100))
        : 5;
      const dets = bd.details || {};
      const handles = [...(dets.safe_handles||[]), ...(dets.risky_handles||[])].join(', ');
      const aceTag = dets.handles_ace ? ' ★ace' : '';
      const label = bn.split(" - ").pop();
      return `<div class="boss-impact-row" title="${handles}${aceTag}">
        <span class="boss-impact-label">${label}</span>
        <div class="boss-impact-bar-bg"><div class="boss-impact-bar gap-${diff}" style="width:${w}%"></div></div>
        <span class="boss-impact-score">${(bd.score||0).toFixed(1)}</span>
      </div>`;
    }).join('');
    bossImpactHtml = `<div class="boss-impact-details collapsed-detail">${bars}</div>`;
  }

  card.innerHTML = `
    <div class="deep-pick-header">
      <img class="tracker-sprite" src="${spriteUrl(pick.sprite || speciesNameToSprite(base)+'.png')}"
           alt="" onerror="this.style.display='none'">
      <div class="deep-pick-info">
        <div class="deep-pick-name">${name} ${exclusiveBadge}${routeCountBadge}${gapBadgesHtml}</div>
        <div class="deep-pick-route">${pick.route || "?"} ${methodBadges}</div>
        <div class="deep-pick-moveset">${movesetHtml}</div>
        ${pick.routing_note ? `<div class="deep-pick-routing">${pick.routing_note}</div>` : ''}
      </div>
      <div class="deep-pick-scores">
        <span class="deep-score-total" title="Total score (all bosses)">${scoreDisplay}</span>
        ${pick.near_score ? `<span class="deep-score-near" title="Next 3 bosses">${pick.near_score.toFixed(1)}</span>` : ''}
      </div>
    </div>
    ${bossImpactHtml}
  `;

  // Toggle collapsible sections on click
  const header = card.querySelector(".deep-pick-header");
  const details = card.querySelectorAll(".collapsed-detail");
  if (header && details.length) {
    header.style.cursor = "pointer";
    header.addEventListener("click", () => {
      details.forEach(d => d.classList.toggle("expanded"));
    });
  }

  return card;
}
