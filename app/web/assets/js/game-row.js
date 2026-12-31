// GameRow: one game, drawn the same in every list. Lists differ only in the columns they show.
// A team comes with its attack first. Side by side, the attack stands next to the score, as in the game window.
import { face } from "./avatars.js";
import { escapeHtml } from "./dom.js";
import { cardFor, formatRelativeDay, isMe, isoDayKey, plural, signedElo } from "./utils.js";
import { scorePill, whoWasAhead } from "./visuals.js";

function team(members, side, size, cards) {
  const players = members
    .map((member) => {
      const name = member.username || "Player";
      const id = member.player_id ?? member.id;
      const me = isMe(id);
      return `<span class="gr-p"${me ? ` data-me="yes"` : ""}${cards ? cardFor(id, name) : ""}>${face(name, { size })}<span>${escapeHtml(name)}</span></span>`;
    })
    .join("");
  return `<span class="gr-t gr-${side}">${players}</span>`;
}

function lastColumn(game, last) {
  if (last === "goals") {
    const goals = Number(game.goals_scored ?? game.viewer_goals ?? 0);
    return `<span class="gr-d"><b>${goals}</b> <span>${goals === 1 ? "goal" : "goals"}</span></span>`;
  }
  if (last !== "elo") return "";
  const delta = game.viewer_elo_delta ?? game.elo_delta;
  if (delta === null || delta === undefined) return `<span class="gr-d"></span>`;
  const tone = Math.round(Number(delta)) > 0 ? "up" : Math.round(Number(delta)) < 0 ? "down" : "flat";
  return `<span class="gr-d" data-tone="${tone}"><b>${signedElo(delta)}</b> <span>Elo</span></span>`;
}

// last: what the last column shows, "elo", "goals" or "" (no column)
// flow: with the "Who was ahead" chart. big: the newest game on Home.
// cards: pointing at a player opens their card. Not on a card itself.
export function gameRow(game, { last = "elo", flow = false, big = false, open = true, cards = true } = {}) {
  const blue = Number(game.blue_score ?? 0);
  const red = Number(game.red_score ?? 0);
  const winner = blue > red ? "blue" : red > blue ? "red" : "none";
  const names = (members = []) => members.map((member) => member.username || "Player").join(" and ");
  const tag = open ? "button" : "span";
  const attrs = open
    ? ` type="button" data-open-game="${Number(game.game_id)}" aria-label="${escapeHtml(`${names(game.blue_team)} ${blue}, ${names(game.red_team)} ${red}`)}"`
    : "";
  const size = big ? "" : "xs";
  return `<${tag} class="gr" data-win="${winner}"${last ? "" : ` data-plain="yes"`}${big ? ` data-big="yes"` : ""}${attrs}>${team(game.blue_team || [], "b", size, cards)}<span class="gr-s">${scorePill(blue, red, { size: big ? "lg" : "" })}</span>${team(game.red_team || [], "r", size, cards)}${flow ? whoWasAhead(game.score_progression, game.duration_seconds) : ""}${lastColumn(game, last)}</${tag}>`;
}

export function groupByDay(games = []) {
  const days = new Map();
  games.forEach((game) => {
    const key = isoDayKey(game.date);
    if (!days.has(key)) days.set(key, { key, label: formatRelativeDay(game.date), games: [] });
    days.get(key).games.push(game);
  });
  return [...days.values()];
}

// GamesByDay: the day and its number of games at the left, one line between two days.
// more: the list goes on, so the last day may have games that are not loaded yet.
export function gamesByDay(games, { more = false, heading = "h3", ...options } = {}) {
  const days = groupByDay(games);
  return days
    .map((day, index) => {
      const complete = !more || index < days.length - 1;
      return `<section class="gd-d"><${heading}>${escapeHtml(day.label)}${complete ? `<small>${plural(day.games.length, "game")}</small>` : ""}</${heading}><div>${day.games
        .map((game) => gameRow(game, { flow: true, ...options }))
        .join("")}</div></section>`;
    })
    .join("");
}
