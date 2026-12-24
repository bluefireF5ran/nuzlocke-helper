/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Run Viability & Past Runs
   ═══════════════════════════════════════════════════════════════════ */

import { $, esc } from "./utils.js";
import { api, showToast } from "./api.js";

const LEVEL_CLS = { easy: "prep-safe", medium: "prep-risky", hard: "prep-risky", deadly: "prep-bad" };
const STATUS = {
  healthy: ["Healthy", "prep-safe"], caution: ["Caution", "prep-risky"], danger: ["In danger", "prep-bad"],
};

let requestId = 0;

const tag = (text, cls) => `<span class="prep-tag ${cls}">${esc(text)}</span>`;
const level = d => tag(d, LEVEL_CLS[d] || "prep-bad");

function bossRow(b) {
  const problems = [
    b.unanswered.length ? `no answer: ${b.unanswered.join(", ")}` : "",
    b.worn.length ? `nobody left for: ${b.worn.join(", ")}` : "",
  ].filter(Boolean).join("; ");
  return `<tr title="Best team: ${esc(b.team.join(", "))}"><td>${esc(b.boss)}
    <div class="text-dim">${esc(problems)}</div></td>
    <td>${esc(b.level_cap)}</td><td>${level(b.difficulty)}</td></tr>`;
}

function worstCase(w) {
  if (!w) return "";
  const list = w.harder.filter(h => h.before !== h.after).slice(0, 5).map(h => `<li>${esc(h.boss)}: ${level(h.before)} → ${level(h.after)}</li>`);
  return `<h3>If you lose ${esc(w.lost)} at ${esc(w.boss)}</h3>
    <p class="prep-note">${w.holds
      ? "No later fight becomes deadly because of it."
      : "At least one later fight becomes deadly. Have a replacement ready first."}</p>
    ${list.length ? `<ul class="prep-list">${list.join("")}</ul>` : ""}`;
}

function render(d) {
  const [name, cls] = STATUS[d.status] || STATUS.caution;
  const parts = Object.entries(d.health.parts).map(([k, v]) => `${esc(k)} ${esc(v)}`).join(" · ");
  const s = d.stats;
  const rows = d.bosses.map(bossRow);
  return `<p>${tag(`${d.health.total}/100`, cls)} <strong>${name}</strong></p>
    <p class="prep-note">${esc(d.summary)}</p>
    <p class="text-dim prep-foot">${parts}</p>
    <p class="prep-note">Deaths: ${esc(s.deaths)} · ${esc(s.usable_now)} usable now ·
      ${esc(s.encounters_left)} encounters left · ${esc(s.bosses_left)} bosses left</p>
    ${d.spikes.length ? `<p class="prep-warning">Hard fights coming: ${esc(d.spikes.join(", "))}</p>` : ""}
    <table class="prep-table"><thead><tr><th>Boss</th><th>Cap</th><th>Fight</th></tr></thead>
      <tbody>${rows.slice(0, 5).join("")}</tbody></table>
    ${rows.length > 5 ? `<details><summary>${rows.length - 5} more bosses</summary>
      <table class="prep-table"><tbody>${rows.slice(5).join("")}</tbody></table></details>` : ""}
    ${worstCase(d.worst_case)}
    <p class="text-dim prep-foot">${d.notes.map(esc).join(" ")}</p>`;
}

function renderRuns(runs) {
  const box = $("#past-runs-list");
  if (!runs.length) {
    box.innerHTML = '<p class="text-dim">No runs archived for this game.</p>';
    return;
  }
  box.innerHTML = `<div class="prep-table-wrap"><table class="prep-table">
    <thead><tr><th>Date</th><th>Result</th><th>Badges</th><th>Deaths</th><th>Reached</th></tr></thead>
    <tbody>${[...runs].reverse().map(r => `<tr title="${esc((r.team || []).join(", "))}">
      <td>${esc(r.date)}</td><td>${esc(r.outcome)}<div class="text-dim">${esc(r.note)}</div></td>
      <td>${esc(r.badges)}</td><td>${esc(r.deaths)}</td><td>${esc(r.next_boss || "the end")}</td></tr>`).join("")}
    </tbody></table></div>`;
}

async function archiveRun() {
  const outcome = $("#past-runs-outcome").value;
  if (!confirm(`Save the current run to the archive as "${outcome}"? The run itself is not changed.`)) return;
  const data = await api("/api/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ outcome, note: $("#past-runs-note").value.trim() }),
  });
  if (data.error) {
    showToast(data.error, "error");
    return;
  }
  $("#past-runs-note").value = "";
  renderRuns(data.runs);
  showToast("Run archived", "success");
}

export async function loadViability() {
  const box = $("#viability-result");
  const id = ++requestId;
  const button = $("#btn-archive-run");
  if (!button.dataset.wired) {
    button.dataset.wired = "1";
    button.addEventListener("click", archiveRun);
  }
  box.innerHTML = '<p class="text-dim">Checking every boss that is left…</p>';
  const [report, past] = await Promise.all([
    api("/api/viability").catch(err => ({ error: err.message })),
    api("/api/runs").catch(err => ({ error: err.message })),
  ]);
  if (id !== requestId) return;
  box.innerHTML = report.error ? `<p class="text-dim">${esc(report.error)}</p>` : render(report);
  if (past.error) $("#past-runs-list").innerHTML = `<p class="prep-warning">${esc(past.error)}</p>`;
  else renderRuns(past.runs);
}
