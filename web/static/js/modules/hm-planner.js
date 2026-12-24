/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — HM Planner
   Container: #hm-content. Optional: #hm-ahead (number of bosses to look at).
   ═══════════════════════════════════════════════════════════════════ */

import { $, esc, spriteUrl } from "./utils.js";
import { api } from "./api.js";
import { state } from "./state.js";

let requestId = 0;

function sprite(row) {
  return `<img class="prep-sprite" src="${esc(spriteUrl(row.sprite))}" alt=""
    onerror="this.style.visibility='hidden'">`;
}

function list(names) {
  return names.map(esc).join(", ") || "—";
}

/** Boss picked in the Battle tab, if any; the server uses the next boss otherwise. */
function selectedBoss() {
  const select = $("#boss-select");
  const label = select?.selectedOptions[0]?.textContent || "";
  return select?.value && !label.startsWith("★") ? select.value : "";
}

function carrierRow(c) {
  const teach = c.teach.length ? `Teach ${list(c.teach)}` : "Already knows it";
  const drop = c.drop.length ? ` over ${list(c.drop)}` : "";
  return `<li>${sprite(c)}<strong>${esc(c.mon)}</strong>: ${list(c.hms)}.
    ${teach}${drop} <span class="text-dim">(combat cost ${esc(c.cost_pct)}%)</span></li>`;
}

function renderPlan(d) {
  if (!d.required.length) {
    return '<p class="prep-note">No HM is needed for the areas that open in this stretch.</p>';
  }
  const best = d.box_options[0];
  const boxed = d.recommendation === "box";
  const carriers = boxed ? best.rest : d.party_plan.carriers;
  const head = boxed ? `<li>${sprite(best)}<strong>${esc(best.mon)}</strong> (box): ${list(best.covers)}.
    ${best.replaces ? `Takes the slot of ${esc(best.replaces)}` : "Uses a free team slot"}
    <span class="text-dim">(combat cost ${esc(best.cost_pct)}% in total)</span></li>` : "";
  return `<h3>Who should carry them</h3>
    <ul class="prep-list">${head}${carriers.map(carrierRow).join("")}</ul>
    ${d.missing.length ? `<p class="prep-warning">Nobody can learn: ${list(d.missing)}</p>` : ""}
    ${d.not_owned.length ? `<p class="prep-note">You still have to get: ${list(d.not_owned)}</p>` : ""}`;
}

function renderBox(d) {
  if (!d.box_options.length) return "";
  return `<h3>Box HM users</h3><ul class="prep-list">${d.box_options.map(o => `<li>${sprite(o)}
    ${esc(o.mon)}: ${list(o.covers)}${o.replaces ? `, instead of ${esc(o.replaces)}` : ""}
    <span class="text-dim">(cost ${esc(o.cost_pct)}%${o.missing.length
      ? `, still missing ${list(o.missing)}` : ""})</span></li>`).join("")}</ul>`;
}

function renderCatch(d) {
  if (!d.catch_options.length) return "";
  return `<h3>Catch to cover the gap</h3><ul class="prep-list">${d.catch_options.map(c => `<li>
    ${sprite(c)}${esc(c.species)}: ${list(c.learns)}
    <span class="text-dim">${c.where.map(w => `${esc(w.route)} (${esc(w.method.replace("_", " "))})`)
      .join(", ")}</span></li>`).join("")}</ul>`;
}

function hmRow(h) {
  const need = h.required.length
    ? h.required.map(r => `${esc(r.area)} <span class="text-dim">(before ${esc(r.before)})</span>`).join(", ")
    : h.later.length ? `<span class="text-dim">Later: ${list(h.later.map(l => l.area))}</span>`
      : h.optional.length ? `<span class="text-dim">Optional: ${list(h.optional.map(o => o.area))}</span>` : "—";
  const when = h.usable_now ? "Now" : h.usable_before ? `Before ${esc(h.usable_before)}` : "Unknown";
  return `<tr><td>${esc(h.code)} ${esc(h.move)}</td>
    <td><span class="prep-tag ${h.owned ? "prep-safe" : "prep-bad"}">${h.owned ? "Owned" : "Not owned"}</span>
      ${h.owned ? "" : `<span class="text-dim">${esc(h.where || "location unknown")}</span>`}</td>
    <td>${when}</td><td>${need}</td><td>${list(h.knows)}</td><td>${list(h.can_learn)}</td></tr>`;
}

function renderStuck(d) {
  const where = d.move_deleter ? `Move Deleter: ${esc(d.move_deleter)}.` : "Its location is not in the data.";
  const rows = d.stuck.filter(s => s.in_party && s.not_needed.length).map(s =>
    `<li>${esc(s.mon)} is stuck with ${list(s.not_needed)}, not needed in this stretch</li>`).join("");
  return `<p class="prep-warning">⚠ HM moves cannot be forgotten before the Move Deleter. ${where}</p>
    ${rows ? `<ul class="prep-list">${rows}</ul>` : ""}`;
}

function render(d) {
  return `<p class="text-dim">Up to ${esc(d.bosses[d.bosses.length - 1] || d.boss)}</p>
    ${renderPlan(d)}${renderStuck(d)}${renderBox(d)}${renderCatch(d)}
    <div class="prep-table-wrap"><table class="prep-table">
      <thead><tr><th>HM</th><th>Item</th><th>Usable</th><th>Needed for</th><th>Knows it</th><th>Can learn</th></tr></thead>
      <tbody>${d.hms.map(hmRow).join("")}</tbody></table></div>
    ${d.unknown.length ? `<p class="text-dim">Not in the data: ${d.unknown.map(esc).join("; ")}.</p>` : ""}
    <p class="text-dim prep-foot">${d.notes.map(esc).join(" ")}</p>`;
}

export async function loadHmPlanner() {
  const box = $("#hm-content");
  if (!box) return;
  const id = ++requestId;
  box.innerHTML = '<p class="text-dim">Checking HMs…</p>';
  const query = new URLSearchParams({ ahead: $("#hm-ahead")?.value || "3" });
  if (selectedBoss()) query.set("boss", selectedBoss());
  try {
    const data = await api(`/api/hm_planner?${query}`);
    if (id !== requestId) return;
    box.innerHTML = data.error
      ? `<p class="text-dim">${esc(data.error)} You can pick a boss in the Battle tab.</p>` : render(data);
    if (!data.error) state.markLoaded("hmplanner");
  } catch (err) {
    if (id === requestId) box.innerHTML = `<p class="prep-warning">Could not load: ${esc(err.message)}</p>`;
  }
}

export function initHmPlanner() {
  $("#hm-ahead")?.addEventListener("change", loadHmPlanner);
}
