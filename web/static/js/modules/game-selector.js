/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — Game Selector, Version Toggle, Theme, Reload
   ═══════════════════════════════════════════════════════════════════ */

import { $ } from "./utils.js";
import { api, showToast } from "./api.js";
import { state, resetAndReloadAll } from "./state.js";
import { showSuggestions } from "./suggestions.js";

// ── Game Selector ───────────────────────────────────────────────────────────

export async function loadGameSelector() {
  const data = await api("/api/games");
  const sel = $("#game-select");
  sel.innerHTML = "";
  (data.games || []).forEach(g => {
    const opt = document.createElement("option");
    opt.value = g.id;
    opt.textContent = g.name + (g.has_save ? "" : " (no save)");
    if (g.id === data.current) opt.selected = true;
    sel.append(opt);
  });
  // Show version toggle if the current game has paired versions
  const currentGame = (data.games || []).find(g => g.id === data.current);
  updateVersionToggle(currentGame, data.current_version);
  applyGameTheme(data.current);
}

// ── Version Toggle (FR/LG, HG/SS) ─────────────────────────────────────────────────

function updateVersionToggle(gameInfo, activeVersion) {
  const container = $("#version-toggle");
  if (!gameInfo || !gameInfo.versions || gameInfo.versions.length < 2) {
    container.style.display = "none";
    return;
  }
  container.style.display = "";
  container.innerHTML = "";
  gameInfo.versions.forEach(version => {
    const btn = document.createElement("button");
    btn.className = "version-btn" + (version.id === activeVersion ? " active" : "");
    btn.dataset.version = version.id;
    btn.textContent = version.label;
    container.append(btn);
  });
}

// ── Game Theme Colors ───────────────────────────────────────────────────────

export function applyGameTheme(gameId) {
  if (!gameId) return;
  // Normalize game ID for CSS attribute selector
  const themeId = gameId.split("_")[0].toLowerCase();
  document.documentElement.setAttribute("data-game", themeId);
}

// ── Init All Game-Selector Event Listeners ──────────────────────────────────

export function initGameSelectorEvents() {
  // Version toggle buttons
  $("#version-toggle").addEventListener("click", async (e) => {
    const btn = e.target.closest(".version-btn");
    if (!btn || btn.classList.contains("active")) return;
    document.querySelectorAll(".version-btn").forEach(b => b.classList.toggle("active", b === btn));
    await fetch("/api/set_version", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({version: btn.dataset.version}),
    });
    // Reset cached state so tabs refresh with new version data
    resetAndReloadAll();
  });

  // Game select dropdown
  $("#game-select").addEventListener("change", async () => {
    const gameId = $("#game-select").value;
    if (!gameId) return;
    $("#game-select").disabled = true;
    try {
      await fetch("/api/switch_game", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({game_id: gameId}),
      });
      // Reset all cached state and apply new game theme
      applyGameTheme(gameId);
      state.missingMons = [];
      resetAndReloadAll();
    } finally {
      $("#game-select").disabled = false;
      // Refresh version toggle for the new game
      const gamesData = await api("/api/games");
      const newGame = (gamesData.games || []).find(g => g.id === gameId);
      updateVersionToggle(newGame, gamesData.current_version);
    }
  });

  // Reload button
  $("#btn-reload").addEventListener("click", async () => {
    $("#btn-reload").disabled = true;
    $("#btn-reload").textContent = "⟳ Reloading...";
    try {
      const reload = await fetch("/api/reload", { method: "POST", cache: "no-store" }).then(r => r.json());
      showSuggestions(reload.suggestions);
      // Reset all loaded flags
      resetAndReloadAll();
      showToast("Save reloaded successfully", "success");
    } catch (err) {
      console.error("Reload failed:", err);
      showToast("Reload failed — check console", "error");
    } finally {
      $("#btn-reload").disabled = false;
      $("#btn-reload").innerHTML = "&#x21bb; Reload";
    }
  });

  // Export report button
  $("#btn-export").addEventListener("click", () => {
    window.open("/api/export_report", "_blank");
  });
}

// ── Theme Toggle ────────────────────────────────────────────────────────────

export function initTheme() {
  const KEY = "nuzlocke_theme";
  const btn = document.getElementById("theme-toggle");
  if (!btn) return;

  function apply(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    btn.textContent = theme === "light" ? "☀️" : "🌙";
    localStorage.setItem(KEY, theme);
  }

  // Restore saved preference
  const saved = localStorage.getItem(KEY);
  if (saved) apply(saved);

  btn.addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-theme");
    apply(current === "light" ? "dark" : "light");
  });
}

// ── Sprite Lazy Loading ─────────────────────────────────────────────────────

export function initLazyLoading() {
  // Use MutationObserver to add loading="lazy" to all new <img> elements
  const observer = new MutationObserver(mutations => {
    for (const mutation of mutations) {
      for (const node of mutation.addedNodes) {
        if (node.nodeType !== 1) continue;
        // Check the node itself
        if (node.tagName === "IMG" && !node.hasAttribute("loading")) {
          node.setAttribute("loading", "lazy");
        }
        // Check descendants
        node.querySelectorAll && node.querySelectorAll("img:not([loading])").forEach(img => {
          img.setAttribute("loading", "lazy");
        });
      }
    }
  });
  observer.observe(document.body, { childList: true, subtree: true });
}
