import { request } from "./api.js";
import { $, $$, closeModal, escapeHtml, hideMessage, openModal, setText, showMessage } from "./dom.js";
import { applySessionPayload, renderSession } from "./session.js";
import { avatarSvg, refreshAvatars } from "./avatars.js";
import { ACTION_LABELS, ACTIONS, IMPACTS, SELECT_IDS, STORAGE, STRICT_GAME_TYPE, STRICT_TARGET, state } from "./state.js";
import { asNumber, formatClock, getPlayer, playerId, playerName } from "./utils.js";
import { setBusy, toast } from "./ui.js";
import { track } from "./telemetry.js";

const PLAYER_POPOVER_COORDS = {
  "blue:attack": { x: "30%", y: "24%", className: "from-blue" },
  "blue:defense": { x: "76%", y: "24%", className: "from-blue" },
  "red:defense": { x: "24%", y: "76%", className: "from-red" },
  "red:attack": { x: "70%", y: "76%", className: "from-red" },
};

const DEFAULT_SCORING_ACTION = "goal";
const SPECIAL_ACTIONS = ACTIONS.filter((action) => action.name !== DEFAULT_SCORING_ACTION);
const SETUP_ORDER = ["blue_attack", "blue_defense", "red_defense", "red_attack"];
const SETUP_LABELS = {
  blue_attack: { side: "blue", position: "attack", sideLabel: "Blue", roleLabel: "Attack" },
  blue_defense: { side: "blue", position: "defense", sideLabel: "Blue", roleLabel: "Defense" },
  red_defense: { side: "red", position: "defense", sideLabel: "Red", roleLabel: "Defense" },
  red_attack: { side: "red", position: "attack", sideLabel: "Red", roleLabel: "Attack" },
};

export async function loadRecordBootstrap({ force = false } = {}) {
  if (state.loaded.record && !force) return;
  hideMessage("#recorderMessage");
  try {
    const data = await request("/web/record/bootstrap");
    applySessionPayload(data.me);
    state.seasons = data.seasons || [];
    state.players = data.players || [];
    if (!state.authenticated) {
      renderRecordLocked();
      state.loaded.record = true;
      return;
    }
    track("record.open", { player_count: state.players.length });
    populatePlayerSelects();
    updateGameTypeControls();
    checkDraft();
    state.loaded.record = true;
  } catch (error) {
    showMessage("#recorderMessage", `Could not load the recorder: ${error.message}`, "error");
    renderSession(error);
  }
}

export function renderRecordLocked() {
  if (state.currentGame) {
    saveDraft();
    stopTimer();
    state.currentGame = null;
  }
  $("#recordLocked")?.classList.remove("hidden");
  $("#draftBanner")?.classList.add("hidden");
  $("#setupCard")?.classList.add("hidden");
  $("#tableStage")?.classList.add("hidden");
  $("#liveControls")?.classList.add("hidden");
  $(".record-layout")?.classList.remove("live-recording", "setup-only");
  $("#tableActionPopover")?.classList.add("hidden");
}

function populatePlayerSelects() {
  ensureSetupDefaults();
  renderRecordPreview();
}

function ensureSetupDefaults() {
  const defaults = state.players.slice(0, 4).map((player) => playerId(player));
  state.setupIds = {
    blue_attack: Number(state.setupIds?.blue_attack || defaults[0] || 0),
    blue_defense: Number(state.setupIds?.blue_defense || defaults[1] || 0),
    red_defense: Number(state.setupIds?.red_defense || defaults[2] || 0),
    red_attack: Number(state.setupIds?.red_attack || defaults[3] || 0),
  };
  if (state.activeSetupKey && !SETUP_ORDER.includes(state.activeSetupKey)) {
    state.activeSetupKey = null;
  }
}

function selectedSetupIds() {
  ensureSetupDefaults();
  state.setupIds = {
    red_attack: Number(state.setupIds?.red_attack || 0),
    red_defense: Number(state.setupIds?.red_defense || 0),
    blue_attack: Number(state.setupIds?.blue_attack || 0),
    blue_defense: Number(state.setupIds?.blue_defense || 0),
  };
  return state.setupIds;
}

function setupLooksValid() {
  const ids = selectedSetupIds();
  const values = Object.values(ids);
  return values.every((id) => Number.isFinite(id) && id > 0) && new Set(values).size === 4;
}

function syncSetupSelectOptions() {
  // Kept for draft compatibility with older markup. The setup now uses slot + roster taps.
}

function setupKeyFromSelector(selectorOrKey) {
  if (SETUP_LABELS[selectorOrKey]) return selectorOrKey;
  return Object.entries(SELECT_IDS).find(([, selectId]) => selectId === selectorOrKey)?.[0];
}

function setSetupValue(selectorOrKey, value) {
  const key = setupKeyFromSelector(selectorOrKey);
  if (key) state.setupIds = { ...(state.setupIds || {}), [key]: Number(value) };
}

function gamesPlayedLabel(player) {
  const games = Number(player?.games_played || 0);
  return `${games} game${games === 1 ? "" : "s"}`;
}

function roleSlotMarkup(key, ids, duplicateSet) {
  const meta = SETUP_LABELS[key];
  const selectedId = ids[key];
  const player = getPlayer(selectedId);
  const duplicated = duplicateSet.has(String(selectedId));
  const active = state.activeSetupKey === key;
  return `
    <article class="setup-assignment ${escapeHtml(meta.side)} ${active ? "active" : ""} ${duplicated ? "duplicate" : ""}" data-setup-slot="${escapeHtml(key)}">
      <button class="setup-slot-button" type="button" data-setup-slot="${escapeHtml(key)}" aria-label="Choose ${escapeHtml(meta.sideLabel)} ${escapeHtml(meta.roleLabel)}">
        ${avatarSvg(playerName(player), "avatar setup-avatar")}
        <span>
          <strong>${escapeHtml(playerName(player))}</strong>
          <small>${escapeHtml(meta.sideLabel)} ${escapeHtml(meta.roleLabel)}</small>
        </span>
      </button>
      <div class="setup-card-actions">
        <button class="ghost-button tiny" type="button" data-setup-action="swap-role" data-setup-side="${escapeHtml(meta.side)}">Swap role</button>
        <button class="ghost-button tiny" type="button" data-setup-action="swap-side" data-setup-position="${escapeHtml(meta.position)}">Swap side</button>
      </div>
    </article>
  `;
}

function sortedRosterPlayers() {
  return [...state.players].sort((a, b) => {
    const gamesDiff = Number(b?.games_played || 0) - Number(a?.games_played || 0);
    if (gamesDiff) return gamesDiff;
    return playerName(a).localeCompare(playerName(b));
  });
}

function rosterPlayerMarkup(player, assignedKeys) {
  const id = playerId(player);
  const assignedKey = assignedKeys.get(String(id));
  const assignedMeta = assignedKey ? SETUP_LABELS[assignedKey] : null;
  return `
    <button class="setup-roster-player ${assignedKey ? "assigned" : ""}" type="button" data-roster-player="${escapeHtml(id)}">
      ${avatarSvg(playerName(player), "avatar roster-avatar")}
      <span>
        <strong>${escapeHtml(playerName(player))}</strong>
        <small>${escapeHtml(assignedMeta ? `On table · ${assignedMeta.sideLabel} ${assignedMeta.roleLabel}` : gamesPlayedLabel(player))}</small>
      </span>
    </button>
  `;
}

function renderSetupPlayerPickerModal() {
  const modal = $("#setupPlayerModal");
  const title = $("#setupPlayerPickerTitle");
  const copy = $("#setupPlayerPickerCopy");
  const content = $("#setupPlayerPickerContent");
  const key = state.activeSetupKey;
  const meta = SETUP_LABELS[key];
  if (!modal || !content || !meta) return;

  const ids = selectedSetupIds();
  const assignedKeys = new Map(Object.entries(ids).filter(([, id]) => id).map(([slotKey, id]) => [String(id), slotKey]));
  if (title) title.textContent = `Choose ${meta.sideLabel} ${meta.roleLabel}`;
  if (copy) {
    copy.textContent = "Players are sorted by current-season games. Pick a player to fill this slot; picking someone already seated swaps the two slots.";
  }
  content.innerHTML = sortedRosterPlayers().map((player) => rosterPlayerMarkup(player, assignedKeys)).join("")
    || `<div class="empty-state">No players available.</div>`;
  refreshAvatars(modal);
}

function openSetupPlayerPicker(key) {
  if (!SETUP_LABELS[key]) return;
  state.activeSetupKey = key;
  renderSetupAssignments();
  renderSetupPlayerPickerModal();
  openModal($("#setupPlayerModal"));
}

function renderSetupAssignments() {
  const container = $("#setupAssignments");
  if (!container) return;
  const ids = selectedSetupIds();
  const duplicateIds = Object.values(ids).filter((id, index, list) => id && list.indexOf(id) !== index);
  const duplicateSet = new Set(duplicateIds.map(String));
  const blueCards = ["blue_attack", "blue_defense"].map((key) => roleSlotMarkup(key, ids, duplicateSet)).join("");
  const redCards = ["red_defense", "red_attack"].map((key) => roleSlotMarkup(key, ids, duplicateSet)).join("");
  const valid = setupLooksValid();
  container.innerHTML = `
    <div class="setup-table-builder">
      <div class="setup-team-row blue-row" aria-label="Blue team slots">${blueCards}</div>
      <div class="setup-team-row red-row" aria-label="Red team slots">${redCards}</div>
    </div>
    ${valid ? "" : `<div class="setup-warning">Choose four different players before starting.</div>`}
  `;
  const startButton = $("#startGameButton");
  const balanceButton = $("#balanceTeamsButton");
  if (startButton) startButton.disabled = !valid;
  if (balanceButton) balanceButton.disabled = !valid;
  refreshAvatars(container);
}

export function handleSetupChange() {
  state.setupIds = selectedSetupIds();
  hideMessage("#recorderMessage");
  $("#balanceExplanation")?.classList.add("hidden");
  syncSetupSelectOptions();
  renderRecordPreview();
}

export function selectSetupSlot(key) {
  if (state.currentGame || !SETUP_LABELS[key]) return;
  track("record.setup_slot_select", { slot: key });
  openSetupPlayerPicker(key);
}

export function assignSetupPlayer(playerIdValue) {
  if (state.currentGame) return;
  ensureSetupDefaults();
  const targetKey = state.activeSetupKey;
  const targetPlayerId = Number(playerIdValue);
  if (!targetPlayerId || !SETUP_LABELS[targetKey]) return;

  const ids = selectedSetupIds();
  const previousTargetPlayer = ids[targetKey];
  const sourceEntry = Object.entries(ids).find(([, id]) => Number(id) === targetPlayerId);
  if (sourceEntry && sourceEntry[0] !== targetKey) {
    setSetupValue(sourceEntry[0], previousTargetPlayer);
  }
  setSetupValue(targetKey, targetPlayerId);
  track("record.setup_player_assign", { slot: targetKey, player_id: targetPlayerId });
  state.activeSetupKey = null;
  closeModal($("#setupPlayerModal"));
  handleSetupChange();
}

export function closeSetupPlayerPicker() {
  if (state.currentGame) return;
  state.activeSetupKey = null;
  closeModal($("#setupPlayerModal"));
  renderRecordPreview();
}

export function swapSetupRoles(side) {
  if (state.currentGame) return;
  const ids = selectedSetupIds();
  const attack = side === "red" ? "red_attack" : "blue_attack";
  const defense = side === "red" ? "red_defense" : "blue_defense";
  setSetupValue(attack, ids[defense]);
  setSetupValue(defense, ids[attack]);
  state.activeSetupKey = null;
  track("record.setup_swap_roles", { side });
  handleSetupChange();
}

export function switchSetupTeams() {
  if (state.currentGame) return;
  const ids = selectedSetupIds();
  setSetupValue("red_attack", ids.blue_attack);
  setSetupValue("red_defense", ids.blue_defense);
  setSetupValue("blue_attack", ids.red_attack);
  setSetupValue("blue_defense", ids.red_defense);
  state.activeSetupKey = null;
  track("record.setup_switch_teams", {});
  handleSetupChange();
}

export function swapSetupAcrossSides(position) {
  if (state.currentGame) return;
  const ids = selectedSetupIds();
  const redKey = position === "attack" ? "red_attack" : "red_defense";
  const blueKey = position === "attack" ? "blue_attack" : "blue_defense";
  setSetupValue(redKey, ids[blueKey]);
  setSetupValue(blueKey, ids[redKey]);
  state.activeSetupKey = null;
  track("record.setup_swap_sides", { position });
  handleSetupChange();
}

function setupActorEntries() {
  const ids = selectedSetupIds();
  return [
    { side: "red", position: "attack", player: getPlayer(ids.red_attack) },
    { side: "red", position: "defense", player: getPlayer(ids.red_defense) },
    { side: "blue", position: "defense", player: getPlayer(ids.blue_defense) },
    { side: "blue", position: "attack", player: getPlayer(ids.blue_attack) },
  ];
}

function validateSetup() {
  const ids = selectedSetupIds();
  const values = Object.values(ids);
  if (values.some((id) => !Number.isFinite(id) || id <= 0)) throw new Error("Choose four players first.");
  if (new Set(values).size !== 4) throw new Error("Each position needs a different player.");
  hideMessage("#recorderMessage");
  return ids;
}

function buildInitialPlayers(ids) {
  return {
    red: { attack: getPlayer(ids.red_attack), defense: getPlayer(ids.red_defense) },
    blue: { attack: getPlayer(ids.blue_attack), defense: getPlayer(ids.blue_defense) },
  };
}

function clonePlayers(players) {
  return {
    red: { attack: { ...players.red.attack }, defense: { ...players.red.defense } },
    blue: { attack: { ...players.blue.attack }, defense: { ...players.blue.defense } },
  };
}

function actorEntries(game) {
  return [
    { side: "red", position: "attack", player: game.players.red.attack },
    { side: "red", position: "defense", player: game.players.red.defense },
    { side: "blue", position: "defense", player: game.players.blue.defense },
    { side: "blue", position: "attack", player: game.players.blue.attack },
  ];
}

function targetLabel(gameType) {
  return `Save at ${STRICT_TARGET}+`;
}

export function updateGameTypeControls() {
  renderRecordPreview();
}

export function currentElapsed() {
  const game = state.currentGame;
  if (!game) return 0;
  if (game.locked || game.paused) return asNumber(game.elapsedBase, game.durationSeconds || 0);
  return asNumber(game.elapsedBase) + ((Date.now() - (game.startedMs || Date.now())) / 1000);
}

function renderClockOnly() {
  setText("#liveClock", formatClock(currentElapsed()));
}

function startTimer() {
  stopTimer();
  state.timerId = setInterval(renderClockOnly, 300);
}

function stopTimer() {
  if (state.timerId) clearInterval(state.timerId);
  state.timerId = null;
}

function actionDelta(action) {
  const impact = IMPACTS[action.name] || { actor: 0, other: 0 };
  if (action.side === "red") return { red: impact.actor, blue: impact.other };
  return { red: impact.other, blue: impact.actor };
}

function swapTeam(players, side) {
  const previousAttack = players[side].attack;
  players[side].attack = players[side].defense;
  players[side].defense = previousAttack;
}

function recomputeGame() {
  const game = state.currentGame;
  if (!game) return;
  game.players = clonePlayers(game.initialPlayers);
  game.scores = { red: 0, blue: 0 };
  game.locked = false;
  game.durationSeconds = asNumber(game.elapsedBase);

  for (const action of game.actions) {
    if (action.name === "swap_players") {
      swapTeam(game.players, action.side);
      continue;
    }
    const delta = actionDelta(action);
    game.scores.red += delta.red;
    game.scores.blue += delta.blue;
  }
}

function scoringActionsCount(game) {
  return (game?.actions || []).filter((action) => action.name !== "swap_players").length;
}

function gameCanBeSaved(game) {
  if (!game) return false;
  return game.scores.red !== game.scores.blue && Math.max(game.scores.red, game.scores.blue) >= STRICT_TARGET;
}

function roleBadgeMarkup(position) {
  const isAttack = position === "attack";
  const paths = isAttack
    ? `<path d="M14.5 17.5 3 6V3h3l11.5 11.5"></path><path d="m13 19 6-6"></path><path d="m16 16 4 4"></path><path d="m19 21 2-2"></path>`
    : `<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z"></path>`;
  return `
    <span class="table-role-badge ${isAttack ? "attack" : "defense"}" aria-hidden="true">
      <svg viewBox="0 0 24 24" focusable="false">${paths}</svg>
    </span>
  `;
}

function renderTablePlayers(game = state.currentGame) {
  const container = $("#tablePlayers");
  if (!container) return;
  const entries = game ? actorEntries(game) : setupActorEntries();
  container.innerHTML = entries.map((entry) => {
    const key = `${entry.side}:${entry.position}`;
    const selected = game?.selectedActor === key;
    const player = entry.player || {};
    const role = entry.position === "attack" ? "Attack" : "Defense";
    const buttonContent = `
      <span class="table-avatar-wrap">
        ${avatarSvg(playerName(player), "avatar table-avatar")}
        ${roleBadgeMarkup(entry.position)}
      </span>
      <strong>${escapeHtml(playerName(player))}</strong>
      <span class="table-role-label">${escapeHtml(role)}</span>
    `;
    return `
      <div class="table-player ${escapeHtml(entry.side)} ${selected ? "selected" : ""}" data-position="${escapeHtml(key)}" data-role="${escapeHtml(entry.position)}">
        ${game ? `<button type="button" data-actor="${escapeHtml(key)}" ${game.locked ? "disabled" : ""} aria-label="Score regular goal for ${escapeHtml(playerName(player))}, ${escapeHtml(role)}. Hold for special goals">${buttonContent}</button>` : buttonContent}
      </div>
    `;
  }).join("");
  refreshAvatars(container);
}

export function renderRecordPreview() {
  if (!state.authenticated) {
    renderRecordLocked();
    return;
  }
  if (state.currentGame) return;
  $("#recordLocked")?.classList.add("hidden");
  syncSetupSelectOptions();
  renderSetupAssignments();
  $("#setupCard")?.classList.remove("hidden");
  $("#tableStage")?.classList.add("hidden");
  $("#liveControls")?.classList.add("hidden");
  $(".record-layout")?.classList.remove("live-recording");
  $(".record-layout")?.classList.add("setup-only");
  $("#foosballTable")?.classList.add("preview-mode");
  const gameType = Number($("#gameTypeSelect")?.value || 0);
  const targetScore = STRICT_TARGET;
  setText("#liveGameType", gameType === STRICT_GAME_TYPE ? "Strict" : "Preview");
  setText("#scoreTargetLabel", targetLabel(gameType));
  setText("#scoreTarget", String(targetScore));
  setText("#redScore", "0");
  setText("#blueScore", "0");
  setText("#liveClock", "00:00");
  $("#strictStopNotice")?.classList.add("hidden");
  const popover = $("#tableActionPopover");
  if (popover) {
    popover.className = "table-action-popover hidden";
    popover.innerHTML = "";
  }
  renderTablePlayers(null);
}

export function renderLiveGame() {
  const game = state.currentGame;
  $("#setupCard")?.classList.toggle("hidden", Boolean(game));
  $("#tableStage")?.classList.toggle("hidden", !game);
  $("#liveControls")?.classList.toggle("hidden", !game);
  $(".record-layout")?.classList.toggle("live-recording", Boolean(game));
  $(".record-layout")?.classList.toggle("setup-only", !game);
  $("#foosballTable")?.classList.toggle("preview-mode", !game);
  if (!game) {
    renderRecordPreview();
    return;
  }

  setText("#liveGameType", game.locked ? "Complete" : game.paused ? "Paused" : game.gameType === STRICT_GAME_TYPE ? "Strict" : "Free");
  setText("#liveClock", formatClock(currentElapsed()));
  setText("#redScore", String(game.scores.red));
  setText("#blueScore", String(game.scores.blue));
  setText("#scoreTargetLabel", targetLabel(game.gameType));
  setText("#scoreTarget", String(game.targetScore));
  $("#strictStopNotice")?.classList.toggle("hidden", !gameCanBeSaved(game));
  const scoringCount = scoringActionsCount(game);
  setText("#actionCount", `${scoringCount} scoring event${scoringCount === 1 ? "" : "s"}`);

  const paused = Boolean(game.paused);
  const locked = Boolean(game.locked);
  $("#undoButton").disabled = game.actions.length === 0;
  $("#saveGameButton").disabled = !gameCanBeSaved(game);
  $("#swapRedButton").disabled = locked || paused;
  $("#swapBlueButton").disabled = locked || paused;
  const clockButton = $("#pauseGameButton");
  clockButton?.classList.toggle("hidden", locked);
  clockButton?.classList.toggle("paused", paused);
  clockButton?.setAttribute("aria-label", paused ? "Resume game" : "Pause game");
  if (clockButton) clockButton.title = paused ? "Resume game" : "Pause game";

  const sheet = $("#playerActionSheet");
  const hint = $("#selectPlayerHint");
  const hasSelection = Boolean(game.selectedActor);
  const hasSwapPrompt = Boolean(game.pendingSwapPrompt && !paused && !locked);
  const hasActionBox = hasSelection || hasSwapPrompt;
  sheet?.classList.toggle("hidden", !hasActionBox);
  hint?.classList.toggle("hidden", hasActionBox);

  if (hasSelection) {
    const [side, position] = game.selectedActor.split(":");
    const selected = game.players[side][position];
    $("#selectedPlayerContextLabel")?.classList.remove("hidden");
    setText("#selectedPlayerContextLabel", "Special goals");
    setText("#selectedPlayerLabel", `${playerName(selected)} · ${position}`);
  } else if (hasSwapPrompt) {
    $("#selectedPlayerContextLabel")?.classList.add("hidden");
    setText("#selectedPlayerLabel", "Any teammates swapping positions?");
  }

  renderTablePlayers(game);
  renderActionDeck(game);
  renderTableActionPopover(game);
  renderActionList(game);
  saveDraft();
}

function actionTone(action) {
  const impact = IMPACTS[action.name] || { actor: 0, other: 0 };
  const net = asNumber(impact.actor) - asNumber(impact.other);
  if (action.name === "suicide_goal" || impact.actor < 0) return "dangerous";
  return net > 0 ? "positive" : "";
}

function projectedScoreForAction(game, actionName) {
  if (!game?.selectedActor) return null;
  const [side] = game.selectedActor.split(":");
  const action = { name: actionName, side };
  const delta = actionDelta(action);
  return {
    red: game.scores.red + delta.red,
    blue: game.scores.blue + delta.blue,
  };
}

function actionDisabledReason(game, action) {
  if (!game) return "";
  if (game.locked) return "Game complete";
  if (game.paused) return "Resume first";
  const projected = projectedScoreForAction(game, action.name);
  if (!projected) return "Pick a player first";
  return "";
}

function actionButtonMarkup(action, disabledReason = "") {
  const disabled = Boolean(disabledReason);
  return `
    <button class="action-button ${escapeHtml(actionTone(action))}" type="button" data-action="${escapeHtml(action.name)}" ${disabled ? "disabled" : ""}>
      <strong>${escapeHtml(action.short)} · ${escapeHtml(action.label)}</strong>
      <span>${escapeHtml(disabledReason || action.detail)}</span>
    </button>
  `;
}

function renderActionDeck(game) {
  const container = $("#actionDeck");
  if (!container) return;
  container.classList.toggle("swap-choice-deck", Boolean(game.pendingSwapPrompt && !game.locked && !game.paused));
  if (game.pendingSwapPrompt && !game.locked && !game.paused) {
    container.innerHTML = swapSuggestionMarkup(game.pendingSwapPrompt);
    return;
  }
  if (!game.selectedActor) {
    container.innerHTML = "";
    return;
  }
  container.innerHTML = SPECIAL_ACTIONS.map((action) => actionButtonMarkup(action, actionDisabledReason(game, action))).join("");
}

function renderTableActionPopover(game) {
  const popover = $("#tableActionPopover");
  if (!popover) return;
  const prompt = game?.pendingSwapPrompt;
  const actorKey = game?.selectedActor || prompt?.actorKey;
  if (!actorKey) {
    popover.className = "table-action-popover hidden";
    popover.innerHTML = "";
    return;
  }

  const [side, position] = actorKey.split(":");
  const player = game.players[side]?.[position];
  const coords = PLAYER_POPOVER_COORDS[actorKey] || PLAYER_POPOVER_COORDS["red:attack"];
  const showSwapPrompt = Boolean(prompt && !game.locked && !game.paused && !game.selectedActor);
  popover.style.setProperty("--popover-x", coords.x);
  popover.style.setProperty("--popover-y", coords.y);
  popover.className = `table-action-popover ${coords.className}`;
  popover.innerHTML = `
    <div class="popover-heading">
      <div>
        ${showSwapPrompt ? "" : `<span>${escapeHtml(`${side} ${position}`)}</span>`}
        <strong>${escapeHtml(showSwapPrompt ? "Any teammates swapping positions?" : playerName(player))}</strong>
      </div>
      <button id="closeTableActionPopover" class="ghost-button small" type="button" aria-label="Close action choices">×</button>
    </div>
    <div class="action-deck ${showSwapPrompt ? "swap-choice-deck" : ""}">
      ${showSwapPrompt ? swapSuggestionMarkup(prompt) : SPECIAL_ACTIONS.map((action) => actionButtonMarkup(action, actionDisabledReason(game, action))).join("")}
    </div>
  `;
  refreshAvatars(popover);
}

function swapSuggestionMarkup() {
  return `
    <div class="swap-suggestion-options" aria-label="Choose whether teammates swapped positions">
      <button class="swap-choice-none" type="button" data-swap-suggestion="none" aria-label="No teammates swapped positions">
        <span aria-hidden="true">=</span>
      </button>
      <div class="swap-choice-team-row">
        <button class="swap-choice-button red" type="button" data-swap-suggestion="red" aria-label="Red teammates swapped positions">
          <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
            <path d="M7 7h10l-3-3"></path>
            <path d="m17 7-3 3"></path>
            <path d="M17 17H7l3 3"></path>
            <path d="m7 17 3-3"></path>
          </svg>
        </button>
        <button class="swap-choice-button blue" type="button" data-swap-suggestion="blue" aria-label="Blue teammates swapped positions">
          <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">
            <path d="M7 7h10l-3-3"></path>
            <path d="m17 7-3 3"></path>
            <path d="M17 17H7l3 3"></path>
            <path d="m7 17 3-3"></path>
          </svg>
        </button>
      </div>
    </div>
  `;
}

function describeAction(action) {
  const time = formatClock(action.offset_time);
  if (action.name === "swap_players") return `${time} · ${action.side} swapped roles`;
  return `${time} · ${action.player_name || playerName(action.player_id)} (${action.position}) · ${ACTION_LABELS[action.name]}`;
}

function renderActionList(game) {
  const list = $("#actionList");
  if (!list) return;
  list.innerHTML = game.actions.length
    ? [...game.actions].reverse().map((action) => `<li class="${escapeHtml(action.side || "")}">${escapeHtml(describeAction(action))}</li>`).join("")
    : `<li>No actions yet.</li>`;
}

export function openSpecialActions(actorKey) {
  const game = state.currentGame;
  if (!game || game.locked || !actorKey) return;
  if (game.selectedActor || game.pendingSwapPrompt) return;
  const [side, position] = actorKey.split(":");
  const player = game.players[side]?.[position];
  if (!player) return;
  game.pendingSwapPrompt = null;
  game.selectedActor = actorKey;
  track("record.special_actions_open", { side, position, player_id: playerId(player) });
  if (navigator.vibrate) navigator.vibrate(12);
  renderLiveGame();
}

export function clearSelectedActor() {
  if (!state.currentGame) return;
  state.currentGame.selectedActor = null;
  state.currentGame.pendingSwapPrompt = null;
  renderLiveGame();
}

function pulseScore(side) {
  const selector = side === "red" ? "#redScore" : "#blueScore";
  const chip = $(selector)?.closest(".score-chip");
  if (!chip) return;
  chip.classList.remove("score-pulse");
  void chip.offsetWidth;
  chip.classList.add("score-pulse");
}

export function addScoringAction(actionName) {
  const game = state.currentGame;
  if (!game || !game.selectedActor) return;
  addScoringActionForActor(game.selectedActor, actionName, "special");
}

export function scoreDefaultGoal(actorKey) {
  const game = state.currentGame;
  if (!game || game.selectedActor || game.pendingSwapPrompt) return;
  addScoringActionForActor(actorKey, DEFAULT_SCORING_ACTION, "quick");
}

function addScoringActionForActor(actorKey, actionName, source) {
  const game = state.currentGame;
  if (!game || !actorKey) return;
  game.selectedActor = null; // Close any open action choices immediately after the tap.
  game.pendingSwapPrompt = null;

  if (game.locked || game.paused) {
    renderLiveGame();
    return;
  }

  const [side, position] = actorKey.split(":");
  const player = game.players[side]?.[position];
  if (!player) {
    renderLiveGame();
    return;
  }
  const action = {
    name: actionName,
    side,
    position,
    player_id: playerId(player),
    player_name: playerName(player),
    offset_time: Math.floor(currentElapsed()),
  };
  const delta = actionDelta(action);
  const nextRed = game.scores.red + delta.red;
  const nextBlue = game.scores.blue + delta.blue;
  hideMessage("#recorderMessage");
  game.actions.push(action);
  game.scores.red = nextRed;
  game.scores.blue = nextBlue;
  game.pendingSwapPrompt = {
    actionIndex: game.actions.length - 1,
    actionName,
    actorKey,
    playerName: playerName(player),
    offsetTime: action.offset_time,
  };
  track("record.action", {
    action_type: actionName,
    side,
    position,
    player_id: playerId(player),
    red_score: nextRed,
    blue_score: nextBlue,
    offset_seconds: action.offset_time,
    source,
  });
  pulseScore(side);
  if (navigator.vibrate) navigator.vibrate(18);

  renderLiveGame();
}

function appendSwapAction(game, side, offset, source = "manual") {
  game.pendingSwapPrompt = null;
  game.selectedActor = null;
  game.actions.push({ name: "swap_players", side, position: null, offset_time: offset });
  track("record.swap", { side, offset_seconds: offset, source });
  swapTeam(game.players, side);
  hideMessage("#recorderMessage");
}

export function addSwapAction(side) {
  const game = state.currentGame;
  if (!game || game.locked || game.paused) return;
  if (game.selectedActor || game.pendingSwapPrompt) return;
  appendSwapAction(game, side, Math.floor(currentElapsed()));
  renderLiveGame();
}

export function resolveSwapSuggestion(choice) {
  const game = state.currentGame;
  if (!game?.pendingSwapPrompt) return;
  const prompt = game.pendingSwapPrompt;
  const normalizedChoice = choice === "red" || choice === "blue" ? choice : "none";
  game.pendingSwapPrompt = null;
  track("record.swap_suggestion", { choice: normalizedChoice });
  if (game.locked || game.paused) {
    renderLiveGame();
    return;
  }
  if (normalizedChoice === "red" || normalizedChoice === "blue") {
    appendSwapAction(game, normalizedChoice, Math.floor(asNumber(prompt.offsetTime, currentElapsed())), "suggestion");
    renderLiveGame();
    return;
  }
  hideMessage("#recorderMessage");
  renderLiveGame();
}

export function startGame() {
  try {
    const ids = validateSetup();
    const gameType = Number($("#gameTypeSelect")?.value || 0);
    const targetScore = STRICT_TARGET;
    const initialPlayers = buildInitialPlayers(ids);
    state.currentGame = {
      startedAt: new Date().toISOString(),
      startedMs: Date.now(),
      elapsedBase: 0,
      durationSeconds: 0,
      gameType,
      targetScore,
      initialPlayers: clonePlayers(initialPlayers),
      players: clonePlayers(initialPlayers),
      scores: { red: 0, blue: 0 },
      selectedActor: null,
      actions: [],
      locked: false,
      paused: false,
    };
    closeModal($("#setupPlayerModal"));
    hideMessage("#recorderMessage");
    track("record.start", { game_type: gameType === STRICT_GAME_TYPE ? "strict" : "free", target_score: targetScore });
    startTimer();
    renderLiveGame();
  } catch (error) {
    track("ui.error", { context: "record.start" });
    showMessage("#recorderMessage", error.message, "error");
  }
}

export function pauseGame() {
  const game = state.currentGame;
  if (!game || game.locked || game.paused) return;
  game.pendingSwapPrompt = null;
  game.elapsedBase = currentElapsed();
  game.durationSeconds = game.elapsedBase;
  game.startedMs = null;
  game.paused = true;
  track("record.pause", { elapsed_seconds: Math.floor(game.elapsedBase), actions: game.actions.length });
  stopTimer();
  toast("Clock stopped. Resume before adding actions.", "info", 2400);
  renderLiveGame();
}

export function resumeGame() {
  const game = state.currentGame;
  if (!game || game.locked || !game.paused) return;
  game.startedMs = Date.now();
  game.paused = false;
  track("record.resume", { elapsed_seconds: Math.floor(game.elapsedBase), actions: game.actions.length });
  startTimer();
  toast("Clock resumed.", "success", 1800);
  renderLiveGame();
}

export function cancelGame() {
  const game = state.currentGame;
  track("record.cancel", { actions: game?.actions?.length || 0, elapsed_seconds: Math.floor(currentElapsed()) }, { flushNow: true });
  stopTimer();
  state.currentGame = null;
  localStorage.removeItem(STORAGE.draft);
  hideMessage("#recorderMessage");
  checkDraft();
  renderLiveGame();
}

export function undoAction() {
  const game = state.currentGame;
  if (!game || !game.actions.length) return;
  const removed = game.actions.pop();
  track("record.undo", { action_type: removed?.name || "unknown", actions_remaining: game.actions.length });
  game.pendingSwapPrompt = null;
  const elapsed = currentElapsed();
  game.elapsedBase = elapsed;
  game.durationSeconds = elapsed;
  game.startedMs = game.paused ? null : Date.now();
  recomputeGame();
  if (!game.locked && !game.paused) startTimer();
  renderLiveGame();
}

export function saveDraft() {
  if (!state.currentGame) return;
  const elapsed = currentElapsed();
  const draft = {
    ...state.currentGame,
    elapsedBase: state.currentGame.locked || state.currentGame.paused ? state.currentGame.elapsedBase : elapsed,
    durationSeconds: state.currentGame.locked || state.currentGame.paused ? state.currentGame.durationSeconds : elapsed,
    savedAt: new Date().toISOString(),
  };
  localStorage.setItem(STORAGE.draft, JSON.stringify(draft));
}

function checkDraft() {
  const hasDraft = Boolean(localStorage.getItem(STORAGE.draft));
  $("#draftBanner")?.classList.toggle("hidden", !hasDraft || Boolean(state.currentGame));
}

export function resumeDraft() {
  const raw = localStorage.getItem(STORAGE.draft);
  if (!raw) return;
  try {
    const draft = JSON.parse(raw);
    state.currentGame = draft;
    state.currentGame.startedMs = draft.paused || draft.locked ? null : Date.now();
    state.currentGame.elapsedBase = draft.locked || draft.paused ? asNumber(draft.durationSeconds, draft.elapsedBase) : asNumber(draft.elapsedBase, draft.durationSeconds);
    state.currentGame.durationSeconds = asNumber(draft.durationSeconds, state.currentGame.elapsedBase);
    state.currentGame.selectedActor = null;
    track("record.draft_resume", { actions: state.currentGame.actions?.length || 0 });
    recomputeGame();
    if (!state.currentGame.paused && !state.currentGame.startedMs) {
      state.currentGame.startedMs = Date.now();
    }
    if (!state.currentGame.locked && !state.currentGame.paused) startTimer();
    hideMessage("#recorderMessage");
    checkDraft();
    renderLiveGame();
  } catch (error) {
    localStorage.removeItem(STORAGE.draft);
    showMessage("#recorderMessage", "The saved draft could not be restored.", "error");
  }
}

export function discardDraft() {
  track("record.draft_discard", {}, { flushNow: true });
  localStorage.removeItem(STORAGE.draft);
  checkDraft();
}

export async function saveGame() {
  const game = state.currentGame;
  if (!game) return;
  if (!gameCanBeSaved(game)) {
    showMessage("#recorderMessage", "Games can only be saved once one side reaches at least 10 and the score is not tied.", "error");
    return;
  }
  if (scoringActionsCount(game) === 0) {
    showMessage("#recorderMessage", "Add at least one scoring action before saving.", "error");
    return;
  }

  const payload = {
    started_at: game.startedAt,
    game_type: game.gameType === STRICT_GAME_TYPE ? "strict" : "free",
    duration_seconds: Math.floor(currentElapsed()),
    teams: {
      red: {
        attack: playerId(game.initialPlayers.red.attack),
        defense: playerId(game.initialPlayers.red.defense),
      },
      blue: {
        attack: playerId(game.initialPlayers.blue.attack),
        defense: playerId(game.initialPlayers.blue.defense),
      },
    },
    actions: game.actions.map((action) => ({
      type: action.name,
      side: action.side,
      position: action.name === "swap_players" ? null : action.position,
      player_id: action.name === "swap_players" ? null : action.player_id,
      offset_seconds: Math.floor(action.offset_time),
    })),
  };

  try {
    const saveButton = $("#saveGameButton");
    setBusy(saveButton, true, "Saving…");
    track("record.save_attempt", { game_type: game.gameType === STRICT_GAME_TYPE ? "strict" : "free", actions: game.actions.length, red_score: game.scores.red, blue_score: game.scores.blue }, { flushNow: true });
    const result = await request("/web/games/standard", { method: "POST", body: JSON.stringify(payload) });
    track("record.save_success", { game_id: result?.game_id || null, actions: game.actions.length, red_score: game.scores.red, blue_score: game.scores.blue }, { flushNow: true });
    localStorage.removeItem(STORAGE.draft);
    stopTimer();
    state.currentGame = null;
    state.loaded.home = false;
    state.loaded.private = false;
    await loadRecordBootstrap({ force: true });
    showMessage("#recorderMessage", "Game saved. Receipts secured.", "success");
    toast("Game saved.", "success");
    renderLiveGame();
  } catch (error) {
    track("record.save_failure", { actions: game.actions.length, red_score: game.scores.red, blue_score: game.scores.blue }, { flushNow: true });
    showMessage("#recorderMessage", `Could not save the game: ${error.message}`, "error");
    toast("Could not save the game.", "error");
    renderLiveGame();
  } finally {
    setBusy($("#saveGameButton"), false);
    renderLiveGame();
  }
}

function teamLabel(ids) {
  return (ids || []).map((id) => playerName(getPlayer(id))).join(" + ");
}

function ratingLabel(value) {
  return Number.isFinite(Number(value)) ? Math.round(Number(value)) : "1000";
}

export async function balanceTeams() {
  const balanceButton = $("#balanceTeamsButton");
  try {
    setBusy(balanceButton, true, "Balancing…");
    const ids = validateSetup();
    const selected = Object.values(ids);
    track("record.balance_attempt", { player_ids: selected });
    const result = await request("/web/balance", { method: "POST", body: JSON.stringify({ player_ids: selected }) });
    track("record.balance_success", { difference: result.difference, red_strength: result.red_strength, blue_strength: result.blue_strength });
    const redAttack = result.red_team?.find((player) => player.recommended_position === "attack") || result.red_team?.[0];
    const redDefense = result.red_team?.find((player) => player.recommended_position === "defense") || result.red_team?.[1];
    const blueAttack = result.blue_team?.find((player) => player.recommended_position === "attack") || result.blue_team?.[0];
    const blueDefense = result.blue_team?.find((player) => player.recommended_position === "defense") || result.blue_team?.[1];
    setSetupValue("red_attack", playerId(redAttack));
    setSetupValue("red_defense", playerId(redDefense));
    setSetupValue("blue_attack", playerId(blueAttack));
    setSetupValue("blue_defense", playerId(blueDefense));
    state.activeSetupKey = null;
    renderRecordPreview();

    const explanation = $("#balanceExplanation");
    if (explanation) {
      explanation.innerHTML = `
        <strong>Balanced shuffle applied</strong>
        <p>This split was chosen to minimize the rating gap between the two teams.</p>
      `;
      explanation.classList.remove("hidden");
      toast("Balanced shuffle applied.", "success", 2400);
    }
  } catch (error) {
    track("record.balance_failure", { reason: "invalid_or_error" });
    showMessage("#recorderMessage", error.message, "error");
    toast("Could not balance those players.", "error");
  } finally {
    setBusy(balanceButton, false);
    renderSetupAssignments();
  }
}
