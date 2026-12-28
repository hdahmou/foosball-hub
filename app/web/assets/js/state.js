export const STORAGE = {
  draft: "foosballHub.liveDraft.v4",
};

export const STRICT_GAME_TYPE = 1;
export const STRICT_TARGET = 10;

export let ACTIONS = [];
export let ACTION_LABELS = {};
export let IMPACTS = {};

export const SELECT_IDS = {
  red_attack: "#redAttackSelect",
  red_defense: "#redDefenseSelect",
  blue_attack: "#blueAttackSelect",
  blue_defense: "#blueDefenseSelect",
};

export const state = {
  route: "/",
  authenticated: false,
  me: null,
  eloLeagues: [],
  seasons: [],
  selectedStatsSeasonId: "",
  statsPanel: "global",
  globalStatsPanel: "leaderboard",
  networkMode: "both",
  networkFocusedPlayerId: null,
  networkFocusedPlayerName: "",
  globalGamePage: 1,
  contributionSort: { key: "games", direction: "desc" },
  profileGamePage: 1,
  activeProfile: null,
  pendingProfileId: null,
  setupIds: null,
  activeSetupKey: null,
  players: [],
  actionTypes: [],
  actionTypeByName: {},
  contactEmail: "",
  homeChartIndex: 0,
  publicStats: null,
  privateDashboard: null,
  adminDashboard: null,
  currentGame: null,
  timerId: null,
  settingsPanel: "competitive",
  adminPanel: "players",
  adminPlayersPage: 1,
  loaded: {
    home: false,
    record: false,
    private: false,
    admin: false,
  },
};

export function currentSeason() {
  return state.seasons.find((season) => season.status === "current");
}

export function invalidateSeasonData() {
  state.loaded.home = false;
  state.loaded.record = false;
  state.loaded.private = false;
  state.loaded.admin = false;
}

export function setActionCatalog(actionTypes = []) {
  const normalized = actionTypes.map((actionType) => normalizeActionType(actionType));
  state.actionTypes = normalized;
  state.actionTypeByName = Object.fromEntries(normalized.map((actionType) => [actionType.name, actionType]));
  ACTIONS = normalized
    .filter((actionType) => actionType.is_scoring)
    .map((actionType) => ({
      name: actionType.name,
      label: actionType.label,
      short: actionType.short,
      detail: actionType.detail,
    }));
  ACTION_LABELS = Object.fromEntries(normalized.map((actionType) => [actionType.name, actionType.label]));
  IMPACTS = Object.fromEntries(normalized.map((actionType) => [
    actionType.name,
    { actor: actionType.actor, other: actionType.other },
  ]));
}

function normalizeActionType(actionType) {
  const name = String(actionType?.name || "");
  const actor = Number(actionType?.actor || 0);
  const other = Number(actionType?.other || 0);
  return {
    id: Number(actionType?.id || 0),
    name,
    label: String(actionType?.label || labelFromName(name)),
    short: String(actionType?.short || impactSummary(actor, other)),
    detail: String(actionType?.detail || `Score impact ${impactSummary(actor, other)}`),
    actor,
    other,
    is_scoring: Boolean(actionType?.is_scoring ?? (actor || other)),
  };
}

function labelFromName(name) {
  const label = name.replaceAll("_", " ");
  return label ? `${label.slice(0, 1).toUpperCase()}${label.slice(1)}` : "Action";
}

function signed(value) {
  return value > 0 ? `+${value}` : `-${Math.abs(value)}`;
}

function impactSummary(actor, other) {
  const parts = [];
  if (actor) parts.push(signed(actor));
  if (other) parts.push(`${signed(other)} other`);
  return parts.length ? parts.join(" / ") : "0";
}
