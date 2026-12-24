/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Grinding Optimizer
   Container: #grinding-plan. Optional: #grinding-pc (checkbox, include box).
   ═══════════════════════════════════════════════════════════════════ */

import { $, esc, spriteUrl } from "./utils.js";
import { api } from "./api.js";
import { state } from "./state.js";

const RATING = { safe: ["Safe", "prep-safe"], risky: ["Risky", "prep-risky"] };

let requestId = 0;

function num(value) {
  return value === null || value === undefined ? "?" : esc(Number(value).toLocaleString());
}

function rating(spot) {
  const [label, cls] = RATING[spot.rating] || ["Unknown", "prep-bad"];
  return `<span class="prep-tag ${cls}">${label}</span>${spot.threat
    ? ` <span class="text-dim">${esc(spot.threat)}</span>` : ""}`;
}

/** Boss picked in the Battle tab, if any; the server uses the next boss otherwise. */
function selectedBoss() {
  const select = $("#boss-select");
  const label = select?.selectedOptions[0]?.textContent || "";
  return select?.value && !label.startsWith("★") ? select.value : "";
}

function wildRow(s) {
  const range = s.battles_range[0] === null ? "" : ` (${num(s.battles_range[0])}–${num(s.battles_range[1])})`;
  return `<tr><td>${esc(s.name)} <span class="text-dim">Lv ${s.levels.map(esc).join("–")}</span></td>
    <td>${rating(s)}</td><td>${num(s.exp_avg)}${s.rates_known ? "" : " ~"}</td>
    <td>${num(s.battles)}${range}</td>
    <td>${s.fights_per_heal === null ? "—" : num(s.fights_per_heal)}</td>
    <td>${s.cap_risk ? "⚠ one battle can pass the cap" : ""}</td></tr>`;
}

function trainerRow(s) {
  return `<tr><td>${esc(s.name)} <span class="text-dim">trainers</span></td>
    <td>${rating(s)}</td><td>${num(s.exp_total)} total</td>
    <td>${num(s.battles)}${s.covers_pct === null ? "" : ` · covers ${num(s.covers_pct)}%`}</td>
    <td>—</td><td>${s.passes_cap ? "⚠ all of them pass the cap" : ""}</td></tr>`;
}

function renderCarry(m) {
  if (!m.carry) {
    return m.wild.length || m.trainers.length ? ""
      : '<p class="prep-warning">No usable spot found at its level.</p>';
  }
  return `<p class="prep-note">No safe spot alone. Lead with ${esc(m.mon)} and switch to
    ${esc(m.carry.fighter)} (or give it the Exp. Share) at ${esc(m.carry.spot)}:
    ${num(m.carry.exp_avg)} EXP each, ${num(m.carry.battles)} battles.</p>`;
}

function renderMon(m) {
  const head = `<h3><img class="prep-sprite" src="${esc(spriteUrl(m.sprite))}" alt=""
    onerror="this.style.visibility='hidden'"> ${m.priority ? `${esc(m.priority)}. ` : ""}${esc(m.mon)}
    Lv ${esc(m.level)}`;
  if (m.status !== "below") {
    return `<div class="prep-boss">${head} <span class="prep-tag ${m.status === "over" ? "prep-bad" : "prep-safe"}">
      ${m.status === "over" ? "Over the cap" : "At the cap: stop"}</span></h3></div>`;
  }
  const rows = [...m.wild.map(wildRow), ...m.trainers.map(trainerRow)].join("");
  return `<div class="prep-boss">${head}
      <span class="text-dim">${num(m.exp_needed)} EXP to Lv ${esc(m.cap)}${m.traded ? " · traded: 1.5× EXP" : ""}</span></h3>
    ${m.milestones.length ? `<p class="text-dim">Learns ${m.milestones.map(x =>
      `${esc(x.move)} at Lv ${esc(x.level)} (${num(x.exp)} EXP)`).join(", ")}</p>` : ""}
    ${renderCarry(m)}
    ${rows ? `<div class="prep-table-wrap"><table class="prep-table">
      <thead><tr><th>Where</th><th>Safety</th><th>EXP</th><th>Battles</th><th>Per heal</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table></div>` : ""}
    ${m.avoid.length ? `<p class="text-dim">Avoid: ${m.avoid.map(esc).join(", ")}</p>` : ""}</div>`;
}

function itemLine(name, item) {
  const text = item.holders.length ? `held by ${item.holders.map(esc).join(", ")}`
    : item.in_bag ? "in your bag, nobody holds it"
      : `not owned (${esc(item.where || "location unknown")})`;
  return `<li>${name}: ${text}</li>`;
}

function renderItems(d) {
  const candy = d.rare_candy.plan.map(c => `<li>${esc(c.mon)}: ${c.exp_left
    ? `grind to Lv ${esc(c.grind_to)} (${num(c.exp_left)} EXP), then ` : "use "}${esc(c.candies)} Rare Candy — saves ${num(c.exp_saved)} EXP</li>`).join("");
  return `<h3>Items</h3><ul class="prep-list">
    <li>Rare Candy: ${num(d.rare_candy.count)}</li>${candy}
    ${itemLine("Lucky Egg", d.lucky_egg)}${itemLine("Exp. Share", d.exp_share)}</ul>`;
}

function render(d) {
  return `<p><strong>${num(d.total_exp)} EXP</strong> to bring everyone to Lv ${esc(d.level_cap)}
      <span class="text-dim">for ${esc(d.boss)}</span></p>
    ${renderItems(d)}${d.mons.map(renderMon).join("")}
    ${d.locked.length ? `<p class="text-dim">Closed for now: ${d.locked.map(l =>
      `${esc(l.area)} (${l.needs.map(n => esc(n.replace("_", " "))).join(", ")})`).join("; ")}</p>` : ""}
    ${d.unknown.length ? `<p class="text-dim">Not in the data: ${d.unknown.map(esc).join("; ")}.</p>` : ""}
    <p class="text-dim prep-foot">~ species rates unknown. ${d.notes.map(esc).join(" ")}</p>`;
}

export async function loadGrinding() {
  const box = $("#grinding-plan");
  if (!box) return;
  const id = ++requestId;
  box.innerHTML = '<p class="text-dim">Looking for safe EXP…</p>';
  const query = new URLSearchParams();
  if (selectedBoss()) query.set("boss", selectedBoss());
  if ($("#grinding-pc")?.checked) query.set("pc", "1");
  try {
    const data = await api(`/api/grinding?${query}`);
    if (id !== requestId) return;
    box.innerHTML = data.error
      ? `<p class="text-dim">${esc(data.error)} You can pick a boss in the Battle tab.</p>` : render(data);
    if (!data.error) state.markLoaded("grinding");
  } catch (err) {
    if (id === requestId) box.innerHTML = `<p class="prep-warning">Could not load: ${esc(err.message)}</p>`;
  }
}

export function initGrinding() {
  $("#grinding-pc")?.addEventListener("change", loadGrinding);
}
