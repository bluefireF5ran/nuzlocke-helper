/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Death Recovery
   What a lost Pokemon leaves uncovered and who can cover it.
   ═══════════════════════════════════════════════════════════════════ */

import { $, esc, spriteUrl } from "./utils.js";
import { api } from "./api.js";

let _requestId = 0; // Only the latest request may paint

function badges(types) {
  return (types || []).map(t =>
    `<span class="type-badge type-${esc(t)}">${esc(t)}</span>`).join(" ");
}

function message(text) {
  return `<div class="recovery-empty">${esc(text)}</div>`;
}

/** Fill the selector. `preferred` is an option value such as "grave:0". */
export async function loadRecovery(preferred) {
  const select = $("#recovery-select");
  const box = $("#recovery-result");
  if (!select || !box) return;
  if (!select.dataset.wired) {
    select.dataset.wired = "1";
    select.addEventListener("change", () => analyze(select.value));
  }

  const wanted = preferred || select.value;
  let data;
  try {
    data = await api("/api/recovery/options");
  } catch {
    box.innerHTML = message("Could not reach the server.");
    return;
  }
  if (data.error) {
    box.innerHTML = message(data.error);
    return;
  }

  select.replaceChildren(new Option("Choose a Pokemon…", ""));
  const addGroup = (label, rows, toOption) => {
    if (!rows.length) return;
    const group = document.createElement("optgroup");
    group.label = label;
    rows.forEach(r => group.append(toOption(r)));
    select.append(group);
  };
  addGroup("Graveyard", [...data.graveyard].reverse(), g => new Option(
    `${g.species}${g.level ? ` (Lv ${g.level})` : ""}${g.cause ? ` — ${g.cause}` : ""}`,
    `grave:${g.grave}`));
  const living = m => {
    const query = new URLSearchParams({ species: m.species });
    if (m.level != null) query.set("level", m.level);
    if (m.pid) query.set("pid", m.pid);
    return new Option(`${m.species} (Lv ${m.level})`, `mon:${query}`);
  };
  addGroup("What if I lose… (party)", data.alive.filter(m => m.location === "party"), living);
  addGroup("What if I lose… (box)", data.alive.filter(m => m.location === "box"), living);

  // Open on the last death; a removed option falls back to the placeholder
  select.value = wanted || (data.graveyard.length ? `grave:${data.graveyard.length - 1}` : "");
  if (select.selectedIndex < 0) select.value = "";
  await analyze(select.value);
}

async function analyze(choice) {
  const box = $("#recovery-result");
  const id = ++_requestId;
  if (!choice) {
    box.innerHTML = message("Pick a dead Pokemon, or a living one to see how much losing it would hurt.");
    return;
  }
  box.innerHTML = message("Analysing…");
  const split = choice.indexOf(":");
  const query = choice.slice(0, split) === "grave"
    ? new URLSearchParams({ grave: choice.slice(split + 1) })
    : choice.slice(split + 1);
  let data;
  try {
    data = await api(`/api/recovery?${query}`);
  } catch {
    data = { error: "Could not reach the server." };
  }
  if (id !== _requestId) return;
  box.innerHTML = data.error ? message(data.error) : render(data);
}

function render(d) {
  return [
    renderHeader(d), renderPlan(d), renderGap(d), renderBosses(d),
    renderCandidates("From the box", d.box, "No living mon in the box."),
    renderCandidates("Catch a replacement", d.wild, "No open route with a new species."),
    renderCandidates("Party members that can share the job", d.party_cover, "The party is empty."),
    `<ul class="recovery-notes">${d.notes.map(n => `<li>${esc(n)}</li>`).join("")}</ul>`,
  ].join("");
}

function section(title, body) {
  return `<section class="recovery-section"><h3>${esc(title)}</h3>${body}</section>`;
}

function renderHeader(d) {
  const verb = d.mode === "graveyard" ? "Lost" : "If you lose";
  const evo = d.dead.projected !== d.dead.species ? ` → ${esc(d.dead.projected)}` : "";
  return `<div class="recovery-header">
    <img class="sprite" src="${esc(spriteUrl(d.dead.sprite))}" alt="">
    <div>
      <strong>${verb} ${esc(d.dead.species)}</strong> Lv ${esc(d.dead.level)}${evo} ${badges(d.dead.types)}
      <div class="recovery-sub">Next boss: ${esc(d.next_boss)} (cap Lv ${esc(d.level_cap)})
        · Left in party: ${d.team_after.map(esc).join(", ") || "nobody"}</div>
    </div>
  </div>`;
}

function renderPlan(d) {
  if (!d.plan.length) return "";
  return section("Recovery plan", `<ol class="recovery-plan">${d.plan.map(s =>
    `<li class="recovery-step recovery-step-${esc(s.kind)}">${esc(s.text)}</li>`).join("")}</ol>`);
}

function renderGap(d) {
  const g = d.gap;
  const rows = [
    ...g.defensive.map(x => `<li>${badges([x.type])} ${x.was === "immune" ? "immunity" : "resistance"} lost:
      ${esc(x.threats)} upcoming boss mon${x.threats === 1 ? "" : "s"} use it</li>`),
    ...g.offensive.map(x => `<li>${badges([x.type])} was the only super-effective answer to
      ${x.examples.map(esc).join(", ")}</li>`),
  ];
  if (g.speed.no_longer_outsped.length) {
    rows.push(`<li>Speed ${esc(g.speed.dead)} lost (fastest left: ${esc(g.speed.fastest_left)}).
      No longer outspeeds ${g.speed.no_longer_outsped.slice(0, 5).map(esc).join(", ")}</li>`);
  }
  if (g.roles.lost.length) rows.push(`<li>Roles lost: ${g.roles.lost.map(esc).join(", ")}</li>`);
  return section("What is now missing", rows.length
    ? `<ul class="recovery-gap">${rows.join("")}</ul>`
    : message("The rest of the party still covers everything it did."));
}

function renderBosses(d) {
  return section("Upcoming bosses", `<table class="recovery-bosses">
    <thead><tr><th>Boss</th><th>Cap</th><th>Before</th><th>After</th><th>No 1v1 answer left for</th></tr></thead>
    <tbody>${d.bosses.map(b => `<tr class="${b.harder ? "recovery-harder" : ""}">
      <td>${esc(b.boss)}</td><td>${esc(b.level_cap)}</td>
      <td>${esc(b.before)}</td><td>${esc(b.after)}${b.harder ? " ▲ harder" : ""}</td>
      <td>${b.unanswered.map(u => esc(u.species)).join(", ") || "—"}</td></tr>`).join("")}</tbody>
  </table>`);
}

function renderCandidates(title, list, empty) {
  if (!list.length) return section(title, message(empty));
  return section(title, `<div class="recovery-list">${list.map(c => `
    <article class="recovery-card ${c.usable ? "" : "recovery-unusable"}">
      <img class="sprite" src="${esc(spriteUrl(c.sprite))}" alt="">
      <div class="recovery-card-body">
        <div><strong>${esc(c.species)}</strong>${c.level ? ` Lv ${esc(c.level)}` : ""}${
          c.becomes !== c.species ? ` → ${esc(c.becomes)}` : ""} ${badges(c.types)}
          <span class="recovery-score" title="0-100: fights won, gaps covered, effort">${esc(c.score)}</span></div>
        <div class="recovery-sub">${c.moves.map(esc).join(" · ") || "No useful moves"}${
          c.teach.length ? ` (teach ${c.teach.map(t => `${esc(t.tm)} ${esc(t.move)}`).join(", ")})` : ""}</div>
        <ul>${c.reasons.map(r => `<li>${esc(r)}</li>`).join("")}${
          c.warnings.map(w => `<li class="recovery-warning">⚠ ${esc(w)}</li>`).join("")}</ul>
      </div>
    </article>`).join("")}</div>`);
}
