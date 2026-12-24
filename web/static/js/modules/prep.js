/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Pre-boss Checklist & Switch-in Table
   ═══════════════════════════════════════════════════════════════════ */

import { $, esc, spriteUrl, typeBadges } from "./utils.js";
import { api } from "./api.js";

const STATUS = {
  safe:  { label: "Safe",  cls: "prep-safe" },
  risky: { label: "Risky", cls: "prep-risky" },
  pivot: { label: "Pivot only", cls: "prep-risky" },
  loses: { label: "Loses", cls: "prep-bad" },
  dies:  { label: "Dies on entry", cls: "prep-bad" },
  none:  { label: "No answer", cls: "prep-bad" },
};
const ICONS = { box: "📦", swap: "🔁", level: "⬆️", teach: "💿", equip: "🎒", lead: "🚩" };

let requestId = 0;  // drops replies for a boss that is no longer selected

function tag(status) {
  const s = STATUS[status] || STATUS.none;
  return `<span class="prep-tag ${s.cls}">${s.label}</span>`;
}

function scoreBlock(title, score) {
  const cls = score.total >= 75 ? "prep-safe" : score.total >= 45 ? "prep-risky" : "prep-bad";
  const parts = Object.entries(score.parts)
    .map(([name, pts]) => `${esc(name)} ${esc(pts)}`).join(" · ");
  return `<div class="prep-score"><span class="prep-tag ${cls}">${esc(score.total)}/100</span>
    <strong>${title}</strong><div class="text-dim">${parts}</div></div>`;
}

function alertText(a) {
  const exp = Number(a.exp).toLocaleString();
  return a.kind === "learns_soon"
    ? `${a.mon} is ${exp} EXP from Lv ${a.level}, where it learns ${a.move}`
    : `${a.mon} is ${exp} EXP from passing the level cap`;
}

function matchupRows(data) {
  return data.matchups_after.map((after, i) => {
    const now = data.matchups_now[i];
    return `<tr>
      <td>${esc(after.species)} <span class="text-dim">Lv${esc(after.level)}</span></td>
      <td>${now.answer ? `${esc(now.answer)} · ${esc(now.move)}` : "—"} ${tag(now.status)}</td>
      <td>${after.answer ? `${esc(after.answer)} · ${esc(after.move)}` : "—"} ${tag(after.status)}
        ${after.crit_risk ? '<span title="A critical hit could KO it from full HP">⚡</span>' : ""}</td>
      <td>${after.backup ? esc(after.backup) : "—"}</td></tr>`;
  }).join("");
}

function renderQueue(data) {
  const steps = data.actions.map(a => `<li>
    <span>${ICONS[a.kind] || "•"} ${esc(a.text)}</span>
    <div class="text-dim">${esc(a.why)}</div></li>`).join("");
  const threats = data.status_threats.map(t => `<li>${esc(t.boss)}: ${esc(t.move)} —
    ${t.answers.length ? `safe: ${esc(t.answers.join(", "))}` : "<strong>nobody is immune</strong>"}</li>`).join("");
  return `
    <div class="prep-scores">${scoreBlock("Right now", data.score_now)}
      ${scoreBlock("After this list", data.score_after)}</div>
    ${data.unanswered.length ? `<p class="prep-warning">Nobody beats:
      ${esc(data.unanswered.join(", "))}. Look for another encounter or plan around it.</p>` : ""}
    ${data.alerts.map(a => `<p class="prep-note">⏱ ${esc(alertText(a))}</p>`).join("")}
    <ol class="prep-steps">${steps || "<li>Nothing left to prepare.</li>"}</ol>
    <div class="prep-table-wrap"><table class="prep-table">
      <thead><tr><th>Boss</th><th>Now</th><th>After the list</th><th>Backup</th></tr></thead>
      <tbody>${matchupRows(data)}</tbody></table></div>
    ${threats ? `<h3>Status moves</h3><ul class="prep-list">${threats}</ul>` : ""}
    <p class="text-dim prep-foot">${data.notes.map(esc).join(" ")}</p>`;
}

function switchRow(r) {
  return `<tr class="${r.in_party ? "" : "prep-pc"}">
    <td><img class="prep-sprite" src="${esc(spriteUrl(r.sprite))}" alt=""
      onerror="this.style.visibility='hidden'">${esc(r.mon)}</td>
    <td>${tag(r.verdict)}</td>
    <td title="${esc(r.worst_move || "no damaging move")}">${esc(r.entry_pct[0])}–${esc(r.entry_pct[1])}%
      ${r.crit_risk ? "⚡" : ""}</td>
    <td>${r.move ? esc(r.move) : "—"}</td>
    <td>${esc(Math.round(100 * r.hp_left / r.hp))}%</td>
    <td>${r.faster ? "Yes" : "No"}</td></tr>`;
}

function renderSwitch(data) {
  return data.bosses.map(b => `<div class="prep-boss">
    <h3><img class="prep-sprite" src="${esc(spriteUrl(b.sprite))}" alt=""
      onerror="this.style.visibility='hidden'"> ${esc(b.species)} Lv${esc(b.level)}
      ${typeBadges((b.types || []).map(esc))}</h3>
    ${b.no_safe_switch ? '<p class="prep-warning">No safe switch-in: use a free switch after a faint or a bait.</p>' : ""}
    <div class="prep-table-wrap"><table class="prep-table">
      <thead><tr><th>Switch in</th><th>Result</th><th>Entry damage</th><th>Then use</th><th>HP left</th><th>Faster</th></tr></thead>
      <tbody>${b.rows.map(switchRow).join("")}</tbody></table></div>
    ${b.baits.map(x => `<p class="prep-note">🎣 If ${esc(x.active)} is in, expect ${esc(x.bait_move)}:
      switch to ${esc(x.switch_to)} (${x.immune ? "immune" : `takes up to ${esc(x.entry_pct)}%`})</p>`).join("")}
  </div>`).join("") + `<p class="text-dim prep-foot">⚡ a critical hit could KO it from full HP.
    Entry damage assumes the strongest move of the boss.</p>`;
}

function query(extra = {}) {
  return new URLSearchParams({ boss: $("#boss-select").value, ...extra }).toString();
}

async function loadSwitch(id) {
  const options = {};
  if ($("#switch-current").checked) options.levels = "current";
  if ($("#switch-pc").checked) options.pc = "1";
  const data = await api(`/api/switch_in?${query(options)}`);
  if (id !== requestId) return;
  $("#switch-card").style.display = "";
  $("#switch-content").innerHTML = data.error
    ? `<p class="text-dim">${esc(data.error)}</p>` : renderSwitch(data);
}

async function loadPrep() {
  const select = $("#boss-select");
  const id = ++requestId;
  const cards = [$("#prep-card"), $("#switch-card")];
  if (!select.value || select.selectedOptions[0]?.textContent.startsWith("★")) {
    cards.forEach(c => { c.style.display = "none"; });
    return;
  }
  $("#prep-card").style.display = "";
  $("#prep-content").innerHTML = '<p class="text-dim">Checking your team…</p>';
  try {
    const data = await api(`/api/boss_queue?${query()}`);
    if (id !== requestId) return;
    $("#prep-content").innerHTML = data.error
      ? `<p class="text-dim">${esc(data.error)}</p>` : renderQueue(data);
    await loadSwitch(id);
  } catch (err) {
    if (id === requestId) $("#prep-content").innerHTML = `<p class="prep-warning">Could not load: ${esc(err.message)}</p>`;
  }
}

export function initPrep() {
  document.addEventListener("boss-selected", loadPrep);
  $("#boss-select").addEventListener("change", loadPrep);
  for (const id of ["#switch-current", "#switch-pc"]) {
    $(id).addEventListener("change", () => loadSwitch(++requestId));
  }
}
