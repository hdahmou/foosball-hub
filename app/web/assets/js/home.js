import { request } from "./api.js";
import { face } from "./avatars.js";
import { $, escapeHtml } from "./dom.js";
import { gameRow, groupByDay } from "./game-row.js";
import { gameStrip, mountGameStrip } from "./game-strip.js";
import { mountGame } from "./game-view.js";
import { ICONS } from "./icons.js";
import { state } from "./state.js";
import {
  formatHours,
  formatRelativeDay,
  formatShortDay,
  isMe,
  leagueLabel,
  ordinal,
  percentage,
  playerRoute,
  playerTag,
  plural,
  roundedElo,
  signedElo,
} from "./utils.js";
import { foosballTable, hourDial, sparkline } from "./visuals.js";

let stopReplay = null;

export function stopHomeReplay() {
  stopReplay?.();
  stopReplay = null;
}

export async function loadHome({ force = false, onSession = null } = {}) {
  if (state.homePayload && !force) {
    renderHome();
    return state.homePayload;
  }
  const data = await request(`/web/home?tz=${encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC")}`);
  state.contactEmail = data.contact_email || "";
  if (onSession && data.me) onSession(data.me, { needsSetup: data.needs_setup });
  state.homePayload = data;
  state.seasons = data.seasons || [];
  renderHome();
  return data;
}

function renderHome() {
  stopHomeReplay();
  const root = $("#homePage");
  if (!root || !state.homePayload) return;
  const { home, public_stats: publicStats = {} } = state.homePayload;
  if (state.authenticated && home) renderSignedIn(root, home, publicStats);
  else renderGuest(root, publicStats);
}

/* ---------------------------------------------------------------- Shared parts */

// StatCell. value and sub may hold markup, so the callers escape what comes from people.
function statCell(label, value, sub, { hero = false } = {}) {
  return `<div class="st"${hero ? ` data-size="hero"` : ""}><p class="st-l">${label}</p><p class="st-v">${value}</p><p class="st-s">${sub}</p></div>`;
}

const none = (text) => `<span class="st-none">${text}</span>`;

function paneHead(title, action = "") {
  return `<div class="ph"><h2 class="ph-t">${title}</h2><div class="ph-a">${action}</div></div>`;
}

function whenWePlay(publicStats) {
  const { time_of_day: slots, busiest_slot: busiest } = publicStats.charts || {};
  return `<section class="home-side">${paneHead("When we play", "Games this season")}${hourDial(slots, busiest)}</section>`;
}

// NoGames
function noGames() {
  return `<section class="empty wrap">${foosballTable()}<h2>No games yet this season</h2><p>The first one shows up here as soon as it's recorded</p></section>`;
}

/* ---------------------------------------------------------------- Signed in */

function resultsCell(personal) {
  if (!personal.games_played) return statCell("Your games", none("None yet"), "Your results show up here");
  const results = personal.last_10_results || [];
  const label = personal.games_played > 10 ? `Your last ${results.length} games` : "Your games";
  const sub = `${plural(personal.last_10_wins, "win")}, ${plural(personal.last_10_losses, "loss", "losses")}`;
  return statCell(label, gameStrip(results, personal.last_10_games), sub);
}

function competitiveCells(personal) {
  let rankSub = "Play a game to get one";
  if (personal.player_ahead) {
    const gap = Math.max(1, Math.round(personal.player_ahead.elo_gap));
    rankSub = `${gap} Elo behind ${escapeHtml(personal.player_ahead.username)}`;
  } else if (personal.rank) {
    rankSub = `First of ${personal.ranked_player_count}`;
  }

  let eloSub = personal.starting_elo_source === "previous_season" ? "Based on last season" : "Your starting Elo";
  if (personal.games_played) {
    const peak = roundedElo(personal.peak_elo);
    eloSub = `<span><i>${leagueLabel(personal.league)}</i><i>${peak > roundedElo(personal.current_elo) ? `peaked at ${peak}` : "highest so far"}</i></span>`;
  }
  const elo = `${roundedElo(personal.current_elo) ?? 1000}${sparkline(personal.elo_sparkline)}`;
  return [
    statCell("Your rank", personal.rank ? ordinal(personal.rank) : none("–"), rankSub, { hero: true }),
    statCell("Elo this season", elo, eloSub),
    resultsCell(personal),
  ];
}

function nonCompetitiveCells(personal) {
  const played = personal.games_played || 0;
  const day = formatShortDay(personal.last_game_date);
  const lastOn = played ? `Last one ${day.includes(" ") ? `on ${day}` : day.toLowerCase()}` : "Your season starts with the first one";
  return [
    statCell("Played this season", played, lastOn),
    statCell(
      "You mostly play",
      personal.dominant_role ? leagueLabel(personal.dominant_role) : none("–"),
      personal.dominant_role ? `${percentage(personal.dominant_role_share)} of the time` : "Play a game to find out"
    ),
    resultsCell(personal),
  ];
}

// GamesList: the latest games by day. lead: the newest one is big.
function gamesList(games, options, lead = true) {
  const list = groupByDay(games)
    .map((day, index) => {
      const heading = `<h3 class="lh"${index ? ` data-gap="line"` : ""}>${escapeHtml(day.label)}</h3>`;
      return heading + day.games.map((game, at) => gameRow(game, { ...options, big: lead && !index && !at })).join("");
    })
    .join("");
  return `<div class="home-games">${list}</div>`;
}

function latestGames(home, last) {
  const mine = state.homeGamesTab === "mine";
  const list = mine ? "mine" : "all";
  const games = home.latest_games?.[list] || [];
  const more = home.latest_games?.has_more?.[list] ? `<div class="home-more"><a class="tl" href="/games" data-route="/games" data-more-games>More games</a></div>` : "";
  const option = (key, label, on) => `<button type="button" data-home-games-tab="${key}" aria-pressed="${on}">${label}</button>`;
  const picker = `<div class="seg" role="group" aria-label="Which games">${option("all", "All games", !mine)}${option("mine", "My games", mine)}</div>`;
  const body = games.length
    ? gamesList(games, { last }) + more
    : `<p class="home-none">You haven't played this season</p>`;
  return paneHead("Latest games", picker) + body;
}

// The switch redraws this list only, the rest of the page stays as it is.
function mountLatestGames(section, home, last) {
  section.innerHTML = latestGames(home, last);
  section.querySelectorAll("[data-home-games-tab]").forEach((button) => {
    button.addEventListener("click", () => {
      state.homeGamesTab = button.dataset.homeGamesTab;
      mountLatestGames(section, home, last);
      $(`[data-home-games-tab="${state.homeGamesTab}"]`, section).focus({ preventScroll: true });
    });
  });
  // "More games" goes on with the list on screen: "My games" opens with only yourself chosen.
  $("[data-more-games]", section)?.addEventListener("click", () => {
    state.gamesFilterIds = state.homeGamesTab === "mine" ? [Number(state.me.id)] : [];
    state.gamesPageData = null;
  });
}

// MoverBar: what somebody won or lost. All bars share one scale: "full" is the longest bar.
function mover(entry, full) {
  const delta = Math.round(entry.elo_delta);
  const tone = delta > 0 ? "up" : delta < 0 ? "down" : "flat";
  const name = escapeHtml(entry.username);
  const link = (attributes, content) => playerTag(entry.player_id, entry.username, attributes, content);
  const games = entry.games_in_window ? plural(entry.games_in_window, "game") : "No games";
  return `<li class="mb" data-tone="${tone}"${isMe(entry.player_id) ? ` data-me="yes"` : ""}${playerRoute(entry.player_id, entry.username) ? "" : ` tabindex="0"`} style="--p:${(Math.abs(delta) / full).toFixed(3)}"><span class="mb-b"><b class="mb-d">${signedElo(entry.elo_delta)}</b><i class="mb-i"></i></span>${link(`class="mb-f" tabindex="-1" aria-hidden="true"`, face(entry.username, { size: "sm" }))}${link(`class="mb-w"`, name)}<span class="mb-n"><b>${name}</b><span>${games}</span></span></li>`;
}

function eloChanges(movers) {
  if (!movers) return "";
  const rounded = (list = []) => list.filter((entry) => Math.round(entry.elo_delta) !== 0);
  const gains = rounded(movers.biggest_gains);
  const drops = rounded(movers.biggest_drops);
  const me = movers.current_user;
  // Small changes stay small bars, also in a quiet week.
  const full = Math.max(35, ...[...gains, ...drops, ...(me ? [me] : [])].map((entry) => Math.abs(entry.elo_delta)));
  const group = (title, list) =>
    list.length
      ? `<h3 class="lh" data-align="side">${title}</h3><ul>${list.map((entry) => mover(entry, full)).join("")}</ul>`
      : "";
  return `<section class="home-side">${paneHead("Elo changes", "Last 5 days played")}<div class="ce">${group("Biggest gains", gains)}${me ? `<ul class="ce-y">${mover(me, full)}</ul>` : ""}${group("Biggest drops", drops)}</div><div class="home-more"><a class="tl" href="/stats/ranking" data-route="/stats/ranking">Full leaderboard</a></div></section>`;
}

function renderSignedIn(root, home, publicStats) {
  const personal = home.personal || {};
  const competitive = Boolean(personal.is_competitive);
  const cells = competitive ? competitiveCells(personal) : nonCompetitiveCells(personal);
  const played = (publicStats.metrics?.games_tracked || 0) > 0;
  const body = played
    ? `<div class="wrap home"><section class="home-main"></section>${competitive ? eloChanges(home.elo_movers) : whenWePlay(publicStats)}</div>`
    : noGames();

  root.innerHTML = `
    <h1 class="sr">Home</h1>
    <div class="band"><div class="wrap">
      ${cells.map((cell) => `<div class="band-c">${cell}</div>`).join("")}
      <a class="btn band-act" href="/record" data-route="/record">${ICONS.plus}<span>Record a game</span></a>
    </div></div>
    ${body}`;

  mountGameStrip(root, personal.last_10_games);
  if (played) mountLatestGames($(".home-main", root), home, competitive ? "elo" : "");
}

/* ---------------------------------------------------------------- Signed out: no real names */

// Visitors see what players see, with stand-ins for the players. The scores and the goals are real.
const STAND_INS = [
  ["Alice", "Bob", "Charlie", "David"],
  ["Charlie", "Alice", "David", "Bob"],
  ["Bob", "Charlie", "Alice", "David"],
  ["David", "Charlie", "Bob", "Alice"],
  ["Alice", "David", "Charlie", "Bob"],
  ["Bob", "David", "Charlie", "Alice"],
];

function withStandIns(game, index) {
  const names = STAND_INS[index % STAND_INS.length].map((username) => ({ username }));
  return { ...game, blue_team: names.slice(0, 2), red_team: names.slice(2) };
}

// The last game as GameView wants it. The server sends no players, only where each goal came from
// and when a team switched: that is enough to tell which of the two stand-ins it was.
function replayWithStandIns(replay) {
  const [alice, bob, charlie, david] = STAND_INS[0].map((username, index) => ({ player_id: index + 1, username }));
  let positions = { blue: { attack: alice, defense: bob }, red: { attack: charlie, defense: david } };
  const team = ({ attack, defense }) => [{ ...attack, initial_position: "attack" }, { ...defense, initial_position: "defense" }];
  const summary = { ...replay, blue_team: team(positions.blue), red_team: team(positions.red) };
  const timeline = (replay.events || []).map((event) => {
    if (event.action_type === "swap_players") {
      const { attack, defense } = positions[event.side];
      positions = { ...positions, [event.side]: { attack: defense, defense: attack } };
      return event;
    }
    const player = positions[event.side][event.position] || positions[event.side].attack;
    return { ...event, player_id: player.player_id, player_username: player.username, positions };
  });
  return { summary, timeline: { timeline } };
}

function renderGuest(root, publicStats) {
  const metrics = publicStats.metrics || {};
  const games = metrics.games_tracked || 0;
  const time = metrics.total_duration_seconds || 0;
  const replay = publicStats.last_game_replay;
  const latest = (publicStats.recent_games || []).map(withStandIns);

  root.innerHTML = `
    <div class="band" data-lead="sentence"><div class="wrap">
      <div class="band-c band-say"><h1>Good&nbsp;games, good&nbsp;company</h1><p>Sign in to see the real names and the leaderboard</p></div>
      <div class="band-c">${statCell("Played this season", plural(games, "game"), games ? `${plural(metrics.total_goals, "goal")} scored` : "The season just started")}</div>
      <div class="band-c">${statCell("Time at the table", time ? formatHours(time) : none("–"), time ? `Shared by ${plural(metrics.player_count, "player")}` : "Known after the first game")}</div>
    </div></div>
    ${
      games
        ? `<div class="wrap home" data-guest="yes">
            <section class="home-main">${paneHead("Latest games")}${gamesList(latest, { last: "", open: false }, false)}</section>
            <section class="home-game">${replay ? `${paneHead("Last game, goal by goal", escapeHtml(formatRelativeDay(replay.date)))}<div id="homeReplay"></div>` : ""}</section>
          </div>`
        : noGames()
    }`;

  if (games && replay) stopReplay = mountGame($("#homeReplay", root), replayWithStandIns(replay), { cover: "Watch the replay" });
}
