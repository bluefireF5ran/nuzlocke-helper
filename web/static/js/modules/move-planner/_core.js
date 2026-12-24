/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — What-If Move Planner
   Preview how teaching a move changes boss matchups before committing.
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "../utils.js";
import { spriteUrl, speciesNameToSprite } from "../utils.js";
import { api, showToast } from "../api.js";
import { state } from "../state.js";
import { TYPE_COLORS } from "../config.js";

// ── State ────────────────────────────────────────────────────────────────────
let _partyMoves = null; // cached learnable moves per species

// ── Main Loader ──────────────────────────────────────────────────────────────

export async function loadMovePlanner() {
  const container = $("#move-planner-content");
  if (!container) return;

  // Fetch party data to build species selector
  let party = [];
  try {
    const dashData = await api("/api/dashboard");
    if (dashData && !dashData.error && dashData.party) {
      party = dashData.party.filter(m => !m.is_egg);
    }
  } catch (e) {
    container.innerHTML = `<p class="text-dim">Error loading party: ${e.message}</p>`;
    return;
  }
  if (!party.length) {
    container.innerHTML = '<p class="text-dim">No party data available.</p>';
    return;
  }

  // Build UI
  container.innerHTML = "";

  // Species selector row
  const selectorRow = document.createElement("div");
  selectorRow.className = "planner-selector-row";

  const speciesSelect = document.createElement("select");
  speciesSelect.className = "filter-select planner-species-select";
  speciesSelect.innerHTML = '<option value="">— Select Pokémon —</option>';
  party.forEach(m => {
    const opt = document.createElement("option");
    opt.value = m.species;
    opt.textContent = m.species;
    speciesSelect.append(opt);
  });
  selectorRow.append(speciesSelect);

  const spriteImg = document.createElement("img");
  spriteImg.className = "planner-sprite";
  spriteImg.style.display = "none";
  selectorRow.append(spriteImg);

  const currentMovesEl = document.createElement("div");
  currentMovesEl.className = "planner-current-moves";
  selectorRow.append(currentMovesEl);

  container.append(selectorRow);

  // Move list section
  const moveSection = document.createElement("div");
  moveSection.className = "planner-move-section";
  moveSection.style.display = "none";
  container.append(moveSection);

  // Analysis panel
  const analysisPanel = document.createElement("div");
  analysisPanel.className = "planner-analysis";
  analysisPanel.style.display = "none";
  container.append(analysisPanel);

  // Species change handler
  speciesSelect.addEventListener("change", async () => {
    const species = speciesSelect.value;
    if (!species) {
      moveSection.style.display = "none";
      analysisPanel.style.display = "none";
      spriteImg.style.display = "none";
      currentMovesEl.innerHTML = "";
      return;
    }

    spriteImg.src = spriteUrl(speciesNameToSprite(species) + ".png");
    spriteImg.style.display = "";
    spriteImg.onerror = () => { spriteImg.style.display = "none"; };

    // Show current moves
    const mon = party.find(m => m.species === species);
    const moves = (mon?.moves || []).map(mv => mv.split(" (")[0].trim());
    currentMovesEl.innerHTML = "";
    if (moves.length) {
      const label = document.createElement("span");
      label.className = "planner-moves-label";
      label.textContent = "Current:";
      currentMovesEl.append(label);
      moves.forEach(mv => {
        const pill = createMovePill(mv);
        pill.classList.add("current");
        currentMovesEl.append(pill);
      });
    }

    // Load learnable moves
    moveSection.style.display = "";
    moveSection.innerHTML = '<div class="loading-indicator"><div class="loading-spinner"></div>Loading moves...</div>';
    analysisPanel.style.display = "none";

    try {
      const data = await api(`/api/learnable_moves?species=${encodeURIComponent(species)}`);
      renderMoveList(moveSection, data, analysisPanel);
    } catch (e) {
      moveSection.innerHTML = `<p class="text-dim">Error loading moves: ${e.message}</p>`;
    }
  });
}

// ── Move List Rendering ──────────────────────────────────────────────────────

function renderMoveList(container, data, analysisPanel) {
  container.innerHTML = "";

  const groups = [
    { key: "tm", label: "TM Moves", icon: "💿", items: data.tm || [] },
    { key: "tutor", label: "Tutor Moves", icon: "📖", items: data.tutor || [] },
    { key: "levelup", label: "Level-Up Moves", icon: "⬆️", items: data.levelup || [] },
  ];

  let hasAny = false;
  for (const group of groups) {
    if (!group.items.length) continue;
    hasAny = true;

    const header = document.createElement("div");
    header.className = "planner-group-header";
    header.textContent = `${group.icon} ${group.label} (${group.items.length})`;
    container.append(header);

    const grid = document.createElement("div");
    grid.className = "planner-move-grid";

    group.items.forEach(move => {
      const card = document.createElement("div");
      card.className = "planner-move-card";
      if (move.used) card.classList.add("used");

      const typeColor = TYPE_COLORS[move.type] || "#888";
      const powerText = move.power > 0 ? `${move.power}bp` : "Status";
      const catIcon = move.category === "Physical" ? "⚔" : move.category === "Special" ? "✦" : "○";

      let badges = "";
      if (move.source === "tm") {
        if (move.renewable) badges += '<span class="planner-badge renewable">♻ Renewable</span>';
        else if (move.used) badges += '<span class="planner-badge used-badge">Used</span>';
        else badges += '<span class="planner-badge single-use">1× Use</span>';
      }
      if (move.source === "tutor" && move.one_time) {
        badges += '<span class="planner-badge single-use">1× Use</span>';
      }

      card.innerHTML = `
        <div class="planner-move-header">
          <span class="planner-move-name">${move.move}</span>
          <span class="planner-move-type" style="color:${typeColor}">${move.type}</span>
        </div>
        <div class="planner-move-meta">
          <span>${catIcon} ${powerText}</span>
          ${move.level ? `<span>Lv${move.level}</span>` : ""}
          ${badges}
        </div>
        ${move.location ? `<div class="planner-move-loc">📍 ${move.location}</div>` : ""}
      `;

      card.addEventListener("click", () => {
        // Highlight selected
        grid.querySelectorAll(".planner-move-card").forEach(c => c.classList.remove("selected"));
        card.classList.add("selected");
        // Run analysis
        runAnalysis(data.species, move.move, analysisPanel);
      });

      grid.append(card);
    });

    container.append(grid);
  }

  if (!hasAny) {
    container.innerHTML = '<p class="text-dim">No learnable moves found.</p>';
  }
}

// ── Analysis ─────────────────────────────────────────────────────────────────

async function runAnalysis(species, move, panel) {
  panel.style.display = "";
  panel.innerHTML = '<div class="loading-indicator"><div class="loading-spinner"></div>Analyzing matchup impact...</div>';

  try {
    const data = await api(`/api/what_if_move?species=${encodeURIComponent(species)}&move=${encodeURIComponent(move)}`);
    renderAnalysis(panel, data);
  } catch (e) {
    panel.innerHTML = `<p class="text-dim">Error: ${e.message}</p>`;
  }
}

function renderAnalysis(panel, data) {
  panel.innerHTML = "";

  // Recommendation badge
  const rec = document.createElement("div");
  const recClass = data.recommendation === "TEACH" ? "rec-teach"
    : data.recommendation === "CONSIDER" ? "rec-consider" : "rec-skip";
  rec.className = `planner-recommendation ${recClass}`;
  rec.innerHTML = `
    <span class="rec-label">${data.recommendation}</span>
    <span class="rec-reason">${data.reason}</span>
  `;
  panel.append(rec);

  // Move info
  const moveInfo = document.createElement("div");
  moveInfo.className = "planner-move-info";
  const typeColor = TYPE_COLORS[data.move_type] || "#888";
  const stabBadge = data.stab ? '<span class="planner-badge stab">STAB</span>' : "";
  moveInfo.innerHTML = `
    <strong>${data.new_move}</strong>
    <span style="color:${typeColor}">${data.move_type}</span>
    ${data.move_power > 0 ? `<span>${data.move_power}bp</span>` : '<span>Status</span>'}
    <span>${data.move_category}</span>
    ${stabBadge}
    ${data.tm_status ? `<span class="planner-badge ${data.tm_status === 'renewable' ? 'renewable' : 'single-use'}">${data.tm_status === 'renewable' ? '♻ Renewable' : '1× Use'}</span>` : ""}
    ${data.future_value_score != null ? `<span class="planner-badge fv-score">FV: ${data.future_value_score.toFixed(1)}</span>` : ""}
  `;
  panel.append(moveInfo);

  // Coverage change
  const cov = data.coverage_change;
  if (cov.new_types_hit.length) {
    const covEl = document.createElement("div");
    covEl.className = "planner-coverage-change";
    covEl.innerHTML = `
      <div class="planner-section-title">🆕 New Super-Effective Coverage</div>
      <div class="planner-type-pills">
        ${cov.new_types_hit.map(t => {
          const tc = TYPE_COLORS[t] || "#888";
          return `<span class="type-pill" style="border-color:${tc};color:${tc}">${t}</span>`;
        }).join("")}
      </div>
    `;
    panel.append(covEl);
  }

  // Boss matchup improvements
  if (data.bosses_improved && data.bosses_improved.length) {
    const bossSection = document.createElement("div");
    bossSection.className = "planner-boss-section";
    bossSection.innerHTML = `<div class="planner-section-title">⚔ vs ${data.boss_name || "Next Boss"}</div>`;

    data.bosses_improved.forEach(b => {
      const row = document.createElement("div");
      row.className = "planner-boss-row";
      const effClass = b.effectiveness >= 4 ? "eff-amazing" : b.effectiveness >= 2 ? "eff-se" : "eff-neutral";
      const impText = b.improvement > 0 ? `<span class="improvement positive">+${b.improvement}</span>` : "";
      row.innerHTML = `
        <img class="planner-boss-sprite" src="${spriteUrl(speciesNameToSprite(b.target) + '.png')}"
             alt="${b.target}" onerror="this.style.display='none'">
        <div class="planner-boss-info">
          <span class="planner-boss-name">${b.target}</span>
          <span class="planner-boss-types">${(b.target_types || []).join("/")}</span>
        </div>
        <span class="eff-badge ${effClass}">${b.effectiveness}×</span>
        <span class="planner-power">${b.power_score}</span>
        ${impText}
      `;
      bossSection.append(row);
    });
    panel.append(bossSection);
  }

  // Future bosses
  if (data.future_improved && data.future_improved.length) {
    const futureSection = document.createElement("div");
    futureSection.className = "planner-future-section";
    futureSection.innerHTML = `<div class="planner-section-title">🔮 Future Bosses</div>`;

    // Group by boss
    const byBoss = {};
    data.future_improved.forEach(f => {
      if (!byBoss[f.boss]) byBoss[f.boss] = [];
      byBoss[f.boss].push(f);
    });

    for (const [boss, targets] of Object.entries(byBoss)) {
      const row = document.createElement("div");
      row.className = "planner-future-row";
      row.innerHTML = `
        <span class="planner-future-boss">${boss}</span>
        <span class="planner-future-targets">
          ${targets.map(t => `${t.target} (${t.effectiveness}×)`).join(", ")}
        </span>
      `;
      futureSection.append(row);
    }
    panel.append(futureSection);
  }
}

// ── Helpers ──────────────────────────────────────────────────────────────────

function createMovePill(moveName) {
  const pill = document.createElement("span");
  pill.className = "move-pill planner-move-pill";
  pill.textContent = moveName;
  return pill;
}
