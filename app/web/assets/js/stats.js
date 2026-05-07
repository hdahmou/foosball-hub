import { request, statsSeasonQuery } from "./api.js";
import { $, $$, escapeHtml, hideMessage, openModal, closeModal, showMessage, setText } from "./dom.js";
import { avatarSvg, refreshAvatars } from "./avatars.js";
import { ACTION_LABELS, IMPACTS, state } from "./state.js";
import { asNumber, eloLeague, formatDate, formatDuration, formatRelativeSeconds, percentage, playerId, playerName, seasonLabel, signedNumber } from "./utils.js";
import { renderPartnershipNetworkChart, renderProfileChart, resizeCharts } from "./charts.js?v=root-routes-20260504";
import { track } from "./telemetry.js";

export function statsSeasonQueryString() {
  return statsSeasonQuery(state.selectedStatsSeasonId);
}

export function populateStatsSeasonSelect() {
  const select = $("#statsSeasonSelect");
  if (!select) return;
  if (!state.seasons.length) {
    select.innerHTML = `<option value="">Current season</option>`;
    state.selectedStatsSeasonId = "";
    return;
  }

  const previous = state.selectedStatsSeasonId;
  const options = state.seasons.map((season) => `<option value="${escapeHtml(season.id)}">${escapeHtml(seasonLabel(season))}</option>`).join("");
  select.innerHTML = options;
  if (previous && state.seasons.some((season) => String(season.id) === String(previous))) {
    select.value = previous;
  } else {
    select.value = String(state.seasons[0].id);
  }
  state.selectedStatsSeasonId = select.value;
}

export function renderPrivateLocked() {
  $("#privateLocked")?.classList.remove("hidden");
  $("#privateDashboard")?.classList.add("hidden");
}

export async function loadPrivateDashboard({ force = false, panel = state.statsPanel } = {}) {
  if (panel) state.statsPanel = panel;
  if (state.loaded.private && !force) {
    renderPrivateDashboard();
    return;
  }
  try {
    hideMessage("#privateStatsMessage");
    state.privateDashboard = await request(`/web/private/dashboard${statsSeasonQueryString()}`);
    state.globalGamePage = 1;
    state.loaded.private = true;
    track("stats.private_view", {
      season_id: state.selectedStatsSeasonId || "current",
      games: state.privateDashboard?.games?.length || 0,
      players: state.privateDashboard?.players?.length || 0,
    });
    renderPrivateDashboard();
  } catch (error) {
    track("ui.error", { context: "stats.private_dashboard" });
    state.loaded.private = false;
    renderPrivateLocked();
    showMessage("#privateStatsMessage", `Signed-in stats could not load: ${error.message}`, "error");
  }
}

function canOpenProfileFor(player) {
  const id = playerId(player);
  if (!Number.isFinite(id)) return false;
  if (!state.privateDashboard) return true;
  if (state.me?.id && id === Number(state.me.id)) return true;
  return [ ...(state.privateDashboard.competitive_players || []), ...(state.privateDashboard.leaderboard || []) ]
    .some((candidate) => playerId(candidate) === id);
}

function playerProfileButton(player, secondary = "", avatarClass = "avatar small", extraClass = "") {
  const id = playerId(player);
  const name = playerName(player);
  const inner = `${avatarSvg(name, avatarClass)}<span><strong>${escapeHtml(name)}</strong>${secondary ? `<span>${escapeHtml(secondary)}</span>` : ""}</span>`;
  if (!canOpenProfileFor(player)) return `<span class="player-line ${escapeHtml(extraClass)}">${inner}</span>`;
  return `<button class="player-line player-profile-button ${escapeHtml(extraClass)}" type="button" data-player-profile="${escapeHtml(id)}" aria-label="Open stats for ${escapeHtml(name)}">${inner}</button>`;
}

function playerLine(player, secondary = "", avatarClass = "avatar small") {
  return playerProfileButton(player, secondary, avatarClass);
}

function roleUsageAttackShare(value) {
  if (value && typeof value === "object") {
    const attackSeconds = Number(value.attack_seconds);
    const defenseSeconds = Number(value.defense_seconds);
    if (!Number.isFinite(attackSeconds) || !Number.isFinite(defenseSeconds) || attackSeconds + defenseSeconds <= 0) return NaN;
    return Number(value.attack_share);
  }
  return Number(value);
}

function roleUsagePercentages(value) {
  const attack = roleUsageAttackShare(value);
  if (!Number.isFinite(attack)) return null;
  const attackPct = Math.max(0, Math.min(100, Math.round(attack * 100)));
  return { attackPct, defensePct: 100 - attackPct };
}

function attackMeter(value) {
  const emptyMeter = `
    <div class="role-meter muted" title="No role data yet">
      <div class="role-meter-labels"><span>Defense</span><span>Attack</span></div>
      <div class="attack-meter neutral" aria-hidden="true"><span style="left:calc(50% - 2px)" title="No role data"></span></div>
    </div>
  `;
  if (value === null || value === undefined || value === "") return emptyMeter;
  const percentages = roleUsagePercentages(value);
  if (!percentages) return emptyMeter;
  const { attackPct, defensePct } = percentages;
  return `
    <div class="role-meter" title="${attackPct}% attack time, ${defensePct}% defense time">
      <div class="role-meter-labels"><span>Defense</span><span>Attack</span></div>
      <div class="attack-meter" aria-hidden="true"><span style="left:calc(${attackPct}% - 2px)" title="${attackPct}% attack time"></span></div>
    </div>
  `;
}

function leaderboardStreakFor(player) {
  const id = playerId(player);
  const row = (state.privateDashboard?.contributions || []).find((item) => playerId(item) === id);
  return row?.current_streak || player.current_streak || "—";
}

function formatStreak(value) {
  const match = String(value || "").match(/^([WL])(\d+)/i);
  if (!match) return "No streak";
  return `${match[2]}${match[1].toUpperCase()}`;
}

function roundedElo(value) {
  if (value === null || value === undefined || value === "") return null;
  const elo = Number(value);
  return Number.isFinite(elo) ? Math.round(elo) : null;
}

function leagueBadge(value, extraClass = "") {
  if (!Number.isFinite(Number(value))) return "";
  const league = eloLeague(value);
  const classes = ["league-badge", `league-${league.key}`, extraClass].filter(Boolean).join(" ");
  return `<span class="${escapeHtml(classes)}" title="${escapeHtml(`${league.label} league`)}">${escapeHtml(league.label)}</span>`;
}

function eloTextWithLeague(value, extraClass = "") {
  const elo = roundedElo(value);
  if (elo === null) return "—";
  return `${elo} ELO ${leagueBadge(elo, extraClass)}`;
}

function streakValue(value) {
  const match = String(value || "").match(/^([WL])(\d+)/i);
  if (!match) return 0;
  const magnitude = Number(match[2]) || 0;
  return match[1].toUpperCase() === "W" ? magnitude : -magnitude;
}

const COMPETITIVE_CONTRIBUTION_KEYS = new Set(["win_rate", "point_swing", "streak"]);

function competitiveContributionIds() {
  return new Set((state.privateDashboard?.competitive_players || []).map((player) => String(playerId(player))));
}

function isCompetitiveContribution(row) {
  if (row?.is_competitive === true) return true;
  return competitiveContributionIds().has(String(playerId(row)));
}

function competitiveContributionCell(row, value) {
  return isCompetitiveContribution(row) ? value : `<span class="subtle">█████</span>`;
}

function contributionSortValue(row, key) {
  if (key === "player") return playerName(row).toLowerCase();
  if (key === "win_rate") return asNumber(row.win_rate, -1);
  if (key === "point_swing") return asNumber(row.point_swing);
  if (key === "role_usage") return asNumber(roleUsageAttackShare(row.role_usage), -1);
  if (key === "streak") return streakValue(row.current_streak);
  return asNumber(row.games);
}

function sortedContributionRows(rows) {
  const sort = state.contributionSort || { key: "games", direction: "desc" };
  const direction = sort.direction === "asc" ? 1 : -1;
  return [...rows].sort((a, b) => {
    if (COMPETITIVE_CONTRIBUTION_KEYS.has(sort.key)) {
      const aCompetitive = isCompetitiveContribution(a);
      const bCompetitive = isCompetitiveContribution(b);
      if (aCompetitive !== bCompetitive) return aCompetitive ? -1 : 1;
    }
    const av = contributionSortValue(a, sort.key);
    const bv = contributionSortValue(b, sort.key);
    if (typeof av === "string" || typeof bv === "string") return String(av).localeCompare(String(bv)) * direction;
    if (av === bv) return playerName(a).localeCompare(playerName(b));
    return (av > bv ? 1 : -1) * direction;
  });
}

function updateContributionSortButtons() {
  const sort = state.contributionSort || { key: "games", direction: "desc" };
  $$('[data-contribution-sort]').forEach((button) => {
    const active = button.dataset.contributionSort === sort.key;
    button.classList.toggle("active", active);
    button.setAttribute("aria-sort", active ? (sort.direction === "asc" ? "ascending" : "descending") : "none");
  });
}

export function setContributionSort(key) {
  const previous = state.contributionSort || { key: "games", direction: "desc" };
  state.contributionSort = {
    key,
    direction: previous.key === key && previous.direction === "desc" ? "asc" : "desc",
  };
  track("stats.contribution_sort", state.contributionSort);
  renderContributionTable(state.privateDashboard?.contributions || []);
}

function renderLeaderboard(players) {
  const count = $("#leaderboardCount");
  if (count) count.textContent = `${players.length} competitive player${players.length === 1 ? "" : "s"}`;

  const podium = $("#leaderboardPodium");
  if (podium) {
    podium.innerHTML = players.length
      ? players.slice(0, 3).map((player, index) => {
          const elo = roundedElo(player.elo_score) ?? 1000;
          const medal = ["🥇", "🥈", "🥉"][index] || `#${index + 1}`;
          const streak = formatStreak(leaderboardStreakFor(player));
          return `
            <button class="podium-card podium-${index + 1}" type="button" data-player-profile="${escapeHtml(playerId(player))}" aria-label="Open stats for ${escapeHtml(playerName(player))}">
              <span class="medal">${medal}</span>
              ${avatarSvg(playerName(player), "avatar podium-avatar")}
              <strong>${escapeHtml(playerName(player))}</strong>
              <span class="podium-elo">${elo} ELO ${leagueBadge(elo, "league-badge-small")}</span>
              <span class="streak-badge">${escapeHtml(streak)} streak</span>
            </button>
          `;
        }).join("")
      : "";
  }

  const body = $("#leaderboardBody");
  if (!body) return;
  if (!players.length) {
    body.innerHTML = `<div class="empty-state">No competitive rankings yet.</div>`;
    return;
  }

  const eloValues = players.map((player) => Math.round(asNumber(player.elo_score, 1000)));
  const leaderElo = Math.max(...eloValues, 1000);
  body.innerHTML = players.map((player, index) => {
    const elo = roundedElo(player.elo_score) ?? 1000;
    const gap = index === 0 ? "leader" : `${Math.round(leaderElo - elo)} behind`;
    const streak = formatStreak(leaderboardStreakFor(player));
    return `
      <button class="leaderboard-row leaderboard-ranking-row" type="button" data-player-profile="${escapeHtml(playerId(player))}" aria-label="Open stats for ${escapeHtml(playerName(player))}">
        <span class="leaderboard-rank-group">
          <span class="rank-pill">#${index + 1}</span>
          ${avatarSvg(playerName(player), "avatar leaderboard-avatar")}
        </span>
        <span class="leaderboard-main">
          <span class="leaderboard-title-line">
            <strong>${escapeHtml(playerName(player))}</strong>
            ${leagueBadge(elo, "league-badge-small")}
          </span>
          <span class="leaderboard-meta">
            <span>${escapeHtml(streak)} streak</span>
            <span>${escapeHtml(gap)}</span>
          </span>
        </span>
        <span class="leaderboard-elo"><strong>${elo}</strong><span>ELO</span></span>
      </button>
    `;
  }).join("");
}

function renderRegistrationLeaderboard(rows = []) {
  const body = $("#registrationLeaderboardBody");
  const summary = $("#registrationLeaderboardSummary");
  const totalRegistered = rows.reduce((sum, row) => sum + asNumber(row.games_registered), 0);
  if (summary) {
    summary.textContent = rows.length
      ? `${totalRegistered} registered game${totalRegistered === 1 ? "" : "s"} by ${rows.length} player${rows.length === 1 ? "" : "s"}`
      : "No registered games yet";
  }
  if (!body) return;
  if (!rows.length) {
    body.innerHTML = `<div class="empty-state">No signed-in registrations yet.</div>`;
    return;
  }

  const leaderCount = Math.max(...rows.map((row) => asNumber(row.games_registered)), 1);
  body.innerHTML = rows.map((row, index) => {
    const games = asNumber(row.games_registered);
    const progress = Math.max(10, Math.min(100, Math.round((games / leaderCount) * 100)));
    const canOpen = canOpenProfileFor(row);
    const tag = canOpen ? "button" : "div";
    const attrs = canOpen
      ? `type="button" data-player-profile="${escapeHtml(playerId(row))}" aria-label="Open stats for ${escapeHtml(playerName(row))}"`
      : "";
    return `
      <${tag} class="leaderboard-row" ${attrs}>
        <span class="rank-pill">#${index + 1}</span>
        ${avatarSvg(playerName(row), "avatar leaderboard-avatar")}
        <span class="leaderboard-main">
          <strong>${escapeHtml(playerName(row))}</strong>
          <small>${games} game${games === 1 ? "" : "s"} registered</small>
          <span class="leaderboard-progress" aria-label="Relative registration count"><span style="width:${progress}%"></span></span>
        </span>
        <span class="leaderboard-elo"><strong>${games}</strong><span>logged</span></span>
      </${tag}>
    `;
  }).join("");
}

function renderContributionTable(rows) {
  const body = $("#contributionBody");
  if (!body) return;
  const sortedRows = sortedContributionRows(rows || []);
  updateContributionSortButtons();
  body.innerHTML = sortedRows.length ? sortedRows.map((row) => `
    <tr>
      <td data-label="Player">${playerLine(row, "", "avatar table-list-avatar")}</td>
      <td data-label="Games">${row.games}</td>
      <td data-label="Win rate">${competitiveContributionCell(row, percentage(row.win_rate))}</td>
      <td data-label="Point swing">${competitiveContributionCell(row, signedNumber(row.point_swing))}</td>
      <td data-label="Role usage">${attackMeter(row.role_usage)}</td>
      <td data-label="Streak">${competitiveContributionCell(row, escapeHtml(row.current_streak || "—"))}</td>
    </tr>
  `).join("") : `<tr><td colspan="6">No player contribution rows yet.</td></tr>`;
}

const NETWORK_MODES = new Set(["both", "with", "against"]);

function networkPlayerId(player) {
  return String(player?.id ?? player?.player_id ?? player?.username);
}

function networkPairKey(row) {
  const ids = Array.isArray(row?.player_ids) && row.player_ids.length === 2
    ? row.player_ids.map((id) => String(id))
    : (row?.players || []).map(networkPlayerId);
  if (ids.length !== 2 || ids.some((id) => !id || id === "undefined")) return "";
  return ids.sort((a, b) => {
    const an = Number(a);
    const bn = Number(b);
    if (Number.isFinite(an) && Number.isFinite(bn) && an !== bn) return an - bn;
    return a.localeCompare(b);
  }).join(":");
}

function dashboardNetworkRows(mode) {
  const dashboard = state.privateDashboard || {};
  const partnerships = dashboard.partnership_network || dashboard.duos || [];
  const opponents = dashboard.opponent_network || [];
  if (mode === "with") return partnerships;
  if (mode === "against") return opponents;

  const merged = new Map();
  const addRows = (rows, keyName) => {
    for (const row of rows || []) {
      const key = networkPairKey(row);
      if (!key) continue;
      const games = asNumber(row.games);
      const existing = merged.get(key) || {
        player_ids: key.split(":").map((id) => Number(id)),
        players: row.players,
        games: 0,
        with_games: 0,
        against_games: 0,
      };
      existing.players = existing.players?.length === 2 ? existing.players : row.players;
      existing[keyName] += games;
      existing.games = existing.with_games + existing.against_games;
      merged.set(key, existing);
    }
  };
  addRows(partnerships, "with_games");
  addRows(opponents, "against_games");
  return [...merged.values()].sort((a, b) => asNumber(b.games) - asNumber(a.games));
}

function networkCopy(mode) {
  if (mode === "with") {
    return {
      empty: "No partnerships yet",
      edge: "partnership",
      total: "shared games",
      help: "A tidy ring layout keeps names readable. Thicker links mean more games played as teammates; click a player to focus their links.",
    };
  }
  if (mode === "against") {
    return {
      empty: "No opponent links yet",
      edge: "opponent link",
      total: "opposed games",
      help: "A tidy ring layout keeps names readable. Thicker links mean more games played against each other; click a player to focus their links.",
    };
  }
  return {
    empty: "No relationships yet",
    edge: "relationship",
    total: "total games",
    help: "A tidy ring layout keeps names readable. Thicker links mean more games involving the pair; click a player to focus their links.",
  };
}

function updateNetworkModeButtons(mode) {
  $$("[data-network-mode]").forEach((button) => {
    const active = button.dataset.networkMode === mode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", active ? "true" : "false");
  });
}

function networkRowsForFocus(rows, focusedPlayerId) {
  if (!focusedPlayerId) return rows;
  const id = String(focusedPlayerId);
  return rows.filter((row) => (row.players || []).some((player) => networkPlayerId(player) === id));
}

function updateNetworkFocusButton(focusedPlayerName) {
  const button = $("#networkFocusClear");
  if (!button) return;
  button.classList.toggle("hidden", !focusedPlayerName);
  button.textContent = "Show all links";
}

function renderPartnershipNetwork() {
  const mode = NETWORK_MODES.has(state.networkMode) ? state.networkMode : "both";
  state.networkMode = mode;
  const allRows = dashboardNetworkRows(mode);
  const rows = networkRowsForFocus(allRows, state.networkFocusedPlayerId);
  const copy = networkCopy(mode);
  if (state.networkFocusedPlayerId && rows.length === 0) {
    state.networkFocusedPlayerId = null;
    state.networkFocusedPlayerName = "";
    return renderPartnershipNetwork();
  }
  const summary = $("#networkSummary");
  if (summary) summary.textContent = "";
  setText("#networkHelp", copy.help);
  updateNetworkModeButtons(mode);
  updateNetworkFocusButton(state.networkFocusedPlayerName);
  renderPartnershipNetworkChart(rows || [], {
    mode,
    focusedNodeId: state.networkFocusedPlayerId,
    onNodeClick: setNetworkFocus,
  });
}

export function setNetworkMode(mode) {
  const normalized = NETWORK_MODES.has(mode) ? mode : "both";
  state.networkMode = normalized;
  track("stats.network_mode", { mode: normalized });
  renderPartnershipNetwork();
}

function setNetworkFocus(node) {
  const nodeId = String(node?.id || "");
  if (!nodeId || nodeId === "empty") return;
  if (String(state.networkFocusedPlayerId || "") === nodeId) {
    clearNetworkFocus();
    return;
  }
  state.networkFocusedPlayerId = nodeId;
  state.networkFocusedPlayerName = String(node?.name || `Player ${nodeId}`);
  track("stats.network_focus", { player_id: nodeId });
  renderPartnershipNetwork();
}

export function clearNetworkFocus() {
  if (!state.networkFocusedPlayerId) return;
  state.networkFocusedPlayerId = null;
  state.networkFocusedPlayerName = "";
  track("stats.network_focus_clear");
  renderPartnershipNetwork();
}

function teamNames(team) {
  return (team || []).map((player) => playerName(player)).join(" / ") || "—";
}

function renderNamedRecent(games = []) {
  const container = $("#recentGames");
  if (!container) return;
  const pageSize = 10;
  const maxPage = Math.max(1, Math.ceil(games.length / pageSize));
  state.globalGamePage = Math.max(1, Math.min(state.globalGamePage || 1, maxPage));
  const start = (state.globalGamePage - 1) * pageSize;
  const pageGames = games.slice(start, start + pageSize);

  setText("#globalGamesSummary", games.length ? `${games.length} game${games.length === 1 ? "" : "s"}` : "No games yet");
  setText("#globalGamesPageLabel", `Page ${state.globalGamePage} / ${maxPage}`);
  $$('[data-global-games-page]').forEach((button) => {
    const direction = button.dataset.globalGamesPage;
    button.disabled = direction === "prev" ? state.globalGamePage <= 1 : state.globalGamePage >= maxPage;
  });

  container.innerHTML = pageGames.length ? pageGames.map((game) => `
    <div class="recent-row">
      <div>
        <strong>${escapeHtml(game.red_score)}–${escapeHtml(game.blue_score)}</strong>
        <span>${escapeHtml(teamNames(game.red_team))} vs ${escapeHtml(teamNames(game.blue_team))}</span>
        <span>${escapeHtml(formatDate(game.date))} · ${escapeHtml(game.game_type)} · ${escapeHtml(formatDuration(game.duration_seconds))}</span>
      </div>
      <button class="ghost-button small" type="button" data-game-detail="${escapeHtml(game.game_id)}">Details</button>
    </div>
  `).join("") : `<div class="recent-row"><div><strong>No games yet</strong><span>Saved games will show up here.</span></div></div>`;
}

export function changeGlobalGamePage(delta) {
  state.globalGamePage = (state.globalGamePage || 1) + delta;
  renderNamedRecent(state.privateDashboard?.games || []);
}

function selectableProfilePlayers(players) {
  const competitiveIds = new Set((state.privateDashboard?.competitive_players || []).map((player) => String(playerId(player))));
  const selfId = state.me?.id ? String(state.me.id) : "";
  const byId = new Map();
  for (const player of players || []) {
    const id = String(playerId(player));
    if (!id || id === "NaN") continue;
    if (competitiveIds.has(id) || id === selfId || player.is_competitive === true) byId.set(id, player);
  }
  for (const player of state.privateDashboard?.competitive_players || []) byId.set(String(playerId(player)), player);
  if (selfId && !byId.has(selfId)) {
    const self = (players || []).find((player) => String(playerId(player)) === selfId) || state.me;
    if (self) byId.set(selfId, self);
  }
  return [...byId.values()].sort((a, b) => {
    const selfIdText = selfId;
    if (String(playerId(a)) === selfIdText) return -1;
    if (String(playerId(b)) === selfIdText) return 1;
    const aCompetitive = competitiveIds.has(String(playerId(a))) || a.is_competitive === true;
    const bCompetitive = competitiveIds.has(String(playerId(b))) || b.is_competitive === true;
    if (aCompetitive !== bCompetitive) return aCompetitive ? -1 : 1;
    return playerName(a).localeCompare(playerName(b));
  });
}

function populateProfileSelect(players) {
  const select = $("#profilePlayerSelect");
  if (!select) return;
  const allowedPlayers = selectableProfilePlayers(players || []);
  const previous = select.value;
  const requested = state.pendingProfileId ? String(state.pendingProfileId) : "";
  select.innerHTML = allowedPlayers.map((player) => `<option value="${playerId(player)}">${escapeHtml(playerName(player))}</option>`).join("");
  const optionValues = new Set([...select.options].map((option) => option.value));
  const selfId = state.me?.id ? String(state.me.id) : "";
  if (requested && optionValues.has(requested)) select.value = requested;
  else if (previous && optionValues.has(previous)) select.value = previous;
  else if (selfId && optionValues.has(selfId)) select.value = selfId;
  else if (allowedPlayers[0]) select.value = String(playerId(allowedPlayers[0]));
  state.pendingProfileId = null;
  if (select.value) loadProfile(select.value);
}

export async function loadProfile(playerIdValue) {
  if (!state.authenticated || !playerIdValue) return;
  try {
    track("stats.profile_view", {
      player_id: Number(playerIdValue),
      profile_player_id: Number(playerIdValue),
      season_id: state.selectedStatsSeasonId || "current",
    });
    const profile = await request(`/web/private/players/${encodeURIComponent(playerIdValue)}/profile${statsSeasonQueryString()}`);
    state.profileGamePage = 1;
    track("stats.profile_loaded", {
      player_id: Number(playerIdValue),
      profile_player_id: Number(playerIdValue),
      season_id: state.selectedStatsSeasonId || "current",
    });
    renderProfile(profile);
  } catch (error) {
    track("ui.error", {
      context: "stats.profile_view",
      player_id: Number(playerIdValue),
      profile_player_id: Number(playerIdValue),
      season_id: state.selectedStatsSeasonId || "current",
    });
    const card = $("#profileCard");
    if (card) card.innerHTML = `<div class="message error">Could not load this profile: ${escapeHtml(error.message)}</div>`;
  }
}

function relationText(block, key) {
  const relation = block?.[key];
  if (!relation?.player) return "—";
  return `${relation.match_count} games · ${percentage(relation.win_rate)} win rate`;
}

function relationName(block, key) {
  const relation = block?.[key];
  if (!relation?.player) return "—";
  return playerName(relation.player);
}

function roleLabel(role) {
  if (role === "attack") return "Attack";
  if (role === "defense") return "Defense";
  return "—";
}

function bestRoleLabel(metric) {
  if (!metric?.role) return "—";
  return `${metric.wins}–${metric.losses} · ${percentage(metric.win_rate)} win rate when mostly ${metric.role}`;
}

function rolePerformanceMarkup(performance, totalGames = 0) {
  if (!totalGames) {
    return `
      <div class="role-panel empty">
        <span class="role-panel-kicker">Role performance</span>
        <div class="role-panel-head">
          <strong>No games yet</strong>
          <small>Role win rates appear after this player has games</small>
        </div>
      </div>
    `;
  }

  const rows = performance?.by_role || [];
  const bestRole = performance?.best_role;
  return `
    <div class="role-panel">
      <span class="role-panel-kicker">Role performance</span>
      <div class="role-panel-head">
        <strong>${escapeHtml(roleLabel(bestRole?.role))}</strong>
        <small>${escapeHtml(bestRoleLabel(bestRole))}</small>
      </div>
      <div class="role-performance-list">
        ${rows.length ? rows.map((row) => `
          <div class="role-performance-row">
            <span>${escapeHtml(roleLabel(row.role))}</span>
            <strong>${escapeHtml(row.games ? `${row.wins}–${row.losses}` : "—")}</strong>
            <small>${escapeHtml(row.games ? `${percentage(row.win_rate)} wins` : "No games")}</small>
          </div>
        `).join("") : `<div class="role-performance-row empty"><span>No role games yet</span></div>`}
      </div>
    </div>
  `;
}

function roleUsageMarkup(roleUsage, totalGames = 0) {
  if (!totalGames) {
    return `
      <div class="role-panel empty">
        <span class="role-panel-kicker">Role usage</span>
        <div class="role-panel-head">
          <strong>No games yet</strong>
          <small>Role usage appears after this player has games</small>
        </div>
      </div>
    `;
  }

  const percentages = roleUsagePercentages(roleUsage);
  const attackText = percentages ? `${percentages.attackPct}%` : "—";
  const defenseText = percentages ? `${percentages.defensePct}%` : "—";
  const headline = percentages ? `${attackText} attack` : "No role data";
  const helpText = percentages
    ? "Share of elapsed game time spent in each role"
    : "Role usage appears after this player has games";
  return `
    <div class="role-panel">
      <span class="role-panel-kicker">Role usage</span>
      <div class="role-panel-head">
        <strong>${escapeHtml(headline)}</strong>
        <small>${escapeHtml(helpText)}</small>
      </div>
      <div class="role-usage-split">
        <span><strong>${escapeHtml(defenseText)}</strong><small>Defense</small></span>
        <span><strong>${escapeHtml(attackText)}</strong><small>Attack</small></span>
      </div>
      ${attackMeter(roleUsage)}
    </div>
  `;
}

function playerGameResultClass(game) {
  if (game.result === "win") return "win";
  if (game.result === "loss") return "loss";
  return "draw";
}

function renderOpponentNames(game) {
  return (game.opponents || []).map((opponent) => playerName(opponent)).join(" / ") || "—";
}

function renderProfileGames(profile) {
  const games = profile.games || [];
  const list = $("#profileGamesList");
  const summary = $("#profileGamesSummary");
  const pageLabel = $("#profilePageLabel");
  const showElo = Boolean(profile.player?.is_competitive);
  const pageSize = 6;
  const maxPage = Math.max(1, Math.ceil(games.length / pageSize));
  state.profileGamePage = Math.max(1, Math.min(state.profileGamePage || 1, maxPage));
  const start = (state.profileGamePage - 1) * pageSize;
  const pageGames = games.slice(start, start + pageSize);

  if (summary) summary.textContent = games.length ? `${games.length} games played` : "No games yet";
  if (pageLabel) pageLabel.textContent = `Page ${state.profileGamePage} / ${maxPage}`;

  $$('[data-profile-page]').forEach((button) => {
    const direction = button.dataset.profilePage;
    button.disabled = direction === "prev" ? state.profileGamePage <= 1 : state.profileGamePage >= maxPage;
  });

  if (!list) return;
  list.innerHTML = pageGames.length ? pageGames.map((game) => `
    <article class="profile-game-row ${escapeHtml(playerGameResultClass(game))}">
      <div class="profile-game-score">
        <strong>${escapeHtml(game.player_score)}–${escapeHtml(game.opponent_score)}</strong>
        <span>${escapeHtml((game.result || "").toUpperCase())}</span>
      </div>
      <div class="profile-game-main">
        <strong>${escapeHtml(formatDate(game.date))}</strong>
        <span>${escapeHtml(game.side || "side")} · started ${escapeHtml(game.initial_position || "—")} · ${escapeHtml(formatDuration(game.duration_seconds))}</span>
        <span>With ${escapeHtml(playerName(game.teammate))} vs ${escapeHtml(renderOpponentNames(game))}</span>
      </div>
      <div class="profile-game-actions">
        ${showElo ? `<span class="profile-game-elo">${eloTextWithLeague(game.elo_after, "league-badge-small")}</span>` : ""}
        <button class="ghost-button small" type="button" data-game-detail="${escapeHtml(game.game_id)}">Details</button>
      </div>
    </article>
  `).join("") : `<div class="empty-state">No games for this player in the selected season.</div>`;
}

export function changeProfileGamePage(delta) {
  if (!state.activeProfile) return;
  state.profileGamePage = (state.profileGamePage || 1) + delta;
  renderProfileGames(state.activeProfile);
}

function renderProfile(profile) {
  state.activeProfile = profile;
  const player = profile.player || {};
  const wins = asNumber(profile.record?.wins);
  const losses = asNumber(profile.record?.losses);
  const total = wins + losses;
  const roleUsage = profile.metrics?.role_usage || null;
  const history = profile.ranking?.elo_history || [];
  const showElo = Boolean(player.is_competitive);
  const currentElo = showElo ? (profile.ranking?.elo ?? profile.metrics?.current_elo ?? history[history.length - 1]) : null;
  const currentEloRounded = roundedElo(currentElo);
  const rolePerformance = profile.metrics?.role_performance || {};
  const longestStreak = profile.metrics?.longest_win_streak;
  const rankText = profile.ranking?.rank ? `Rank #${profile.ranking.rank}` : showElo ? "Competitive · unranked" : "Casual profile";
  const winRateText = total ? percentage(wins / total) : "—";
  const card = $("#profileCard");
  if (card) {
    card.classList.remove("empty-state");
    card.innerHTML = `
      <div class="profile-hero-card">
        <div class="mini-player profile-hero-player">
          ${avatarSvg(playerName(player), "avatar big")}
          <span>
            <strong>${escapeHtml(playerName(player))}</strong>
            <span>${escapeHtml(rankText)}</span>
          </span>
        </div>
        ${showElo ? `<div class="profile-elo-pill"><strong>${currentEloRounded ?? "—"}</strong><span>Current ELO</span>${currentEloRounded === null ? "" : leagueBadge(currentEloRounded)}</div>` : `<div class="profile-elo-pill casual"><strong>Casual</strong><span>No ELO shown</span></div>`}
      </div>
      <div class="profile-metric-grid">
        <article><span>Record</span><strong>${wins}–${losses}</strong><small>${escapeHtml(winRateText)} win rate</small></article>
        <article><span>Best streak</span><strong>${longestStreak ? `${longestStreak}W` : "—"}</strong><small>Longest consecutive wins</small></article>
      </div>
      <div class="profile-role-card">
        ${roleUsageMarkup(roleUsage, total)}
        ${rolePerformanceMarkup(rolePerformance, total)}
      </div>
      <div class="profile-insight-grid">
        <article><span>Best partner</span><strong>${escapeHtml(relationName(profile.partners, "best"))}</strong><small>${escapeHtml(relationText(profile.partners, "best"))}</small></article>
        <article><span>Most played partner</span><strong>${escapeHtml(relationName(profile.partners, "most_played"))}</strong><small>${escapeHtml(relationText(profile.partners, "most_played"))}</small></article>
        <article><span>Toughest opponent</span><strong>${escapeHtml(relationName(profile.opponents, "worst"))}</strong><small>${escapeHtml(relationText(profile.opponents, "worst"))}</small></article>
      </div>
    `;
  }
  renderProfileChart(showElo ? (profile.ranking?.elo_history || []) : [], profile.games || [], (gameId) => loadGameDetail(gameId));
  renderProfileGames(profile);
  refreshAvatars();
}

export function setStatsPanel(panel = "global") {
  const normalized = panel === "player" ? "player" : "global";
  state.statsPanel = normalized;
  $$('[data-stats-panel]').forEach((section) => {
    section.classList.toggle("hidden", section.dataset.statsPanel !== normalized);
  });
  $$('[data-stats-tab-link]').forEach((link) => {
    const active = link.dataset.statsTabLink === normalized;
    link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  resizeCharts();
}

export function setGlobalStatsPanel(panel = "leaderboard") {
  const allowed = new Set(["leaderboard", "registrations", "network", "contributions", "games"]);
  const normalized = allowed.has(panel) ? panel : "leaderboard";
  state.globalStatsPanel = normalized;
  $$('[data-global-panel]').forEach((section) => {
    section.classList.toggle("hidden", section.dataset.globalPanel !== normalized);
  });
  $$('[data-global-tab]').forEach((button) => {
    const active = button.dataset.globalTab === normalized;
    button.classList.toggle("active", active);
    if (active) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  });
  if (normalized === "network") renderPartnershipNetwork();
  if (normalized === "registrations") renderRegistrationLeaderboard(state.privateDashboard?.registration_leaderboard || []);
  track("stats.global_section_view", { section: normalized });
  resizeCharts();
}

export function renderPrivateDashboard() {
  const dashboard = state.privateDashboard;
  if (!dashboard) return renderPrivateLocked();
  $("#privateLocked")?.classList.add("hidden");
  $("#privateDashboard")?.classList.remove("hidden");
  renderLeaderboard(dashboard.leaderboard || []);
  renderRegistrationLeaderboard(dashboard.registration_leaderboard || []);
  renderContributionTable(dashboard.contributions || []);
  renderPartnershipNetwork();
  renderNamedRecent(dashboard.games || []);
  populateProfileSelect(dashboard.players || []);
  setStatsPanel(state.statsPanel || "global");
  setGlobalStatsPanel(state.globalStatsPanel || "leaderboard");
  refreshAvatars();
  resizeCharts();
}

export async function loadGameDetail(gameId) {
  if (!gameId) return;
  const modal = $("#gameDetailModal");
  const content = $("#gameDetailContent");
  if (!modal || !content) return;
  content.innerHTML = `<div class="message info">Loading game details…</div>`;
  openModal(modal);
  track("stats.game_detail_open", { game_id: Number(gameId) }, { flushNow: true });
  try {
    const detail = await request(`/web/private/games/${encodeURIComponent(gameId)}/detail`);
    track("stats.game_detail_loaded", { game_id: Number(gameId), actions: normalizeTimeline(detail).length });
    renderGameDetail(detail);
  } catch (error) {
    track("ui.error", { context: "stats.game_detail", game_id: Number(gameId) });
    content.innerHTML = `<div class="message error">Could not load game details: ${escapeHtml(error.message)}</div>`;
  }
}

export function closeGameDetail() {
  track("stats.game_detail_close", {}, { flushNow: true });
  closeModal($("#gameDetailModal"));
}

function actionIcon(actionType) {
  if (actionType === "swap_players") return "↔";
  if (actionType === "gamelle_lob") return "💫";
  if (actionType === "lob_goal") return "🛫";
  if (actionType === "lob_gamelle") return "🧨";
  if (actionType === "gamelle") return "💥";
  if (actionType === "suicide_goal") return "🤡";
  return "⚽";
}

function normalizeTimeline(detail) {
  const raw = detail.timeline?.timeline || detail.timeline || [];
  const hiddenTypes = new Set(["start", "end", "game_start", "game_end"]);
  return raw.filter((item) => !hiddenTypes.has(item.action_type));
}

function snapshotName(positions, side, role) {
  const player = positions?.[side]?.[role];
  return player?.username || "—";
}

function positionSnapshotMarkup(item) {
  if (!item?.positions) return "";
  return `
    <div class="action-position-snapshot" aria-label="Positions after this action">
      <span class="snapshot-team red-event-list"><span class="side-swatch" aria-hidden="true"></span><b>A</b> ${escapeHtml(snapshotName(item.positions, "red", "attack"))}<b>D</b> ${escapeHtml(snapshotName(item.positions, "red", "defense"))}</span>
      <span class="snapshot-team blue-event-list"><span class="side-swatch" aria-hidden="true"></span><b>A</b> ${escapeHtml(snapshotName(item.positions, "blue", "attack"))}<b>D</b> ${escapeHtml(snapshotName(item.positions, "blue", "defense"))}</span>
    </div>
  `;
}

function actionActorLabel(item) {
  if (item.action_type === "swap_players") return "Positions switched";
  return item.player_username || "Player";
}

function actionDetailLabel(item) {
  const label = ACTION_LABELS[item.action_type] || item.action_type || "Action";
  if (item.action_type === "swap_players") return "Roles swapped";
  return label;
}

function eventSideClass(item) {
  return item.side === "red" ? "red" : item.side === "blue" ? "blue" : "neutral";
}

function actionScoreDelta(item) {
  if (item.action_type === "swap_players") return { red: 0, blue: 0 };
  const impact = IMPACTS[item.action_type] || { actor: 0, other: 0 };
  if (item.side === "red") return { red: asNumber(impact.actor), blue: asNumber(impact.other) };
  if (item.side === "blue") return { red: asNumber(impact.other), blue: asNumber(impact.actor) };
  return { red: 0, blue: 0 };
}

function timelineWithScores(timeline) {
  let red = 0;
  let blue = 0;
  return timeline.map((item, index) => {
    const delta = actionScoreDelta(item);
    red = Math.max(0, red + delta.red);
    blue = Math.max(0, blue + delta.blue);
    return {
      ...item,
      sequence: index + 1,
      red_score_after: red,
      blue_score_after: blue,
      score_after: `${red}–${blue}`,
      is_scoring: item.action_type !== "swap_players",
    };
  });
}

function playByPlayMarkup(events) {
  if (!events.length) return `<div class="empty-state">No play-by-play was stored for this game.</div>`;
  return `
    <ol class="match-event-feed">
      ${events.map((item) => item.action_type === "swap_players" ? `
        <li class="match-event match-event-swap ${escapeHtml(eventSideClass(item))}">
          <div class="match-event-rail">
            <span class="match-event-dot" aria-hidden="true" style="font-size: 20px;">${escapeHtml(actionIcon(item.action_type))}</span>
            <time>${escapeHtml(formatRelativeSeconds(item.time))}</time>
          </div>
          <article class="match-event-card match-swap-card">
            <span>positions switched</span>
          </article>
        </li>
      ` : `
        <li class="match-event ${escapeHtml(eventSideClass(item))}">
          <div class="match-event-rail">
            <span class="match-event-dot" aria-hidden="true" style="font-size: 20px;">${escapeHtml(actionIcon(item.action_type))}</span>
            <time>${escapeHtml(formatRelativeSeconds(item.time))}</time>
          </div>
          <article class="match-event-card">
            <div class="match-event-main centered-score">
              <div class="match-event-copy">
                <strong>${escapeHtml(actionActorLabel(item))}</strong>
                <span>${escapeHtml(actionDetailLabel(item))}</span>
              </div>
              <div class="match-event-score" aria-label="Score after action">${escapeHtml(item.score_after)}</div>
              <div class="match-event-spacer" aria-hidden="true"></div>
            </div>
            ${positionSnapshotMarkup(item)}
          </article>
        </li>
      `).join("")}
    </ol>
  `;
}

function renderGameDetail(detail) {
  const content = $("#gameDetailContent");
  if (!content) return;
  const summary = detail.summary || {};
  const timeline = normalizeTimeline(detail);
  const events = timelineWithScores(timeline);
  const redTeam = summary.red_team || detail.red_team || [];
  const blueTeam = summary.blue_team || detail.blue_team || [];
  const lastEvent = events[events.length - 1];
  const redScore = summary.red_score ?? detail.final_score_red ?? lastEvent?.red_score_after ?? "—";
  const blueScore = summary.blue_score ?? detail.final_score_blue ?? lastEvent?.blue_score_after ?? "—";
  const startTime = summary.date || detail.start_time || detail.timeline?.start_time;
  const duration = summary.duration_seconds ?? detail.timeline?.duration_seconds ?? Math.max(0, ...events.map((item) => asNumber(item.time)));
  const gameId = summary.game_id ?? detail.game_id ?? detail.timeline?.game_id;
  const gameIdLabel = gameId ? `Game #${gameId}` : "Game";

  content.innerHTML = `
    <div class="detail-score">
      <div class="detail-team red"><span class="side-swatch" aria-label="Red side"></span><strong>${escapeHtml(teamNames(redTeam))}</strong></div>
      <div class="detail-scoreline">${escapeHtml(redScore)}–${escapeHtml(blueScore)}</div>
      <div class="detail-team blue"><span class="side-swatch" aria-label="Blue side"></span><strong>${escapeHtml(teamNames(blueTeam))}</strong></div>
    </div>
    <div class="subtle detail-meta-line">${escapeHtml(gameIdLabel)} · ${escapeHtml(formatDate(startTime))} · ${escapeHtml(summary.game_type || detail.game_type || "game")} · ${escapeHtml(formatDuration(duration))}</div>
    <section class="play-by-play-section">
      <div class="match-flow-heading compact">
        <div><p class="eyebrow">Play-by-play</p><h3>Actions and table positions</h3></div>
        <span class="subtle">${escapeHtml(events.length)} action${events.length === 1 ? "" : "s"}</span>
      </div>
      ${playByPlayMarkup(events)}
    </section>
  `;
  refreshAvatars(content);
}
