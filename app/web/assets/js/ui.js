import { $, escapeHtml } from "./dom.js";

export function setBusy(button, busy, busyLabel = "Working…") {
  if (!button) return;
  if (busy) {
    if (!button.dataset.idleLabel) button.dataset.idleLabel = button.innerHTML;
    button.dataset.busy = "true";
    button.setAttribute("aria-busy", "true");
    button.disabled = true;
    button.innerHTML = `<span>${escapeHtml(busyLabel)}</span>`;
  } else {
    button.dataset.busy = "false";
    button.removeAttribute("aria-busy");
    button.disabled = false;
    if (button.dataset.idleLabel) button.innerHTML = button.dataset.idleLabel;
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

// A page while it loads: nothing at first, words only when it takes longer.
export function pageLoading(root, text = "Loading") {
  root.innerHTML = `<p class="wait" role="status">${escapeHtml(text)}</p>`;
}

export function pageError(root, error, retry) {
  root.innerHTML = `<section class="empty"><h2>This page could not load</h2><p>${escapeHtml(error?.message || "Check your internet connection")}</p><button type="button" class="btn" data-tone="secondary"><span>Try again</span></button></section>`;
  root.querySelector("button").addEventListener("click", retry);
}

// Turns the formulas in this part of the page into real ones
export function typesetMath(root) {
  const mathJax = window.MathJax;
  if (!mathJax?.typesetPromise) return;
  mathJax.typesetPromise(root ? [root] : undefined).catch(() => {});
}
