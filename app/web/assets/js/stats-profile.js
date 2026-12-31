// Profile: one player's season.
import { achievementIcon } from "./achievement-icons.js";
import { request } from "./api.js";
import { face } from "./avatars.js";
import { $, escapeHtml } from "./dom.js";
import { mountEloCurve } from "./elo-curve.js";
import { gamesByDay } from "./game-row.js";
import { pocketIcon } from "./icons.js";
import { currentSeason, state } from "./state.js";
import { pageError, pageLoading, toast, typesetMath } from "./ui.js";
import { formatRelativeDay, isMe, ordinal, playerTag, plural, roundedElo } from "./utils.js";
import { daysPlayed, mountDaysPlayed, roleBar, winBar, winDial } from "./visuals.js";

const PAGE_SIZE = 15;
const MOST_PEOPLE = 6; // with more of them the lists of people scroll
// With fewer games than this, everybody you played with is shown instead of the four cards.
// Non-competitive players see the cards only on their own page, and of the others how often they played.
const CARDS_FROM = 10;

function profileUrl(playerId, offset) {
  const params = new URLSearchParams();
  if (state.selectedStatsSeasonId) params.set("season_id", state.selectedStatsSeasonId);
  params.set("limit", String(PAGE_SIZE));
  params.set("offset", String(offset));
  return `/web/private/players/${encodeURIComponent(playerId)}/profile?${params.toString()}`;
}

export async function loadProfile({ playerId = null, force = false } = {}) {
  const root = $("#statsContent");
  if (!root) return;
  const targetId = Number(playerId || state.profileTargetId || state.me?.id);
  if (!targetId) return;
  state.profileTargetId = targetId;

  if (!force && state.profileData && Number(state.profileData.player?.id) === targetId) {
    renderProfile(root);
    return;
  }
  pageLoading(root);
  try {
    state.profileData = await request(profileUrl(targetId, 0));
  } catch (err) {
    pageError(root, err, () => loadProfile({ playerId: targetId, force: true }));
    return;
  }
  renderProfile(root);
}

// The profile tells the game from the player's side; a game row wants blue and red.
function toGame(game, player) {
  const own = [
    { player_id: player.id, username: player.username },
    { player_id: game.teammate?.id, username: game.teammate?.username },
  ];
  if (game.initial_position === "defense") own.reverse(); // attack first, as in every list
  const others = (game.opponents || []).map((other) => ({ player_id: other.id, username: other.username }));
  const isRed = game.side === "red";
  return {
    game_id: game.game_id,
    date: game.date,
    duration_seconds: game.duration_seconds,
    red_team: isRed ? own : others,
    blue_team: isRed ? others : own,
    red_score: isRed ? game.player_score : game.opponent_score,
    blue_score: isRed ? game.opponent_score : game.player_score,
    score_progression: game.score_progression || [],
    elo_delta: game.elo_delta,
    goals_scored: game.goals_scored,
  };
}

// The games behind the Elo curve, oldest first. They come with ids only, everybody's name is in the lists of people.
function eloGames({ player, ranking, partners, opponents }) {
  const people = new Map([...(partners?.all || []), ...(opponents?.all || [])].map((person) => [person.player.id, person.player]));
  return (ranking.elo_series || []).map((entry) => ({
    ...toGame({ ...entry, teammate: people.get(entry.teammate_id), opponents: (entry.opponent_ids || []).map((id) => people.get(id)).filter(Boolean) }, player),
    elo_after: entry.elo_after,
  }));
}

function shownSeason() {
  const id = Number(state.selectedStatsSeasonId);
  return id ? state.seasons.find((season) => Number(season.id) === id) : currentSeason();
}

function seasonBefore() {
  const visible = state.seasons.filter((season) => season.status !== "scheduled");
  const index = visible.indexOf(shownSeason());
  return visible[index + 1] || null;
}

/* ---------------------------------------------------------------- Parts */

// The achievements this player has, as small signs. Point at one and a card says which, what for, when, and in which game.
function earned(items = []) {
  const signs = items
    .filter((item) => item.unlocked)
    .map((item) => {
      const title = escapeHtml(item.title);
      const meaning = item.clear_title || !item.description ? "" : `<p>${escapeHtml(item.description)}</p>`;
      const day = item.unlocked_at ? `<span>${escapeHtml(formatRelativeDay(item.unlocked_at))}</span>` : "";
      const game = item.one_game && item.game_id ? `<button type="button" class="tl" data-open-game="${Number(item.game_id)}">See the game</button>` : "";
      return `<li><button type="button" class="aw-i" aria-label="${title}">${achievementIcon(item.icon)}</button><div class="aw-c"><div><b>${title}</b>${meaning}${day}${game}</div></div></li>`;
    });
  return signs.length ? `<ul class="aw" aria-label="Achievements">${signs.join("")}</ul>` : "";
}

function head(profile, { games, competitive }) {
  const { player, ranking = {}, record, goals } = profile;
  const name = `<h2>${escapeHtml(player.username)}</h2>`;
  const picture = face(player.username, { size: "2xl", me: isMe(player.id) });
  const mine = isMe(player.id) ? ` data-me="yes"` : "";
  if (!games) return `<header class="me-h"><div class="me-w"${mine}>${picture}<div class="me-n">${name}<p>No games this season</p></div></div></header>`;

  const elo = roundedElo(ranking.elo);
  const peak = roundedElo(ranking.peak_elo);
  const place = ranking.rank ? `${ordinal(ranking.rank)} place of ${ranking.ranked_player_count || ranking.rank}` : "No rank yet";
  const under = competitive ? place : plural(record.wins, "win");
  const [big, small] = competitive
    ? [`${elo} Elo`, peak > elo ? `Peaked at ${peak}` : "Highest so far"]
    : [plural(goals.total, "goal"), `Most in one game: ${goals.max_in_game}`];
  return `<header class="me-h"><div class="me-w"${mine}>${picture}<div class="me-n">${name}<p>${under}</p>${earned(profile.achievements)}</div><p class="me-b"><b>${big}</b>${small}</p></div>${roleBar(profile.metrics?.role_usage?.defense_share)}${daysPlayed(profile.daily_activity, shownSeason())}</header>`;
}

const WEIGHTED = String.raw`<div class="wm-d"><button type="button" class="wm-i">Weighted by share of game time</button><div class="wm-f"><div>
  \[W_{\text{position}} = \frac{\sum_{g \,\in\, \text{won}} t_g / T_g}{\sum_{g \,\in\, \text{all}} t_g / T_g}\]
  <ul><li>\(t_g\): time in the position in game \(g\)</li><li>\(T_g\): length of game \(g\)</li></ul>
</div></div></div>`;

// Why there is no percentage yet. Rounded down, so that it never says 5 of 5 before there are 5.
function tooEarly(role, played, needed) {
  const far = played < 0.1 ? "Under 0.1" : Math.floor(played * 10) / 10;
  return `<div class="wm-y"><button type="button" class="wm-i">Too early</button><div class="wm-f"><div><b>${far} of ${needed} full games in ${role}</b><span>Half a game in ${role} counts as 0.5. The percentage shows from ${needed} on.</span></div></div></div>`;
}

// All games as a dial, and a bar per role. There a game counts by the time spent in the role, so it has no number of games.
function gamesWon(profile, games) {
  const { by_role: roles = [], min_games_required: needed } = profile.metrics?.role_performance || {};
  const role = (key, name) => {
    const { games: played = 0, win_rate: rate = null } = roles.find((entry) => entry.role === key) || {};
    const share = Math.round(rate * 100);
    const result = rate !== null ? `<b>${share}%</b>` : played ? tooEarly(key, played, needed) : `<span class="wm-y">Not played</span>`;
    return `<div><div class="wm-h">${pocketIcon(key)}${name}${result}</div>${rate !== null ? winBar(share, 100 - share) : winBar(0, 0)}</div>`;
  };
  return `<section class="me-g"><h2>Games won</h2><div class="wm">${winDial("Overall", profile.record.wins / games, `of ${plural(games, "game")}`)}<div class="wm-r">${role("defense", "Defense")}${role("attack", "Attack")}${WEIGHTED}</div></div></section>`;
}

function personBox(person, className, size, content) {
  const { id, username } = person.player;
  const me = isMe(id);
  return playerTag(id, username, `class="${className}"${me ? ` data-me="yes"` : ""}`, content(face(username, { size, me }), `<b>${escapeHtml(username)}</b>`), "div");
}
const score = (person) => `${person.wins ? plural(person.wins, "win") : ""}${person.wins && person.losses ? ", " : ""}${person.losses ? plural(person.losses, "loss", "losses") : ""}`;

function personCard(title, person, missing) {
  if (person?.player) {
    return personBox(person, "pc", "lg", (picture, name) => `<div class="pc-h">${picture}<div><small>${title}</small>${name}</div></div><p class="pc-t"><span>${plural(person.wins, "win")}</span><span>${plural(person.losses, "loss", "losses")}</span></p>${winBar(person.wins, person.losses)}`);
  }
  return `<div class="pc" data-state="none"><div class="pc-h"><i class="pc-o"></i><div><small>${title}</small><b>${missing.name}</b></div></div><p class="pc-t">${missing.text}</p>${winBar(0, 0)}</div>`;
}

// A best partner is somebody you win with more often than not, a tough opponent somebody you lose to.
function peopleCards(profile) {
  const { partners = {}, opponents = {} } = profile;
  const least = partners.min_games_required || 5;
  // Nobody has enough games yet: name the one who is closest, so it is clear which games count.
  const pick = (block, person, fits, nobody) => {
    if (person?.player && fits(person)) return [person];
    const next = (block.all || []).find((other) => other.match_count < least && fits(other));
    return [null, next ? { name: "Too early", text: `<span>${escapeHtml(next.player.username)}</span><span>${next.match_count} of ${least} games</span>` } : { name: "Nobody yet", text: `<span>${nobody}</span>` }];
  };
  const wins = (person) => person.wins > person.losses;
  const loses = (person) => person.losses > person.wins;
  return `<div class="pcs">${[
    ["Best partner", ...pick(partners, partners.best, wins, "Mostly losses so far")],
    ["Most games with", partners.most_played],
    ["Toughest opponent", ...pick(opponents, opponents.worst, loses, "Mostly wins so far")],
    ["Easiest opponent", ...pick(opponents, opponents.best, wins, "Mostly losses so far")],
  ]
    .map(([title, person, missing]) => personCard(title, person, missing))
    .join("")}</div>`;
}

// wins: with the results, or only with the number of games (see shows_wins)
function peopleTiles(title, people = [], { wins, three }) {
  const tiles = people
    .map((person) => personBox(person, "pt", "xl", (picture, name) => `${picture}${name}<span>${wins ? score(person) : plural(person.match_count, "game")}</span>`))
    .join("");
  return `<section class="me-t"><h2>${title}</h2><div class="pp"${people.length > MOST_PEOPLE ? ` data-many="yes"` : ""}${three ? ` data-row="three"` : ""}>${tiles}</div></section>`;
}

function noGames(player) {
  const before = seasonBefore();
  const button = shownSeason()?.status === "closed"
    ? ""
    : before
      ? `<button type="button" class="btn" data-tone="secondary" data-switch-season="${before.id}"><span>See last season</span></button>`
      : "";
  return `<section class="none"><div class="none-p" aria-hidden="true">${face(player.username, { size: "2xl" })}<i data-team="blue"></i><i data-team="red"></i><i data-team="red"></i></div>${isMe(player.id) ? `<h2>Find three players</h2><p>Your results show up here after your first game</p>` : `<h2>No games yet</h2><p>The results show up here after the first game</p>`}${button}</section>`;
}

/* ---------------------------------------------------------------- Page */

function gamesHtml(profile, competitive) {
  const more = Boolean(profile.games_pagination?.has_more);
  return gamesByDay((profile.games || []).map((game) => toGame(game, profile.player)), { more, last: competitive ? "elo" : "goals" });
}

function renderProfile(root = $("#statsContent")) {
  const profile = state.profileData;
  if (!root || !profile) return;
  const player = profile.player || {};
  const record = profile.record || { wins: 0, losses: 0 };
  const games = record.wins + record.losses;
  const competitive = Boolean(player.is_competitive);

  if (!games) {
    root.innerHTML = `<div class="wrap me">${head(profile, { games })}${noGames(player)}</div>`;
    root.querySelector("[data-switch-season]")?.addEventListener("click", (event) => {
      const select = $("#statsSeasonSelect");
      select.value = event.currentTarget.dataset.switchSeason;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    return;
  }

  const wins = Boolean(profile.shows_wins);
  // "72 games" is short enough for three players per row, "2 wins, 1 loss" is not. Both boxes do the same.
  const three = !wins && [profile.partners, profile.opponents].some((people) => people?.all?.length > MOST_PEOPLE);
  const cards = wins && games >= CARDS_FROM;
  const people = cards
    ? `<section class="me-c"><h2${competitive ? ` class="only-ph"` : ""}>Partners and opponents</h2>${peopleCards(profile)}</section>`
    : `${peopleTiles("Played with", profile.partners?.all, { wins, three })}${peopleTiles("Played against", profile.opponents?.all, { wins, three })}`;
  const elo = competitive ? `<section class="me-e"><h2>Elo</h2><div data-elo-curve></div></section>` : "";

  root.innerHTML = `<div class="wrap me" data-view="${competitive ? "competitive" : "non-competitive"}" data-people="${cards ? "cards" : "tiles"}">
    ${head(profile, { games, competitive })}
    <div class="me-m">${elo}${gamesWon(profile, games)}${people}</div>
    <section class="me-l"><h2>${plural(profile.games_pagination?.total_count ?? games, "game")}</h2>
      <div class="gd"><div class="gd-h" aria-hidden="true"><span>Who was ahead</span>${competitive ? "" : `<span class="gd-g">${isMe(player.id) ? "You scored" : "Goals"}</span>`}</div><div data-game-list>${gamesHtml(profile, competitive)}</div></div>
      <div class="more"${profile.games_pagination?.has_more ? "" : " hidden"}><button type="button" class="btn" data-tone="secondary" data-more><span>Show more</span></button></div>
    </section>
  </div>`;

  mountDaysPlayed(root.querySelector(".me"));
  typesetMath(root.querySelector(".wm-d"));
  if (competitive) mountEloCurve(root.querySelector("[data-elo-curve]"), eloGames(profile), profile.ranking.starting_elo ?? 1000);

  const button = root.querySelector("[data-more]");
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      const next = await request(profileUrl(player.id, profile.games.length));
      profile.games = [...profile.games, ...(next.games || [])];
      profile.games_pagination = next.games_pagination;
      root.querySelector("[data-game-list]").innerHTML = gamesHtml(profile, competitive);
      button.parentElement.hidden = !next.games_pagination?.has_more;
    } catch (err) {
      toast(err.message, "error");
    } finally {
      button.disabled = false;
    }
  });
}
