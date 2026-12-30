export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

const modalFocusStack = [];
let activeConfirmCleanup = null;

const FOCUSABLE_SELECTOR = [
  'a[href]:not([tabindex="-1"])',
  'button:not([disabled]):not([tabindex="-1"])',
  'input:not([disabled]):not([type="hidden"]):not([tabindex="-1"])',
  'select:not([disabled]):not([tabindex="-1"])',
  'textarea:not([disabled]):not([tabindex="-1"])',
  '[tabindex]:not([tabindex="-1"])',
].join(", ");

function getFocusableElements(root) {
  if (!root) return [];
  return $$(FOCUSABLE_SELECTOR, root).filter(
    (el) => !el.closest(".hidden") && el.offsetParent !== null
  );
}

export function focusInsideModal(modal) {
  if (!modal || modal.classList.contains("hidden")) return;
  const auto = $("[autofocus]:not([disabled])", modal);
  const target =
    auto && !auto.closest(".hidden") && auto.offsetParent !== null
      ? auto
      : getFocusableElements(modal)[0] || $(".modal-panel", modal) || modal;
  if (target && !target.hasAttribute("tabindex") && target === $(".modal-panel", modal)) {
    target.setAttribute("tabindex", "-1");
  }
  target?.focus({ preventScroll: true });
}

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

export function openModal(modal) {
  if (!modal) return;
  const prev = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  modalFocusStack.push({ modal, prev });
  modal.classList.remove("hidden");
  document.body.classList.add("modal-open");
  window.setTimeout(() => focusInsideModal(modal), 20);
}

export function closeModal(modal) {
  if (!modal) return;
  const wasOpen = !modal.classList.contains("hidden");
  modal.classList.add("hidden");
  if (!$$(".modal-backdrop:not(.hidden)").length) {
    document.body.classList.remove("modal-open");
  }
  if (wasOpen) {
    modal.dispatchEvent(new CustomEvent("modal:close", { bubbles: false }));
  }
  const idx = modalFocusStack.findIndex((entry) => entry.modal === modal);
  const entry = idx >= 0 ? modalFocusStack.splice(idx, 1)[0] : null;
  if (entry?.prev?.isConnected && !$$(".modal-backdrop:not(.hidden)").length) {
    entry.prev.focus({ preventScroll: true });
  }
}

export function closeAllModals() {
  if (activeConfirmCleanup) activeConfirmCleanup(false);
  $$(".modal-backdrop:not(.hidden)").forEach((modal) => closeModal(modal));
}

// ConfirmBox: a picture of what it is about, the question, what happens (the second line stands out).
export function openConfirm({
  title,
  picture = "",
  lines = [],
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  danger = false,
}) {
  const modal = $("#confirmModal");
  const titleEl = $("#confirmTitle");
  const bodyEl = $("#confirmBody");
  const okBtn = $("#confirmOkBtn");
  const cancelBtn = $("#confirmCancelBtn");
  if (!modal || !titleEl || !bodyEl || !okBtn || !cancelBtn) {
    return Promise.resolve(window.confirm(title));
  }

  if (activeConfirmCleanup) activeConfirmCleanup(false);

  titleEl.textContent = title;
  const picEl = $("#confirmPic");
  if (picEl) picEl.innerHTML = picture;
  const [text = "", strong = ""] = lines;
  bodyEl.innerHTML = `${text ? `<span>${escapeHtml(text)}</span>` : ""}${strong ? `<b>${escapeHtml(strong)}</b>` : ""}`;
  okBtn.innerHTML = `<span>${escapeHtml(confirmLabel)}</span>`;
  cancelBtn.innerHTML = `<span>${escapeHtml(cancelLabel)}</span>`;
  okBtn.dataset.tone = danger ? "danger" : "secondary";

  return new Promise((resolve) => {
    const finish = (accepted) => {
      okBtn.removeEventListener("click", onOk);
      cancelBtn.removeEventListener("click", onCancel);
      modal.removeEventListener("click", onBackdrop);
      activeConfirmCleanup = null;
      closeModal(modal);
      resolve(accepted);
    };
    const onOk = () => finish(true);
    const onCancel = () => finish(false);
    const onBackdrop = (event) => {
      if (event.target === modal) finish(false);
    };
    activeConfirmCleanup = finish;
    okBtn.addEventListener("click", onOk);
    cancelBtn.addEventListener("click", onCancel);
    modal.addEventListener("click", onBackdrop);
    openModal(modal);
  });
}

document.addEventListener("keydown", (event) => {
  const openModals = $$(".modal-backdrop:not(.hidden)");

  if (event.key === "Tab" && openModals.length) {
    const top = openModals[openModals.length - 1];
    const focusables = getFocusableElements(top);
    if (!focusables.length) {
      event.preventDefault();
      return;
    }
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    const active = document.activeElement;
    if (!top.contains(active)) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
      return;
    }
    if (event.shiftKey && active === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
    return;
  }

  if (event.key !== "Escape") return;
  if (!openModals.length) {
    document.dispatchEvent(new CustomEvent("app:dismiss-popovers"));
    return;
  }
  const top = openModals[openModals.length - 1];
  if (top.id === "confirmModal" && activeConfirmCleanup) {
    activeConfirmCleanup(false);
    return;
  }
  const closeBtn = $(".modal-close", top);
  if (closeBtn) closeBtn.click();
  else closeModal(top);
});

// Everything grows with the base size on large screens (see html in the styles).
// Sizes a script draws itself are written for a base of 16px and multiplied by this.
export const unit = () => parseFloat(getComputedStyle(document.documentElement).fontSize) / 16;
