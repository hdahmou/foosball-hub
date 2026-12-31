export const STORAGE = {
  draft: "foosballHub.liveDraft.v5",
};

export const STRICT_TARGET = 10;

export let ACTIONS = [];
export let ACTION_LABELS = {};
export let IMPACTS = {};

export const state = {
  route: "/",
  authenticated: false,
  needsSetup: false,
  me: null,
  competitive: new Map(), // yes or no for every player by name; empty when the viewer isn't competitive
  eloLeagues: [
    ["gold", 1350],
    ["silver", 1200],
    ["bronze", 1100],
    ["iron", 1050],
    ["wooden", 1000],
  ],
  seasons: [],
  selectedStatsSeasonId: "",
  playerCards: new Map(), // what the hover card of a player shows
  contactEmail: "",

  // Action catalog
  actionTypes: [],
  actionTypeByName: {},

  // Home cache
  homePayload: null,
  homeGamesTab: "all",

  // Stats caches
  rankingData: null,
  rankingSelectedPlayerId: null,
  duosData: null,
  duosMode: "together",
  duosSelectedPair: null,
  duosRowIds: null,
  gamesPageData: null,
  gamesFilterIds: [],
  gamesOffset: 0,
  profileData: null,
  profileTargetId: null,

  // Record state
  recordPlayers: [],
  recordSetup: {
    blue_attack: null,
    blue_defense: null,
    red_attack: null,
    red_defense: null,
    game_type: 0,
    autoSwap: { blue: false, red: false },
  },
  recordSelectedSlot: null,
  currentGame: null,
  recordTimerId: null,

  // Settings & Admin
  settingsAccount: null,
  adminBootstrap: null,
  adminGamesData: null,
  adminPlayerSearch: "",
  adminShowAllPlayers: false,
  adminExpandedPlayerId: null,
  adminNewPlayerOpen: false,
  adminNewPlayerPassword: null,
  adminResetPasswords: {},
  adminNewSeasonOpen: false,
  adminRescheduleSeasonId: null,
  adminGameSearch: "",
  adminSearchedGame: undefined,
  adminExpandedGameId: null,
};

export function currentSeason() {
  return state.seasons.find((season) => season.status === "current") || null;
}

export function setLeaguesFromMap(map) {
  if (!map || typeof map !== "object") return;
  state.eloLeagues = Object.entries(map)
    .map(([key, min]) => [String(key), Number(min)])
    .sort((a, b) => b[1] - a[1]);
}

export function invalidateData() {
  state.playerCards = new Map();
  state.homePayload = null;
  state.rankingData = null;
  state.duosData = null;
  state.gamesPageData = null;
  state.profileData = null;
  state.recordPlayers = [];
  state.adminBootstrap = null;
  state.adminGamesData = null;
}

export function clearAdminCredentials() {
  state.adminNewPlayerPassword = null;
  state.adminResetPasswords = {};
}

export function resetUserScopedState() {
  if (state.recordTimerId) {
    window.clearInterval(state.recordTimerId);
    state.recordTimerId = null;
  }
  state.selectedStatsSeasonId = "";
  state.homeGamesTab = "all";
  state.rankingSelectedPlayerId = null;
  state.duosMode = "together";
  state.duosSelectedPair = null;
  state.duosRowIds = null;
  state.gamesFilterIds = [];
  state.gamesOffset = 0;
  state.profileTargetId = null;
  state.recordPlayers = [];
  state.recordSetup = {
    blue_attack: null,
    blue_defense: null,
    red_attack: null,
    red_defense: null,
    game_type: 0,
    autoSwap: { blue: false, red: false },
  };
  state.recordSelectedSlot = null;
  state.currentGame = null;
  state.settingsAccount = null;
  state.adminPlayerSearch = "";
  state.adminShowAllPlayers = false;
  state.adminExpandedPlayerId = null;
  state.adminNewPlayerOpen = false;
  clearAdminCredentials();
  state.adminNewSeasonOpen = false;
  state.adminRescheduleSeasonId = null;
  state.adminGameSearch = "";
  state.adminSearchedGame = undefined;
  state.adminExpandedGameId = null;
  invalidateData();
}

export function invalidateStatsCaches() {
  state.rankingData = null;
  state.rankingSelectedPlayerId = null;
  state.duosData = null;
  state.duosSelectedPair = null;
  state.duosRowIds = null;
  state.gamesPageData = null;
  state.gamesFilterIds = [];
  state.gamesOffset = 0;
  state.profileData = null;
}

export function setActionCatalog(actionTypes = []) {
  const normalized = actionTypes.map((at) => {
    const name = String(at?.name || "");
    const actor = Number(at?.actor || 0);
    const other = Number(at?.other || 0);
    return {
      id: Number(at?.id || 0),
      name,
      label: String(at?.label || name.replaceAll("_", " ")),
      short: String(at?.short || ""),
      actor,
      other,
      is_scoring: Boolean(at?.is_scoring ?? (actor || other)),
    };
  });
  state.actionTypes = normalized;
  state.actionTypeByName = Object.fromEntries(normalized.map((a) => [a.name, a]));
  ACTIONS = normalized.filter((a) => a.is_scoring);
  ACTION_LABELS = Object.fromEntries(normalized.map((a) => [a.name, a.label]));
  IMPACTS = Object.fromEntries(normalized.map((a) => [a.name, { actor: a.actor, other: a.other }]));
}
