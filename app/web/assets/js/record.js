// Record a game: put four players at the table, tap whoever scores, save.
// One tap is a normal goal; a long press opens the six kinds of goals.
import { request } from "./api.js";
import { face } from "./avatars.js";
import { $, escapeHtml } from "./dom.js";
import { ICONS, pocketIcon } from "./icons.js";
import { syncContactLinks } from "./session.js";
import { ACTIONS, IMPACTS, invalidateData, state, STORAGE, STRICT_TARGET } from "./state.js";
import { track } from "./telemetry.js";
import { pageError, pageLoading, toast } from "./ui.js";
import { formatClock, isMe, playerId } from "./utils.js";
import { digits } from "./visuals.js";

const SEATS = ["blue_attack", "blue_defense", "red_defense", "red_attack"];
const HOLD = 450; // a long press, in milliseconds
const DRAG = 8; // pixels before a press becomes a drag
const LONG_LIST = 15; // more players than this: the list slides sideways
const LAST_SECOND = 4095; // the longest time a game can store

// Under the table: "score", "kinds" (of goals), "goals" (all of them) or "quit" (the question)
let panel = "score";
let kindsFor = null; // the seat that was pressed long
let gameTypeOpen = false;
let benchPick = null; // a player from the list, when all four places are taken
let saving = "no"; // "no", "busy", "done" or "failed"
let saveError = null;
let savedTimer = null;
let muteClicksUntil = 0; // the click that ends a long press or a drag does nothing
let openLoginHandler = () => {};

export function setRecordLoginHandler(handler) {
  openLoginHandler = handler;
}

function resetScreen() {
  panel = "score";
  kindsFor = null;
  gameTypeOpen = false;
  benchPick = null;
}

export function stopRecordTimer() {
  if (state.recordTimerId) {
    window.clearInterval(state.recordTimerId);
    state.recordTimerId = null;
  }
  if (savedTimer) {
    window.clearTimeout(savedTimer);
    savedTimer = null;
    if (saving === "done") {
      state.currentGame = null;
      saving = "no";
    }
  }
  dropUndone(state.currentGame);
  resetScreen();
}

/* ---------------------------------------------------------------- The unfinished game, kept on this device */

function currentOwnerId() {
  return state.authenticated && state.me?.id ? Number(state.me.id) : null;
}

function draftKey(ownerId = currentOwnerId()) {
  return ownerId ? `${STORAGE.draft}.u${ownerId}` : null;
}

function readDraft() {
  const ownerId = currentOwnerId();
  const key = draftKey(ownerId);
  if (!key) return null;
  try {
    window.localStorage.removeItem(STORAGE.draft); // from before drafts had an owner
    const draft = JSON.parse(window.localStorage.getItem(key) || "null");
    if (!draft?.initial || Number(draft.owner_id) !== ownerId) return null;
    draft.elapsed_base_ms = Math.max(Number(draft.elapsed_base_ms || 0), lastActionTime(draft) * 1000);
    draft.paused = true;
    draft.resumed_at_ms = null;
    return draft;
  } catch (_) {
    return null;
  }
}

function writeDraft(game) {
  const ownerId = currentOwnerId();
  const key = draftKey(ownerId);
  if (!key) return;
  try {
    if (!game) window.localStorage.removeItem(key);
    else {
      const draft = { ...game, owner_id: ownerId, elapsed_base_ms: elapsedMs(game), paused: true, resumed_at_ms: null };
      window.localStorage.setItem(key, JSON.stringify(draft));
    }
  } catch (_) {
    /* no room left on the device */
  }
}

// The clock is saved too, so a reload never sets it back
window.addEventListener("pagehide", () => {
  if (state.currentGame && saving !== "busy" && saving !== "done") writeDraft(state.currentGame);
});

/* ---------------------------------------------------------------- The game */

function lastActionTime(game) {
  return (game?.actions || []).reduce((last, action) => (action.undone ? last : Math.max(last, Number(action.offset_time) || 0)), 0);
}

function elapsedMs(game) {
  if (!game) return 0;
  const running = !game.paused && game.resumed_at_ms ? Math.max(0, Date.now() - Number(game.resumed_at_ms)) : 0;
  return Math.max(Number(game.elapsed_base_ms || 0) + running, lastActionTime(game) * 1000);
}

function elapsedSeconds(game) {
  return Math.min(LAST_SECOND, Math.floor(elapsedMs(game) / 1000));
}

function stopClock(game) {
  game.elapsed_base_ms = elapsedMs(game);
  game.resumed_at_ms = null;
  game.paused = true;
}

function startClock(game) {
  game.paused = false;
  game.resumed_at_ms = Date.now();
}

function computeGameState(game) {
  const pos = {
    blue: { attack: game.initial.blue_attack, defense: game.initial.blue_defense },
    red: { attack: game.initial.red_attack, defense: game.initial.red_defense },
  };
  const score = { blue: 0, red: 0 };
  game.actions.forEach((action) => {
    if (action.undone) return;
    if (action.name === "swap_players") {
      const side = pos[action.side];
      [side.attack, side.defense] = [side.defense, side.attack];
      return;
    }
    const impact = IMPACTS[action.name] || { actor: 1, other: 0 };
    score[action.side] += impact.actor;
    score[action.side === "blue" ? "red" : "blue"] += impact.other;
  });
  return { pos, blue: score.blue, red: score.red };
}

const canSave = ({ blue, red }) => Math.max(blue, red) >= STRICT_TARGET && blue !== red;
const isGoal = (action) => action.name !== "swap_players";

// An automatic switch goes with its goal, but only as long as that team did nothing after it:
// taking back an older goal changes the score, not where people stand now.
function settleSwitches(game) {
  const later = { blue: false, red: false };
  for (let index = game.actions.length - 1; index >= 0; index -= 1) {
    const action = game.actions[index];
    if (action.auto) {
      const goal = game.actions.find((item) => item.group_id === action.group_id && isGoal(item));
      action.undone = Boolean(goal?.undone) && !later[action.side];
    }
    if (!action.undone) later[action.side] = true;
  }
}

// Goals that were taken back leave for good; a switch that stays is from then on an ordinary one.
function dropUndone(game) {
  if (!game?.actions?.some((action) => action.undone)) return;
  game.actions = game.actions.filter((action) => !action.undone);
  const goals = new Set(game.actions.filter(isGoal).map((action) => action.group_id));
  game.actions.forEach((action) => {
    if (action.auto && !goals.has(action.group_id)) {
      action.auto = false;
      action.group_id = null;
    }
  });
}

function recordAction(name, side, position) {
  const game = state.currentGame;
  if (!game || game.paused || saving !== "no") return;
  dropUndone(game);
  const prevScores = computeGameState(game);
  const offset = Math.max(elapsedSeconds(game), lastActionTime(game));
  const goal = name !== "swap_players";
  const group = goal ? (game.nextGroupId = (game.nextGroupId || 1) + 1) : null;
  const add = (action) => game.actions.push({ offset_time: offset, group_id: group, undone: false, side, position: null, player_id: null, ...action });

  add(goal ? { name, position, player_id: prevScores.pos[side][position] } : { name });
  if (goal) {
    // Automatic switch: only after a goal of this team's own player, never because the others scored for them
    const scored = (IMPACTS[name] || { actor: 1 }).actor > 0;
    if (scored && game.autoSwap?.[side]) add({ name: "swap_players", auto: true });
    const nextScores = computeGameState(game);
    if (
      Math.max(prevScores.blue, prevScores.red) < STRICT_TARGET &&
      Math.max(nextScores.blue, nextScores.red) >= STRICT_TARGET
    ) {
      game.dismissedEndPrompt = false;
    }
    if (canSave(nextScores) && !game.dismissedEndPrompt) stopClock(game);
  }
  panel = "score";
  kindsFor = null;
  writeDraft(game);
  renderRecord();
}

function playerById(id) {
  return state.recordPlayers.find((player) => playerId(player) === Number(id)) || null;
}

const nameOf = (id) => playerById(id)?.username || "Player";

function hasInactivePlayer(initial) {
  return SEATS.some((seat) => initial[seat] && !playerById(initial[seat]));
}

function pruneSetup() {
  SEATS.forEach((seat) => {
    if (state.recordSetup[seat] && !playerById(state.recordSetup[seat])) state.recordSetup[seat] = null;
  });
}

/* ---------------------------------------------------------------- Loading */

export async function loadRecord({ force = false, onSession = null } = {}) {
  const root = $("#recordContent");
  if (!root) return;
  bindOnce(root);
  if (!state.recordPlayers.length || force || !state.contactEmail) {
    if (!root.childElementCount) pageLoading(root);
    try {
      const data = await request("/web/record/bootstrap");
      if (data.contact_email !== undefined) state.contactEmail = data.contact_email || "";
      state.seasons = data.seasons || state.seasons;
      if (onSession && data.me) onSession(data.me);
      state.recordPlayers = (data.players || []).sort((a, b) => a.username.localeCompare(b.username));
      syncContactLinks();
    } catch (err) {
      // A game that is going on needs nothing from the server until it is saved
      if (!(state.currentGame && state.recordPlayers.length)) {
        pageError(root, err, () => loadRecord({ force: true, onSession }));
        return;
      }
    }
  }
  pruneSetup();

  // Somebody else signed in: the game on screen was not theirs
  if (state.currentGame && Number(state.currentGame.owner_id) !== currentOwnerId()) {
    state.currentGame = null;
    saving = "no";
    resetScreen();
  }
  renderRecord();
}

/* ---------------------------------------------------------------- Parts */

const cross = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>`;
const kindLabel = (name) => state.actionTypeByName[name]?.label || "Goal";
const kindMark = (action) => pocketIcon(action.name, { team: action.side });
const button = (label, attributes, tone = "") => `<button class="btn" type="button"${tone ? ` data-tone="${tone}"` : ""} ${attributes}><span>${label}</span></button>`;

// Seat: one of the four places. state: "full", "open", "next" (the next player goes here) or "over" (picked)
function seat(key, { id = null, look = "full", live = false }) {
  const [side, role] = key.split("_");
  const word = role === "attack" ? "Attack" : "Defense";
  const name = id ? escapeHtml(nameOf(id)) : "";
  const label = !id ? `${side} ${word}, nobody yet` : live ? `${name}, ${side} ${word}: goal` : `${name}, ${side} ${word}`;
  return `<button class="seat" type="button" data-seat="${key}" data-side="${side}" data-role="${role}" data-state="${look}"${id ? ` data-player="${id}"` : ""}${id && isMe(id) ? ` data-me="yes"` : ""} aria-label="${label}"${live ? ` aria-haspopup="true"` : ` aria-pressed="${look === "over" || look === "next"}"`}><span class="seat-disc">${id ? face(nameOf(id)) : ""}<span class="seat-role">${pocketIcon(role)}</span></span><strong>${id ? name : word}</strong></button>`;
}

const COVERS = {
  asking: "",
  paused: `<span class="play">${ICONS.play}</span>`,
  saving: `<svg class="rt-save" viewBox="0 0 88 88" aria-hidden="true"><circle class="rt-ring" cx="44" cy="44" r="40"/><circle class="rt-arc" cx="44" cy="44" r="40"/></svg><span class="rt-say"><b>Saving…</b></span>`,
  saved: `<svg class="rt-save" viewBox="0 0 88 88" aria-hidden="true"><circle class="rt-ring" cx="44" cy="44" r="40"/><path d="M27 45l12 12 23-25"/></svg><span class="rt-say"><b>Saved</b></span>`,
  failed: `<svg class="rt-save" viewBox="0 0 88 88" aria-hidden="true"><circle class="rt-ring" cx="44" cy="44" r="40"/><path d="M44 25v23M44 61.5v.1"/></svg>`,
};

// SeatTable: blue above, red below. cover: what lies over it when nobody can score.
function seatTable(seats, { auto, live = false, cover = "", say = "", off = false }) {
  const roles = (side) => {
    const none = !seats.some((item) => item.key.startsWith(side) && item.id);
    const on = Boolean(auto[side]);
    return `<button class="rt-sw" type="button" data-roles="${side}"${none || off ? " disabled" : ""} data-auto="${on ? "on" : "off"}" aria-label="Swap ${side} roles${on ? ", switches by itself after each goal" : ""}">${pocketIcon("roles")}</button>`;
  };
  let top = "";
  if (cover === "paused") top = `<button class="rt-cover" type="button" data-do="resume" aria-label="Keep playing">${COVERS.paused}</button>`;
  else if (cover) top = `<div class="rt-cover" data-cover="${cover}" role="status">${COVERS[cover]}${say}</div>`;
  return `<div class="rt"${cover ? ` data-covered="${cover}"` : ""}><div class="rt-seats"${cover ? " inert" : ""}>${seats.map((item) => seat(item.key, { ...item, live })).join("")}</div>${roles("blue")}${live ? "" : `<button class="rt-sw rt-sides" type="button" data-do="sides"${off || !seats.some((item) => item.id) ? " disabled" : ""} aria-label="Swap sides">${pocketIcon("sides")}</button>`}${roles("red")}${top}</div>`;
}

const scoreRow = (score) => `${digits(score.blue, "blue")}<i class="sc-dash"></i>${digits(score.red, "red")}`;

function goalText(action) {
  const name = nameOf(action.player_id);
  return { name: escapeHtml(name), face: face(name, { size: "rec" }), what: `${kindLabel(action.name)}, ${formatClock(action.offset_time)}` };
}

// ScoreCard: the score, and under it the last goal or a question
function scoreCard(score, { last = null, ask = "" } = {}) {
  let row = ask;
  if (!ask) {
    const text = last && goalText(last);
    row = `${last ? `<button class="sc-open" type="button" data-do="goals" aria-label="Show all goals"${isMe(last.player_id) ? ` data-me="yes"` : ""}><span class="sc-ic">${kindMark(last)}</span>${text.face}<span class="sc-text"><strong><span>${text.name}</span>${ICONS.chevron}</strong><small>${text.what}</small></span></button>` : "<span></span>"}<button class="sc-undo" type="button" data-do="undo"${last ? "" : " disabled"}>${pocketIcon("undo")}<span>Undo</span></button>`;
  }
  return `<section class="sc"><div class="sc-score" role="status" aria-label="Blue ${score.blue}, red ${score.red}">${scoreRow(score)}</div><div class="sc-last">${row}</div></section>`;
}

const signed = (points) => (points > 0 ? `+${points}` : `−${Math.abs(points)}`);

// GoalMenu: the six kinds of goals, with what each one does to the score
function goalMenu(key, id) {
  const [side] = key.split("_");
  const other = side === "blue" ? "red" : "blue";
  const kinds = ACTIONS.map((action) => {
    const points = [action.actor && `<i data-team="${side}">${signed(action.actor)}</i>`, action.other && `<i data-team="${other}">${signed(action.other)}</i>`].filter(Boolean).join("");
    return `<button type="button" data-kind="${escapeHtml(action.name)}">${pocketIcon(action.name, { team: side })}<span>${escapeHtml(action.label)}</span><b>${points}</b></button>`;
  }).join("");
  return `<section class="gm" aria-label="Kind of goal"><div class="gm-top"${isMe(id) ? ` data-me="yes"` : ""}>${face(nameOf(id), { size: "rec" })}<strong>${escapeHtml(nameOf(id))}</strong><button class="rec-x" type="button" data-do="score" aria-label="Close">${cross}</button></div><div class="gm-kinds">${kinds}</div></section>`;
}

// GoalList: every goal, the latest at the bottom. A goal taken back stays until the list closes.
function goalList(game, score) {
  const rows = game.actions
    .map((action, index) => ({ action, index }))
    .filter(({ action }) => isGoal(action))
    .map(({ action, index }) => {
      const text = goalText(action);
      return `<div class="gl-r" data-state="${action.undone ? "undone" : "on"}"${isMe(action.player_id) ? ` data-me="yes"` : ""}><span class="sc-ic">${kindMark(action)}</span>${text.face}<span class="sc-text"><strong><span>${text.name}</span></strong><small>${text.what}</small></span><button class="sc-undo" type="button" data-toggle="${index}">${pocketIcon("undo")}<span>${action.undone ? "Redo" : "Undo"}</span></button></div>`;
    });
  return `<section class="gl" aria-label="All goals"><div class="gl-top">${scoreRow(score)}<button class="rec-x" type="button" data-do="score" aria-label="Close">${cross}</button></div><div class="gl-rows"><div>${rows.join("")}</div></div></section>`;
}

/* ---------------------------------------------------------------- Screens */

function renderRecord({ still = false } = {}) {
  const root = $("#recordContent");
  if (!root) return;
  const before = still ? null : seatPlaces(root);
  const benchAt = $(".rec-faces", root)?.scrollLeft || 0;
  const list = $(".gl-rows", root);
  const goalsAt = list ? list.scrollTop : null;
  const focused = root.contains(document.activeElement) ? focusKey(document.activeElement) : "";

  const game = state.authenticated ? state.currentGame : null;
  document.body.classList.toggle("record-live-mode", Boolean(game));
  if (!state.authenticated) root.innerHTML = signedOutScreen();
  else if (game) root.innerHTML = liveScreen(game);
  else {
    const draft = readDraft();
    root.innerHTML = draft ? draftScreen(draft) : setupScreen();
  }
  runClock(root, game);

  const bench = $(".rec-faces", root);
  if (bench) bench.scrollLeft = benchAt;
  const goals = $(".gl-rows", root);
  if (goals) goals.scrollTop = goalsAt ?? goals.scrollHeight;
  if (focused) $(focused, root)?.focus({ preventScroll: true });
  if (before) slideSeats(root, before);
}

function focusKey(element) {
  const attribute = ["data-seat", "data-roles", "data-bench", "data-do", "data-toggle"].find((name) => element.hasAttribute(name));
  return attribute ? `[${attribute}="${element.getAttribute(attribute)}"]` : "";
}

function runClock(root, game) {
  if (state.recordTimerId) window.clearInterval(state.recordTimerId);
  state.recordTimerId = null;
  if (!game || game.paused || saving !== "no") return;
  const text = $("[data-clock]", root);
  state.recordTimerId = window.setInterval(() => {
    if (text) text.textContent = formatClock(elapsedSeconds(game));
  }, 400);
}

// Faces glide to their new place when roles or sides change, so the switch is seen.
function seatPlaces(root) {
  return new Map([...root.querySelectorAll(".seat[data-player]")].map((item) => [item.dataset.player, $(".fc", item).getBoundingClientRect()]));
}

function slideSeats(root, before) {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  root.querySelectorAll(".seat[data-player]").forEach((item) => {
    const from = before.get(item.dataset.player);
    if (!from?.width) return;
    const picture = $(".fc", item);
    const to = picture.getBoundingClientRect();
    const [x, y] = [from.left - to.left, from.top - to.top];
    if (Math.abs(x) + Math.abs(y) < 4) return;
    picture.animate([{ transform: `translate(${x}px, ${y}px)` }, { transform: "none" }], { duration: 260, easing: "ease-out" });
  });
}

// casual: one of the chosen players has no Elo to make fair teams with
const tools = ({ ready, casual = false, off = false }) => {
  const strict = state.recordSetup.game_type === 1;
  const types = [[0, "Free game"], [1, "Strict game"]]
    .map(([type, label]) => `<button type="button" data-type="${type}" aria-pressed="${state.recordSetup.game_type === type}">${label}</button>`)
    .join("");
  return `<div class="rec-tools"${off ? " inert" : ""}><button class="rec-tool" type="button" data-do="fair"${(ready && !casual) || off ? "" : " disabled"}${casual ? ` title="Only for four competitive players"` : ""}>${pocketIcon("fair")}<span>Fair teams</span></button><button class="rec-tool" type="button" data-do="shuffle"${ready || off ? "" : " disabled"}>${pocketIcon("shuffle")}<span>Shuffle</span></button><div class="so"><button class="rec-tool" type="button" data-do="type" aria-expanded="${gameTypeOpen}"><span>${strict ? "Strict game" : "Free game"}</span>${ICONS.chevron}</button>${gameTypeOpen ? `<div class="so-card" role="group" aria-label="Game type">${types}</div>` : ""}</div></div>`;
};

const screen = (table, side, kind) => `<div class="wrap rec" data-screen="${kind}"><div class="rec-t">${table}</div><div class="rec-s">${side}</div></div>`;

function signedOutScreen() {
  const seats = SEATS.map((key) => ({ key, look: "open" }));
  const none = { blue: false, red: false };
  return screen(
    seatTable(seats, { auto: none, cover: "asking", off: true }),
    `${tools({ ready: false, off: true })}<div class="rec-faces" aria-hidden="true">${"<i></i>".repeat(13)}</div><div class="rec-bar">${button("Sign in to record", `data-do="sign-in"`)}</div>`,
    "signed-out"
  );
}

function setupScreen() {
  pruneSetup();
  const setup = state.recordSetup;
  const picked = state.recordSelectedSlot;
  const next = picked || (benchPick ? null : SEATS.find((key) => !setup[key]));
  const seats = SEATS.map((key) => {
    const id = setup[key];
    return { key, id, look: id ? (key === picked ? "over" : "full") : key === next ? "next" : "open" };
  });
  const chosen = SEATS.map((key) => setup[key]).filter(Boolean);
  const ready = chosen.length === 4;
  const casual = chosen.some((id) => !playerById(id).is_competitive);
  const bench = state.recordPlayers
    .filter((player) => !chosen.includes(playerId(player)))
    .map((player) => {
      const id = playerId(player);
      return `<button class="bp" type="button" data-bench="${id}"${isMe(id) ? ` data-me="yes"` : ""}${id === benchPick ? ` data-on="yes"` : ""}>${face(player.username)}<span>${escapeHtml(player.username)}</span></button>`;
    });
  const long = state.recordPlayers.length > LONG_LIST;
  return screen(
    seatTable(seats, { auto: setup.autoSwap }),
    `${tools({ ready, casual })}<div class="rec-faces"${long ? ` data-long="yes"` : ""} role="group" aria-label="Players">${bench.join("")}</div><div class="rec-bar">${button("Start", `data-do="start"${ready ? "" : " disabled"}`)}</div>`,
    "setup"
  );
}

function liveSeats(game, { over = "" } = {}) {
  const { pos } = computeGameState(game);
  return SEATS.map((key) => {
    const [side, role] = key.split("_");
    return { key, id: pos[side][role], look: key === over ? "over" : "full" };
  });
}

// A game that was left open: go on with it, or throw it away
function draftScreen(draft) {
  const gone = hasInactivePlayer(draft.initial);
  const quit = button("Quit without saving", `data-do="quit-draft"`, "danger");
  const say = `<span class="rt-say"><b>This game can't go on</b><small>A player was removed</small></span>`;
  return screen(
    seatTable(liveSeats(draft), { auto: draft.autoSwap || {}, live: true, cover: gone ? "failed" : "paused", say: gone ? say : "" }),
    `<div class="rec-under">${scoreCard(computeGameState(draft), { ask: gone ? "<span></span>" : quit })}</div><div class="rec-bar">${gone ? quit : button("Keep playing", `data-do="resume"`)}</div>`,
    "live"
  );
}

function liveScreen(game) {
  const score = computeGameState(game);
  const savable = canSave(score);
  const atTen = saving === "no" && savable && !game.dismissedEndPrompt;
  const goals = game.actions.filter((action) => isGoal(action) && !action.undone);
  const last = goals[goals.length - 1] || null;
  const quitting = panel === "quit" && saving === "no";
  const refused = saveError?.status >= 400 && saveError.status < 500;

  let cover = "";
  let say = "";
  if (saving === "busy") cover = "saving";
  else if (saving === "done") cover = "saved";
  else if (saving === "failed") {
    cover = "failed";
    say = `<span class="rt-say"><b>Not saved yet</b><small>${escapeHtml(saveError?.message || "Check your internet connection")}</small></span>`;
  } else if (quitting || atTen) cover = "asking";
  else if (game.paused) cover = "paused";

  let under;
  let bar;
  if (saving === "failed") {
    // The server refused it: trying again may never work, so the way out is there too
    under = scoreCard(score, { ask: refused ? button("Quit without saving", `data-do="quit"`, "danger") : "<span></span>" });
    bar = button("Try again", `data-do="save"`);
  } else if (saving !== "no") {
    under = scoreCard(score, { ask: "<span></span>" });
    bar = button("Save", "disabled");
  } else if (quitting) {
    under = scoreCard(score, { ask: button("Quit without saving", `data-do="quit"`, "danger") });
    bar = button("Keep playing", `data-do="score"`);
  } else if (atTen) {
    under = scoreCard(score, { ask: button("Keep playing", `data-do="keep"`, "secondary") });
    bar = button("Save", `data-do="save"`);
  } else {
    if (panel === "kinds" && kindsFor) under = goalMenu(kindsFor, score.pos[kindsFor.split("_")[0]][kindsFor.split("_")[1]]);
    else if (panel === "goals") under = goalList(game, score);
    else under = scoreCard(score, { last });
    bar = button("Save", `data-do="save"${savable ? "" : " disabled"}`);
  }
  const locked = saving !== "no" || quitting || atTen;
  const topBar = `<header class="gb"${locked ? " inert" : ""}><div class="wrap"><button class="rec-x" type="button" data-quit-game data-do="ask-quit" aria-label="Quit the game">${cross}</button><button class="gb-clock" type="button" data-do="pause" aria-label="${game.paused ? "Keep playing" : "Pause"}">${game.paused && !locked ? ICONS.play : pocketIcon("pause")}<span data-clock>${formatClock(elapsedSeconds(game))}</span></button></div></header>`;
  return `${topBar}${screen(
    seatTable(liveSeats(game, { over: panel === "kinds" ? kindsFor : "" }), { auto: game.autoSwap || {}, live: true, cover, say }),
    `<div class="rec-under">${under}</div><div class="rec-bar">${bar}</div>`,
    "live"
  )}`;
}

/* ---------------------------------------------------------------- Taps, long presses and drags */

let bound = false;

function bindOnce(root) {
  if (bound) return;
  bound = true;
  let press = null;

  const forget = () => {
    if (!press) return;
    window.clearTimeout(press.timer);
    press.ghost?.remove();
    root.querySelectorAll("[data-under]").forEach((item) => item.removeAttribute("data-under"));
    press = null;
  };

  const hold = (element) => {
    muteClicksUntil = Date.now() + 700;
    navigator.vibrate?.(12);
    if (element.dataset.roles) toggleAuto(element.dataset.roles);
    else {
      panel = "kinds";
      kindsFor = element.dataset.seat;
      renderRecord();
    }
  };
  const canHold = (element) => element && !element.disabled && (element.dataset.roles || (element.dataset.seat && state.currentGame));

  root.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || press) return;
    const element = event.target.closest("[data-seat], [data-roles], [data-bench]");
    if (!element || element.disabled) return;
    const drag = !state.currentGame && (element.dataset.bench || (element.dataset.seat && element.dataset.player));
    press = { id: event.pointerId, element, x: event.clientX, y: event.clientY, drag: Boolean(drag), touch: event.pointerType === "touch" };
    if (canHold(element)) {
      press.timer = window.setTimeout(() => {
        const target = press?.element;
        forget();
        if (target) hold(target);
      }, HOLD);
    }
  });

  root.addEventListener("pointermove", (event) => {
    if (!press || event.pointerId !== press.id) return;
    const [x, y] = [event.clientX - press.x, event.clientY - press.y];
    if (!press.ghost) {
      if (Math.hypot(x, y) < DRAG) return;
      window.clearTimeout(press.timer);
      // Sideways on a list that slides: that is the finger looking for somebody
      const sliding = press.touch && press.element.closest(".rec-faces[data-long]") && Math.abs(x) > Math.abs(y);
      if (!press.drag || sliding) {
        forget();
        return;
      }
      root.setPointerCapture(press.id);
      press.ghost = $(".fc", press.element).cloneNode(true);
      press.ghost.classList.add("rec-ghost");
      document.body.append(press.ghost);
      press.element.dataset.under = "gone";
    }
    press.ghost.style.translate = `${event.clientX}px ${event.clientY}px`;
    const over = document.elementFromPoint(event.clientX, event.clientY)?.closest("[data-seat]");
    if (over !== press.over) {
      press.over?.removeAttribute("data-under");
      press.over = over && over !== press.element ? over : null;
      if (press.over) press.over.dataset.under = "yes";
    }
  });

  root.addEventListener("pointerup", (event) => {
    if (!press || event.pointerId !== press.id) return;
    const { ghost, element, over } = press;
    const outside = !document.elementFromPoint(event.clientX, event.clientY)?.closest(".rt");
    forget();
    if (!ghost) return;
    muteClicksUntil = Date.now() + 300;
    if (over) place(element.dataset.bench ? { player: Number(element.dataset.bench) } : { seat: element.dataset.seat }, over.dataset.seat);
    else if (outside && element.dataset.seat) state.recordSetup[element.dataset.seat] = null;
    state.recordSelectedSlot = null;
    renderRecord({ still: true });
  });
  root.addEventListener("pointercancel", forget);

  // Right click, or the menu key: same as a long press
  root.addEventListener("contextmenu", (event) => {
    const element = event.target.closest("[data-seat], [data-roles], [data-bench]");
    if (!element) return;
    event.preventDefault();
    forget();
    if (Date.now() < muteClicksUntil) return;
    if (canHold(element)) hold(element);
  });

  root.addEventListener("click", (event) => {
    if (Date.now() < muteClicksUntil) return;
    const element = event.target.closest("button");
    if (element) tap(element);
  });

  // With a mouse the wheel moves the long list of players too
  root.addEventListener("wheel", (event) => {
    const list = event.target.closest(".rec-faces[data-long]");
    if (!list || Math.abs(event.deltaX) > Math.abs(event.deltaY) || list.scrollWidth <= list.clientWidth) return;
    event.preventDefault();
    list.scrollLeft += event.deltaY;
  }, { passive: false });

  document.addEventListener("click", (event) => {
    if (!event.target.closest(".so")) closeGameType();
  });
  document.addEventListener("app:dismiss-popovers", () => {
    closeGameType();
    if (state.route === "/record" && state.currentGame && saving === "no" && panel !== "score") {
      dropUndone(state.currentGame);
      resetScreen();
      renderRecord();
    }
  });
}

function closeGameType() {
  if (!gameTypeOpen) return;
  gameTypeOpen = false;
  if (state.route === "/record") renderRecord();
}

function toggleAuto(side) {
  const target = state.currentGame || state.recordSetup;
  target.autoSwap[side] = !target.autoSwap[side];
  if (state.currentGame) writeDraft(state.currentGame);
  renderRecord();
}

// Puts a player from the list, or from another place, in a place. Two places trade.
function place(from, to) {
  const setup = state.recordSetup;
  if (from.seat) [setup[to], setup[from.seat]] = [setup[from.seat], setup[to]];
  else setup[to] = from.player;
}

function tap(element) {
  const { seat: key, roles, bench, kind, toggle, type } = element.dataset;
  const game = state.currentGame;
  const setup = state.recordSetup;

  if (key && game) {
    recordAction("goal", ...key.split("_"));
  } else if (key) {
    const picked = state.recordSelectedSlot;
    let next = null;
    if (benchPick) place({ player: benchPick }, key);
    else if (picked === key) setup[key] = null; // a second tap puts the player back in the list
    else if (picked && (setup[picked] || setup[key])) place({ seat: picked }, key);
    else next = key;
    state.recordSelectedSlot = next;
    benchPick = null;
    renderRecord();
  } else if (bench) {
    const id = Number(bench);
    const to = state.recordSelectedSlot || SEATS.find((item) => !setup[item]);
    if (to) place({ player: id }, to);
    else benchPick = benchPick === id ? null : id;
    if (to) state.recordSelectedSlot = null;
    renderRecord();
  } else if (roles && game) {
    recordAction("swap_players", roles, null);
  } else if (roles) {
    place({ seat: `${roles}_attack` }, `${roles}_defense`);
    renderRecord();
  } else if (kind) {
    if (kindsFor) recordAction(kind, ...kindsFor.split("_"));
  } else if (toggle) {
    game.actions[Number(toggle)].undone = !game.actions[Number(toggle)].undone;
    settleSwitches(game);
    writeDraft(game);
    renderRecord();
  } else if (type) {
    setup.game_type = Number(type);
    gameTypeOpen = false;
    renderRecord();
  } else DOES[element.dataset.do]?.(element);
}

const DOES = {
  "sign-in": () => openLoginHandler(),
  type: () => {
    gameTypeOpen = !gameTypeOpen;
    renderRecord();
  },
  sides: () => {
    const setup = state.recordSetup;
    place({ seat: "blue_attack" }, "red_attack");
    place({ seat: "blue_defense" }, "red_defense");
    // The switch belongs to the team, so it goes with them
    [setup.autoSwap.blue, setup.autoSwap.red] = [setup.autoSwap.red, setup.autoSwap.blue];
    renderRecord();
  },
  shuffle: () => {
    const setup = state.recordSetup;
    const ids = SEATS.map((key) => setup[key]);
    const before = ids.join();
    while (ids.join() === before) ids.sort(() => Math.random() - 0.5);
    SEATS.forEach((key, index) => {
      setup[key] = ids[index];
    });
    renderRecord();
  },
  fair: fairTeams,
  start: startGame,
  resume: () => {
    const draft = state.currentGame ? null : readDraft();
    if (draft) state.currentGame = draft;
    const game = state.currentGame;
    if (!game) return;
    saving = "no";
    resetScreen();
    // At ten the question comes first, and the clock waits for the answer
    if (!canSave(computeGameState(game)) || game.dismissedEndPrompt) startClock(game);
    writeDraft(game);
    renderRecord();
  },
  pause: () => {
    const game = state.currentGame;
    if (game.paused) startClock(game);
    else stopClock(game);
    dropUndone(game);
    resetScreen();
    writeDraft(game);
    renderRecord();
  },
  goals: () => {
    panel = "goals";
    renderRecord();
  },
  score: () => {
    dropUndone(state.currentGame);
    resetScreen();
    writeDraft(state.currentGame);
    renderRecord();
  },
  undo: () => {
    const game = state.currentGame;
    const last = game.actions.findLast((action) => isGoal(action) && !action.undone);
    if (!last) return;
    last.undone = true;
    settleSwitches(game);
    dropUndone(game);
    writeDraft(game);
    renderRecord();
  },
  keep: () => {
    const game = state.currentGame;
    game.dismissedEndPrompt = true;
    startClock(game);
    writeDraft(game);
    renderRecord();
  },
  "ask-quit": () => {
    dropUndone(state.currentGame);
    resetScreen();
    panel = "quit";
    renderRecord();
  },
  quit: () => {
    stopRecordTimer();
    state.currentGame = null;
    saving = "no";
    saveError = null;
    writeDraft(null);
    loadRecord({ force: !state.recordPlayers.length });
  },
  "quit-draft": () => {
    writeDraft(null);
    renderRecord();
  },
  save: saveGame,
};

// Fair is who plays with whom, not on which side. New teams get their side by chance;
// teams that were fair already trade sides, so that a tap always does something.
async function fairTeams(element) {
  const setup = state.recordSetup;
  const ids = SEATS.map((key) => setup[key]).filter(Boolean);
  if (ids.length !== 4) return;
  element.disabled = true;
  try {
    const split = await request("/web/balance", { method: "POST", body: JSON.stringify({ player_ids: ids }) });
    const teams = [split.blue_team, split.red_team];
    const isFirst = (seat) => teams[0].some((player) => playerId(player) === setup[seat]);
    const sameTeams = isFirst("blue_attack") === isFirst("blue_defense");
    if (sameTeams ? isFirst("blue_attack") : Math.random() < 0.5) teams.reverse();
    // The switch belongs to the team, so it goes with them
    if (sameTeams) [setup.autoSwap.blue, setup.autoSwap.red] = [setup.autoSwap.red, setup.autoSwap.blue];
    ["blue", "red"].forEach((side, index) => {
      const team = teams[index];
      const attack = team.find((player) => player.recommended_position === "attack") || team[0];
      setup[`${side}_attack`] = playerId(attack);
      setup[`${side}_defense`] = playerId(team.find((player) => player !== attack));
    });
    renderRecord();
  } catch (err) {
    toast(err.message, "error");
    if (err.status) await loadRecord({ force: true });
    else renderRecord();
  }
}

function startGame() {
  const setup = state.recordSetup;
  const now = Date.now();
  state.currentGame = {
    owner_id: currentOwnerId(),
    started_at: new Date(now).toISOString(),
    game_type: setup.game_type,
    initial: Object.fromEntries(SEATS.map((key) => [key, setup[key]])),
    autoSwap: { ...setup.autoSwap },
    actions: [],
    nextGroupId: 1,
    elapsed_base_ms: 0,
    resumed_at_ms: now,
    paused: false,
    dismissedEndPrompt: false,
  };
  saving = "no";
  saveError = null;
  state.recordSelectedSlot = null;
  resetScreen();
  writeDraft(state.currentGame);
  track("record.start", { game_type: setup.game_type });
  window.scrollTo({ top: 0 });
  renderRecord({ still: true });
}

/* ---------------------------------------------------------------- Saving */

async function saveGame() {
  const game = state.currentGame;
  if (!game || saving === "busy" || saving === "done") return;
  dropUndone(game);
  if (!game.paused) stopClock(game); // trying again later does not make the game longer
  const active = [...game.actions];
  while (active.length && active[active.length - 1].name === "swap_players") active.pop();
  resetScreen();
  saving = "busy";
  saveError = null;
  writeDraft(game);
  renderRecord();

  try {
    const saved = await request("/web/games/standard", {
      method: "POST",
      body: JSON.stringify({
        started_at: game.started_at,
        game_type: game.game_type === 1 ? "strict" : "free",
        duration_seconds: elapsedSeconds(game),
        teams: {
          red: { attack: game.initial.red_attack, defense: game.initial.red_defense },
          blue: { attack: game.initial.blue_attack, defense: game.initial.blue_defense },
        },
        actions: active.map((action) => ({
          type: action.name,
          side: action.side,
          position: action.position,
          offset_seconds: action.offset_time,
        })),
      }),
    });
    track("record.save_success", { game_id: saved.game_id });

    if (Array.isArray(saved.unlocked_achievements) && saved.unlocked_achievements.length) {
      const byPlayer = new Map();
      saved.unlocked_achievements.forEach((item) => {
        const who = isMe(item.player_id) ? "You" : item.username || "Player";
        const titles = byPlayer.get(who) || [];
        titles.push(item.title);
        byPlayer.set(who, titles);
      });
      byPlayer.forEach((titles, who) => {
        toast(`${who} unlocked ${titles.join(", ")}!`, "ach", 5500);
      });
    }

    // Next game: the same four, on the other sides. The automatic switch goes with its team.
    state.recordSetup.blue_attack = game.initial.red_attack;
    state.recordSetup.blue_defense = game.initial.red_defense;
    state.recordSetup.red_attack = game.initial.blue_attack;
    state.recordSetup.red_defense = game.initial.blue_defense;
    state.recordSetup.autoSwap = { blue: Boolean(game.autoSwap?.red), red: Boolean(game.autoSwap?.blue) };
    state.recordSetup.game_type = game.game_type;

    saving = "done";
    writeDraft(null);
    const players = state.recordPlayers;
    invalidateData();
    state.recordPlayers = players; // the names on this screen
    renderRecord();
    savedTimer = window.setTimeout(() => {
      savedTimer = null;
      stopRecordTimer();
      state.currentGame = null;
      saving = "no";
      loadRecord({ force: true });
    }, 1200);
  } catch (err) {
    saving = "failed";
    saveError = err;
    renderRecord();
  }
}
