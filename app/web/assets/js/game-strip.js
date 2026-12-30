// GameStrip: your last results as boxes, oldest first.
// Point at a box and a card shows who played and the score. A click opens the game.
import { $, escapeHtml } from "./dom.js";
import { gameRow } from "./game-row.js";
import { formatRelativeDay, isMe } from "./utils.js";

const EDGE = 16; // room between the card and the side of the window

function inWords(game, result) {
  const name = (player) => player.username || "Player";
  const [mine, others] = game.blue_team.some((player) => isMe(player.player_id)) ? ["blue", "red"] : ["red", "blue"];
  const partner = game[`${mine}_team`].filter((player) => !isMe(player.player_id)).map(name).join(" and ");
  const against = game[`${others}_team`].map(name).join(" and ");
  return `${result === "W" ? "Won" : "Lost"} ${game[`${mine}_score`]} to ${game[`${others}_score`]} with ${partner} against ${against}, ${formatRelativeDay(game.date)}`;
}

// results and games go together: the first result belongs to the first game.
export function gameStrip(results, games) {
  const boxes = results
    .map((result, index) => `<button type="button" data-open-game="${Number(games[index].game_id)}" aria-label="${escapeHtml(inWords(games[index], result))}"><i data-r="${result === "W" ? "w" : "l"}"></i></button>`)
    .join("");
  return `<span class="fs" data-size="lg" data-game-strip role="group" aria-label="Oldest first">${boxes}</span><span class="dc gc" hidden></span>`;
}

export function mountGameStrip(root, games) {
  const strip = $("[data-game-strip]", root);
  if (!strip) return;
  const card = strip.nextElementSibling;
  const show = (box) => {
    const game = box && games.find((item) => Number(item.game_id) === Number(box.dataset.openGame));
    if (!game) return;
    card.innerHTML = `<span class="gc-d">${escapeHtml(formatRelativeDay(game.date))}</span>${gameRow(game, { last: "", open: false })}`;
    card.hidden = false;
    // Under the box, in its middle, and always inside the window
    const from = card.offsetParent.getBoundingClientRect();
    const at = box.firstElementChild.getBoundingClientRect();
    const middle = at.left + at.width / 2 - card.offsetWidth / 2;
    const furthest = document.documentElement.clientWidth - card.offsetWidth - EDGE;
    card.style.left = `${Math.max(EDGE, Math.min(furthest, middle)) - from.left}px`;
    card.style.top = `${at.bottom - from.top + EDGE / 2}px`;
  };
  const hide = () => {
    card.hidden = true;
  };
  strip.addEventListener("pointerover", (event) => event.pointerType !== "touch" && show(event.target.closest("button")));
  strip.addEventListener("pointerleave", hide);
  // Only when you move with Tab: closing a game also puts the focus back here.
  strip.addEventListener("keyup", (event) => event.key === "Tab" && show(event.target));
  strip.addEventListener("focusout", hide);
  strip.addEventListener("click", hide);
  strip.addEventListener("keydown", (event) => event.key === "Escape" && hide());
}
