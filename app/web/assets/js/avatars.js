import { $$, escapeHtml } from "./dom.js";

let avatarRetryTimer = null;
let retryRoot = null;
let retryCount = 0;

export function avatarSeed(seed) {
  return `foosball:${String(seed || "unknown").trim().toLowerCase()}`;
}

export function avatarSvg(seed, className = "avatar") {
  const label = `${String(seed || "Player")} avatar`;
  return `<svg class="${escapeHtml(className)}" width="96" height="96" data-avatar-seed="${escapeHtml(avatarSeed(seed))}" role="img" aria-label="${escapeHtml(label)}"></svg>`;
}

function scheduleAvatarRetry(root) {
  retryRoot = root || retryRoot || document;
  if (avatarRetryTimer || retryCount > 36) return;
  retryCount += 1;
  avatarRetryTimer = window.setTimeout(() => {
    avatarRetryTimer = null;
    const rootToRender = retryRoot || document;
    retryRoot = null;
    refreshAvatars(rootToRender);
  }, retryCount < 8 ? 120 : 320);
}

export function refreshAvatars(root = document) {
  const elements = $$('svg[data-avatar-seed]', root);
  if (!elements.length) return;

  if (!window.jdenticon?.update) {
    scheduleAvatarRetry(root);
    return;
  }

  retryCount = 0;
  elements.forEach((element) => {
    const seed = element.getAttribute("data-avatar-seed");
    if (!seed || element.dataset.renderedSeed === seed) return;
    try {
      window.jdenticon.update(element, seed);
      element.dataset.renderedSeed = seed;
    } catch (error) {
      console.warn("Could not render avatar", error);
      scheduleAvatarRetry(root);
    }
  });
}
