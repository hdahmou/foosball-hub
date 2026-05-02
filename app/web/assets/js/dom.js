export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

let lastFocusedBeforeModal = null;

export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

export function setText(selector, value) {
  const element = typeof selector === "string" ? $(selector) : selector;
  if (element) element.textContent = value;
}

export function showMessage(target, text, type = "info") {
  const element = typeof target === "string" ? $(target) : target;
  if (!element) return;
  element.className = `message ${type}`;
  element.textContent = text;
  element.classList.remove("hidden");
}

export function hideMessage(target) {
  const element = typeof target === "string" ? $(target) : target;
  if (!element) return;
  element.classList.add("hidden");
  element.textContent = "";
}

export function openModal(modal) {
  if (!modal) return;
  lastFocusedBeforeModal = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  modal.classList.remove("hidden");
  document.body.classList.add("modal-open");
  const focusTarget = $('[autofocus], input, select, textarea, button, a[href]', modal);
  window.setTimeout(() => focusTarget?.focus(), 30);
}

export function closeModal(modal) {
  if (!modal) return;
  modal.classList.add("hidden");
  if (!$$('.modal:not(.hidden)').length) document.body.classList.remove("modal-open");
  if (lastFocusedBeforeModal?.isConnected) lastFocusedBeforeModal.focus();
  lastFocusedBeforeModal = null;
}

document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  const openModalElement = $('.modal:not(.hidden)');
  if (!openModalElement) return;
  const closeButton = $('.modal-close', openModalElement);
  if (closeButton) closeButton.click();
});
