/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Boss Analysis Module
   ═══════════════════════════════════════════════════════════════════ */

import { api, showToast } from "../api.js";
import { $, spriteUrl, typeBadges, speciesNameToSprite, formatAction, hpClass, showSkeleton } from "../utils.js";
import { state } from "../state.js";
import { monCard, restoreCollapsible, switchTab } from "../ui/index.js";
import { TYPE_COLORS } from "../config.js";

// ── Deferred timeline state ──────────────────────────────────────────────────
let _pendingTimeline = null;

// Listen for advanced section open to re-render deferred timeline
document.addEventListener("advanced-opened", () => {
  if (_pendingTimeline) {
    const canvas = document.getElementById("mc-timeline-canvas");
    if (canvas) _drawTimelineCanvas(canvas, _pendingTimeline);
    _pendingTimeline = null;
  }
});

// ── Plan Export ──────────────────────────────────────────────────────────────

function exportPlanAsText(plan, idx) {
  let text = `=== Plan ${idx + 1}: Lead ${plan.lead || "?"} ===\n`;
  if (plan.strategy) text += `Strategy: ${plan.strategy.replace(/_/g, " ")}\n`;
  const deaths = plan.deaths || plan.max_death_risk || 0;
  text += `Safety: ${deaths > 0 ? deaths + " DEATH(S)" : plan.has_crit_risk ? "CRIT RISK" : "SAFE"}\n\n`;

  (plan.steps || []).forEach((step, i) => {
    const action = step.action || "";
    const move = step.move || "";
    const turns = step.turns || 0;
    let line = `Step ${i + 1}: ${formatAction(action)}`;
    if (move && move !== "?") line += ` — ${move}${turns > 1 ? ` (${turns}t KO)` : ""}`;
    if (step.death) line += " 💀";
    if (step.crit_kills) line += " ⚡CRIT";
    if (step.recovery_vulnerable) line += " 🔄STALL";
    if (step.confusion_warning) line += " 💫CONFUSE";
    if (step.berry_protection) line += ` 🫐${step.berry_protection}`;
    if (step.free_turn_prediction && step.free_turn_prediction.free_turn_prob >= 0.3) line += ` ⏳FREE TURN`;
    text += line + "\n";
  });

  return text;
}

function exportPlanAsDiscord(plan, idx) {
  let text = `**Plan ${idx + 1}: Lead ${plan.lead || "?"}**`;
  const deaths = plan.deaths || plan.max_death_risk || 0;
  text += ` — ${deaths > 0 ? `⚠️ ${deaths} death(s)` : plan.has_crit_risk ? "⚡ Crit Risk" : "✅ Safe"}\n`;

  (plan.steps || []).forEach((step, i) => {
    const action = step.action || "";
    const move = step.move || "";
    const turns = step.turns || 0;
    let line = `\`${i + 1}.\` ${formatAction(action)}`;
    if (move && move !== "?") line += ` — **${move}**${turns > 1 ? ` (${turns}t)` : ""}`;
    if (step.death) line += " 💀";
    if (step.recovery_vulnerable) line += " 🔄STALL";
    if (step.berry_protection) line += ` 🫐${step.berry_protection}`;
    if (step.free_turn_prediction && step.free_turn_prediction.free_turn_prob >= 0.3) line += " ⏳FREE";
    text += line + "\n";
  });

  return text;
}

function copyPlanToClipboard(plan, idx, format) {
  const text = format === "discord"
    ? exportPlanAsDiscord(plan, idx)
    : exportPlanAsText(plan, idx);
  navigator.clipboard.writeText(text).then(
    () => showToast("Plan copied to clipboard", "success"),
    () => showToast("Failed to copy", "error")
  );
}

// ── Boss List Loading ────────────────────────────────────────────────────────

export async function loadBossList() {
  const bosses = await api("/api/bosses");
  state.markLoaded("boss");
  state.markLoaded("battle");
  const sel = $("#boss-select");
  sel.innerHTML = "";
  const regular = bosses.filter(b => !b.is_gauntlet);
  const gauntlet = bosses.filter(b => b.is_gauntlet);
  let lastUndefeated = null;
  regular.forEach(b => {
    const opt = document.createElement("option");
    opt.value = b.name;
    const prefix = b.defeated ? "✓ " : "";
    opt.textContent = `${prefix}${b.name} (Cap ${b.level_cap})`;
    if (b.defeated) opt.classList.add("boss-option-defeated");
    if (b.name === state.currentBoss) opt.selected = true;
    if (!b.defeated) lastUndefeated = b.name;
    sel.append(opt);
  });
  if (gauntlet.length) {
    const sep = document.createElement("option");
    sep.disabled = true;
    sep.textContent = "── Combined ──";
    sel.append(sep);
    gauntlet.forEach(b => {
      const opt = document.createElement("option");
      opt.value = b.name;
      opt.textContent = `★ ${b.name} (Cap ${b.level_cap})`;
      sel.append(opt);
    });
  }
  // The dashboard may not have answered yet: the server marks the next boss too
  if (!state.currentBoss) {
    const next = regular.find(b => b.next)?.name || lastUndefeated;
    if (next) sel.value = next;
  }
  document.dispatchEvent(new CustomEvent("boss-selected"));
}

// ── Run Boss Analysis ────────────────────────────────────────────────────────

export async function runBossAnalysis(bossName) {
  const loading = $("#analysis-loading");
  loading.style.display = "inline";

  const sections = [
    "#verdict-card", "#plans-section", "#speed-section", "#heatmap-section",
    "#roster-section", "#tier-section", "#tm-section", "#tradeoff-section",
    "#cov-section", "#mc-section", "#counter-pick-section", "#synergy-section",
    "#advanced-toggle", "#advanced-sections"
  ];
  sections.forEach(s => { const el = $(s); if (el) el.style.display = "none"; });

  const skeletonTargets = [
    ["#roster-grid", 3], ["#plans-container", 2], ["#tier-grid", 2],
    ["#speed-grid", 3], ["#heatmap-grid", 1], ["#counter-pick-grid", 2], ["#synergy-content", 1]
  ];
  skeletonTargets.forEach(([sel, count]) => {
    const el = $(sel);
    if (el) showSkeleton(el, count);
  });

  const data = await api(`/api/boss_analysis?boss=${encodeURIComponent(bossName)}`);
  loading.style.display = "none";

  if (data.error) {
    skeletonTargets.forEach(([sel]) => { const el = $(sel); if (el) el.innerHTML = ""; });
    $("#verdict-card").style.display = "block";
    $("#verdict-text").textContent = "Error: " + data.error;
    $("#verdict-text").className = "verdict-text dangerous";
    return;
  }

  if (data.is_gauntlet) {
    skeletonTargets.forEach(([sel]) => { const el = $(sel); if (el) el.innerHTML = ""; });
    renderTierList(data.pre_computed_tiers || {});
    return;
  }

  skeletonTargets.forEach(([sel]) => { const el = $(sel); if (el) el.innerHTML = ""; });

  state._partyTiers = data.party_tiers || null;
  state._preComputedTiers = data.pre_computed_tiers || {};
  state._showPartyTiers = false;

  renderVerdict(data);
  renderRoster(data.roster || []);
  renderPlans(data.plans || []);

  renderMonteCarlo(data.monte_carlo);
  renderTierList(data.pre_computed_tiers || {});
  renderSpeedTiers(data.speed_tiers || []);
  renderCovWarnings(data.coverage_warnings || []);
  renderHeatmap(data.heatmap || [], data.boss_team || []);
  renderTmRecs(data.tm_recommendations || {}, data.tm_future_values || {});
  renderCounterPicks(data.counter_picks || []);
  renderBossSynergy(data.boss_synergy || null);

  renderResourceTradeoffs(data.resource_tradeoffs || []);

  renderStoneEvos(data.stone_evos || []);

  const advToggle = $("#advanced-toggle");
  if (advToggle) advToggle.style.display = "block";

  renderBossComparison();

  if (data.game_id) {
    document.documentElement.setAttribute("data-game", data.game_id.split("_")[0].toLowerCase());
  }

  document.querySelectorAll(".boss-collapsible").forEach(restoreCollapsible);
}

// ── Render Functions ─────────────────────────────────────────────────────────

function renderVerdict(data) {
  const card = $("#verdict-card");
  card.style.display = "block";

  const plans = data.plans || [];
  const best = plans[0];
  const mc = data.monte_carlo;
  let verdictClass = "dangerous";
  let verdictLabel = "UNKNOWN";

  if (best) {
    const deaths = best.deaths || best.max_death_risk || 0;
    const crit   = best.has_crit_risk;
    if (deaths === 0 && !crit) {
      verdictClass = "deathless"; verdictLabel = "DEATHLESS";
    } else if (deaths === 0 && crit) {
      verdictClass = "crit-risk"; verdictLabel = "CRIT RISK";
    } else if (deaths <= 1) {
      verdictClass = "winnable"; verdictLabel = `WINNABLE (${deaths} death risk)`;
    } else {
      verdictClass = "dangerous"; verdictLabel = `DANGEROUS (${deaths} deaths)`;
    }
    if (mc && mc.win_rate != null) {
      verdictLabel += ` · ${Math.round(mc.win_rate * 100)}% win`;
    }
  } else {
    verdictLabel = "NO PLANS FOUND";
  }

  $("#verdict-text").textContent = verdictLabel;
  $("#verdict-text").className = `verdict-text ${verdictClass}`;

  const doublesTag = data.doubles ? " [DOUBLES]" : "";
  const rivalTag = data.rival ? ` (${data.rival})` : "";
  $("#verdict-boss-name").textContent = data.boss_name + rivalTag + doublesTag;
  const partnerNote = data.partner
    ? ` · You bring ${data.team_size} Pokémon and ${data.partner} fights beside you: the simulation uses the first ${data.team_size} of the plan` : "";
  $("#verdict-cap").textContent = `Level Cap ${data.level_cap}${partnerNote}`;

  const playerRow = $("#verdict-player-team");
  playerRow.innerHTML = "";
  (data.roster || []).forEach(r => {
    const sp = r.species || "?";
    const div = document.createElement("div");
    div.className = "verdict-mon";
    div.innerHTML = `
      <img class="verdict-sprite" src="${spriteUrl(r.sprite || speciesNameToSprite(sp) + '.png')}" alt="${sp}"
           onerror="this.src='${spriteUrl("substitute.png")}'">
      <span class="verdict-mon-name">${sp}</span>`;
    playerRow.append(div);
  });

  const bossTeamRow = $("#verdict-boss-team");
  bossTeamRow.innerHTML = "";
  (data.boss_team || []).forEach(b => {
    const sp = b.species || b.name || "?";
    const spriteName = speciesNameToSprite(sp);
    const div = document.createElement("div");
    div.className = "verdict-mon";
    div.dataset.species = sp;
    const itemTag = b.item ? `<span class="verdict-item">🎒 ${b.item}</span>` : "";
    div.innerHTML = `
      <img class="verdict-sprite" src="${spriteUrl(b.sprite || spriteName + '.png')}" alt="${sp}"
           onerror="this.src='${spriteUrl("substitute.png")}'">
      <span class="verdict-mon-name">${sp}</span>${itemTag}`;
    if (b.base_stats) {
      const statNames = ["HP", "Atk", "Def", "SpA", "SpD", "Spe"];
      const statKeys = ["hp", "atk", "def", "spa", "spd", "spe"];
      const lines = statKeys.map((key, i) => {
        const val = b.base_stats[key] || 0;
        const bar = "█".repeat(Math.round(val / 255 * 10));
        return `${statNames[i]}: ${val} ${bar}`;
      });
      const topStat = b.top_stat ? `\nTop: ${b.top_stat.toUpperCase()}` : "";
      div.title = `${sp} Lv${b.level || "?"}${topStat}\n${lines.join("\n")}`;
    }
    bossTeamRow.append(div);
  });

  const threatsRow = $("#threats-row");
  threatsRow.innerHTML = "";
  (data.threats || []).forEach(t => {
    const badge = document.createElement("span");
    const isHigh = (typeof t === "object" && t.priority === "HIGH");
    badge.className = `threat-badge${isHigh ? "" : " medium"}`;
    if (typeof t === "string") {
      badge.textContent = t;
    } else {
      badge.textContent = `${t.boss || ""}: ${t.move || ""} — ${t.desc || ""}`;
    }
    threatsRow.append(badge);
  });

  const factorsRow = $("#key-factors-row");
  if (factorsRow) {
    factorsRow.innerHTML = "";
    (data.key_factors || []).forEach(f => {
      const el = document.createElement("div");
      const icon = f.type === "positive" ? "✅" : f.type === "warning" ? "⚠️" : f.type === "critical" ? "🔴" : "ℹ️";
      el.className = `key-factor key-factor-${f.type || "info"}`;
      el.innerHTML = `<span class="key-factor-icon">${icon}</span> ${f.text}`;
      factorsRow.append(el);
    });
  }
}

function renderSpeedTiers(tiers) {
  const section = $("#speed-section");
  const grid = $("#speed-grid");
  if (!tiers.length) { section.style.display = "none"; return; }
  section.style.display = "block";
  grid.innerHTML = "";

  const maxSpeed = tiers[0].speed || 1;
  const speedCounts = {};
  tiers.forEach(t => { speedCounts[t.speed] = (speedCounts[t.speed] || 0) + 1; });

  tiers.forEach(t => {
    const row = document.createElement("div");
    const isTie = speedCounts[t.speed] > 1;
    row.className = `speed-row ${t.side}${isTie ? " speed-tie" : ""}`;

    const sprite = speciesNameToSprite(t.name) + ".png";
    const pct = Math.round((t.speed / maxSpeed) * 100);

    row.innerHTML = `
      <img class="speed-sprite" src="${spriteUrl(sprite)}" alt="${t.name}"
           onerror="this.style.display='none'">
      <span class="speed-name">${t.name}</span>
      <div class="speed-bar-wrap">
        <div class="speed-bar ${t.side}" style="width:${pct}%"></div>
      </div>
      <span class="speed-val">${t.speed}</span>
    `;
    grid.append(row);
  });
}

function renderHeatmap(heatmap, bossTeam) {
  const section = $("#heatmap-section");
  const grid = $("#heatmap-grid");
  if (!heatmap.length || !bossTeam.length) {
    section.style.display = "none";
    return;
  }
  section.style.display = "block";
  grid.innerHTML = "";

  const table = document.createElement("table");
  table.className = "heatmap-table";

  const thead = document.createElement("thead");
  const hrow = document.createElement("tr");
  hrow.innerHTML = "<th></th>";
  bossTeam.forEach(b => {
    const sp = b.species || b.name || "?";
    const th = document.createElement("th");
    th.innerHTML = `<img class="heatmap-sprite" src="${spriteUrl(b.sprite || speciesNameToSprite(sp) + '.png')}"
        alt="${sp}" title="${sp} Lv${b.level || '?'}" onerror="this.style.display='none'">`;
    hrow.append(th);
  });
  thead.append(hrow);
  table.append(thead);

  const tbody = document.createElement("tbody");
  heatmap.forEach(row => {
    const tr = document.createElement("tr");
    const sprite = speciesNameToSprite(row.species) + ".png";
    tr.innerHTML = `<td class="heatmap-label">
      <img class="heatmap-sprite" src="${spriteUrl(sprite)}" alt="${row.species}"
           onerror="this.style.display='none'">
      <span>${row.species}</span>
    </td>`;
    (row.cells || []).forEach(c => {
      const td = document.createElement("td");
      const off = c.off || 1;
      const def = c.def || 1;

      const score = Math.log2(off) - Math.log2(def);
      const norm = Math.max(-2, Math.min(2, score)) / 2;
      const r = norm < 0 ? 220 : Math.round(220 - norm * 140);
      const g = norm > 0 ? 200 : Math.round(200 + norm * 100);
      const bgColor = `rgba(${r}, ${g}, 80, 0.35)`;
      td.className = "heatmap-cell";
      td.style.backgroundColor = bgColor;

      let tooltip = `${row.species} vs ${c.boss}: ATK ${off}× / DEF ${def}×`;
      if (c.best_move) tooltip += `\nBest Move: ${c.best_move}`;
      if (c.worst_incoming) tooltip += `\nWorst Incoming: ${c.worst_incoming}`;
      if (c.speed_comparison) tooltip += `\nSpeed: ${c.speed_comparison}`;
      td.title = tooltip;

      const offSym = off >= 2 ? "⚔️" : off <= 0.5 ? "🛡️" : "";
      const defSym = def >= 2 ? "⚠️" : def <= 0.5 ? "🛡️" : "";
      td.textContent = offSym || defSym || "·";
      tr.append(td);
    });
    tbody.append(tr);
  });
  table.append(tbody);
  grid.append(table);
}

function renderMonteCarlo(mc) {
  const section = $("#mc-section");
  if (!mc) { section.style.display = "none"; return; }
  section.style.display = "block";

  section.querySelector(".mc-trials").textContent = `(${mc.n_trials} simulations)`;

  const pct = Math.round(mc.win_rate * 100);
  const gaugeColor = pct >= 80 ? "var(--safe)" : pct >= 50 ? "var(--risky)" : "var(--danger)";
  const fill = document.getElementById("mc-gauge-fill");
  const arcLen = 157;
  fill.setAttribute("stroke-dasharray", `${arcLen * mc.win_rate} ${arcLen}`);
  fill.setAttribute("stroke", gaugeColor);
  const winEl = document.getElementById("mc-win-pct");
  winEl.textContent = pct + "%";
  winEl.style.color = gaugeColor;

  document.getElementById("mc-deaths").textContent = mc.expected_deaths;
  document.getElementById("mc-turns").textContent = mc.avg_turns;

  const barsEl = document.getElementById("mc-death-bars");
  barsEl.innerHTML = "";
  const dist = mc.death_distribution || {};
  const maxPct = Math.max(...Object.values(dist), 0.01);
  const sortedKeys = Object.keys(dist).sort((a, b) => +a - +b);
  sortedKeys.forEach(k => {
    const v = dist[k];
    const height = Math.max(2, (v / maxPct) * 32);
    const barColor = +k === 0 ? "var(--safe)" : +k <= 1 ? "var(--risky)" : "var(--danger)";
    const col = document.createElement("div");
    col.className = "mc-bar-col";
    col.innerHTML = `
      <span class="mc-bar-pct">${Math.round(v * 100)}%</span>
      <div class="mc-bar" style="height:${height}px;background:${barColor}"></div>
      <span class="mc-bar-label">${k}</span>
    `;
    barsEl.append(col);
  });

  const moveEl = document.getElementById("mc-move-freq");
  moveEl.innerHTML = "";
  // Share of all the moves the boss used; JSON does not keep them in order
  const moves = Object.entries(mc.move_frequency || {}).sort((a, b) => b[1] - a[1]);
  const totalMoves = moves.reduce((sum, [, cnt]) => sum + cnt, 0) || 1;
  moves.slice(0, 10).forEach(([name, cnt]) => {
    const tag = document.createElement("span");
    tag.className = "mc-move-tag";
    tag.innerHTML = `${name}<span class="move-count">${Math.round(cnt / totalMoves * 100)}%</span>`;
    moveEl.append(tag);
  });

  moveEl.parentElement.querySelector(".mc-prediction-section")?.remove();
  if (moves.length) {
    const predSection = document.createElement("details");
    predSection.className = "mc-prediction-section";
    predSection.innerHTML = '<summary class="mc-prediction-title">🧠 Boss AI Move Prediction (click to expand)</summary>';
    const barWrap = document.createElement("div");
    barWrap.className = "mc-prediction-bar-wrap";
    const maxCnt = moves[0][1];
    moves.slice(0, 6).forEach(([name, cnt]) => {
      const pct = Math.round((cnt / totalMoves) * 100);
      const barPct = Math.round((cnt / maxCnt) * 100);
      const barColor = pct >= 40 ? "var(--danger)" : pct >= 20 ? "var(--risky)" : "var(--safe)";
      const row = document.createElement("div");
      row.className = "mc-prediction-row";
      row.innerHTML = `
        <span class="mc-prediction-name">${name}</span>
        <div class="mc-prediction-bar-bg">
          <div class="mc-prediction-bar-fill" style="width:${barPct}%;background:${barColor}"></div>
        </div>
        <span class="mc-prediction-pct">${pct}%</span>
      `;
      barWrap.append(row);
    });
    predSection.append(barWrap);
    moveEl.parentElement.append(predSection);
  }

  renderTimeline(mc.turn_timeline || []);
}

function renderTimeline(timeline) {
  const canvas = document.getElementById("mc-timeline-canvas");
  if (!canvas || !timeline.length) return;

  // If the advanced section is hidden, defer rendering until it opens
  const advSections = document.getElementById("advanced-sections");
  if (!advSections || advSections.style.display === "none") {
    _pendingTimeline = timeline;
    return;
  }
  _pendingTimeline = null;
  _drawTimelineCanvas(canvas, timeline);
}

function _drawTimelineCanvas(canvas, timeline) {
  const ctx = canvas.getContext("2d");

  const rect = canvas.getBoundingClientRect();
  if (rect.width === 0 || rect.height === 0) {
    // Canvas still not visible, retry on next frame
    _pendingTimeline = timeline;
    requestAnimationFrame(() => {
      if (_pendingTimeline === timeline) renderTimeline(timeline);
    });
    return;
  }

  const dpr = window.devicePixelRatio || 1;
  canvas.width = rect.width * dpr;
  canvas.height = rect.height * dpr;
  ctx.scale(dpr, dpr);
  const W = rect.width;
  const H = rect.height;

  ctx.clearRect(0, 0, W, H);

  const pad = { left: 40, right: 10, top: 10, bottom: 25 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  const allHp = timeline.flatMap(t => [
    t.player_hp_p90 || 0, t.boss_hp_p90 || 0,
    t.player_hp_avg || 0, t.boss_hp_avg || 0,
  ]);
  const maxHp = Math.max(...allHp, 1);
  const maxTurn = timeline[timeline.length - 1].turn;
  const xScale = plotW / Math.max(maxTurn, 1);
  const yScale = plotH / maxHp;

  function tx(turn) { return pad.left + turn * xScale; }
  function ty(hp) { return pad.top + plotH - hp * yScale; }

  ctx.strokeStyle = "rgba(58,58,92,0.4)";
  ctx.lineWidth = 0.5;
  for (let i = 0; i <= 4; i++) {
    const y = pad.top + (plotH / 4) * i;
    ctx.beginPath(); ctx.moveTo(pad.left, y); ctx.lineTo(W - pad.right, y); ctx.stroke();
  }

  function drawBand(key, color) {
    ctx.fillStyle = color;
    ctx.beginPath();
    timeline.forEach((t, i) => {
      const x = tx(t.turn);
      const y = ty(t[key + "_p90"] || 0);
      i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    });
    for (let i = timeline.length - 1; i >= 0; i--) {
      const t = timeline[i];
      ctx.lineTo(tx(t.turn), ty(t[key + "_p10"] || 0));
    }
    ctx.closePath(); ctx.fill();
  }
  drawBand("player_hp", "rgba(42,157,143,0.15)");
  drawBand("boss_hp", "rgba(230,57,70,0.12)");

  function drawLine(key, color) {
    ctx.strokeStyle = color; ctx.lineWidth = 2;
    ctx.beginPath();
    timeline.forEach((t, i) => {
      const x = tx(t.turn);
      const y = ty(t[key] || 0);
      i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
    });
    ctx.stroke();
  }
  drawLine("player_hp_avg", "rgba(42,157,143,0.9)");
  drawLine("boss_hp_avg", "rgba(230,57,70,0.85)");

  ctx.fillStyle = "rgba(153,153,179,0.8)";
  ctx.font = "10px Inter, sans-serif";
  ctx.textAlign = "center";
  const xStep = Math.max(1, Math.ceil(maxTurn / 10));
  for (let t = 0; t <= maxTurn; t += xStep) {
    ctx.fillText(t, tx(t), H - 5);
  }
  ctx.textAlign = "right";
  for (let i = 0; i <= 4; i++) {
    const hp = Math.round((maxHp / 4) * (4 - i));
    ctx.fillText(hp, pad.left - 5, pad.top + (plotH / 4) * i + 4);
  }
}

export function renderPlanCards(container, plans) {
  plans.forEach((plan, idx) => {
    const deaths = plan.deaths || plan.max_death_risk || 0;
    const crit   = plan.has_crit_risk;
    let safetyClass = "safe";
    let safetyLabel = "SAFE";
    if (deaths > 0) {
      safetyClass = "deaths"; safetyLabel = `${deaths} DEATH${deaths>1?"S":""}`;
    } else if (crit) {
      safetyClass = "crit"; safetyLabel = "CRIT RISK";
    }

    const card = document.createElement("div");
    card.className = "plan-card";

    const header = document.createElement("div");
    header.className = "plan-header";
    const stratLabel = plan.strategy
      ? ` <span class="plan-strategy">[${plan.strategy.replace(/_/g, " ")}]</span>`
      : "";
    let confidenceHtml = "";
    if (plan.mc_win_rate != null) {
      const winPct = Math.round(plan.mc_win_rate * 100);
      const deathPct = plan.mc_expected_deaths != null ? plan.mc_expected_deaths.toFixed(1) : "—";
      const barColor = winPct >= 80 ? "var(--safe)" : winPct >= 50 ? "var(--risky)" : "var(--danger)";
      confidenceHtml = `<div class="plan-confidence">
        <div class="plan-confidence-bar" style="width:${winPct}%;background:${barColor}"></div>
        <span class="plan-confidence-label">${winPct}% win · ${deathPct} avg deaths</span>
      </div>`;
    }

    header.innerHTML = `
      <span class="plan-label">Plan ${idx + 1}: Lead ${plan.lead || "?"}${stratLabel}</span>
      <span class="plan-safety ${safetyClass}">${safetyLabel}</span>
      ${confidenceHtml}
    `;

    const stepsDiv = document.createElement("div");
    stepsDiv.className = "plan-steps";
    stepsDiv.style.display = idx === 0 ? "block" : "none";

    (plan.steps || []).forEach((step, stepIdx, steps) => {
      if (stepIdx > 0) {
        const prev = steps[stepIdx - 1];
        const prevBoss = prev.boss || "";
        const curBoss  = step.boss || "";
        if (prevBoss && curBoss && prevBoss !== curBoss) {
          const defeatRow = document.createElement("div");
          defeatRow.className = "step-row step-transition";
          const prevBossSprite = spriteUrl(prev.boss_sprite);
          const prevBossSp = prevBoss.includes(" Lv") ? prevBoss.split(" Lv")[0] : prevBoss;
          defeatRow.innerHTML = `
            <img class="step-sprite step-defeated" src="${prevBossSprite}" alt=""
                 onerror="this.src='${spriteUrl("substitute.png")}'">
            <span class="step-transition-text defeat-text">✓ ${prevBossSp} defeated</span>
          `;
          stepsDiv.append(defeatRow);
          const sendRow = document.createElement("div");
          sendRow.className = "step-row step-transition";
          const curBossSprite = spriteUrl(step.boss_sprite);
          const curBossSp = curBoss.split(" Lv")[0];
          sendRow.innerHTML = `
            <img class="step-sprite" src="${curBossSprite}" alt=""
                 onerror="this.src='${spriteUrl("substitute.png")}'">
            <span class="step-transition-text send-text">Trainer sends out ${curBossSp}!</span>
          `;
          stepsDiv.append(sendRow);
        }
      }

      const row = document.createElement("div");
      row.className = "step-row";

      const pSprite = spriteUrl(step.player_sprite);
      const bSprite = spriteUrl(step.boss_sprite);
      const action  = step.action || "";
      const isSwitch = action.toLowerCase().includes("switch") || action.toLowerCase().includes("pivot");
      const isTag    = action.startsWith("tag_");
      const isStatus = action.startsWith("status_lead");
      const isScreen = action.startsWith("screen_lead");
      const actionIcon = isSwitch ? "⇄" : isTag ? "🏷" : isStatus ? "💤" : isScreen ? "🛡" : "⚔";

      let markers = "";
      if (step.crit_kills) markers += '<span class="step-marker crit">CRIT KO</span>';
      if (step.immune_pivot) markers += '<span class="step-marker immune">IMMUNE</span>';
      if (step.death) markers += '<span class="step-marker death">DEATH</span>';
      if (step.recovery_vulnerable) markers += '<span class="step-marker recovery">RECOVER</span>';
      if (step.confusion_warning) markers += `<span class="step-marker confusion" title="${step.confusion_warning}">CONFUSE</span>`;
      if (step.berry_protection) markers += `<span class="step-marker berry" title="Confusion cured by ${step.berry_protection}">BERRY</span>`;
      if (step.free_turn_prediction && step.free_turn_prediction.free_turn_prob >= 0.3) {
        const ft = step.free_turn_prediction;
        markers += `<span class="step-marker free-turn" title="${ft.reason}">FREE TURN ${Math.round(ft.free_turn_prob * 100)}%</span>`;
      }

      let hpText = "";
      if (step.hp_after != null) {
        let pct;
        if (Array.isArray(step.hp_after)) {
          pct = Math.round((step.hp_after[0] + step.hp_after[1]) / 2);
        } else {
          pct = Math.round(step.hp_after);
        }
        const cls = hpClass(pct);
        const barW = Math.max(0, Math.min(100, pct));
        hpText = `<div class="step-hp ${cls}">
          ${pct}% HP
          <div class="step-hp-bar"><div class="step-hp-fill ${cls}" style="width:${barW}%"></div></div>
        </div>`;
      }

      const moveName = step.move || "";
      const turns = step.turns || 0;
      let detailText = "";
      if (isSwitch) {
        detailText = step.switch_damage ? `Takes ~${step.switch_damage}% on switch` : "";
      } else if (moveName && moveName !== "?") {
        detailText = turns > 1
          ? `Use ${moveName} (${turns} turns to KO)`
          : `Use ${moveName}`;
      } else {
        detailText = step.desc || step.boss_move_desc || "";
      }

      const stepNum = `<span class="step-num">${stepIdx + 1}</span>`;

      if (isSwitch && step.prev_player_sprite) {
        const prevSprite = spriteUrl(step.prev_player_sprite);
        row.innerHTML = `
          ${stepNum}
          <img class="step-sprite step-switching-out" src="${prevSprite}" alt=""
               onerror="this.src='${spriteUrl("substitute.png")}'">
          <span class="step-arrow">⇄</span>
          <img class="step-sprite" src="${pSprite}" alt=""
               onerror="this.src='${spriteUrl("substitute.png")}'">
          <span class="step-arrow">⚔</span>
          <img class="step-sprite" src="${bSprite}" alt=""
               onerror="this.src='${spriteUrl("substitute.png")}'">
          <div class="step-info">
            <div class="step-action">${formatAction(action)}${markers}</div>
            <div class="step-detail">${detailText}</div>
          </div>
          ${hpText}
        `;
      } else {
        row.innerHTML = `
          ${stepNum}
          <img class="step-sprite" src="${pSprite}" alt=""
               onerror="this.src='${spriteUrl("substitute.png")}'">
          <span class="step-arrow">${actionIcon}</span>
          <img class="step-sprite" src="${bSprite}" alt=""
               onerror="this.src='${spriteUrl("substitute.png")}'">
          <div class="step-info">
            <div class="step-action">${formatAction(action)}${markers}</div>
            <div class="step-detail">${detailText}</div>
          </div>
          ${hpText}
        `;
      }
      stepsDiv.append(row);

      if (step.damage_min != null || step.damage_max != null || step.crit_chance || step.effect_chance) {
        const detailDiv = document.createElement("div");
        detailDiv.className = "step-damage-detail";
        let detailHtml = "";
        if (step.damage_min != null && step.damage_max != null) {
          const avgDmg = Math.round((step.damage_min + step.damage_max) / 2);
          const dmgPct = Math.min(100, avgDmg);
          const barColor = dmgPct > 60 ? "#e5383b" : dmgPct > 30 ? "var(--risky)" : "var(--safe)";
          detailHtml += `<div class="dmg-range">
            <span class="dmg-label">Damage:</span>
            <span class="dmg-value">${step.damage_min}%–${step.damage_max}%</span>
            <div class="dmg-bar-bg"><div class="dmg-bar-fill" style="width:${dmgPct}%;background:${barColor}"></div></div>
          </div>`;
        }
        if (step.crit_chance) {
          detailHtml += `<div><span class="dmg-label">Crit:</span> <span class="dmg-value">${step.crit_chance}</span></div>`;
        }
        if (step.effect_chance) {
          detailHtml += `<div><span class="dmg-label">Effect:</span> <span class="dmg-value">${step.effect_chance}</span></div>`;
        }
        if (step.ko_chance) {
          detailHtml += `<div><span class="dmg-label">KO Chance:</span> <span class="dmg-value">${step.ko_chance}</span></div>`;
        }
        detailDiv.innerHTML = detailHtml;
        stepsDiv.append(detailDiv);

        const expandBtn = document.createElement("span");
        expandBtn.className = "step-expand-btn";
        expandBtn.textContent = "📊";
        expandBtn.title = "Show damage details";
        expandBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          detailDiv.classList.toggle("visible");
          expandBtn.textContent = detailDiv.classList.contains("visible") ? "✕" : "📊";
        });
        row.querySelector(".step-info").append(expandBtn);
      }
    });

    header.addEventListener("click", () => {
      const visible = stepsDiv.style.display !== "none";
      stepsDiv.style.display = visible ? "none" : "block";
    });

    const exportRow = document.createElement("div");
    exportRow.className = "plan-export-row";
    exportRow.innerHTML = `
      <button class="plan-export-btn" data-format="text">📋 Copy Text</button>
      <button class="plan-export-btn" data-format="discord">💬 Copy Discord</button>
      <button class="plan-export-btn" data-format="replay">🎬 Replay</button>
    `;
    exportRow.querySelector('[data-format="text"]').addEventListener("click", () => copyPlanToClipboard(plan, idx, "text"));
    exportRow.querySelector('[data-format="discord"]').addEventListener("click", () => copyPlanToClipboard(plan, idx, "discord"));

    const replayDiv = document.createElement("div");
    replayDiv.className = "replay-container";
    replayDiv.style.display = "none";

    exportRow.querySelector('[data-format="replay"]').addEventListener("click", () => {
      if (replayDiv.style.display === "none") {
        replayDiv.style.display = "";
        // Lazy import to avoid circular deps
        import("../battle-replay.js").then(m => m.renderReplayUI(replayDiv, plan));
      } else {
        replayDiv.style.display = "none";
        replayDiv.innerHTML = "";
      }
    });

    card.append(header, stepsDiv, exportRow, replayDiv);
    container.append(card);
  });
}

function renderPlans(plans) {
  if (!plans.length) return;
  const section = $("#plans-section");
  section.style.display = "block";
  const container = $("#plans-container");
  container.innerHTML = "";

  // Plan 1 goes in main section
  if (plans.length >= 1) {
    renderPlanCards(container, [plans[0]]);
  }

  // Plans 2+ go into advanced section
  if (plans.length > 1) {
    const advancedContainer = document.createElement("div");
    advancedContainer.className = "advanced-plans-section";
    // Add a header with count
    const note = document.createElement("div");
    note.className = "advanced-plans-note";
    note.innerHTML = `<span class="text-dim" style="font-size:12px;margin-bottom:8px;display:block">
      ${plans.length - 1} more plan${plans.length > 2 ? "s" : ""} available — expand Advanced Analysis above to see them.
    </span>`;
    container.append(note);
    renderPlanCards(advancedContainer, plans.slice(1));
    const advSections = $("#advanced-sections");
    if (advSections) advSections.prepend(advancedContainer);
  }
}

function renderRoster(roster) {
  if (!roster.length) return;
  const section = $("#roster-section");
  section.style.display = "block";
  const grid = $("#roster-grid");
  grid.innerHTML = "";
  roster.forEach(m => grid.append(monCard(m)));
}

function renderTierList(tiers) {
  const section = $("#tier-section");
  if (!tiers || !Object.keys(tiers).length) {
    section.style.display = "none";
    return;
  }
  section.style.display = "block";
  const grid = $("#tier-grid");
  grid.innerHTML = "";

  const firstEntry = Object.values(tiers)[0];
  const isGauntlet = firstEntry && firstEntry.per_boss && Object.keys(firstEntry.per_boss).length > 0;

  const tierOrder = ["S", "A", "B", "C", "F"];
  const grouped = {};
  tierOrder.forEach(t => grouped[t] = []);
  for (const [species, info] of Object.entries(tiers)) {
    const t = info.tier || "F";
    if (!grouped[t]) grouped[t] = [];
    grouped[t].push({ species, ...info });
  }

  tierOrder.forEach(tier => {
    const entries = grouped[tier];
    if (!entries.length) return;
    entries.sort((a, b) => (b.score || 0) - (a.score || 0));

    const row = document.createElement("div");
    row.className = "tier-row";
    row.innerHTML = `<div class="tier-label tier-${tier}">${tier}</div>`;
    const mons = document.createElement("div");
    mons.className = "tier-mons";
    entries.forEach(e => {
      const sp = e.evolved || e.species;
      const spriteName = speciesNameToSprite(sp);
      const el = document.createElement("div");
      el.className = "tier-entry";

      let tooltip = `${e.species}${e.evolved !== e.species ? " → " + e.evolved : ""}\nScore: ${e.score}\nMoves: ${(e.best_moveset || []).join(", ")}`;
      if (e.first_route) tooltip += `\nFound: ${e.first_route}`;
      if (isGauntlet && e.per_boss) {
        const bossLines = Object.entries(e.per_boss)
          .map(([b, d]) => `  ${b}: ${d.tier} (${d.score})`)
          .join("\n");
        tooltip += `\nCoverage: ${e.coverage || 0}/5 bosses\n${bossLines}`;
      }
      el.title = tooltip;

      let badgeHtml = "";
      if (isGauntlet && e.coverage != null) {
        badgeHtml = `<span class="coverage-badge cov-${e.coverage}">${e.coverage}/5</span>`;
      }

      el.innerHTML = `
        <img class="tier-sprite" src="${spriteUrl(spriteName + '.png')}"
             alt="${sp}" onerror="this.src='${spriteUrl("substitute.png")}'">
        <span class="tier-species">${sp}</span>
        ${badgeHtml}
      `;
      mons.append(el);
    });
    row.append(mons);
    grid.append(row);
  });

  const toggleBtn = $("#tier-toggle-btn");
  if (toggleBtn) {
    toggleBtn.style.display = state._partyTiers ? "" : "none";
    toggleBtn.textContent = state._showPartyTiers ? "Base Tiers" : "Your Tiers";
    toggleBtn.onclick = () => {
      state._showPartyTiers = !state._showPartyTiers;
      const tiersToUse = state._showPartyTiers ? state._partyTiers : state._preComputedTiers;
      toggleBtn.textContent = state._showPartyTiers ? "Base Tiers" : "Your Tiers";
      const subtitle = $("#tier-subtitle");
      if (subtitle) subtitle.textContent = state._showPartyTiers
        ? "(party-aware, based on your team)"
        : "(pre-computed, 0IV/0EV worst case)";
      renderTierList(tiersToUse || {});
    };
  }
}

function renderCounterPicks(counterPicks) {
  const section = $("#counter-pick-section");
  if (!section) return;
  if (!counterPicks || !counterPicks.length) { section.style.display = "none"; return; }
  section.style.display = "block";
  const grid = $("#counter-pick-grid");
  grid.innerHTML = "";

  counterPicks.forEach(cp => {
    const card = document.createElement("div");
    card.className = "counter-pick-card";
    const spriteName = speciesNameToSprite(cp.species);
    const tierClass = `tier-${(cp.tier || "B").charAt(0)}`;
    const routeTag = cp.route ? `<span class="cp-route">📍 ${cp.route}</span>` : "";
    const deltaTag = cp.delta != null
      ? `<span class="cp-delta ${cp.delta > 0 ? "positive" : "negative"}">${cp.delta > 0 ? "+" : ""}${cp.delta} pts</span>`
      : "";

    card.innerHTML = `
      <div class="cp-header">
        <img class="cp-sprite" src="${spriteUrl(spriteName + '.png')}" alt="${cp.species}"
             onerror="this.src='${spriteUrl("substitute.png")}'">
        <div class="cp-info">
          <span class="cp-name">${cp.species}</span>
          <span class="cp-tier ${tierClass}">${cp.tier || "B"}</span>
          ${deltaTag}
        </div>
        ${routeTag}
      </div>
      <div class="cp-moves">${(cp.best_moveset || cp.best_moves || []).map(m => `<span class="cp-move">${m}</span>`).join("")}</div>
    `;
    grid.append(card);
  });
}

function renderBossSynergy(synergy) {
  const section = $("#synergy-section");
  if (!section) return;
  if (!synergy) { section.style.display = "none"; return; }
  section.style.display = "block";
  const content = $("#synergy-content");
  content.innerHTML = "";

  // Shared weaknesses — always prominent
  if (synergy.shared_weaknesses && synergy.shared_weaknesses.length) {
    const div = document.createElement("div");
    div.className = "synergy-block synergy-main-block";
    const tc = (typeof TYPE_COLORS !== "undefined") ? TYPE_COLORS : {};
    div.innerHTML = `<h3 class="synergy-section-title">Shared Weaknesses</h3><div class="synergy-tags">
      ${synergy.shared_weaknesses.map(w => {
        const color = tc[w] || "#888";
        return `<span class="synergy-tag synergy-weakness" style="border-color:${color};color:${color}">${w}</span>`;
      }).join("")}
    </div>`;
    content.append(div);
  }

  // Extras in a collapsible sub-section
  const extras = [];
  if (synergy.uncovered_types && synergy.uncovered_types.length) {
    extras.push(`<h4>Uncovered Types</h4><div class="synergy-tags">
      ${synergy.uncovered_types.map(t => `<span class="synergy-tag synergy-uncovered">${t}</span>`).join("")}
    </div>`);
  }
  if (synergy.defensive_score != null) {
    const scorePct = Math.round(synergy.defensive_score);
    const barColor = scorePct >= 70 ? "var(--safe)" : scorePct >= 40 ? "var(--risky)" : "var(--danger)";
    extras.push(`<h4>Defensive Synergy Score</h4>
      <div class="synergy-score-bar">
        <div class="synergy-score-fill" style="width:${scorePct}%;background:${barColor}"></div>
        <span class="synergy-score-label">${scorePct}/100</span>
      </div>`);
  }
  // Only show doubles combos for actual doubles fights
  if (synergy.doubles_combos && synergy.doubles_combos.length && synergy.is_doubles) {
    extras.push(`<h4>Doubles Combos</h4><div class="synergy-combos">
      ${synergy.doubles_combos.map(c => `<div class="synergy-combo">${typeof c === "string" ? c : c.desc || JSON.stringify(c)}</div>`).join("")}
    </div>`);
  }

  if (extras.length) {
    const details = document.createElement("details");
    details.className = "synergy-extras";
    details.innerHTML = `<summary class="synergy-extras-toggle">More details</summary>
      <div class="synergy-extras-body">${extras.join("")}</div>`;
    content.append(details);
  }

  if (!content.innerHTML) section.style.display = "none";
}

function renderTmRecs(recs, futureValues) {
  const hmList = recs.hm_renewable || [];
  const tmList = recs.single_use || [];
  const tutorList = recs.tutors || [];
  if (!hmList.length && !tmList.length && !tutorList.length) return;

  const section = $("#tm-section");
  section.style.display = "block";
  const container = $("#tm-recs");
  container.innerHTML = "";

  function renderCategory(title, subtitle, items) {
    if (!items.length) return;
    const header = document.createElement("h4");
    header.className = "tm-cat-header";
    header.textContent = title;
    container.append(header);
    if (subtitle) {
      const sub = document.createElement("p");
      sub.className = "tm-cat-sub";
      sub.textContent = subtitle;
      container.append(sub);
    }
    items.forEach(r => {
      const row = document.createElement("div");
      row.className = "tm-rec-row";
      const tmName = r.tm || r.source || r.key || "?";
      const move   = r.move || "";
      const target = r.target || r.mon || r.pokemon || "";
      const reason = r.reason || r.why || "";
      const rec = r.recommendation || "";
      const fv = r.future_value != null ? r.future_value : null;
      const peakBoss = r.peak_boss || "";

      let recBadge = "";
      if (r.category === "hm_renewable") {
        recBadge = '<span class="tm-badge renewable">RENEWABLE</span>';
      } else if (rec === "USE_NOW") {
        recBadge = '<span class="tm-badge use-now">USE NOW</span>';
      } else if (rec === "SAVE") {
        recBadge = `<span class="tm-badge save">SAVE for ${peakBoss}</span>`;
      } else if (rec === "LOW_VALUE") {
        recBadge = '<span class="tm-badge low-value">LOW VALUE</span>';
      }

      let fvText = "";
      if (fv != null && r.category !== "hm_renewable") {
        fvText = `<span class="tm-fv" title="Future value across remaining bosses">FV ${fv.toFixed(1)}</span>`;
      }

      let saveHint = "";
      if (rec === "SAVE" && peakBoss) {
        const bestUsers = (r.best_users || []).map(u => u.species).join(", ");
        saveHint = `<div class="tm-save-hint">Better used at ${peakBoss}${bestUsers ? " on " + bestUsers : ""}</div>`;
      }

      row.innerHTML = `
        <span class="tm-key">${tmName}</span>
        <span class="tm-move">${move}</span>
        <span class="tm-target">${target}</span>
        ${recBadge}
        ${fvText}
        <span class="tm-reason">${reason}</span>
        ${saveHint}
      `;
      container.append(row);
    });
  }

  renderCategory("HMs & Renewable TMs", "Helpful for this boss — renewable, free to use.", hmList);
  renderCategory("Single-Use TMs", "One-time use — check if this is the best moment.", tmList);
  renderCategory("Move Tutors", "One-time tutors — consider future value before teaching.", tutorList);
}

function renderResourceTradeoffs(tradeoffs) {
  const section = $("#tradeoff-section");
  if (!tradeoffs || !tradeoffs.length) {
    section.style.display = "none";
    return;
  }
  section.style.display = "block";
  const container = $("#tradeoff-cards");
  container.innerHTML = "";

  tradeoffs.forEach(t => {
    const card = document.createElement("div");
    card.className = "tradeoff-card";

    const sackSprite = spriteUrl(t.sack_species.toLowerCase().replace(/[^a-z0-9-]/g, "") + ".png");

    let optionsHtml = "";
    (t.tm_options || []).forEach(opt => {
      const verdictClass = opt.verdict === "USE_TM" ? "use-tm"
        : opt.verdict === "ACCEPT_SACK" ? "accept-sack" : "close-call";
      optionsHtml += `
        <div class="tradeoff-option ${verdictClass}">
          <span class="tradeoff-tm">${opt.tm_key}</span>
          <span class="tradeoff-move">${opt.tm_move}</span>
          <span class="tradeoff-verdict">${opt.verdict.replace("_", " ")}</span>
          <span class="tradeoff-reasoning">${opt.reasoning || ""}</span>
        </div>`;
    });

    card.innerHTML = `
      <div class="tradeoff-header">
        <img class="tradeoff-sprite" src="${sackSprite}" alt=""
             onerror="this.src='${spriteUrl("substitute.png")}'">
        <div class="tradeoff-info">
          <div class="tradeoff-species">${t.sack_species} <span class="tradeoff-fv">FV ${t.sack_fv}</span></div>
          <div class="tradeoff-advice">${t.best_advice}</div>
        </div>
      </div>
      ${optionsHtml ? '<div class="tradeoff-options">' + optionsHtml + '</div>' : ''}
    `;
    container.append(card);
  });
}

function renderCovWarnings(warnings) {
  if (!warnings.length) return;
  const section = $("#cov-section");
  section.style.display = "block";
  const ul = $("#cov-warnings");
  ul.innerHTML = "";
  warnings.forEach(w => {
    const li = document.createElement("li");
    li.textContent = typeof w === "string" ? w : (w.desc || JSON.stringify(w));
    ul.append(li);
  });
}

async function renderBossComparison() {
  const card = $("#boss-compare-card");
  const list = $("#boss-compare-list");
  if (!card || !list) return;

  try {
    const data = await api("/api/bosses");
    const bosses = data.bosses || [];
    if (!bosses.length) { card.style.display = "none"; return; }

    card.style.display = "";
    list.innerHTML = "";

    const sorted = [...bosses].sort((a, b) => (a.level_cap || 0) - (b.level_cap || 0));

    sorted.forEach(boss => {
      const row = document.createElement("div");
      row.className = "boss-compare-row";
      row.dataset.boss = boss.name;

      const teamSize = (boss.team || []).length;
      const cap = boss.level_cap || 50;
      const difficultyPct = Math.min(100, Math.round((teamSize / 6) * 60 + (cap / 100) * 40));
      const diffClass = difficultyPct >= 70 ? "difficulty-danger" : difficultyPct >= 40 ? "difficulty-warn" : "difficulty-safe";

      const teamSprites = (boss.team || []).slice(0, 4).map(m => {
        const sp = typeof m === "string" ? m : m.species || "";
        return `<img class="tracker-sprite" src="${spriteUrl(speciesNameToSprite(sp) + '.png')}" alt="${sp}" onerror="this.style.display='none'" title="${sp}">`;
      }).join("");

      row.innerHTML = `
        <span class="boss-compare-name">${boss.name}</span>
        <span class="boss-compare-label">Lv${cap}</span>
        ${teamSprites}
        <div class="boss-compare-bar-bg"><div class="boss-compare-bar-fill ${diffClass}" style="width:${difficultyPct}%"></div></div>
        <span class="boss-compare-pct">${difficultyPct}%</span>
      `;

      row.addEventListener("click", () => {
        $("#boss-select").value = boss.name;
        runBossAnalysis(boss.name);
      });

      list.append(row);
    });
  } catch {
    card.style.display = "none";
  }
}

// ── Stone Evolution Suggestions ──────────────────────────────────────────────

function renderStoneEvos(stoneEvos) {
  const section = $("#stone-evo-section");
  if (!section) return;
  if (!stoneEvos || !stoneEvos.length) { section.style.display = "none"; return; }
  section.style.display = "block";
  const container = $("#stone-evo-cards");
  container.innerHTML = "";

  stoneEvos.forEach(evo => {
    const card = document.createElement("div");
    card.className = "tradeoff-card";
    card.style.borderLeftColor = "var(--gold)";

    const fromSprite = spriteUrl(speciesNameToSprite(evo.mon_species) + ".png");
    const toSprite = spriteUrl(speciesNameToSprite(evo.evolved_species) + ".png");

    let statText = "";
    if (evo.stat_gains) {
      const gains = Object.entries(evo.stat_gains)
        .filter(([_, [old, nw]]) => nw > old)
        .map(([stat, [old, nw]]) => `+${nw - old} ${stat}`);
      statText = gains.join(", ");
    }

    let lostText = "";
    if (evo.moves_lost && evo.moves_lost.length) {
      const moves = evo.moves_lost.map(([mv, lvl]) => `${mv}(Lv${lvl})`);
      lostText = `<div class="tradeoff-option accept-sack" style="margin-top:4px">
        <span class="tradeoff-verdict" style="background:#641220;color:#e5383b">LOST</span>
        <span style="color:var(--text-dim);font-size:11px">${moves.join(", ")}</span>
      </div>`;
    }

    const safeTag = evo.safe
      ? '<span class="tm-badge renewable">SAFE EVO</span>'
      : '<span class="tm-badge use-now">CHECK MOVES</span>';

    card.innerHTML = `
      <div class="tradeoff-header">
        <div style="display:flex;align-items:center;gap:8px">
          <img class="tradeoff-sprite" src="${fromSprite}" alt="${evo.mon_species}"
               onerror="this.src='${spriteUrl("substitute.png")}'">
          <span style="font-size:18px;color:var(--text-dim)">→</span>
          <img class="tradeoff-sprite" src="${toSprite}" alt="${evo.evolved_species}"
               onerror="this.src='${spriteUrl("substitute.png")}'">
        </div>
        <div class="tradeoff-info">
          <div class="tradeoff-species">${evo.mon_species} → ${evo.evolved_species} ${safeTag}</div>
          <div class="tradeoff-advice">${evo.stone} · ${statText}</div>
        </div>
      </div>
      ${lostText}
    `;
    container.append(card);
  });
}

// ── Button event listeners ──────────────────────────────────────────────────

export function initBossButtons() {
  $("#btn-run-analysis")?.addEventListener("click", () => {
    const boss = $("#boss-select")?.value;
    if (boss) runBossAnalysis(boss);
  });

  $("#btn-analyze")?.addEventListener("click", () => {
    switchTab("battle");
    loadBossList().then(() => {
      if (state.currentBoss) {
        $("#boss-select").value = state.currentBoss;
        runBossAnalysis(state.currentBoss);
      }
    });
  });
}
