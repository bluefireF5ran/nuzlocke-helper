/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — DOM & Formatting Utilities
   ═══════════════════════════════════════════════════════════════════ */

import { paths } from "./config.js";

// ── DOM shortcuts ────────────────────────────────────────────────────────────

export function $(sel) { return document.querySelector(sel); }
export function $$(sel) { return document.querySelectorAll(sel); }

// ── Escaping ─────────────────────────────────────────────────────────────────
// Species, nicknames and notes come from the save or the user.

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, c => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// ── Sprite / Badge URLs ──────────────────────────────────────────────────────

export function spriteUrl(filename) {
  return paths.spriteBase + (filename || "substitute.png");
}

export function badgeUrl(name) {
  return paths.badgeBase + name + ".png";
}

// ── Type / HP / Stat helpers ─────────────────────────────────────────────────

export function typeBadges(types) {
  return (types || []).map(t =>
    `<span class="type-badge type-${t}">${t}</span>`
  ).join("");
}

export function hpClass(pct) {
  if (pct <= 0)  return "dead";
  if (pct < 40)  return "risky";
  return "safe";
}

export function formatAction(action) {
  if (action === "tag_chip")          return "Chip damage";
  if (action === "tag_finish")        return "Switch in & finish";
  if (action === "fight")             return "Fight";
  if (action === "switch")            return "Switch";
  if (action === "doubles_fight")     return "Doubles fight";
  if (action === "doubles_ko")        return "Doubles KO!";
  if (action === "doubles_fight (DEATH)") return "Doubles fight 💀";
  if (action === "fight (DEATH)")     return "Fight 💀";
  if (action === "fight (RISKY)")     return "Fight ⚠";
  if (action.startsWith("status_lead"))  return action.replace(/^status_lead /, "");
  if (action.startsWith("screen_lead"))  return action.replace(/^screen_lead /, "");
  if (action.startsWith("fight (after")) return action;
  if (action.startsWith("fight (with"))  return action;
  if (action.includes("Berry protects")) return "Fight 🫐";
  if (action.includes("para fish")) {
    const m = action.match(/(\d+)% para/);
    return m ? `Para Fish (${m[1]}%)` : "Para Fish";
  }
  return action;
}

export function statColor(val) {
  if (val >= 100) return "#2a9d8f";
  if (val >= 60)  return "#f4a261";
  return "#e63946";
}

// ── Species name → sprite filename ──────────────────────────────────────────

export function speciesNameToSprite(name) {
  const mapping = {
    "mr-mime": "mrmime", "mime-jr": "mimejr", "ho-oh": "hooh", "porygon-z": "porygonz",
    "nidoran-m": "nidoran",
  };
  name = name.split(" → ").pop();  // "Magikarp → Gyarados" shows the evolution
  name = name.toLowerCase().replace("♀", "-f").replace("♂", "-m").replace(/ /g, "-").replace(/[.'’]/g, "");
  return mapping[name] || name;
}

// ── Move type lookup ─────────────────────────────────────────────────────────

const _moveTypeCache = {};
export function getMoveType(moveName) {
  if (_moveTypeCache[moveName]) return _moveTypeCache[moveName];
  return "Normal";
}

// ── Skeleton loading helper ──────────────────────────────────────────────────

export function showSkeleton(container, count = 3) {
  container.innerHTML = "";
  for (let i = 0; i < count; i++) {
    const skel = document.createElement("div");
    skel.className = "skeleton skeleton-card";
    container.append(skel);
  }
}
