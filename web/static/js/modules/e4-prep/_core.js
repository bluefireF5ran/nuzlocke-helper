/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — E4 Prep / Boss Prep (SSE Streaming)
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "../utils.js";
import { spriteUrl } from "../utils.js";
import { api } from "../api.js";
import { state } from "../state.js";
import { NATURE_MODS } from "../config.js";
import { renderPlanCards } from "../boss/index.js";

// ── E4 Prep Loader ──────────────────────────────────────────────────────────

export async function loadE4Prep() {
  state.markLoaded("e4prep");

  // Populate boss range selectors
  try {
    const bl = await api("/api/boss_list");
    state.prepBossList = bl.bosses || [];
    const fromSel = $("#prep-from");
    const thruSel = $("#prep-through");
    fromSel.innerHTML = "";
    thruSel.innerHTML = "";
    state.prepBossList.forEach(b => {
      fromSel.add(new Option(b.name, b.name));
      thruSel.add(new Option(b.name, b.name));
    });
    const cur = state.currentBoss || "";
    if (cur) {
      const idx = state.prepBossList.findIndex(b => b.name === cur);
      if (idx >= 0) fromSel.selectedIndex = idx;
    }
    thruSel.selectedIndex = state.prepBossList.length - 1;
  } catch (e) { /* boss list unavailable */ }

  // Wire buttons — no auto-run
  $("#prep-run").onclick = () => runBossPrep();
  $("#prep-e4").onclick = () => runBossPrep(true);
}

// ── Boss Prep Runner (SSE) ──────────────────────────────────────────────────

function runBossPrep(e4Only = false) {
  const loading = $("#e4-loading");
  const teamSec = $("#e4-team-section");
  const fightsSec = $("#e4-fights-section");
  const checkSec = $("#e4-checklist-section");
  const bar = $("#prep-bar");
  const barFill = $("#prep-bar-fill");
  const progressText = $("#e4-progress");

  loading.style.display = "flex";
  teamSec.style.display = "none";
  fightsSec.style.display = "none";
  checkSec.style.display = "none";
  bar.style.display = "block";
  barFill.style.width = "0%";
  progressText.textContent = "Starting...";

  // Build SSE URL
  let url;
  if (e4Only) {
    url = "/api/boss_prep_stream?e4_only=1";
  } else {
    const from = $("#prep-from").value;
    const thru = $("#prep-through").value;
    const fromIdx = state.prepBossList.findIndex(b => b.name === from);
    const thruIdx = state.prepBossList.findIndex(b => b.name === thru);
    if (fromIdx < 0 || thruIdx < 0 || fromIdx > thruIdx) {
      progressText.textContent = "Invalid boss range";
      bar.style.display = "none";
      return;
    }
    const names = state.prepBossList.slice(fromIdx, thruIdx + 1).map(b => b.name);
    url = "/api/boss_prep_stream?bosses=" + encodeURIComponent(names.join(","));
  }

  const es = new EventSource(url);
  es.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "progress") {
      barFill.style.width = msg.pct + "%";
      progressText.textContent = msg.message;
    } else if (msg.type === "done") {
      es.close();
      barFill.style.width = "100%";
      progressText.textContent = "Done!";
      setTimeout(() => { loading.style.display = "none"; bar.style.display = "none"; }, 400);

      const data = msg.result;
      renderE4Summary(data.summary);
      renderE4Team(data.team);
      renderE4Fights(data.fights);
      renderE4Checklist(data.checklist);
      teamSec.style.display = "block";
      fightsSec.style.display = "block";
      const cl = data.checklist || {};
      if ((cl.team_swaps||[]).length || (cl.move_changes||[]).length || (cl.item_changes||[]).length) {
        checkSec.style.display = "block";
      }
    } else if (msg.type === "error") {
      es.close();
      bar.style.display = "none";
      progressText.textContent = "Error: " + msg.message;
    }
  };
  es.onerror = () => {
    es.close();
    bar.style.display = "none";
    progressText.textContent = "Connection lost";
  };
}

// ── Renderers ───────────────────────────────────────────────────────────────

function renderE4Summary(summary) {
  const el = $("#e4-summary");
  if (!summary) { el.innerHTML = ""; return; }
  const deaths = summary.total_deaths || 0;
  const cls = deaths === 0 ? "deathless" : deaths <= 2 ? "winnable" : "dangerous";

  // MC gauntlet win rate badge
  let mcBadge = "";
  if (summary.gauntlet_win_rate != null) {
    const gwPct = Math.round(summary.gauntlet_win_rate * 100);
    const gwCls = gwPct >= 70 ? "deathless" : gwPct >= 40 ? "winnable" : "dangerous";
    const gwDeaths = summary.gauntlet_expected_deaths != null
      ? ` · ~${summary.gauntlet_expected_deaths} expected deaths` : "";
    mcBadge = `<span class="e4-summary-badge ${gwCls}">${gwPct}% gauntlet win${gwDeaths}</span>`;
  }

  el.innerHTML = `
    <div class="e4-summary-row">
      <span class="e4-summary-badge ${cls}">${deaths === 0 ? "DEATHLESS RUN" : deaths + " predicted death" + (deaths > 1 ? "s" : "")}</span>
      ${mcBadge}
      <span class="e4-summary-detail">Level cap ${summary.level_cap} · Hardest: ${summary.hardest_fight}</span>
      <span class="e4-summary-detail">${summary.move_changes} move change${summary.move_changes !== 1 ? "s" : ""} · ${summary.item_changes} item change${summary.item_changes !== 1 ? "s" : ""}</span>
    </div>`;
}

function renderE4Team(team) {
  const grid = $("#e4-team-grid");
  grid.innerHTML = "";

  team.forEach(mon => {
    const card = document.createElement("div");
    card.className = "e4-team-card";

    const nm = NATURE_MODS[mon.nature];
    const natureStr = mon.nature + (nm ? ` (${nm})` : "");

    const statOrder = ["HP","Atk","Def","SpA","SpD","Spe"];
    const maxStat = Math.max(...statOrder.map(s => mon.stats[s] || 0), 1);
    const statBars = statOrder.map(s => {
      const v = mon.stats[s] || 0;
      const pct = Math.round(v / maxStat * 100);
      return `<div class="e4-stat-row">
        <span class="e4-stat-label">${s}</span>
        <div class="e4-stat-bar-bg"><div class="e4-stat-bar-fill" style="width:${pct}%"></div></div>
        <span class="e4-stat-val">${v}</span>
      </div>`;
    }).join("");

    const movesHtml = (mon.moveset_typed || []).map(mv => {
      const change = (mon.move_changes || []).find(c => c.new === mv.name);
      const badge = change ? `<span class="e4-teach-badge">\u2190 ${change.source}</span>` : "";
      return `<div class="e4-move-row">
        <span class="move-pill move-type-${mv.type.toLowerCase()}">${mv.name}</span>${badge}
      </div>`;
    }).join("");

    const pcBadge = mon.from_pc ? '<span class="e4-pc-badge">FROM PC</span>' : "";
    const itemBadge = mon.item_change ? '<span class="e4-equip-badge">EQUIP</span>' : "";
    const itemDisplay = mon.item && mon.item !== "(none)" ? mon.item : "No Item";

    // Gauntlet tier badge
    let tierBadge = "";
    if (mon.gauntlet_tier) {
      const t = mon.gauntlet_tier;
      tierBadge = `<span class="e4-tier-badge tier-${t}" title="Gauntlet: ${t}-tier (${mon.gauntlet_score}) · Covers ${mon.gauntlet_coverage || 0}/5 bosses">${t}</span>`;
    }

    // Per-boss tier mini-row
    let bossRow = "";
    if (mon.gauntlet_per_boss && Object.keys(mon.gauntlet_per_boss).length) {
      const pills = Object.entries(mon.gauntlet_per_boss).map(([b, d]) => {
        const short = b.slice(0, 3);
        return `<span class="e4-boss-pill tier-${d.tier}" title="${b}: ${d.tier} (${d.score})">${short}:${d.tier}</span>`;
      }).join("");
      bossRow = `<div class="e4-boss-row">${pills}</div>`;
    }

    card.innerHTML = `
      <div class="e4-card-header">
        <img class="e4-sprite" src="${spriteUrl(mon.sprite)}" alt="${mon.species}"
             onerror="this.src='${spriteUrl("substitute.png")}'">
        <div class="e4-card-title">
          <div class="e4-species-line">
            <span class="e4-species">${mon.species}</span>
            ${tierBadge}
            <span class="e4-item">@ ${itemDisplay}</span>
            ${pcBadge}${itemBadge}
          </div>
          <div class="e4-subtitle">Ability: ${mon.ability || "\u2014"} | ${natureStr}</div>
          <div class="e4-level">Lv ${mon.level}</div>
        </div>
      </div>
      <div class="e4-moveset">${movesHtml}</div>
      ${bossRow}
      <div class="e4-stats">${statBars}</div>`;

    grid.appendChild(card);
  });

  // PokePaste copy
  $("#e4-copy-paste").onclick = () => {
    const text = team.map(m => {
      const lines = [`${m.species} @ ${m.item && m.item !== "(none)" ? m.item : ""}`];
      if (m.ability) lines.push(`Ability: ${m.ability}`);
      lines.push(`Level: ${m.level}`);
      if (m.nature) lines.push(`${m.nature} Nature`);
      const evParts = Object.entries(m.evs || {}).filter(([,v]) => v > 0).map(([k,v]) => `${v} ${k}`);
      if (evParts.length) lines.push(`EVs: ${evParts.join(" / ")}`);
      const ivParts = Object.entries(m.ivs || {}).filter(([,v]) => v !== 31).map(([k,v]) => `${v} ${k}`);
      if (ivParts.length) lines.push(`IVs: ${ivParts.join(" / ")}`);
      (m.moves || []).forEach(mv => lines.push(`- ${mv}`));
      return lines.join("\n");
    }).join("\n\n");
    navigator.clipboard.writeText(text).then(() => {
      const btn = $("#e4-copy-paste");
      btn.textContent = "\u2713 Copied!";
      setTimeout(() => btn.textContent = "\ud83d\udccb Copy PokePaste", 2000);
    });
  };
}

function renderE4Fights(fights) {
  const container = $("#e4-fights-container");
  container.innerHTML = "";
  (fights || []).forEach((fight, idx) => {
    const section = document.createElement("div");
    section.className = "e4-fight-section";

    let vClass = "dangerous";
    if (fight.verdict === "DEATHLESS") vClass = "deathless";
    else if (fight.verdict === "CRIT RISK") vClass = "crit-risk";
    else if (fight.verdict === "WINNABLE") vClass = "winnable";

    // MC win rate badge in header
    const mc = fight.monte_carlo;
    let mcTag = "";
    if (mc && mc.win_rate != null) {
      const pct = Math.round(mc.win_rate * 100);
      const mcCls = pct >= 80 ? "deathless" : pct >= 50 ? "winnable" : "dangerous";
      mcTag = `<span class="e4-fight-mc ${mcCls}">${pct}% win</span>`;
    }

    const bossSprites = (fight.boss_team || []).map(b =>
      `<img class="e4-boss-sprite" src="${spriteUrl(b.sprite)}" alt="${b.species}"
            title="${b.species} Lv${b.level}"
            onerror="this.src='${spriteUrl("substitute.png")}'">
      `).join("");

    const header = document.createElement("div");
    header.className = "e4-fight-header";
    header.innerHTML = `
      <div class="e4-fight-title">
        <span class="e4-fight-name">${fight.boss_name}</span>
        <span class="e4-fight-verdict ${vClass}">${fight.verdict}${fight.deaths > 0 ? " (" + fight.deaths + " death" + (fight.deaths > 1 ? "s" : "") + ")" : ""}</span>
        ${mcTag}
      </div>
      <div class="e4-boss-team">${bossSprites}</div>
      <span class="e4-fight-cap">Cap Lv${fight.level_cap}</span>`;

    const body = document.createElement("div");
    body.className = "e4-fight-body";
    body.style.display = idx === 0 ? "block" : "none";

    // Compact MC panel
    if (mc) {
      const mcPanel = document.createElement("div");
      mcPanel.className = "e4-mc-panel";
      const winPct = Math.round(mc.win_rate * 100);
      const barColor = winPct >= 80 ? "var(--safe)" : winPct >= 50 ? "var(--risky)" : "var(--danger)";

      // Death distribution mini-bars
      const dist = mc.death_distribution || {};
      const maxPct = Math.max(...Object.values(dist), 0.01);
      const sortedKeys = Object.keys(dist).sort((a, b) => +a - +b);
      const distBars = sortedKeys.map(k => {
        const v = dist[k];
        const h = Math.max(2, (v / maxPct) * 24);
        const c = +k === 0 ? "var(--safe)" : +k <= 1 ? "var(--risky)" : "var(--danger)";
        return `<div class="mc-bar-col" style="gap:2px">
          <span style="font-size:0.65rem;color:var(--text-dim)">${Math.round(v*100)}%</span>
          <div style="width:14px;height:${h}px;background:${c};border-radius:2px"></div>
          <span style="font-size:0.6rem;color:var(--text-dim)">${k}</span>
        </div>`;
      }).join("");

      mcPanel.innerHTML = `
        <div class="e4-mc-stats">
          <div class="e4-mc-win">
            <div class="e4-mc-bar-bg">
              <div class="e4-mc-bar-fill" style="width:${winPct}%;background:${barColor}"></div>
            </div>
            <span class="e4-mc-pct" style="color:${barColor}">${winPct}%</span>
            <span class="e4-mc-label">win rate (${mc.n_trials} sims)</span>
          </div>
          <div class="e4-mc-detail">
            <span>~${mc.expected_deaths} avg deaths</span>
            <span>${mc.avg_turns} avg turns</span>
          </div>
        </div>
        <div class="e4-mc-dist">
          <span style="font-size:0.7rem;color:var(--text-dim);margin-bottom:2px">Deaths</span>
          <div style="display:flex;gap:4px;align-items:flex-end">${distBars}</div>
        </div>`;
      body.appendChild(mcPanel);
    }

    if (fight.plans && fight.plans.length) {
      renderPlanCards(body, fight.plans);
    } else {
      body.innerHTML += '<p class="text-dim">No plan generated</p>';
    }

    header.addEventListener("click", () => {
      body.style.display = body.style.display === "none" ? "block" : "none";
    });

    section.append(header, body);
    container.append(section);
  });
}

function renderE4Checklist(checklist) {
  const container = $("#e4-checklist");
  container.innerHTML = "";
  const sections = [
    { title: "\ud83d\udd04 Team Changes", items: checklist.team_swaps },
    { title: "\ud83d\udcda Move Changes", items: checklist.move_changes },
    { title: "\ud83c\udf92 Item Changes", items: checklist.item_changes },
  ];
  sections.forEach(sec => {
    if (!sec.items || !sec.items.length) return;
    const h = document.createElement("h3");
    h.className = "e4-check-title";
    h.textContent = sec.title;
    container.append(h);
    sec.items.forEach(item => {
      const row = document.createElement("div");
      row.className = "e4-check-item";
      row.innerHTML = `<span class="e4-check-bullet">\u25b8</span> ${item}`;
      container.append(row);
    });
  });
}
