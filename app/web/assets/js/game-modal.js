// GameWindow: one game in a window on top of the page.
import { request } from "./api.js";
import { $, closeModal, escapeHtml, focusInsideModal, openModal } from "./dom.js";
import { mountGame } from "./game-view.js";
import { formatDurationWords, formatGameDateTime } from "./utils.js";

let stopWindow = null;
let opening = 0;

export function closeGameModal() {
  closeModal($("#gameDetailModal"));
}

// However the window closes, its replay stops
$("#gameDetailModal")?.addEventListener("modal:close", () => {
  opening += 1;
  stopWindow?.();
  stopWindow = null;
});

export async function openGameModal(gameId) {
  const modal = $("#gameDetailModal");
  const panel = $("#gameDetailPanel");
  if (!modal || !panel) return;
  stopWindow?.();
  stopWindow = null;
  opening += 1;
  const mine = opening;

  panel.innerHTML = `<article class="gw" data-state="wait">${head(gameId)}<p class="wait">Loading</p></article>`;
  bindClose(panel);
  if (modal.classList.contains("hidden")) openModal(modal);

  try {
    const detail = await request(`/web/private/games/${encodeURIComponent(gameId)}/detail`);
    if (mine !== opening) return;
    const summary = detail.summary || {};
    stopWindow = mountGame(panel, detail, { header: head(summary.game_id, summary) });
  } catch (err) {
    if (mine !== opening) return;
    panel.innerHTML = `<article class="gw" data-state="wait">${head(gameId)}<div class="empty"><h2>This game didn't load</h2><p>${escapeHtml(err.message)}</p><button class="btn" data-tone="secondary" type="button" data-again><span>Try again</span></button></div></article>`;
    $("[data-again]", panel).addEventListener("click", () => openGameModal(gameId));
  }
  bindClose(panel);
  focusInsideModal(modal);
}

function bindClose(panel) {
  $(".gw-x", panel)?.addEventListener("click", closeGameModal);
}

function head(gameId, summary = null) {
  const when = summary ? `<b>${escapeHtml(formatGameDateTime(summary.date))}</b><span>${escapeHtml(formatDurationWords(summary.duration_seconds))}</span>` : "";
  return `<header class="gw-h" id="gameDetailTitle">${when}<span class="gw-no" title="Game number">#${Number(gameId)}</span><button class="gw-x" type="button" aria-label="Close"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 4l12 12M16 4L4 16"/></svg></button></header>`;
}
