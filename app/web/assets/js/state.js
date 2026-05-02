export const STORAGE = {
  draft: "foosballHub.liveDraft.v4",
};

export const STRICT_GAME_TYPE = 1;
export const STRICT_TARGET = 10;

export const ACTIONS = [
  { name: "goal", label: "Goal", short: "+1", detail: "Score for this side" },
  { name: "gamelle", label: "Gamelle", short: "−1", detail: "Remove one from the other side" },
  { name: "lob_goal", label: "Lob", short: "+2", detail: "Two points here" },
  { name: "lob_gamelle", label: "Lob gamelle", short: "+2 / −1", detail: "Two here, one off there" },
  { name: "gamelle_lob", label: "Gamelle lob", short: "−1 / +2", detail: "One off here, two there" },
  { name: "suicide_goal", label: "Suicide", short: "+1 other", detail: "Point for the other side" },
];

export const ACTION_LABELS = Object.fromEntries(ACTIONS.map((action) => [action.name, action.label]));
ACTION_LABELS.swap_players = "Swap positions";

export const IMPACTS = {
  goal: { actor: 1, other: 0 },
  gamelle: { actor: 0, other: -1 },
  lob_goal: { actor: 2, other: 0 },
  lob_gamelle: { actor: 2, other: -1 },
  gamelle_lob: { actor: -1, other: 2 },
  suicide_goal: { actor: 0, other: 1 },
  swap_players: { actor: 0, other: 0 },
};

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
  contactEmail: "hicham.dahmou@isc.cnrs.fr",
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
