/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Evolution Timing
   ═══════════════════════════════════════════════════════════════════ */

import { $, esc, spriteUrl, typeBadges } from "./utils.js";
import { api } from "./api.js";
import { state } from "./state.js";

const VERDICTS = {
  evolve_now: { label: "Evolve now",     color: "var(--safe)" },
  level_up:   { label: "Level up",       color: "var(--accent2)" },
  wait:       { label: "Wait",           color: "var(--risky)" },
  locked:     { label: "Not yet",        color: "var(--text-dim)" },
  unknown:    { label: "Unknown",        color: "var(--text-dim)" },
};
const SEVERITY = { high: "var(--danger)", medium: "var(--risky)", info: "var(--accent2)" };
const DECISIONS = {
  use_owned: "Gets yours", buy: "Buy one", short: "No stone left", other_stone: "Uses another stone",
};
const KINDS = {
  lost: "Lost if you evolve first", later: "Later after evolving",
  earlier: "Sooner after evolving", same: "Same level", evo_only: "Evolution only",
};

function pill(text, color) {
  return `<span style="background:${color};color:#fff;font-size:11px;font-weight:700;
    padding:2px 8px;border-radius:10px;white-space:nowrap">${esc(text)}</span>`;
}

function sprite(file, name) {
  return `<img src="${esc(spriteUrl(file))}" alt="${esc(name)}" width="40" height="40"
    style="image-rendering:pixelated" onerror="this.style.visibility='hidden'">`;
}

function renderStats(change) {
  if (!change) return "";
  const cells = Object.entries(change.delta).map(([stat, d]) => {
    const color = d > 0 ? "var(--safe)" : d < 0 ? "var(--danger)" : "var(--text-dim)";
    return `<span title="${esc(change.before[stat])} → ${esc(change.after[stat])}">${esc(stat)}
      <strong style="color:${color}">${d > 0 ? "+" : ""}${esc(d)}</strong></span>`;
  }).join("");
  return `<div style="display:flex;flex-wrap:wrap;gap:10px;font-size:12px;margin:6px 0">
    <span class="text-dim">At Lv${esc(change.level)}:</span>${cells}</div>`;
}

function renderMoves(option) {
  if (!option.moves.length) return "";
  const rows = option.moves.map(m => {
    const alt = m.alternatives.map(a => `${a.move} via ${a.source}`).join("; ");
    return `<tr style="${m.key ? "font-weight:700" : "opacity:.75"}">
      <td style="padding:3px 8px">${esc(m.move)}</td>
      <td style="padding:3px 8px">${m.type ? typeBadges([esc(m.type)]) : ""}</td>
      <td style="padding:3px 8px;text-align:right">${m.power > 1 ? esc(m.power) : "—"}</td>
      <td style="padding:3px 8px;text-align:right">${esc(m.pre_level ?? "—")}</td>
      <td style="padding:3px 8px;text-align:right">${esc(m.evo_level ?? "—")}</td>
      <td style="padding:3px 8px;font-weight:400">${esc(KINDS[m.kind] || m.kind)}
        ${alt ? `<br><span class="text-dim">${esc(alt)}</span>` : ""}</td></tr>`;
  }).join("");
  return `<details style="margin-top:6px"><summary style="cursor:pointer;font-size:12px">
      Compare upcoming moves (${option.moves.length})</summary>
    <div style="overflow-x:auto"><table style="font-size:12px;border-collapse:collapse;margin-top:6px">
      <thead><tr class="text-dim"><th style="padding:3px 8px;text-align:left">Move</th><th></th>
        <th style="padding:3px 8px">Power</th><th style="padding:3px 8px">Unevolved</th>
        <th style="padding:3px 8px">Evolved</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table></div></details>`;
}

function renderOption(option) {
  const rec = option.recommendation;
  const verdict = VERDICTS[rec.verdict] || VERDICTS.unknown;
  const label = rec.wait_until ? `Wait until Lv${rec.wait_until}` : verdict.label;
  return `<div style="border-top:1px solid var(--border);padding:10px 0">
    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
      ${sprite(option.sprite, option.target)}<strong>${esc(option.target)}</strong>
      ${pill(label, verdict.color)}
      <span class="text-dim" style="font-size:12px">${esc(option.how)}</span>
    </div>
    <div style="font-size:13px;margin-top:4px">${esc(rec.summary)}</div>
    ${option.note ? `<div class="text-dim" style="font-size:12px">${esc(option.note)}</div>` : ""}
    ${renderStats(option.stat_change)}
    ${rec.reasons.length ? `<ul style="font-size:12px;margin:4px 0 0 18px">
      ${rec.reasons.map(r => `<li>${esc(r)}</li>`).join("")}</ul>` : ""}
    ${renderMoves(option)}</div>`;
}

function renderMon(mon) {
  const nick = mon.nickname && mon.nickname.toLowerCase() !== mon.species.toLowerCase()
    ? ` “${esc(mon.nickname)}”` : "";
  return `<div class="card">
    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
      ${sprite(mon.sprite, mon.species)}<h2 style="margin:0">${esc(mon.species)}${nick}</h2>
      <span class="text-dim">Lv${esc(mon.level)}${mon.in_pc ? " · PC" : ""}</span>
      ${typeBadges(mon.types.map(esc))}
    </div>${mon.options.map(renderOption).join("")}</div>`;
}

function renderStone(stone) {
  const claims = stone.claims.map(c => `<li>${esc(c.species)} → ${esc(c.target)}
    · ${esc(c.label)} (${esc(c.priority)}) · ${esc(DECISIONS[c.decision] || c.decision)}</li>`).join("");
  const places = [stone.buyable, ...stone.pickups].filter(Boolean).join("; ")
    || stone.later.map(l => `${l.source} (${l.badge_req} badges)`).join("; ");
  return `<div style="border-top:1px solid var(--border);padding:8px 0">
    <strong>${esc(stone.stone)}</strong> ×${esc(stone.owned)}
    ${stone.contested ? pill("Contested", "var(--risky)") : ""}
    <div style="font-size:13px">${esc(stone.summary)}</div>
    ${places ? `<div class="text-dim" style="font-size:12px">📍 ${esc(places)}</div>` : ""}
    <ol style="font-size:12px;margin:4px 0 0 18px">${claims}</ol></div>`;
}

export async function loadEvolution() {
  const container = $("#evolution-container");
  if (!container) return;
  const data = await api("/api/evolution");
  if (data.error) {
    container.innerHTML = `<div class="card">${esc(data.error)}</div>`;
    return;
  }
  state.markLoaded("evolution");

  const context = data.boss_name
    ? `Next boss: ${data.boss_name} (cap Lv${data.level_cap})` : "No boss left: no level cap applied";
  const alerts = data.alerts.map(a => `<div style="border-left:3px solid ${SEVERITY[a.severity]};
    padding:4px 10px;margin:6px 0;font-size:13px">${esc(a.text)}</div>`).join("");
  const groups = [["Party", data.mons.filter(m => !m.in_pc)], ["PC", data.mons.filter(m => m.in_pc)]];

  container.innerHTML = `
    <div class="card"><h2>Evolution Timing</h2><p class="text-dim">${esc(context)}</p>
      ${alerts || '<p style="font-size:13px">No important moves about to be missed.</p>'}
      ${data.unknown_species.length ? `<p style="color:var(--danger);font-size:12px">
        No data for: ${esc(data.unknown_species.join(", "))}</p>` : ""}</div>
    ${data.stones.length ? `<div class="card"><h2>Evolution Stones</h2>
      ${data.stones.map(renderStone).join("")}</div>` : ""}
    ${groups.map(([title, mons]) => mons.length
      ? `<h3 style="margin:14px 0 8px">${title}</h3>${mons.map(renderMon).join("")}` : "").join("")}
    ${data.mons.length ? "" : '<div class="card">Everyone is fully evolved.</div>'}`;
}
