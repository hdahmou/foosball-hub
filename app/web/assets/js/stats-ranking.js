// Ranking: the table, with the rank of every player over time next to it.
import { request, statsSeasonQuery } from "./api.js";
import { face } from "./avatars.js";
import { $, escapeHtml } from "./dom.js";
import { ICONS } from "./icons.js";
import { mountRankChart } from "./rank-chart.js";
import { state } from "./state.js";
import { pageError, pageLoading } from "./ui.js";
import { cardFor, isMe, leagueLabel, percentage, playerTag, plural, roundedElo } from "./utils.js";
import { formStrip, splitBar } from "./visuals.js";

const FOLD_FROM = 15; // with more players only the first one and the ones around you are open
const AROUND = 3;

const unfolded = new Set();
const chartView = { season: null, from: undefined };

export async function loadRanking({ force = false } = {}) {
  const root = $("#statsContent");
  if (!root) return;
  if (!state.rankingData || force) {
    pageLoading(root);
    try {
      state.rankingData = await request(`/web/private/ranking${statsSeasonQuery(state.selectedStatsSeasonId)}`);
      unfolded.clear();
    } catch (err) {
      pageError(root, err, () => loadRanking({ force: true }));
      return;
    }
  }
  renderRanking(root);
}

// The rows of one league: players, and the folded stretches between them.
function rowsOf(league, players, open) {
  const rows = [];
  players.forEach((player) => {
    if (open(player)) {
      rows.push({ player });
      return;
    }
    const last = rows[rows.length - 1];
    if (last?.folded) last.folded.push(player);
    else rows.push({ folded: [player] });
  });
  return rows.flatMap((row) => (row.folded?.length === 1 ? [{ player: row.folded[0] }] : [row]));
}

function groupByLeague(players) {
  const leagues = [];
  players.forEach((player) => {
    const key = player.league || "wooden";
    if (leagues[leagues.length - 1]?.key !== key) leagues.push({ key, players: [] });
    leagues[leagues.length - 1].players.push(player);
  });
  return leagues;
}

// A league without players still shows, as long as somebody below can reach it.
function withEmptyLeagues(leagues) {
  const byKey = new Map(leagues.map((league) => [league.key, league]));
  const all = state.eloLeagues.map(([key, from]) => byKey.get(key) || { key, from, players: [] });
  if (leagues.some((league) => !all.includes(league))) return leagues;
  return all.slice(0, all.indexOf(leagues[leagues.length - 1]) + 1);
}

function emptyLeague({ key, from }) {
  return `<section class="rk" data-tier="${escapeHtml(key)}" data-empty="yes"><h2><b>${escapeHtml(leagueLabel(key))}</b> from ${from}<span class="sr">, nobody yet</span></h2></section>`;
}

function playerRow(player) {
  const id = Number(player.player_id);
  const name = escapeHtml(player.username);
  const share = Math.round((player.win_rate || 0) * 100);
  const me = isMe(id);
  return `<div class="re" data-rank="${player.rank}"${me ? ` data-me="yes"` : ""}${id === state.rankingSelectedPlayerId ? ` data-on="yes"` : ""}>
    ${me ? "" : `<button class="re-k" type="button" data-line="${id}" aria-label="Show the line of ${name}" aria-pressed="${id === state.rankingSelectedPlayerId}"></button>`}
    ${playerTag(id, player.username, `class="re-f" tabindex="-1" aria-hidden="true"`, face(player.username, { size: "sm", me }))}
    <b class="re-r">${player.rank}</b>
    ${playerTag(id, player.username, `class="re-n"`, name)}
    <span class="re-l">${formStrip(player.last_5_results, { slots: 5 })}</span>
    <span class="re-w"><b>${percentage(player.win_rate)}</b>${splitBar("won", share, 100 - share)}<span class="re-g">${plural(player.games, "game")}</span></span>
    <b class="re-e">${roundedElo(player.elo_score) ?? "–"}</b>
  </div>`;
}

function foldedRow(players) {
  const [first, last] = [players[0].rank, players[players.length - 1].rank];
  return `<button class="rk-f" type="button" data-open="${first}" aria-label="Show places ${first} to ${last}"><b>${first}–${last}</b><span class="rk-i">${players.slice(0, 8).map((player) => face(player.username, { size: "sm", attributes: cardFor(player.player_id, player.username) })).join("")}</span><span class="rk-n"><span>${plural(players.length, "player")}</span>${ICONS.chevron}</span></button>`;
}

function renderRanking(root = $("#statsContent")) {
  if (!root || !state.rankingData) return;
  const players = state.rankingData.players || [];
  if (!players.length) {
    root.innerHTML = `<section class="empty"><h2>No leaderboard yet</h2><p>It starts with the first game of the season</p></section>`;
    return;
  }

  const mine = players.findIndex((player) => isMe(player.player_id));
  const middle = mine >= 0 ? mine : AROUND;
  const open = (player) => {
    const index = players.indexOf(player);
    return players.length <= FOLD_FROM || index === 0 || Math.abs(index - middle) <= AROUND || unfolded.has(player.rank);
  };
  const leagues = withEmptyLeagues(groupByLeague(players)).map((league) => ({ ...league, rows: rowsOf(league.key, league.players, open) }));
  const allRows = leagues.flatMap((league) => league.rows);
  const rowOfRank = new Map();
  allRows.forEach((row, index) => (row.folded || [row.player]).forEach((player) => rowOfRank.set(player.rank, index)));
  // How many empty leagues stand above each row
  let empty = 0;
  const emptyAbove = leagues.flatMap((league) => {
    if (!league.players.length) empty += 1;
    return league.rows.map(() => empty);
  });

  root.innerHTML = `<div class="wrap rb">
    <div class="rb-c rc"></div>
    <div class="rb-t">
      <div class="rb-h"><span class="rb-r">Rank</span><span class="rb-p">Player</span><span>Last 5<span class="rb-g"> games</span></span><span class="rb-w">Games won</span><span class="rb-e">Elo</span></div>
      ${leagues
        .map((league) => !league.players.length ? emptyLeague(league) : `<section class="rk" data-tier="${escapeHtml(league.key)}"${league.rows.length === 1 ? ` data-size="sm"` : ""}><h2>${escapeHtml(leagueLabel(league.key))}</h2>${league.rows.map((row) => (row.folded ? foldedRow(row.folded) : playerRow(row.player))).join("")}</section>`)
        .join("")}
    </div>
  </div>`;

  const select = (id) => {
    state.rankingSelectedPlayerId = state.rankingSelectedPlayerId === id ? null : id;
    renderRanking(root);
    root.querySelector(`[data-line="${id}"]`)?.focus({ preventScroll: true });
  };
  root.querySelectorAll("[data-line]").forEach((button) => button.addEventListener("click", () => select(Number(button.dataset.line))));
  root.querySelectorAll("[data-open]").forEach((button) => {
    button.addEventListener("click", () => {
      const folded = allRows.find((row) => row.folded?.[0].rank === Number(button.dataset.open));
      folded.folded.forEach((player) => unfolded.add(player.rank));
      renderRanking(root);
    });
  });

  if (chartView.season !== state.selectedStatsSeasonId) Object.assign(chartView, { season: state.selectedStatsSeasonId, from: undefined });
  const ranks = [...rowOfRank.keys()];
  mountRankChart(root.querySelector(".rb-c"), {
    days: state.rankingData.rank_over_time || [],
    emptyAbove,
    // Early in the season there can be ranks that no longer exist: they share the last row.
    rowOf: (rank) => rowOfRank.get(rank) ?? rowOfRank.get(Math.max(...ranks)),
    players,
    selected: state.rankingSelectedPlayerId,
    view: chartView,
    onSelect: select,
  });
}
