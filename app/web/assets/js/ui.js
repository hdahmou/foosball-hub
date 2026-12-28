import { $, $$, escapeHtml } from "./dom.js";
import { eloLeague } from "./utils.js";

export function leagueBadge(value, extraClass = "") {
  const league = eloLeague(value);
  if (!league) return "";
  const classes = ["league-badge", `league-${league.key}`, extraClass].filter(Boolean).join(" ");
  return `<span class="${escapeHtml(classes)}" title="${escapeHtml(`${league.label} league`)}">${escapeHtml(league.label)}</span>`;
}

export function afterNextPaint(callback, frames = 2) {
  let remaining = Math.max(1, frames);
  const tick = () => {
    remaining -= 1;
    if (remaining <= 0) callback();
    else requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

export function setBusy(button, busy, busyLabel = "Working…") {
  if (!button) return;
  if (busy) {
    if (!button.dataset.idleLabel) button.dataset.idleLabel = button.textContent || "";
    button.dataset.busy = "true";
    button.setAttribute("aria-busy", "true");
    button.disabled = true;
    button.textContent = busyLabel;
  } else {
    button.dataset.busy = "false";
    button.removeAttribute("aria-busy");
    button.disabled = false;
    if (button.dataset.idleLabel) button.textContent = button.dataset.idleLabel;
    delete button.dataset.idleLabel;
  }
}

export function toast(message, type = "info", timeout = 4200) {
  const stack = $("#toastStack");
  if (!stack || !message) return;
  const item = document.createElement("div");
  item.className = `toast ${type}`;
  item.textContent = message;
  stack.appendChild(item);
  window.setTimeout(() => {
    item.style.opacity = "0";
    item.style.transform = "translateY(8px)";
    window.setTimeout(() => item.remove(), 180);
  }, timeout);
}

export function refreshFocusableState() {
  $$('[disabled]').forEach((element) => element.setAttribute('aria-disabled', 'true'));
  $$('button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled])')
    .forEach((element) => element.removeAttribute('aria-disabled'));
}
