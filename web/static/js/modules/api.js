/* ═══════════════════════════════════════════════════════════════════
   Nuzlocke Helper — API Helpers & Toast Notifications
   ═══════════════════════════════════════════════════════════════════ */

async function api(path, opts) {
  const res = await fetch(path, { cache: "no-store", ...opts });
  return res.json();
}

async function safeApi(path, opts) {
  try {
    const data = await api(path, opts);
    if (data.error) {
      showToast(data.error || "Unknown API error", "error");
      return null;
    }
    return data;
  } catch (err) {
    console.error(`API error [${path}]:`, err);
    showToast(`Network error: ${err.message}`, "error");
    return null;
  }
}

// ── Toast Notification System ────────────────────────────────────────────────

function showToast(message, type = "info", sticky = false) {
  const container = document.getElementById("toast-container");
  if (!container) return;
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.textContent = message;
  toast.addEventListener("click", () => dismissToast(toast));
  container.append(toast);
  // Auto-dismiss after 3 seconds; sticky ones wait for a click
  if (!sticky) setTimeout(() => dismissToast(toast), 3000);
}

function dismissToast(toast) {
  if (!toast || toast.classList.contains("dismissing")) return;
  toast.classList.add("dismissing");
  toast.addEventListener("animationend", () => toast.remove());
}

export { api, safeApi, showToast, dismissToast };
