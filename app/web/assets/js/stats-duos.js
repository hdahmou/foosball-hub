// Duos: who wins with (or against) whom, and the records of the season.
// Non-competitive players see how often pairs played, not who won: the server sends them nothing else.
import { request, statsSeasonQuery } from "./api.js";
import { face } from "./avatars.js";
import { $, escapeHtml } from "./dom.js";
import { gameRow } from "./game-row.js";
import { ICONS } from "./icons.js";
import { state } from "./state.js";
import { pageError, pageLoading } from "./ui.js";
import { formatDayMonth, formatDurationWords, formatShortDay, isMe, playerTag, plural } from "./utils.js";
import { formStrip, winBar } from "./visuals.js";

const MOST_ROWS = 10;
const FEW_GAMES = 5; // below this a cell is faint: too few games to say much
const MOST_CELLS = 20; // of a winning streak

let openMenu = null; // the row whose list of players is open

function closeMenu() {
  if (openMenu === null) return;
  openMenu = null;
  if (state.route === "/stats/duos") renderDuos();
}

document.addEventListener("click", (event) => {
  if (openMenu !== null && !event.target.closest(".pg-u")) closeMenu();
});
document.addEventListener("app:dismiss-popovers", closeMenu);

export async function loadDuos({ force = false } = {}) {
  const root = $("#statsContent");
  if (!root) return;
  if (!state.duosData || force) {
    pageLoading(root);
    try {
      state.duosData = await request(`/web/private/duos${statsSeasonQuery(state.selectedStatsSeasonId)}`);
      state.duosRowIds = null;
      state.duosSelectedPair = null;
      openMenu = null;
    } catch (err) {
      pageError(root, err, () => loadDuos({ force: true }));
      return;
    }
  }
  renderDuos(root);
}

/* ---------------------------------------------------------------- Data */

const winsShown = () => Boolean(state.duosData.shows_wins);

function pairRow(mode, a, b) {
  const [low, high] = [Math.min(a, b), Math.max(a, b)];
  return (state.duosData[mode] || []).find((item) => item.player_ids[0] === low && item.player_ids[1] === high);
}
const pairGames = (mode, a, b) => pairRow(mode, a, b)?.games || 0;

// You first, then the ones who played most. Without wins the numbers are about you: the ones you played most with or against.
function shownPlayers(all) {
  const byId = new Map(all.map((player) => [player.player_id, player]));
  const kept = (state.duosRowIds || []).map((id) => byId.get(id)).filter(Boolean);
  if (kept.length) return kept;
  const me = all.find((player) => isMe(player.player_id));
  const near = (player) => {
    if (player === me) return Infinity;
    return me && !winsShown() ? pairGames("together", me.player_id, player.player_id) + pairGames("against", me.player_id, player.player_id) : 0;
  };
  const picked = all.map((player) => [near(player), player]).sort(([a], [b]) => (a === b ? 0 : b - a)).slice(0, MOST_ROWS).map(([, player]) => player);
  state.duosRowIds = picked.map((player) => player.player_id);
  return picked;
}

// Won and lost by a, together with b or against b
function pairStat(mode, a, b) {
  const row = pairRow(mode, a, b);
  if (!row) return null;
  if (!winsShown()) return { games: row.games };
  const results = row.last_10_results || [];
  if (mode === "together") return { wins: row.wins, losses: row.losses, results };
  const turned = Number(row.perspective_player_id) !== a;
  return {
    wins: Number(row.wins_by_player?.[a] || 0),
    losses: Number(row.wins_by_player?.[b] || 0),
    results: turned ? results.map((result) => (result === "W" ? "L" : "W")) : results,
  };
}

function shade({ wins, losses }) {
  const rate = wins / (wins + losses);
  if (rate >= 0.695) return "w3";
  if (rate >= 0.595) return "w2";
  if (rate >= 0.535) return "w1";
  if (rate > 0.465) return "n";
  if (rate > 0.405) return "l1";
  return rate > 0.305 ? "l2" : "l3";
}

// More games, brighter cell
const gamesShade = (games) => `g${1 + [3, 6, 10].filter((from) => games >= from).length}`;

function firstPair(mode, players) {
  for (let row = 1; row < players.length; row += 1) {
    for (let column = 0; column < row; column += 1) {
      const pair = [players[column].player_id, players[row].player_id];
      if (pairStat(mode, ...pair)) return pair;
    }
  }
  return [players[0].player_id, players[1].player_id];
}

/* ---------------------------------------------------------------- Parts */

function pairCard(mode, a, b) {
  const stat = pairStat(mode, a.player_id, b.player_id);
  const picture = (player) => playerTag(player.player_id, player.username, `class="pg-f" tabindex="-1" aria-hidden="true"`, face(player.username, { size: "sm" }));
  const name = (player) => playerTag(player.player_id, player.username, "", escapeHtml(player.username));
  const title = (word) => `<div class="pg-n">${picture(a)}${picture(b)}<b>${name(a)} ${word} ${name(b)}</b></div>`;
  if (!winsShown()) {
    const line = (label, key) => `<p class="pg-t"><span>${label}</span><b>${plural(pairGames(key, a.player_id, b.player_id), "game")}</b></p>`;
    return `<div class="pg-s">${title("and")}<div>${line("Together", "together")}${line("Against", "against")}</div></div>`;
  }
  const head = title(mode === "against" ? "against" : "and");
  if (!stat) return `<div class="pg-s">${head}<p>No games ${mode === "against" ? "against each other" : "together"} yet</p></div>`;
  const count = stat.results.length;
  return `<div class="pg-s">${head}<div><p class="pc-t"><span>${plural(stat.wins, "win")}</span><span>${plural(stat.losses, "loss", "losses")}</span></p>${winBar(stat.wins, stat.losses)}</div><div class="pg-l"><span>${count > 1 ? `Last ${count} games` : "Last game"}</span>${formStrip(stat.results, { size: "lg" })}</div></div>`;
}

function grid(mode, players, others) {
  const [a, b] = state.duosSelectedPair;
  const rows = players.map((player, row) => {
    const name = `<b>${escapeHtml(player.username)}</b>`;
    const me = isMe(player.player_id);
    const open = openMenu === row;
    // You always keep the first column; anybody else can be swapped for a player who is not in the grid.
    const label = me || !others.length
      ? name
      : `<button class="pg-b" type="button" data-row="${row}" aria-expanded="${open}" aria-haspopup="listbox" title="Put another player here">${name}${ICONS.chevron}</button>`;
    const menu = open
      ? `<div class="pmenu"${row >= players.length / 2 ? ` data-side="up"` : ""} role="listbox" aria-label="Put another player here">${others.map((other) => `<button type="button" role="option" aria-selected="false" data-swap="${other.player_id}">${face(other.username, { size: "sm" })}<span>${escapeHtml(other.username)}</span></button>`).join("")}</div>`
      : "";
    const cells = players.slice(0, row).map((other) => {
      const stat = pairStat(mode, other.player_id, player.player_id);
      if (!stat) return `<i class="e"></i>`;
      const on = other.player_id === a && player.player_id === b;
      const who = `${other.username} ${mode === "against" ? "against" : "and"} ${player.username}`;
      const cell = (look, words, text) =>
        `<button type="button" class="${look}${on ? " on" : ""}" data-pair="${other.player_id}:${player.player_id}" aria-pressed="${on}" aria-label="${escapeHtml(`${who}: ${words}`)}"><span>${text}</span></button>`;
      if (!winsShown()) return cell(gamesShade(stat.games), plural(stat.games, "game"), stat.games);
      const few = stat.wins + stat.losses < FEW_GAMES;
      return cell(`${shade(stat)}${few ? " f" : ""}`, `${plural(stat.wins, "win")}, ${plural(stat.losses, "loss", "losses")}`, `${stat.wins}–${stat.losses}`);
    });
    return `<div class="pg-r${open ? " pg-u" : ""}"${me ? ` data-me="yes"` : ""}><div class="pg-a">${label}${menu}</div>${cells.join("")}${playerTag(player.player_id, player.username, `class="pg-f" title="${escapeHtml(player.username)}"`, `<span class="sr">${escapeHtml(player.username)}</span>${face(player.username, { size: "sm" })}`)}</div>`;
  });
  return `<div class="pg"${winsShown() ? "" : ` data-plain="yes"`}>${rows.join("")}${isMe(players[0].player_id) ? `<i class="pg-y"></i>` : ""}${pairCard(mode, players.find((player) => player.player_id === a), players.find((player) => player.player_id === b))}</div>`;
}

function days(start, end) {
  const [from, to] = [formatDayMonth(start), formatDayMonth(end)];
  if (from === to) return from;
  const [day, ...month] = from.split(" ");
  return month.join(" ") === to.split(" ").slice(1).join(" ") ? `${day} to ${to}` : `${from} to ${to}`;
}

function record(title, day, value, content) {
  return `<div class="rr"><div class="rr-h"><h3>${title}</h3><span>${day}</span><b>${value}</b></div>${content}</div>`;
}

function recordsHtml(records) {
  const { longest_winning_streak: streak, biggest_win: win, biggest_comeback: comeback, fastest_game: fastest, longest_game: longest } = records;
  const row = (game) => gameRow(game, { last: "" });
  const list = [];
  if (streak) {
    const names = streak.players.map((player) => playerTag(player.id, player.username, `class="gr-p"${isMe(player.id) ? ` data-me="yes"` : ""}`, `${face(player.username, { size: "xs" })}<span>${escapeHtml(player.username)}</span>`)).join("");
    const results = [...Array(Math.min(MOST_CELLS, streak.streak_length)).fill("W"), ...(streak.ended_by_loss ? ["L"] : [])];
    list.push(record("Longest winning streak", days(streak.start_date, streak.end_date), plural(streak.streak_length, "game"), `<div class="ds"><span class="gr-t gr-b">${names}</span>${formStrip(results)}</div>`));
  }
  if (win) list.push(record("Biggest win", formatShortDay(win.game.date), `by ${plural(win.margin, "goal")}`, row(win.game)));
  if (comeback) list.push(record("Biggest comeback", formatShortDay(comeback.game.date), `from ${comeback.from_winner_score}–${comeback.from_loser_score}`, row(comeback.game)));
  if (fastest) list.push(record("Fastest game", formatShortDay(fastest.date), formatDurationWords(fastest.duration_seconds), row(fastest)));
  if (longest) list.push(record("Longest game", formatShortDay(longest.date), formatDurationWords(longest.duration_seconds), row(longest)));
  return list.join("");
}

/* ---------------------------------------------------------------- Page */

function renderDuos(root = $("#statsContent")) {
  if (!root || !state.duosData) return;
  const all = state.duosData.players || [];
  const mode = state.duosMode === "against" ? "against" : "together";
  if (all.length < 2) {
    root.innerHTML = `<section class="empty"><h2>No duos yet</h2><p>They show up here after the first game of the season</p></section>`;
    return;
  }

  const players = shownPlayers(all);
  const others = all
    .filter((player) => !state.duosRowIds.includes(player.player_id))
    .sort((a, b) => a.username.localeCompare(b.username));
  if (!state.duosSelectedPair) state.duosSelectedPair = firstPair(mode, players);
  const tab = (key, label) => `<button type="button" data-mode="${key}" aria-pressed="${mode === key}">${label}</button>`;

  root.innerHTML = `<div class="wrap duos">
    <section class="duos-p"><div class="duos-h"><h2>Who ${winsShown() ? "wins" : "plays"} ${mode === "against" ? "against" : "with"} whom</h2><div class="seg">${tab("together", "Together")}${tab("against", "Against")}</div></div>${grid(mode, players, others)}</section>
    <section class="duos-r"><div class="duos-h"><h2>Records</h2></div><div class="rrs">${recordsHtml(state.duosData.records || {})}</div></section>
  </div>`;

  const redraw = (focus) => {
    renderDuos(root);
    root.querySelector(focus)?.focus({ preventScroll: true });
  };
  root.querySelectorAll("[data-mode]").forEach((button) => {
    button.addEventListener("click", () => {
      state.duosMode = button.dataset.mode;
      // The picked pair stays, unless it has nothing to show in this view
      if (!pairStat(state.duosMode, ...state.duosSelectedPair)) state.duosSelectedPair = null;
      redraw(`[data-mode="${button.dataset.mode}"]`);
    });
  });
  root.querySelectorAll("[data-pair]").forEach((button) => {
    button.addEventListener("click", () => {
      state.duosSelectedPair = button.dataset.pair.split(":").map(Number);
      openMenu = null;
      redraw(`[data-pair="${button.dataset.pair}"]`);
    });
  });
  root.querySelectorAll("[data-row]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const row = Number(button.dataset.row);
      openMenu = openMenu === row ? null : row;
      redraw(`[data-row="${row}"]`);
    });
  });
  root.querySelectorAll("[data-swap]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const row = openMenu;
      const before = state.duosRowIds[row];
      const next = Number(button.dataset.swap);
      state.duosRowIds[row] = next;
      // The picked pair stays when the player in it was swapped
      if (state.duosSelectedPair.includes(before)) state.duosSelectedPair = null;
      openMenu = null;
      redraw(`[data-row="${row}"]`);
    });
  });
}
