/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Route Plan
   Which unclaimed route to use now, which to save, and why.
   ═══════════════════════════════════════════════════════════════════ */

import { $, esc, spriteUrl } from "./utils.js";
import { api } from "./api.js";

const ADVICE = {
  claim_now: "Claim now", save: "Save for later", skip: "Skip", locked: "Not open yet",
};

let _requestId = 0; // Only the latest request may paint

const message = text => `<div class="route-plan-empty">${esc(text)}</div>`;
const percent = p => `${Math.round(p * 100)}%`;
const names = list => list.map(esc).join(", ");

/** Load the plan; without a boss it uses the next one in the run. */
export async function loadRoutePlan(boss = "") {
  const box = $("#route-plan-result");
  if (!box) return;
  const select = $("#route-plan-boss");
  if (select && !select.dataset.wired) {
    select.dataset.wired = "1";
    select.addEventListener("change", () => loadRoutePlan(select.value));
  }
  const id = ++_requestId;
  box.innerHTML = message("Comparing routes…");
  let data;
  try {
    data = await api(`/api/routes/plan${boss ? `?${new URLSearchParams({ boss })}` : ""}`);
  } catch {
    data = { error: "Could not reach the server." };
  }
  if (id !== _requestId) return;
  if (select && data.boss_options) {
    select.replaceChildren(new Option("Next boss", ""),
      ...data.boss_options.map(b => new Option(b, b)));
    select.value = data.boss_name || "";
  }
  box.innerHTML = data.error ? message(data.error) : render(data);
}

function render(d) {
  const groups = Object.keys(ADVICE).map(kind => {
    const routes = d.queue.filter(r => r.advice === kind);
    if (!routes.length) return "";
    return `<details class="route-plan-group" ${kind === "claim_now" || kind === "save" ? "open" : ""}>
      <summary>${ADVICE[kind]} (${routes.length})</summary>${routes.map(renderRoute).join("")}</details>`;
  });
  return [
    renderBosses(d),
    d.notes.length ? `<ul class="route-plan-notes">${d.notes.map(n => `<li>${esc(n)}</li>`).join("")}</ul>` : "",
    d.queue.length ? groups.join("") : message("No unclaimed routes for these bosses."),
    renderTrades(d.trades), renderUnlocks(d.unlocks), renderOther(d),
  ].join("");
}

function renderBosses(d) {
  const rows = d.bosses.map(b => `<li><strong>${esc(b.boss)}</strong> (cap Lv ${esc(b.level_cap)}):
    ${b.without_safe_answer.length ? `no safe answer to ${names(b.without_safe_answer)}` : "every mon has a safe answer"}</li>`);
  const left = d.excluded_over_cap.length
    ? `<p>Not counted, over the level cap: ${names(d.excluded_over_cap.map(m => m.species))}</p>` : "";
  return `<ul class="route-plan-bosses">${rows.join("")}</ul>${left}`;
}

function renderRoute(r) {
  const score = r.best_method ? `<span class="route-plan-score" title="Expected help, 0 to 100">${esc(r.expected)}</span>` : "";
  return `<article class="route-plan-card route-plan-${esc(r.advice)}">
    <h4>${esc(r.route)} ${score}</h4>
    <ul>${r.reasons.map(t => `<li>${esc(t)}</li>`).join("")}</ul>
    <details><summary>Encounters</summary>${r.options.map(renderOption).join("")}${renderEffects(r)}</details>
  </article>`;
}

function renderOption(o) {
  const when = o.available ? "" : o.unlocks_before ? ` · opens before ${esc(o.unlocks_before)}` : " · unlock point unknown";
  const rates = o.choice ? "" : o.rates_known ? (o.rates_vary ? " · average over its floors or times of day" : "") : " · rates missing, equal odds assumed";
  return `<div class="route-plan-option">
    <strong>${esc(o.label)}</strong>${when}${rates}
    ${o.location ? `<div>${esc(o.location)}</div>` : ""}
    <ul>${o.species.map(s => renderSpecies(s, o.choice)).join("")}</ul>
    ${o.note ? `<div class="route-plan-note">${esc(o.note)}</div>` : ""}
  </div>`;
}

function renderSpecies(s, choice) {
  const facts = [];
  if (s.duped) facts.push("dupe");
  else if (!choice) facts.push(percent(s.chance));
  if (!s.duped && s.score != null) facts.push(`help ${s.score}`);
  if (s.how) facts.push(`${s.becomes} via ${s.how}`);
  return `<li class="${s.duped ? "route-plan-duped" : ""}">
    <img class="sprite" loading="lazy" src="${esc(spriteUrl(s.sprite))}" alt="">
    ${esc(s.species)} <span>${esc(facts.join(" · "))}</span></li>`;
}

function renderEffects(r) {
  if (!r.dupes_effects.length) return "";
  return `<strong>Effect on other routes</strong><ul>${r.dupes_effects.map(e => {
    const odds = e.wanted && e.wanted_after !== e.wanted_before
      ? ` (${esc(e.wanted)} ${percent(e.wanted_before)} → ${percent(e.wanted_after)})` : "";
    return `<li>If you get ${esc(e.if_catch)}: ${esc(e.route)} ${esc(e.before)} → ${esc(e.after)}${odds}</li>`;
  }).join("")}</ul>`;
}

function renderTrades(trades) {
  if (!trades.length) return "";
  return `<details class="route-plan-group"><summary>In-game trades (do not use up an encounter)</summary>
    <ul>${trades.map(t => {
      const give = !t.give ? "given Pokemon not in the data"
        : t.have_give ? `you have ${t.give}`
          : `needs ${t.give}${t.give_found_on.length ? ` (${t.give_found_on.join(", ")})` : ""}`;
      const when = t.available ? "" : t.unlocks_before ? ` · opens before ${t.unlocks_before}` : " · unlock point unknown";
      const help = t.score == null ? "" : ` · help ${t.score}`;
      return `<li><img class="sprite" loading="lazy" src="${esc(spriteUrl(t.sprite))}" alt="">
        <strong>${esc(t.receive)}</strong> ${esc(give + when + help + (t.duped ? " · dupe" : ""))}
        <div>${esc(t.location)}</div></li>`;
    }).join("")}</ul></details>`;
}

function renderUnlocks(unlocks) {
  if (!unlocks.length) return "";
  return `<details class="route-plan-group"><summary>Water and special encounters</summary>
    <ul>${unlocks.map(u => `<li><strong>${esc(u.label)}</strong>
      ${u.available ? "available" : u.unlocks_before ? `opens before ${esc(u.unlocks_before)}` : "unlock point unknown"}:
      ${names(u.open_routes)}</li>`).join("")}</ul></details>`;
}

function renderOther(d) {
  const rows = [
    ...d.random_gifts.map(g => `<li><strong>${esc(g.name)}</strong>, ${esc(g.location)}. ${esc(g.note)}</li>`),
    ...d.unranked_statics.map(s => `<li>${esc(s.species)}, ${esc(s.route)}: unlock point not in the data</li>`),
  ];
  if (d.unranked_areas.length) rows.push(`<li>Areas without an unlock point: ${names(d.unranked_areas)}</li>`);
  return rows.length ? `<details class="route-plan-group"><summary>Not ranked</summary><ul>${rows.join("")}</ul></details>` : "";
}
