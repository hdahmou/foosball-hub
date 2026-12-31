// PlayerCard: point at another player's name or face and a card shows who it is, when they last played
// and their achievements. The whole card goes to their profile. It works for everything with data-card (see cardFor).
import { achievementIcon } from "./achievement-icons.js";
import { request, statsSeasonQuery } from "./api.js";
import { face } from "./avatars.js";
import { $, escapeHtml } from "./dom.js";
import { state } from "./state.js";
import { formatRelativeDay } from "./utils.js";

const WAIT = 250; // the mouse rests this long before a card opens, so passing over a list shows nothing
const GRACE = 180; // the time to get from the name to the card
const GAP = 6; // between the name and the card
const EDGE = 8; // between the card and the side of the window

let card = null;
let target = null; // the name or face the card is for, or will be for
let timer = null;

function load(id) {
  const cards = state.playerCards;
  const key = `${state.selectedStatsSeasonId}:${id}`;
  if (!cards.has(key)) {
    const answer = request(`/web/private/players/${id}/card${statsSeasonQuery(state.selectedStatsSeasonId)}`);
    answer.catch(() => cards.delete(key));
    cards.set(key, answer);
  }
  return cards.get(key);
}

function lastPlayed(date) {
  if (!date) return "No games yet";
  const day = formatRelativeDay(date);
  return `Last played ${day.includes(" ") ? day : day.toLowerCase()}`;
}

function content({ player, last_game_at: date, achievements }) {
  const signs = achievements.map((item) => `<span>${achievementIcon(item.icon)}${escapeHtml(item.title)}</span>`).join("");
  return `<span class="plc-h">${face(player.username, { size: "lg" })}<span><b>${escapeHtml(player.username)}</b><small>${escapeHtml(lastPlayed(date))}</small></span></span>${signs ? `<span class="plc-a">${signs}</span>` : ""}`;
}

// Under the name, near the mouse, and always inside the window. No room below: above it.
function place(x) {
  const box = target.getClientRects()[0] || target.lastElementChild.getBoundingClientRect();
  const { offsetWidth: width, offsetHeight: height } = card;
  const middle = Math.max(box.left, Math.min(box.right, x ?? box.left + box.width / 2));
  const below = box.bottom + GAP + height + EDGE <= window.innerHeight;
  card.style.left = `${Math.max(EDGE, Math.min(document.documentElement.clientWidth - width - EDGE, middle - width / 2))}px`;
  card.style.top = `${below ? box.bottom + GAP : Math.max(EDGE, box.top - GAP - height)}px`;
}

function close() {
  window.clearTimeout(timer);
  target = null;
  card.hidden = true;
}

async function open(x) {
  const wanted = target;
  const data = await load(Number(wanted.dataset.card)).catch(() => null);
  if (wanted !== target) return; // the mouse went somewhere else
  if (!data || !wanted.isConnected) {
    close();
    return;
  }
  // The card says it all: no second tooltip from the browser next to it
  wanted.removeAttribute("title");
  $("svg > title", wanted)?.remove();
  const route = `/stats/player?player=${Number(data.player.id)}`;
  card.href = route;
  card.dataset.route = route;
  card.dataset.player = data.player.id;
  card.innerHTML = content(data);
  card.hidden = false;
  place(x);
}

function enter(next, x) {
  window.clearTimeout(timer);
  // From a face to the name next to it: the card stays where it is
  const same = !card.hidden && next.dataset.card === card.dataset.player && next.parentElement === target?.parentElement;
  if (same) return;
  target = next;
  timer = window.setTimeout(() => open(x), WAIT);
}

function leave() {
  if (!target) return;
  window.clearTimeout(timer);
  if (card.hidden) target = null;
  else timer = window.setTimeout(close, GRACE);
}

export function initPlayerCards() {
  card = document.createElement("a");
  card.className = "plc";
  card.hidden = true;
  // For the mouse and the eyes: the name itself is the link for the keyboard and screen readers.
  card.tabIndex = -1;
  card.setAttribute("aria-hidden", "true");
  document.body.append(card);

  document.addEventListener("pointerover", (event) => {
    if (event.pointerType === "touch") return; // a tap on a name goes straight to the profile
    if (card.contains(event.target)) {
      window.clearTimeout(timer);
      return;
    }
    const next = event.target.closest("[data-card]");
    if (next) enter(next, event.clientX);
    else leave();
  });
  document.documentElement.addEventListener("pointerleave", leave);
  document.addEventListener("focusin", (event) => event.target.matches("[data-card]:focus-visible") && enter(event.target));
  document.addEventListener("focusout", (event) => event.target.matches("[data-card]") && leave());
  document.addEventListener("pointerdown", (event) => !card.contains(event.target) && close());
  document.addEventListener("keydown", (event) => event.key === "Escape" && close());
  document.addEventListener("scroll", (event) => target && event.target.contains(target) && close(), true);
  document.addEventListener("app:dismiss-popovers", close);
}
