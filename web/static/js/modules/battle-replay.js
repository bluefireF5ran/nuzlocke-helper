/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Battle Replay / Step-Through
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { speciesNameToSprite, hpClass, formatAction } from "./utils.js";

let _replayState = null;

export function initBattleReplay(plan) {
  if (!plan || !plan.steps || plan.steps.length === 0) return null;

  _replayState = {
    steps: plan.steps,
    currentStep: 0,
    playerHP: 100,
    bossHP: 100,
    log: [],
  };

  return _replayState;
}

export function renderReplayUI(container, plan) {
  const replay = initBattleReplay(plan);
  if (!replay) return;

  container.innerHTML = "";
  container.style.display = "";

  // Controls
  const controls = document.createElement("div");
  controls.className = "replay-controls";
  controls.innerHTML = `
    <button id="replay-prev" disabled>◀ Prev</button>
    <button id="replay-next">Next ▶</button>
    <button id="replay-reset">↺ Reset</button>
    <span class="replay-step-label">Step <span id="replay-step-num">0</span>/${replay.steps.length}</span>`;
  container.append(controls);

  // Battle field
  const field = document.createElement("div");
  field.className = "replay-field";
  field.innerHTML = `
    <div class="replay-mon" id="replay-player">
      <img id="replay-player-img" src="" alt="" loading="lazy">
      <div class="replay-mon-name" id="replay-player-name">—</div>
      <div class="replay-hp-bar"><div class="replay-hp-fill" id="replay-player-hp" style="width:100%;background:#2ecc71"></div></div>
      <div class="replay-hp-text" id="replay-player-hp-text">100%</div>
    </div>
    <div class="replay-vs">VS</div>
    <div class="replay-mon" id="replay-boss">
      <img id="replay-boss-img" src="" alt="" loading="lazy">
      <div class="replay-mon-name" id="replay-boss-name">—</div>
      <div class="replay-hp-bar"><div class="replay-hp-fill" id="replay-boss-hp" style="width:100%;background:#2ecc71"></div></div>
      <div class="replay-hp-text" id="replay-boss-hp-text">100%</div>
    </div>`;
  container.append(field);

  // Log
  const log = document.createElement("div");
  log.className = "replay-log";
  log.id = "replay-log";
  container.append(log);

  // Set initial mon info
  if (plan.player_mon) {
    const sp = speciesNameToSprite(plan.player_mon);
    $("#replay-player-img").src = `/sprites/pokemon/firered-leafgreen/normal/${sp}.png`;
    $("#replay-player-name").textContent = plan.player_mon;
  }
  if (plan.boss_mon) {
    const sp = speciesNameToSprite(plan.boss_mon);
    $("#replay-boss-img").src = `/sprites/pokemon/firered-leafgreen/normal/${sp}.png`;
    $("#replay-boss-name").textContent = plan.boss_mon;
  }

  // Wire controls
  controls.querySelector("#replay-next").addEventListener("click", () => replayStep(1));
  controls.querySelector("#replay-prev").addEventListener("click", () => replayStep(-1));
  controls.querySelector("#replay-reset").addEventListener("click", () => replayReset());
}

function replayStep(dir) {
  if (!_replayState) return;
  const next = _replayState.currentStep + dir;
  if (next < 0 || next >= _replayState.steps.length) return;

  _replayState.currentStep = next;
  const step = _replayState.steps[next];

  // Update HP estimates from damage info
  if (step.damage_min !== undefined) {
    // Approximate HP change
    const dmgPct = Math.max(0, Math.min(100, step.damage_min));
    _replayState.bossHP = Math.max(0, _replayState.bossHP - dmgPct / 3);
  }
  if (step.boss_damage_min !== undefined) {
    const dmgPct = Math.max(0, Math.min(100, step.boss_damage_min));
    _replayState.playerHP = Math.max(0, _replayState.playerHP - dmgPct / 3);
  }

  updateReplayDisplay();
  addReplayLogEntry(step);
}

function replayReset() {
  if (!_replayState) return;
  _replayState.currentStep = 0;
  _replayState.playerHP = 100;
  _replayState.bossHP = 100;
  _replayState.log = [];
  const logEl = $("#replay-log");
  if (logEl) logEl.innerHTML = "";
  updateReplayDisplay();
}

function updateReplayDisplay() {
  if (!_replayState) return;
  const pHP = Math.round(_replayState.playerHP);
  const bHP = Math.round(_replayState.bossHP);

  const pBar = $("#replay-player-hp");
  const bBar = $("#replay-boss-hp");
  if (pBar) {
    pBar.style.width = pHP + "%";
    pBar.style.background = hpClass(pHP) === "hp-red" ? "#e74c3c" : hpClass(pHP) === "hp-yellow" ? "#f39c12" : "#2ecc71";
  }
  if (bBar) {
    bBar.style.width = bHP + "%";
    bBar.style.background = hpClass(bHP) === "hp-red" ? "#e74c3c" : hpClass(bHP) === "hp-yellow" ? "#f39c12" : "#2ecc71";
  }

  const pText = $("#replay-player-hp-text");
  const bText = $("#replay-boss-hp-text");
  if (pText) pText.textContent = pHP + "%";
  if (bText) bText.textContent = bHP + "%";

  const stepNum = $("#replay-step-num");
  if (stepNum) stepNum.textContent = _replayState.currentStep + 1;

  const prevBtn = document.getElementById("replay-prev");
  const nextBtn = document.getElementById("replay-next");
  if (prevBtn) prevBtn.disabled = _replayState.currentStep <= 0;
  if (nextBtn) nextBtn.disabled = _replayState.currentStep >= _replayState.steps.length - 1;
}

function addReplayLogEntry(step) {
  const logEl = $("#replay-log");
  if (!logEl) return;
  const entry = document.createElement("div");
  let cls = "replay-log-entry";
  const action = step.action || step.move || "Unknown action";
  let text = `Step ${_replayState.currentStep + 1}: ${formatAction(action)}`;
  if (step.effectiveness === "super") { text += " — Super effective!"; cls += " effective"; }
  if (step.effectiveness === "not very") { text += " — Not very effective…"; cls += " not-effective"; }
  if (step.is_crit) { text += " — Critical hit!"; cls += " crit"; }
  if (step.damage_min) text += ` (${step.damage_min}${step.damage_max ? "-" + step.damage_max : ""}%)`;
  entry.className = cls;
  entry.textContent = text;
  logEl.append(entry);
  logEl.scrollTop = logEl.scrollHeight;
}
