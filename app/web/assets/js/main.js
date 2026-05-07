import { $, $$ } from "./dom.js";
import { replayCharts, resizeCharts } from "./charts.js?v=root-routes-20260504";
import { refreshAvatars } from "./avatars.js";
import { afterNextPaint, refreshFocusableState } from "./ui.js";
import {
  changeAdminPlayersPage,
  deleteAdminPlayer,
  resetAdminPassword,
  setAdminPanel,
  submitAdminPlayer,
  submitAdminSeason,
  submitDeleteGame,
  updateAdminRole,
} from "./admin.js?v=root-routes-20260504";
import { changeHomeChart, submitContact } from "./home.js?v=root-routes-20260504";
import {
  addScoringAction,
  addSwapAction,
  assignSetupPlayer,
  balanceTeams,
  cancelGame,
  clearSelectedActor,
  closeSetupPlayerPicker,
  discardDraft,
  pauseGame,
  renderRecordPreview,
  resolveSwapSuggestion,
  resumeDraft,
  resumeGame,
  saveDraft,
  saveGame,
  openSpecialActions,
  scoreDefaultGoal,
  startGame,
  undoAction,
  updateGameTypeControls,
  handleSetupChange,
  selectSetupSlot,
  swapSetupAcrossSides,
  swapSetupRoles,
  switchSetupTeams,
} from "./record.js?v=record-choice-close-20260507";
import { navigate, refreshCurrentPage, renderRoute, routeFromLocation } from "./router.js?v=record-choice-close-20260507";
import {
  changeGlobalGamePage,
  changeProfileGamePage,
  closeGameDetail,
  loadGameDetail,
  loadPrivateDashboard,
  loadProfile,
  setContributionSort,
  setGlobalStatsPanel,
  clearNetworkFocus,
  setNetworkMode,
} from "./stats.js?v=game-detail-swap-card-20260507";
import {
  closeLogin,
  logout,
  openLogin,
  setSessionChangeHandler,
  setSettingsPanel,
  submitCompetitiveToggle,
  submitLogin,
  submitPasswordChange,
} from "./session.js?v=root-routes-20260504";
import { state } from "./state.js";
import { flushTelemetry, initializeTelemetry, track } from "./telemetry.js";

const SITE_MAP_TARGET = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";
const ACTOR_LONG_PRESS_MS = 520;
const ACTOR_LONG_PRESS_MOVE_PX = 12;

let actorLongPress = null;
let suppressNextActorClick = "";
let suppressNextActorClickTimer = 0;
let suppressNextSwapClick = "";
let suppressNextSwapClickTimer = 0;

function clearActorLongPress() {
  if (actorLongPress?.timerId) window.clearTimeout(actorLongPress.timerId);
  actorLongPress = null;
}

function suppressActorClick(actor) {
  suppressNextActorClick = actor;
  if (suppressNextActorClickTimer) window.clearTimeout(suppressNextActorClickTimer);
  suppressNextActorClickTimer = window.setTimeout(() => {
    if (suppressNextActorClick === actor) suppressNextActorClick = "";
    suppressNextActorClickTimer = 0;
  }, 900);
}

function consumeSuppressedActorClick(actor) {
  if (suppressNextActorClick !== actor) return false;
  suppressNextActorClick = "";
  if (suppressNextActorClickTimer) window.clearTimeout(suppressNextActorClickTimer);
  suppressNextActorClickTimer = 0;
  return true;
}

function suppressSwapClick(side) {
  suppressNextSwapClick = side;
  if (suppressNextSwapClickTimer) window.clearTimeout(suppressNextSwapClickTimer);
  suppressNextSwapClickTimer = window.setTimeout(() => {
    if (suppressNextSwapClick === side) suppressNextSwapClick = "";
    suppressNextSwapClickTimer = 0;
  }, 700);
}

function consumeSuppressedSwapClick(side) {
  if (suppressNextSwapClick !== side) return false;
  suppressNextSwapClick = "";
  if (suppressNextSwapClickTimer) window.clearTimeout(suppressNextSwapClickTimer);
  suppressNextSwapClickTimer = 0;
  return true;
}

function recordChoiceIsOpen() {
  const game = state.currentGame;
  return Boolean(game && !game.locked && !game.paused && (game.selectedActor || game.pendingSwapPrompt));
}

function clickIsInsideRecordChoice(event) {
  return Boolean(event.target.closest("#tableActionPopover:not(.hidden), #playerActionSheet:not(.hidden)"));
}

function bindActorLongPress() {
  document.addEventListener("pointerdown", (event) => {
    const actorButton = event.target.closest("[data-actor]");
    if (!actorButton || !state.currentGame || actorButton.disabled) return;
    if (recordChoiceIsOpen()) return;
    if (typeof event.button === "number" && event.button !== 0) return;
    clearActorLongPress();
    const actor = actorButton.dataset.actor;
    actorLongPress = {
      actor,
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      timerId: window.setTimeout(() => {
        if (!actorLongPress || actorLongPress.actor !== actor) return;
        suppressActorClick(actor);
        openSpecialActions(actor);
        clearActorLongPress();
      }, ACTOR_LONG_PRESS_MS),
    };
  });

  document.addEventListener("pointermove", (event) => {
    if (!actorLongPress || actorLongPress.pointerId !== event.pointerId) return;
    const distanceX = Math.abs(event.clientX - actorLongPress.startX);
    const distanceY = Math.abs(event.clientY - actorLongPress.startY);
    if (distanceX > ACTOR_LONG_PRESS_MOVE_PX || distanceY > ACTOR_LONG_PRESS_MOVE_PX) clearActorLongPress();
  });

  document.addEventListener("pointerup", clearActorLongPress);
  document.addEventListener("pointercancel", clearActorLongPress);
  document.addEventListener("contextmenu", (event) => {
    if (!event.target.closest("[data-actor]")) return;
    event.preventDefault();
  });
}

function bindEvents() {
  bindActorLongPress();

  document.addEventListener("pointerup", (event) => {
    const swapButton = event.target.closest("[data-table-swap]");
    if (!swapButton || swapButton.disabled) return;
    if (recordChoiceIsOpen()) return;
    const side = swapButton.dataset.tableSwap;
    if (side !== "red" && side !== "blue") return;
    event.preventDefault();
    suppressSwapClick(side);
    addSwapAction(side);
  });

  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-site-map-trigger]")) {
      window.open(SITE_MAP_TARGET, "_blank", "noopener,noreferrer");
      return;
    }

    const playerProfileButton = event.target.closest("[data-player-profile]");
    if (playerProfileButton) {
      const playerId = playerProfileButton.dataset.playerProfile;
      state.pendingProfileId = playerId;
      navigate("/stats/player", { query: { player: playerId } });
      return;
    }

    const routeLink = event.target.closest("[data-route]");
    if (routeLink) {
      event.preventDefault();
      navigate(routeLink.getAttribute("data-route") || "/");
      return;
    }

    const homeChartButton = event.target.closest("[data-home-chart]");
    if (homeChartButton) {
      changeHomeChart(homeChartButton.dataset.homeChart);
      return;
    }

    if (recordChoiceIsOpen() && !clickIsInsideRecordChoice(event)) {
      event.preventDefault();
      clearSelectedActor();
      return;
    }

    const tableSwapButton = event.target.closest("[data-table-swap]");
    if (tableSwapButton) {
      const side = tableSwapButton.dataset.tableSwap;
      if (consumeSuppressedSwapClick(side)) {
        event.preventDefault();
        return;
      }
      if (side === "red" || side === "blue") addSwapAction(side);
      return;
    }

    const actorButton = event.target.closest("[data-actor]");
    if (actorButton && state.currentGame) {
      const actor = actorButton.dataset.actor;
      if (consumeSuppressedActorClick(actor)) {
        event.preventDefault();
        return;
      }
      scoreDefaultGoal(actor);
      return;
    }

    const actionButton = event.target.closest("[data-action]");
    if (actionButton) {
      addScoringAction(actionButton.dataset.action);
      return;
    }

    const swapSuggestionButton = event.target.closest("[data-swap-suggestion]");
    if (swapSuggestionButton) {
      resolveSwapSuggestion(swapSuggestionButton.dataset.swapSuggestion);
      return;
    }

    const setupMoveButton = event.target.closest("[data-setup-action]");
    if (setupMoveButton) {
      const action = setupMoveButton.dataset.setupAction;
      const side = setupMoveButton.dataset.setupSide;
      const position = setupMoveButton.dataset.setupPosition;
      if (action === "swap-role" && side) swapSetupRoles(side);
      if (action === "swap-side" && position) swapSetupAcrossSides(position);
      return;
    }

    if (event.target.closest("[data-setup-picker-close]")) {
      closeSetupPlayerPicker();
      return;
    }

    const setupSlot = event.target.closest("[data-setup-slot]");
    if (setupSlot) {
      selectSetupSlot(setupSlot.dataset.setupSlot);
      return;
    }

    const rosterPlayer = event.target.closest("[data-roster-player]");
    if (rosterPlayer) {
      assignSetupPlayer(rosterPlayer.dataset.rosterPlayer);
      return;
    }

    const resetPasswordButton = event.target.closest("[data-admin-reset-password]");
    if (resetPasswordButton) {
      resetAdminPassword(resetPasswordButton);
      return;
    }

    const globalTab = event.target.closest("[data-global-tab]");
    if (globalTab) {
      setGlobalStatsPanel(globalTab.dataset.globalTab);
      return;
    }

    const networkModeButton = event.target.closest("[data-network-mode]");
    if (networkModeButton) {
      setNetworkMode(networkModeButton.dataset.networkMode);
      return;
    }

    if (event.target.closest("[data-network-focus-clear]")) {
      clearNetworkFocus();
      return;
    }

    const contributionSortButton = event.target.closest("[data-contribution-sort]");
    if (contributionSortButton) {
      setContributionSort(contributionSortButton.dataset.contributionSort);
      return;
    }

    const globalGamesPageButton = event.target.closest("[data-global-games-page]");
    if (globalGamesPageButton) {
      changeGlobalGamePage(globalGamesPageButton.dataset.globalGamesPage === "next" ? 1 : -1);
      return;
    }

    const settingsTabButton = event.target.closest("[data-settings-tab]");
    if (settingsTabButton) {
      setSettingsPanel(settingsTabButton.dataset.settingsTab);
      return;
    }

    const adminTabButton = event.target.closest("[data-admin-tab]");
    if (adminTabButton) {
      setAdminPanel(adminTabButton.dataset.adminTab);
      return;
    }

    const adminPlayersPageButton = event.target.closest("[data-admin-players-page]");
    if (adminPlayersPageButton) {
      changeAdminPlayersPage(adminPlayersPageButton.dataset.adminPlayersPage);
      return;
    }

    const adminDeletePlayerButton = event.target.closest("[data-admin-delete-player]");
    if (adminDeletePlayerButton) {
      deleteAdminPlayer(adminDeletePlayerButton);
      return;
    }

    const profilePageButton = event.target.closest("[data-profile-page]");
    if (profilePageButton) {
      changeProfileGamePage(profilePageButton.dataset.profilePage === "next" ? 1 : -1);
      return;
    }

    if (event.target.closest("#closeTableActionPopover")) {
      clearSelectedActor();
      return;
    }

    const detailButton = event.target.closest("[data-game-detail]");
    if (detailButton) loadGameDetail(detailButton.dataset.gameDetail);
  });

  document.addEventListener("change", (event) => {
    if (event.target.closest("[data-player-select]")) {
      handleSetupChange();
      return;
    }
    const adminRoleCheckbox = event.target.closest("[data-admin-role-player]");
    if (adminRoleCheckbox) updateAdminRole(adminRoleCheckbox);
  });

  $("#loginButton")?.addEventListener("click", openLogin);
  $("#lockedLoginButton")?.addEventListener("click", openLogin);
  $("#recordLoginButton")?.addEventListener("click", openLogin);
  $("#settingsLoginButton")?.addEventListener("click", openLogin);
  $("#adminLoginButton")?.addEventListener("click", openLogin);
  $("#logoutButton")?.addEventListener("click", logout);
  $("#closeLoginButton")?.addEventListener("click", closeLogin);
  $("#loginModal")?.addEventListener("click", (event) => { if (event.target.id === "loginModal") closeLogin(); });
  $("#loginForm")?.addEventListener("submit", submitLogin);
  $("#contactForm")?.addEventListener("submit", submitContact);
  $("#adminCreatePlayerForm")?.addEventListener("submit", submitAdminPlayer);
  $("#adminCreateSeasonForm")?.addEventListener("submit", submitAdminSeason);
  $("#adminDeleteGameForm")?.addEventListener("submit", submitDeleteGame);

  $("#closeGameDetailButton")?.addEventListener("click", closeGameDetail);
  $("#gameDetailModal")?.addEventListener("click", (event) => { if (event.target.id === "gameDetailModal") closeGameDetail(); });
  $("#setupPlayerModal")?.addEventListener("click", (event) => { if (event.target.id === "setupPlayerModal") closeSetupPlayerPicker(); });

  $("#gameTypeSelect")?.addEventListener("change", updateGameTypeControls);
  $("#startGameButton")?.addEventListener("click", startGame);
  $("#balanceTeamsButton")?.addEventListener("click", balanceTeams);
  $("#swapRedSetupButton")?.addEventListener("click", () => swapSetupRoles("red"));
  $("#swapBlueSetupButton")?.addEventListener("click", () => swapSetupRoles("blue"));
  $("#switchTeamsSetupButton")?.addEventListener("click", switchSetupTeams);
  $("#resumeDraftButton")?.addEventListener("click", resumeDraft);
  $("#discardDraftButton")?.addEventListener("click", discardDraft);
  $("#undoButton")?.addEventListener("click", undoAction);
  $("#pauseGameButton")?.addEventListener("click", () => {
    if (state.currentGame?.paused) resumeGame();
    else pauseGame();
  });
  $("#cancelGameButton")?.addEventListener("click", cancelGame);
  $("#saveGameButton")?.addEventListener("click", saveGame);
  $("#clearSelectedPlayerButton")?.addEventListener("click", clearSelectedActor);

  $("#profilePlayerSelect")?.addEventListener("change", (event) => loadProfile(event.target.value));
  $("#statsSeasonSelect")?.addEventListener("change", async (event) => {
    state.selectedStatsSeasonId = event.target.value;
    track("stats.season_change", { season_id: state.selectedStatsSeasonId || "current" });
    state.loaded.private = false;
    if (state.authenticated) await loadPrivateDashboard({ force: true });
  });
  $("#competitiveToggle")?.addEventListener("change", submitCompetitiveToggle);
  $("#passwordForm")?.addEventListener("submit", submitPasswordChange);

  window.addEventListener("popstate", () => renderRoute(routeFromLocation()));
  window.addEventListener("resize", () => {
    afterNextPaint(() => {
      resizeCharts();
      refreshAvatars();
      refreshFocusableState();
    }, 1);
  });
  window.addEventListener("beforeunload", () => {
    saveDraft();
    flushTelemetry({ useBeacon: true });
  });
  window.addEventListener("load", () => {
    afterNextPaint(() => {
      refreshAvatars();
      replayCharts();
      refreshFocusableState();
    }, 2);
  });
}

export async function init() {
  initializeTelemetry();
  setSessionChangeHandler(refreshCurrentPage);
  bindEvents();
  updateGameTypeControls();
  await renderRoute(routeFromLocation());
  [80, 220, 600, 1400].forEach((delay) => window.setTimeout(() => {
    refreshAvatars();
    replayCharts();
    refreshFocusableState();
  }, delay));
  document.fonts?.ready?.then(() => afterNextPaint(() => { refreshAvatars(); replayCharts(); }, 1));
}
