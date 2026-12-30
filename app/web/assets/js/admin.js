// Admin: Players, Seasons and Games. Each page is one list; a row opens in place to show what can be done.
import { request } from "./api.js";
import { face } from "./avatars.js";
import { $, escapeHtml, openConfirm } from "./dom.js";
import { gameRow, groupByDay } from "./game-row.js";
import { ICONS } from "./icons.js";
import { invalidateData, state } from "./state.js";
import { pageError, pageLoading, toast } from "./ui.js";
import { calendarDay, formatDayMonth, formatFullDate, formatShortDay, formatWeekday, isMe, passwordGroups, plural } from "./utils.js";

const PAGE = 20;
let page = "players";
let applySession = null;
let newPlayer = { name: "", competitive: true, admin: false };
let typedDay = ""; // the day in the season form that is open
let problem = ""; // what went wrong with the form that is open
let searchTimer = null;

export async function loadAdmin(tab = "players", { force = false, onSession = null } = {}) {
  const content = $("#adminContent");
  const tools = $("#adminSubnavTools");
  if (!content || !tools) return;
  page = tab;
  applySession = onSession || applySession;
  problem = "";
  bindOnce(content, tools);

  const allowed = Boolean(state.authenticated && state.me?.is_admin);
  $("#adminPage .abar-t")?.classList.toggle("hidden", !allowed);
  if (!allowed) {
    tools.innerHTML = "";
    content.innerHTML = `<section class="empty"><h2>Only admins can open this page</h2></section>`;
    return;
  }

  tools.innerHTML = TOOLS[page]();
  if (force || !state.adminBootstrap || (page === "games" && !state.adminGamesData)) {
    if (!content.childElementCount || !state.adminBootstrap) pageLoading(content);
    try {
      const [boot, games] = await Promise.all([
        force || !state.adminBootstrap ? request("/admin/api/bootstrap") : null,
        page === "games" && (force || !state.adminGamesData) ? request(`/admin/api/games?limit=${PAGE}&offset=0`) : null,
      ]);
      if (boot) {
        if (applySession && boot.me) applySession(boot.me);
        keepBootstrap(boot);
      }
      if (games) state.adminGamesData = games;
    } catch (err) {
      pageError(content, err, () => loadAdmin(tab, { force: true, onSession }));
      return;
    }
  }
  draw();
}

function keepBootstrap(boot) {
  if (!boot) return;
  state.adminBootstrap = boot;
  if (boot.me) applySession?.(boot.me); // there can be a new player
  state.seasons = boot.seasons || state.seasons;
}

// After a change every other page has to load again, but not this one
function changed(boot) {
  invalidateData();
  keepBootstrap(boot);
}

/* ---------------------------------------------------------------- Parts */

const button = (label, attributes, tone = "secondary") => `<button class="btn" type="button" data-tone="${tone}" ${attributes}><span>${label}</span></button>`;
const switcher = (on, label, attributes) => `<button class="sw" type="button" role="switch" aria-checked="${on}" aria-label="${escapeHtml(label)}" ${attributes}><i>${ICONS.lock}</i></button>`;
const search = (id, placeholder, value, extra = "") => `<label class="abar-s">${ICONS.search}<input type="search" id="${id}" placeholder="${placeholder}" aria-label="${placeholder}" value="${escapeHtml(value)}" autocomplete="off" ${extra}/></label>`;
const add = (label, what) => `<button class="btn" type="button" data-tone="secondary" data-size="sm" data-do="${what}"><svg class="btn-ic" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2.5v11M2.5 8h11"/></svg><span>${label}</span></button>`;

const TOOLS = {
  players: () => search("adminFindPlayer", "Find a player", state.adminPlayerSearch) + add("New player", "new-player"),
  seasons: () => add("New season", "new-season"),
  games: () => search("adminFindGame", "Game number", state.adminGameSearch, `inputmode="numeric" `),
};

const heads = (names) => `<div class="ad-h ad-cols" aria-hidden="true">${names.map((name) => `<span>${name}</span>`).join("")}</div>`;

function group(title, rows, { small = "", tall = false } = {}) {
  if (!rows.length) return "";
  return `<section class="ad-g"${tall ? ` data-tall="yes"` : ""}><h2>${escapeHtml(title)}${small ? `<small>${small}</small>` : ""}</h2><div>${rows.join("")}</div></section>`;
}

// A row. what: the button that opens it, or nothing when there is nothing to do. body: shown when it is open.
function row(cells, { what = "", label = "", body = "", kind = "ad-cols" } = {}) {
  const open = Boolean(body);
  return `<div class="ad-r"${open ? ` data-open="yes"` : ""}>${
    what
      ? `<button class="ad-c ${kind}" type="button" ${what} aria-expanded="${open}" aria-label="${escapeHtml(label)}">${cells}${ICONS.chevron}</button>`
      : `<div class="ad-c ${kind}">${cells}</div>`
  }${body}</div>`;
}

function draw() {
  const content = $("#adminContent");
  if (!content || !state.adminBootstrap) return;
  const active = content.contains(document.activeElement) ? document.activeElement : null;
  const key = active && ["id", "data-player", "data-season", "data-game", "data-do"].find((name) => active.hasAttribute(name));
  const focus = key && `[${key}="${active.getAttribute(key)}"]`;
  content.innerHTML = `<div class="wrap ad" data-page="${page}">${PAGES[page]()}</div>`;
  if (focus) $(focus, content)?.focus({ preventScroll: true });
}

/* ---------------------------------------------------------------- Players */

const tick = (yes) => `<span class="ad-k">${yes ? ICONS.check : ""}</span>`;

const passwordBody = (password, done) => `<div class="ad-s ad-pw"><code>${passwordGroups(password).map((part) => `<span>${escapeHtml(part)}</span>`).join("")}</code><p>Copy it now, it is shown only once.</p><div class="ad-b">${button("Copy password", `data-copy="${escapeHtml(password)}"`)}${button("Done", `data-do="${done}"`)}</div></div>`;

function playerRow(player) {
  const own = isMe(player.id);
  const name = escapeHtml(player.username);
  let body = "";
  if (state.adminExpandedPlayerId === player.id) {
    const password = state.adminResetPasswords[player.id];
    body = password
      ? passwordBody(password, "close-player")
      : `<div class="ad-s"><span class="ad-w">Admin${switcher(player.is_admin, `${player.username} is an admin`, `data-do="role"${own ? " disabled" : ""}`)}</span><div class="ad-b">${button("New password", `data-do="password"`)}${own ? "" : button("Remove player", `data-do="remove"`, "danger")}</div></div>`;
  }
  return row(
    `<span class="ad-p"${own ? ` data-me="yes"` : ""}>${face(player.username, { size: "sm" })}<b>${name}</b></span><span class="ad-l">${player.last_game_at ? formatShortDay(player.last_game_at) : "–"}</span>${tick(player.is_competitive)}${tick(player.is_admin)}`,
    { what: `data-player="${player.id}"`, label: player.username, body }
  );
}

function newPlayerRow() {
  const added = state.adminNewPlayerPassword;
  if (added) {
    return row(
      `<span class="ad-p">${face(added.username, { size: "sm" })}<b>${escapeHtml(added.username)}</b></span><span class="ad-l">–</span>${tick(added.is_competitive)}${tick(added.is_admin)}`,
      { body: passwordBody(added.password, "close-new-player") }
    );
  }
  if (!state.adminNewPlayerOpen) return "";
  return `<form class="ad-r ad-n ad-cols" data-open="yes" data-form="player"><label class="ad-p"><span class="ad-i">${ICONS.newPlayer}</span><input id="newPlayerName" type="text" maxlength="255" value="${escapeHtml(newPlayer.name)}" placeholder="Name" aria-label="Name" autocomplete="off" /></label><span class="ad-w"><i>Competitive</i>${switcher(newPlayer.competitive, "Competitive", `data-new="competitive"`)}</span><span class="ad-w"><i>Admin</i>${switcher(newPlayer.admin, "Admin", `data-new="admin"`)}</span><div class="ad-b"><button class="btn" type="submit" data-tone="secondary"${newPlayer.name.trim() ? "" : " disabled"}><span>Add player</span></button>${button("Cancel", `data-do="close-new-player"`)}</div>${problem ? `<p class="note" role="alert">${ICONS.warn}${escapeHtml(problem)}</p>` : ""}</form>`;
}

function playersPage() {
  const all = state.adminBootstrap.players || [];
  const typed = state.adminPlayerSearch.trim().toLowerCase();
  const plain = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const found = typed ? all.filter((player) => plain(player.username).includes(plain(typed))) : all;
  const part = (name) => found.filter((player) => player.activity_group === name);
  const season = part("current_season");
  const showAll = Boolean(typed) || state.adminShowAllPlayers || !season.length;
  const players = (title, list) => group(title, list.map(playerRow), { small: plural(list.length, "player") });
  const fresh = newPlayerRow();
  return `${heads(["Player", "Last game", "Competitive", "Admin"])}${fresh ? group("New player", [fresh], { tall: !state.adminNewPlayerPassword }) : ""}${players("This season", season)}${
    showAll
      ? players("Past seasons", part("past_seasons")) + players("Never played", part("never_played"))
      : all.length > season.length
        ? `<div class="more">${button(`Show all ${all.length} players`, `data-do="all-players"`)}</div>`
        : ""
  }${found.length ? "" : `<p class="ad-none">No player has this name</p>`}`;
}

const openPlayer = () => state.adminBootstrap.players.find((player) => player.id === state.adminExpandedPlayerId);

async function addPlayer() {
  const username = newPlayer.name.trim();
  if (!username) return;
  const { competitive, admin } = newPlayer;
  const sure = await openConfirm({
    title: `Add ${username}?`,
    picture: face(username, { size: "xl" }),
    lines: [`${competitive ? "Competitive" : "Non-competitive"}, ${admin ? "admin" : "not an admin"}.`, "The name can't be changed later."],
    confirmLabel: "Add player",
  });
  if (!sure) return;
  try {
    const answer = await request("/admin/api/players", { method: "POST", body: JSON.stringify({ username, is_competitive: competitive, is_admin: admin }) });
    changed(answer.bootstrap);
    state.adminNewPlayerOpen = false;
    state.adminNewPlayerPassword = { username, password: answer.password, is_competitive: competitive, is_admin: admin };
    problem = "";
  } catch (err) {
    problem = err.status === 409 ? "Somebody already has this name" : err.message;
  }
  draw();
}

async function setAdmin(element) {
  const player = openPlayer();
  if (!player) return;
  element.style.pointerEvents = "none";
  try {
    keepBootstrap((await request(`/admin/api/players/${player.id}/admin-role`, { method: "PUT", body: JSON.stringify({ is_admin: !player.is_admin }) })).bootstrap);
  } catch (err) {
    toast(err.message, "error");
  }
  draw();
}

async function makePassword() {
  const player = openPlayer();
  if (!player) return;
  const sure = await openConfirm({
    title: `New password for ${player.username}?`,
    picture: face(player.username, { size: "xl" }),
    lines: ["The old one stops working right away.", "You see the new one only once."],
    confirmLabel: "New password",
  });
  if (!sure) return;
  try {
    const answer = await request(`/admin/api/players/${player.id}/reset-password`, { method: "POST" });
    keepBootstrap(answer.bootstrap);
    state.adminResetPasswords[player.id] = answer.password || answer.qr_code_content;
  } catch (err) {
    toast(err.message, "error");
  }
  draw();
}

async function removePlayer() {
  const player = openPlayer();
  if (!player) return;
  const sure = await openConfirm({
    title: `Remove ${player.username}?`,
    picture: face(player.username, { size: "xl" }),
    lines: [`${player.username} can't sign in anymore. The games stay, without the name.`, "This can't be undone."],
    confirmLabel: "Remove player",
    danger: true,
  });
  if (!sure) return;
  try {
    changed((await request(`/admin/api/players/${player.id}`, { method: "DELETE" })).bootstrap);
    state.adminExpandedPlayerId = null;
    toast(`${player.username} removed`);
  } catch (err) {
    toast(err.message, "error");
  }
  draw();
}

/* ---------------------------------------------------------------- Seasons */

function shiftDay(day, by) {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + by);
  return date.toISOString().slice(0, 10);
}

const tomorrow = () => shiftDay(new Date().toISOString().slice(0, 10), 1);
const laterOf = (one, two) => (one > two ? one : two);

// The season before the one that starts on this day
function seasonBefore(day, not = null) {
  return state.adminBootstrap.seasons
    .filter((season) => season.id !== not && season.start_date < day)
    .sort((a, b) => b.start_date.localeCompare(a.start_date))[0];
}

function endsText(day, not) {
  const before = seasonBefore(day, not);
  if (!before) return "";
  return `${before.status === "scheduled" ? "The season before it" : "This season"} ends on ${formatWeekday(shiftDay(day, -1), { year: false })}.`;
}

function dateForm(kind, { value: suggested, min, max = "", save, close, not = "" }) {
  const value = typedDay || suggested;
  return `<form class="ad-s ad-d" data-form="${kind}" data-not="${not}"><label class="ad-date">${ICONS.date}<span>${formatWeekday(value, { year: true })}</span><input type="date" name="day" value="${value}" min="${min}"${max ? ` max="${max}"` : ""} required aria-label="First day" /></label><p>${endsText(value, not || null)}</p><div class="ad-b"><button class="btn" type="submit" data-tone="secondary"><span>${save}</span></button>${button("Cancel", `data-do="${close}"`)}</div>${problem ? `<p class="note" role="alert">${ICONS.warn}${escapeHtml(problem)}</p>` : ""}</form>`;
}

function seasonRow(season) {
  const planned = season.status === "scheduled";
  const open = planned && state.adminRescheduleSeasonId === season.id;
  const cells = `<b>${formatFullDate(season.start_date)}</b><span>${formatFullDate(season.end_date)}</span><span>${planned ? "–" : season.games_count}</span><span>${planned ? "–" : season.players_count}</span>`;
  if (!planned) return row(cells);
  const before = seasonBefore(season.start_date, season.id);
  return row(cells, {
    what: `data-season="${season.id}"`,
    label: `Season of ${formatFullDate(season.start_date)}`,
    body: open
      ? dateForm("move-season", {
          value: season.start_date,
          min: before ? laterOf(tomorrow(), shiftDay(before.start_date, 1)) : tomorrow(),
          max: season.end_date || "",
          save: "Save date",
          close: "close-season",
          not: season.id,
        })
      : "",
  });
}

function seasonsPage() {
  const seasons = state.adminBootstrap.seasons || [];
  const part = (status) => seasons.filter((season) => season.status === status);
  const last = seasons.map((season) => season.start_date).sort().at(-1);
  const first = last ? laterOf(tomorrow(), shiftDay(last, 1)) : tomorrow();
  const form = state.adminNewSeasonOpen
    ? `<div class="ad-r" data-open="yes">${dateForm("new-season", { value: first, min: first, save: "Add season", close: "close-new-season" })}</div>`
    : "";
  const planned = part("scheduled");
  return `${heads(["First day", "Last day", "Games", "Players"])}${form ? group("New season", [form], { tall: true }) : ""}${group(planned.length > 1 ? "Next seasons" : "Next season", planned.map(seasonRow))}${group("This season", part("current").map(seasonRow))}${group("Past seasons", part("closed").map(seasonRow))}`;
}

function dayTile(day) {
  const date = calendarDay(day);
  const [, month, year] = formatFullDate(day).split(" ");
  return `<span class="day"><span>${month} ${year}</span><b>${date.getDate()}</b><small>${date.toLocaleDateString("en-GB", { weekday: "long" })}</small></span>`;
}

async function addSeason(day) {
  const sure = await openConfirm({
    title: "Add a new season?",
    picture: dayTile(day),
    lines: [`${seasonBefore(day)?.status === "scheduled" ? "The season before it" : "This season"} ends the day before, and everybody gets a new starting Elo.`, "You can move it until it starts, but not delete it."],
    confirmLabel: "Add season",
  });
  if (!sure) return;
  try {
    changed((await request("/admin/api/seasons", { method: "POST", body: JSON.stringify({ start_date: day }) })).bootstrap);
    state.adminNewSeasonOpen = false;
    problem = "";
  } catch (err) {
    problem = err.message;
  }
  draw();
}

async function moveSeason(id, day) {
  try {
    changed((await request(`/admin/api/seasons/${id}/start-date`, { method: "PUT", body: JSON.stringify({ start_date: day }) })).bootstrap);
    state.adminRescheduleSeasonId = null;
    problem = "";
  } catch (err) {
    problem = err.message;
  }
  draw();
}

/* ---------------------------------------------------------------- Games */

function adminGame(game, open = state.adminExpandedGameId === game.game_id) {
  return row(`<b>#${game.game_id}</b>${gameRow(game, { last: "", open: false })}`, {
    kind: "ad-game",
    what: `data-game="${game.game_id}"`,
    label: `Game ${game.game_id}`,
    body: open ? `<div class="ad-s"><div class="ad-b">${button("Delete game", `data-do="delete-game"`, "danger")}</div></div>` : "",
  });
}

function gamesPage() {
  const { games = [], has_more: more = false } = state.adminGamesData || {};
  const typed = state.adminGameSearch.trim();
  if (typed && state.adminSearchedGame === null) return `<p class="ad-none">No game has this number</p>`;
  const list = typed && state.adminSearchedGame ? [state.adminSearchedGame] : games;
  if (!list.length) return `<p class="ad-none">No games yet</p>`;
  const days = groupByDay(list);
  const head = `<div class="ad-h" aria-hidden="true">Number</div>`;
  return `${head}${days
    .map((day, index) =>
      group(day.label, day.games.map((game) => adminGame(game)), {
        small: typed || (more && index === days.length - 1) ? "" : plural(day.games.length, "game"),
      })
    )
    .join("")}${more && !typed ? `<div class="more">${button("Show more", `data-do="more-games"`)}</div>` : ""}`;
}

function findGame(value) {
  state.adminGameSearch = value;
  window.clearTimeout(searchTimer);
  const typed = value.trim().replace(/^#/, "");
  if (!typed) {
    state.adminSearchedGame = undefined;
    draw();
    return;
  }
  searchTimer = window.setTimeout(async () => {
    let game = null;
    try {
      if (/^\d+$/.test(typed)) game = (await request(`/admin/api/games/${typed}`)).game || null;
    } catch (err) {
      if (err.status !== 404 && err.status !== 422) {
        toast(err.message, "error");
        return;
      }
    }
    if (state.adminGameSearch !== value) return; // another number by now
    state.adminSearchedGame = game;
    state.adminExpandedGameId = game?.game_id ?? null;
    draw();
  }, 220);
}

async function deleteGame() {
  const id = state.adminExpandedGameId;
  const game = [state.adminSearchedGame, ...(state.adminGamesData?.games || [])].find((item) => item?.game_id === id);
  if (!game) return;
  const sure = await openConfirm({
    title: `Delete game #${id}?`,
    picture: gameRow(game, { last: "", open: false }),
    lines: ["Stats and Elo are recalculated without it.", "This can't be undone."],
    confirmLabel: "Delete game",
    danger: true,
  });
  if (!sure) return;
  try {
    const answer = await request(`/admin/api/games/${id}`, { method: "DELETE" });
    const { games, ...rest } = state.adminGamesData || { games: [] };
    changed(answer.bootstrap);
    state.adminGamesData = { ...rest, games: games.filter((item) => item.game_id !== id) };
    state.adminExpandedGameId = null;
    state.adminSearchedGame = undefined;
    state.adminGameSearch = "";
    $("#adminSubnavTools").innerHTML = TOOLS.games();
    toast(`Game #${id} deleted`);
  } catch (err) {
    toast(err.message, "error");
  }
  draw();
}

async function moreGames(element) {
  element.disabled = true;
  try {
    const { games } = state.adminGamesData;
    const next = await request(`/admin/api/games?limit=${PAGE}&offset=${games.length}`);
    const known = new Set(games.map((game) => game.game_id));
    state.adminGamesData = { ...next, games: [...games, ...next.games.filter((game) => !known.has(game.game_id))] };
  } catch (err) {
    toast(err.message, "error");
  }
  draw();
}

const PAGES = { players: playersPage, seasons: seasonsPage, games: gamesPage };

/* ---------------------------------------------------------------- What the buttons do */

function closeOpenPlayer() {
  delete state.adminResetPasswords[state.adminExpandedPlayerId];
  state.adminExpandedPlayerId = null;
  draw();
}

function closeNewPlayer() {
  state.adminNewPlayerOpen = false;
  state.adminNewPlayerPassword = null;
  problem = "";
  draw();
}

const DOES = {
  "new-player": () => {
    if (!state.adminNewPlayerOpen) newPlayer = { name: "", competitive: true, admin: false };
    state.adminNewPlayerOpen = true;
    state.adminNewPlayerPassword = null;
    problem = "";
    draw();
    const input = $("#newPlayerName");
    input?.scrollIntoView({ block: "nearest" });
    input?.focus();
  },
  "close-new-player": closeNewPlayer,
  "close-player": closeOpenPlayer,
  "all-players": () => {
    state.adminShowAllPlayers = true;
    draw();
  },
  role: setAdmin,
  password: makePassword,
  remove: removePlayer,
  "new-season": () => {
    state.adminNewSeasonOpen = true;
    state.adminRescheduleSeasonId = null;
    typedDay = "";
    problem = "";
    draw();
  },
  "close-new-season": () => {
    state.adminNewSeasonOpen = false;
    problem = "";
    draw();
  },
  "close-season": () => {
    state.adminRescheduleSeasonId = null;
    problem = "";
    draw();
  },
  "delete-game": deleteGame,
  "more-games": moreGames,
};

let bound = false;

function bindOnce(content, tools) {
  if (bound) return;
  bound = true;

  tools.addEventListener("click", (event) => DOES[event.target.closest("[data-do]")?.dataset.do]?.());
  tools.addEventListener("input", (event) => {
    if (event.target.id === "adminFindPlayer") {
      state.adminPlayerSearch = event.target.value;
      draw();
    } else if (event.target.id === "adminFindGame") findGame(event.target.value);
  });

  content.addEventListener("click", async (event) => {
    const element = event.target.closest("button, input[type=date]");
    if (!element) return;
    const { player, season, game, copy } = element.dataset;
    if (element.type === "date") {
      element.showPicker?.();
    } else if (player) {
      const same = state.adminExpandedPlayerId === Number(player);
      delete state.adminResetPasswords[state.adminExpandedPlayerId];
      state.adminExpandedPlayerId = same ? null : Number(player);
      draw();
    } else if (season) {
      state.adminRescheduleSeasonId = state.adminRescheduleSeasonId === Number(season) ? null : Number(season);
      state.adminNewSeasonOpen = false;
      typedDay = "";
      problem = "";
      draw();
    } else if (game) {
      state.adminExpandedGameId = state.adminExpandedGameId === Number(game) ? null : Number(game);
      draw();
    } else if (element.dataset.new) {
      newPlayer[element.dataset.new] = !newPlayer[element.dataset.new];
      element.setAttribute("aria-checked", String(newPlayer[element.dataset.new]));
    } else if (copy) {
      const said = await navigator.clipboard?.writeText(copy).then(() => "Copied", () => "");
      if (!said) toast("Copying didn't work. Select the password and copy it.", "error");
      else $("span", element).textContent = said;
    } else DOES[element.dataset.do]?.(element);
  });

  content.addEventListener("input", (event) => {
    if (event.target.id === "newPlayerName") {
      newPlayer.name = event.target.value;
      $("button[type=submit]", event.target.form).disabled = !newPlayer.name.trim();
    } else if (event.target.name === "day" && event.target.value) {
      typedDay = event.target.value;
      const form = event.target.form;
      $(".ad-date span", form).textContent = formatWeekday(event.target.value, { year: true });
      $("p", form).textContent = endsText(event.target.value, Number(form.dataset.not) || null);
    }
  });

  content.addEventListener("submit", (event) => {
    event.preventDefault();
    const { form, not } = event.target.dataset;
    if (form === "player") addPlayer();
    else if (form === "new-season") addSeason(event.target.elements.day.value);
    else if (form === "move-season") moveSeason(Number(not), event.target.elements.day.value);
  });
}
