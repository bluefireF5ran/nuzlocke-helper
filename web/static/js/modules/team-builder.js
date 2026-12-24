/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Team Builder
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { speciesNameToSprite, typeBadges } from "./utils.js";
import { api, safeApi, showToast } from "./api.js";
import { TYPE_COLORS } from "./config.js";

let _tbParty = [];
let _tbPC = [];

export async function loadTeamBuilder() {
  const partyContainer = $("#team-builder-party");
  const pcSection = $("#team-builder-pc");
  const pcGrid = $("#team-builder-pc-grid");
  const covCard = $("#team-builder-coverage");
  const covGrid = $("#team-builder-cov-grid");
  const warnCard = $("#team-builder-warnings");
  const warnList = $("#team-builder-warn-list");

  partyContainer.innerHTML = "";
  pcGrid.innerHTML = "";
  covCard.style.display = "none";
  warnCard.style.display = "none";

  const data = await safeApi("/api/dashboard");
  if (!data) return;

  _tbParty = (data.party || []).filter(m => !m.dead).map(m => ({ ...m }));
  _tbPC = (data.pc || []).filter(m => !m.dead).map(m => ({ ...m }));

  renderTeamBuilderSlots(partyContainer);
  if (_tbPC.length > 0) {
    pcSection.style.display = "";
    renderTeamBuilderPC(pcGrid);
  }
  updateTeamBuilderCoverage();
}

function renderTeamBuilderSlots(container) {
  container.innerHTML = "";
  // Render 6 slots (party size max)
  for (let i = 0; i < 6; i++) {
    const mon = _tbParty[i];
    const slot = document.createElement("div");
    slot.className = "team-builder-slot " + (mon ? "filled" : "empty");
    if (mon) {
      const sp = speciesNameToSprite(mon.species || "?");
      const types = mon.types || [];
      slot.innerHTML = `
        <button class="team-builder-slot-remove" title="Remove">&times;</button>
        <img src="/sprites/pokemon/firered-leafgreen/normal/${sp}.png" alt="${mon.species}" loading="lazy"
             onerror="this.style.display='none'">
        <div class="team-builder-slot-name">${mon.species}</div>
        <div class="team-builder-slot-level">Lv.${mon.level || "?"}</div>
        <div class="team-builder-slot-types">${typeBadges(types)}</div>`;
      slot.querySelector(".team-builder-slot-remove").addEventListener("click", (e) => {
        e.stopPropagation();
        _tbParty.splice(i, 1);
        renderTeamBuilderSlots(container);
        updateTeamBuilderCoverage();
      });
    } else {
      slot.innerHTML = `<div style="color:var(--text-dim);font-size:24px">+</div><div style="font-size:11px;color:var(--text-dim)">Empty</div>`;
    }
    container.append(slot);
  }
}

function renderTeamBuilderPC(container) {
  container.innerHTML = "";
  for (const mon of _tbPC) {
    const el = document.createElement("div");
    el.className = "team-builder-pc-mon";
    const sp = speciesNameToSprite(mon.species || "?");
    el.innerHTML = `
      <img src="/sprites/pokemon/firered-leafgreen/normal/${sp}.png" alt="${mon.species}" loading="lazy"
           onerror="this.style.display='none'">
      <div>${mon.species}</div>
      <div style="color:var(--text-dim)">Lv.${mon.level || "?"}</div>`;
    el.addEventListener("click", () => {
      if (_tbParty.length >= 6) {
        showToast("Party is full (6/6)", "warning");
        return;
      }
      _tbParty.push(mon);
      renderTeamBuilderSlots($("#team-builder-party"));
      updateTeamBuilderCoverage();
    });
    container.append(el);
  }
}

async function updateTeamBuilderCoverage() {
  const covCard = $("#team-builder-coverage");
  const covGrid = $("#team-builder-cov-grid");
  const warnCard = $("#team-builder-warnings");
  const warnList = $("#team-builder-warn-list");

  if (_tbParty.length === 0) {
    covCard.style.display = "none";
    warnCard.style.display = "none";
    return;
  }

  try {
    const species = _tbParty.map(m => m.species).join(",");
    const data = await api(`/api/coverage?party=${encodeURIComponent(species)}`);
    covCard.style.display = "";

    // Render coverage grid
    covGrid.innerHTML = "";
    if (data.coverage) {
      const types = Object.keys(data.coverage);
      types.forEach(t => {
        const count = data.coverage[t];
        const el = document.createElement("div");
        el.className = "cov-cell";
        const color = TYPE_COLORS[t] || "#777";
        const pct = _tbParty.length > 0 ? Math.round((count / _tbParty.length) * 100) : 0;
        el.innerHTML = `<div class="cov-type" style="background:${color}">${t}</div>
          <div class="cov-count">${count}/${_tbParty.length}</div>
          <div class="cov-bar"><div class="cov-fill" style="width:${pct}%;background:${color}"></div></div>`;
        covGrid.append(el);
      });
    }

    // Coverage warnings
    if (data.warnings && data.warnings.length > 0) {
      warnCard.style.display = "";
      warnList.innerHTML = data.warnings.map(w => `<div class="cov-warning">${w}</div>`).join("");
    } else {
      warnCard.style.display = "none";
    }
  } catch (e) {
    // Graceful degradation — coverage is optional
    covCard.style.display = "none";
  }
}
