// Profile: one player's season.
import { request } from "./api.js";
import { face } from "./avatars.js";
import { $, escapeHtml } from "./dom.js";
import { mountEloCurve } from "./elo-curve.js";
import { gamesByDay } from "./game-row.js";
import { pocketIcon } from "./icons.js";
import { currentSeason, state } from "./state.js";
import { pageError, pageLoading, toast } from "./ui.js";
import { isMe, ordinal, playerTag, plural, roundedElo } from "./utils.js";
import { daysPlayed, mountDaysPlayed, roleBar, winBar, winDial } from "./visuals.js";

const PAGE_SIZE = 15;
const MOST_PEOPLE = 6; // in the short lists of somebody who played little
// With fewer games than this, everybody you played with is shown instead of the four cards.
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
  return `<header class="me-h"><div class="me-w"${mine}>${picture}<div class="me-n">${name}<p>${under}</p></div><p class="me-b"><b>${big}</b>${small}</p></div>${roleBar(profile.metrics?.role_usage?.defense_share)}${daysPlayed(profile.daily_activity, shownSeason())}</header>`;
}

function gamesWon(profile, games) {
  const roles = profile.metrics?.role_performance?.by_role || [];
  const role = (key) => {
    const found = roles.find((entry) => entry.role === key);
    return { games: found?.games || 0, rate: found?.win_rate || 0 };
  };
  return `<section class="me-g"><h2>Games won</h2><div class="wm">${winDial("Overall", { games, rate: profile.record.wins / games, big: true })}${winDial(pocketIcon("defense", { label: "Defense" }), role("defense"))}${winDial(pocketIcon("attack", { label: "Attack" }), role("attack"))}</div></section>`;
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

function peopleTiles(title, people = []) {
  const tiles = people
    .slice(0, MOST_PEOPLE)
    .map((person) => personBox(person, "pt", "xl", (picture, name) => `${picture}${name}<span>${score(person)}</span>`))
    .join("");
  return `<section class="me-t"><h2>${title}</h2><div class="pp">${tiles}</div></section>`;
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

  const cards = games >= CARDS_FROM;
  const people = cards
    ? `<section class="me-c"><h2${competitive ? ` class="only-ph"` : ""}>Partners and opponents</h2>${peopleCards(profile)}</section>`
    : `${peopleTiles("Played with", profile.partners?.all)}${peopleTiles("Played against", profile.opponents?.all)}`;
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
  if (competitive) mountEloCurve(root.querySelector("[data-elo-curve]"), profile.ranking.elo_series || [], profile.ranking.starting_elo ?? 1000);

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
