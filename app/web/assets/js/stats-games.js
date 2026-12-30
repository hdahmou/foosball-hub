// Games: every game of the season, or only the ones with up to four chosen players.
import { request } from "./api.js";
import { face } from "./avatars.js";
import { $, escapeHtml } from "./dom.js";
import { gamesByDay } from "./game-row.js";
import { ICONS } from "./icons.js";
import { state } from "./state.js";
import { pageError, pageLoading, setBusy, toast } from "./ui.js";
import { isMe } from "./utils.js";

const PAGE_SIZE = 20;
const PLACES = 4;

const names = new Map(); // of the players seen so far, for the chosen ones
let openPlace = null; // the place whose list of players is open
let loads = 0;

function closeMenu() {
  if (openPlace === null) return;
  openPlace = null;
  if (state.route === "/games") renderGames();
}

document.addEventListener("click", (event) => {
  if (openPlace !== null && !event.target.closest(".ps")) closeMenu();
});
document.addEventListener("app:dismiss-popovers", closeMenu);

function gamesUrl(offset) {
  const params = new URLSearchParams();
  if (state.selectedStatsSeasonId) params.set("season_id", state.selectedStatsSeasonId);
  state.gamesFilterIds.forEach((id) => params.append("player_ids", String(id)));
  params.set("limit", String(PAGE_SIZE));
  params.set("offset", String(offset));
  return `/web/private/games?${params}`;
}

export async function loadGames({ force = false } = {}) {
  const root = $("#statsContent");
  if (!root) return;
  if (!state.gamesPageData || force) {
    loads += 1;
    const load = loads;
    openPlace = null;
    pageLoading(root);
    try {
      const data = await request(gamesUrl(0));
      if (load !== loads) return;
      state.gamesPageData = data;
    } catch (err) {
      if (load === loads) pageError(root, err, () => loadGames({ force: true }));
      return;
    }
  }
  renderGames(root);
}

// Other players were chosen: the list stays on screen until the new one is there.
async function filterBy(ids) {
  state.gamesFilterIds = ids;
  openPlace = null;
  loads += 1;
  const load = loads;
  renderGames();
  $(".games-list")?.setAttribute("aria-busy", "true");
  try {
    const data = await request(gamesUrl(0));
    if (load !== loads) return;
    state.gamesPageData = data;
    if (state.route === "/games") renderGames();
  } catch (err) {
    const root = $("#statsContent");
    if (load === loads && root && state.route === "/games") pageError(root, err, () => loadGames({ force: true }));
  }
}

async function loadMore(button) {
  setBusy(button, true, "Loading");
  const load = loads;
  try {
    const more = await request(gamesUrl(state.gamesPageData.games.length));
    if (load !== loads) return;
    state.gamesPageData = { ...more, games: [...state.gamesPageData.games, ...more.games] };
    if (state.route === "/games") renderGames();
  } catch (err) {
    setBusy(button, false);
    toast(err.message, "error");
  }
}

/* ---------------------------------------------------------------- Parts */

const ADD = `<svg class="ps-a" viewBox="0 0 24 24" aria-hidden="true"><path d="M9.5 11.5a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM2.5 20.5c0-3.9 3.1-6.5 7-6.5 1.5 0 2.9.4 4 1.100M18 14v7M14.5 17.5h7"/></svg>`;

function place(index, chosen, others) {
  const id = chosen[index];
  if (id) {
    const name = names.get(id) || "Player";
    return `<div class="ps" data-state="on"${isMe(id) ? ` data-me="yes"` : ""}>${face(name, { size: "sm" })}<b>${escapeHtml(name)}</b><button type="button" data-remove="${id}" aria-label="Remove ${escapeHtml(name)}">${ICONS.close}</button></div>`;
  }
  const open = openPlace === index;
  const menu = open
    ? `<div class="pmenu"${index >= PLACES / 2 ? ` data-align="right"` : ""} role="listbox" aria-label="Players">${others.map((player) => `<button type="button" role="option" aria-selected="false" data-add="${player.player_id}">${face(player.username, { size: "sm" })}<span>${escapeHtml(player.username)}</span></button>`).join("")}</div>`
    : "";
  return `<div class="ps"><button class="ps-b" type="button" data-place="${index}" aria-label="Add a player" aria-haspopup="listbox" aria-expanded="${open}"${others.length ? "" : " disabled"}>${ADD}</button>${menu}</div>`;
}

/* ---------------------------------------------------------------- Page */

function renderGames(root = $("#statsContent")) {
  if (!root || !state.gamesPageData) return;
  const { games = [], matching_players: players = [], has_more: more = false } = state.gamesPageData;
  const chosen = state.gamesFilterIds;
  players.forEach((player) => names.set(player.player_id, player.username));
  const others = players
    .filter((player) => !chosen.includes(player.player_id))
    .sort((a, b) => a.username.localeCompare(b.username));

  const mine = state.me?.is_competitive && games.some((game) => game.viewer_elo_delta !== null && game.viewer_elo_delta !== undefined);
  const list = games.length
    ? `<div class="gd"><div class="gd-h"><span>Who was ahead</span></div><div>${gamesByDay(games, { more, heading: "h2", last: mine ? "elo" : "" })}</div></div>${more ? `<div class="more"><button class="btn" data-tone="secondary" type="button" data-more><span>Show more</span></button></div>` : ""}`
    : `<div class="empty"><h2>${chosen.length ? "No games with these players" : "No games yet"}</h2><p>${chosen.length ? "Take a player out to see more" : "They show up here after the first one"}</p></div>`;

  root.innerHTML = `<div class="wrap games">
    ${games.length || chosen.length ? `<div class="pf" role="group" aria-label="Show only games with these players"><p>Show only games with</p><div class="pf-c">${Array.from({ length: PLACES }, (_, index) => place(index, chosen, others)).join("")}</div><button class="btn" data-tone="secondary" type="button" data-reset${chosen.length ? "" : " disabled"}><span>Reset</span></button></div>` : ""}
    <div class="games-list">${list}</div>
  </div>`;

  root.querySelectorAll("[data-place]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const index = Number(button.dataset.place);
      openPlace = openPlace === index ? null : index;
      renderGames(root);
      root.querySelector(openPlace === null ? `[data-place="${index}"]` : "[data-add]")?.focus({ preventScroll: true });
    });
  });
  root.querySelectorAll("[data-add]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      filterBy([...chosen, Number(button.dataset.add)].slice(0, PLACES));
    });
  });
  root.querySelectorAll("[data-remove]").forEach((button) => {
    button.addEventListener("click", () => filterBy(chosen.filter((id) => id !== Number(button.dataset.remove))));
  });
  $("[data-reset]", root)?.addEventListener("click", () => filterBy([]));
  $("[data-more]", root)?.addEventListener("click", (event) => loadMore(event.currentTarget));
}
