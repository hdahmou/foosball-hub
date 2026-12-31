// Drawn pieces: the foosball table, the lit score, result strips and charts.
import { escapeHtml } from "./dom.js";
import { pocketIcon } from "./icons.js";
import { calendarDay, formatDayMonth, formatRelativeDay, plural } from "./utils.js";

/* ---------------------------------------------------------------- Score */

export function scorePill(blue, red, { size = "" } = {}) {
  const winner = blue > red ? "blue" : red > blue ? "red" : "";
  return `<span class="sp"${size ? ` data-size="${size}"` : ""}${winner ? ` data-winner="${winner}"` : ""}><b class="sp-b">${blue}</b><span class="sr"> to </span><b class="sp-r">${red}</b></span>`;
}

// One side of the lit score. The digits switch at once, like on a real scoreboard.
export function digits(score, team) {
  const text = String(score).replace("-", "−");
  return `<b class="dig" data-team="${team}" data-full="${text.length > 1 ? "yes" : "no"}">${text}</b>`;
}

export function setDigits(element, score) {
  if (!element) return;
  const text = String(score).replace("-", "−");
  if (element.textContent !== text) element.textContent = text;
  element.dataset.full = text.length > 1 ? "yes" : "no";
}

/* ---------------------------------------------------------------- Results, oldest first */

export function formStrip(results = [], { size = "", slots = 0 } = {}) {
  const marks = results.map((r) => (r === "W" ? "w" : "l"));
  const wins = marks.filter((m) => m === "w").length;
  const cells = [...marks, ...Array(Math.max(0, slots - marks.length)).fill("e")];
  const label = marks.length
    ? `Last ${marks.length} games, oldest first: ${marks.map((m) => (m === "w" ? "won" : "lost")).join(", ")}`
    : "No games yet";
  return `<span class="fs"${size ? ` data-size="${size}"` : ""} role="img" aria-label="${label}" data-wins="${wins}">${cells
    .map((mark) => `<i data-r="${mark}"></i>`)
    .join("")}</span>`;
}

/* ---------------------------------------------------------------- Foosball table */

let tableCount = 0;

const RODS = {
  "t-bd blue": [[-147, 0], [-105, -33.6], [-105, 33.6]],
  "t-ba blue": [[-21, -71.7], [-21, -35.8], [-21, 0], [-21, 35.8], [-21, 71.7], [63, -53.2], [63, 0], [63, 53.2]],
  "t-rd red": [[105, -33.6], [105, 33.6], [147, 0]],
  "t-ra red": [[-63, -53.2], [-63, 0], [-63, 53.2], [21, -71.7], [21, -35.8], [21, 0], [21, 35.8], [21, 71.7]],
};

export function foosballTable() {
  tableCount += 1;
  const id = `tbl${tableCount}`;
  const men = Object.entries(RODS)
    .map(([cls, spots]) => {
      const flip = cls.endsWith("red") ? " scale(-1 1)" : "";
      return `<g class="t-m ${cls}">${spots
        .map(([x, y]) => `<use href="#${id}-man" transform="translate(${x} ${y})${flip}"/>`)
        .join("")}</g>`;
    })
    .join("");
  const grips = (team, y, xs) =>
    `<g class="t-h ${team}">${xs.map((x) => `<use href="#${id}-grip" x="${x}" y="${y}"/>`).join("")}</g>`;
  const goal = (team, other, flip) =>
    `<g class="t-g ${team}"${flip ? ` transform="scale(-1 1)"` : ""}><use href="#${id}-in"/><use class="t-n t-n${other}" href="#${id}-in"/><use class="t-o" href="#${id}-out"/></g>`;

  return `<svg class="tbl" viewBox="-190.4 -141.7 380.8 283.4" aria-hidden="true"><defs>
    <g id="${id}-man" style="paint-order:stroke"><path style="fill:var(--color-table-rod)" d="M2.4 -3.4L8.5 -3.4Q10.6 -3.4 10.6 -1.4L10.6 1.4Q10.6 3.4 8.5 3.4L2.4 3.4Z"/><path d="M-.5 -12.2C2.6 -12.2 3.5 -10.3 4.1 -8C4.7 -5.9 5.9 -3.8 5.9 0C5.9 3.8 4.7 5.9 4.1 8C3.5 10.3 2.6 12.2 -.5 12.2C-3.8 12.2 -4.7 10.3 -5.2 8C-5.6 5.4 -6.1 3.3 -6.1 0C-6.1 -3.3 -5.6 -5.4 -5.2 -8C-4.7 -10.3 -3.8 -12.2 -.5 -12.2Z"/><circle style="fill:var(--color-text)" r="5.1"/></g>
    <rect id="${id}-grip" x="-5" y="-9.8" width="10" height="19.6" rx="3.6"/>
    <path id="${id}-in" d="M-168 -30.8H-178.1Q-182.6 -30.8 -182.6 -26.3V26.3Q-182.6 30.8 -178.1 30.8H-168Z"/>
    <path id="${id}-out" d="M-168 -28.8H-177.8Q-180.6 -28.8 -180.6 -26V26Q-180.6 28.8 -177.8 28.8H-168"/></defs>
    <rect class="t-w" x="-188.7" y="-110.3" width="377.4" height="220.6" rx="6.7"/><path class="t-f" d="M-168 -98H168V98H-168Z"/>
    ${goal("blue", "r", false)}${goal("red", "b", true)}
    <path class="t-r" d="M-147 -98V123.2M-105 -98V123.2M-63 -123.2V98M-21 -98V123.2M21 -123.2V98M63 -98V123.2M105 -123.2V98M147 -123.2V98"/>
    ${grips("blue", 130.2, [-147, -105, -21, 63])}${grips("red", -130.2, [-63, 21, 105, 147])}${men}</svg>`;
}

// Shows one goal: the men on the scorer's rods move, the goal they hit lights up.
export function playShot(table, { side, position, action, time }) {
  if (!table) return;
  window.clearTimeout(Number(table.dataset.timer));
  const own = action === "suicide_goal";
  table.dataset.shot = `${side}-${position}`;
  table.dataset.own = own ? "yes" : "no";
  table.dataset.lit = (side === "blue") === own ? "blue" : "red";
  table.dataset.timer = String(window.setTimeout(() => clearShot(table), time));
}

export function clearShot(table) {
  if (!table) return;
  window.clearTimeout(Number(table.dataset.timer));
  delete table.dataset.shot;
  delete table.dataset.lit;
}

/* ---------------------------------------------------------------- When people play */

const DIAL_FOOT = 88.5; // where the bars start
const DIAL_REACH = 40; // how far the busiest one goes

// A 12-hour clock: 12 at the top, 15 at the right, 18 at the bottom. One step per quarter of an hour.
export function hourDial(slots = [], busiest = null) {
  if (!busiest) return "";
  const used = slots.filter((slot) => slot.games > 0);
  const max = busiest.games;
  const at = (quarter, radius) => {
    const angle = (quarter / 4 - 12) * (Math.PI / 6);
    return [radius * Math.sin(angle), -radius * Math.cos(angle)].map((v) => v.toFixed(1));
  };

  const isTop = (slot) => slot.games >= 0.8 * max;
  const bars = [...used]
    .sort((a, b) => isTop(a) - isTop(b)) // the light ones on top of their neighbours
    .map((slot) => {
      const end = DIAL_FOOT + (slot.games / max) * DIAL_REACH;
      const d = `M${at(slot.slot, DIAL_FOOT).join(" ")}L${at(slot.slot, end).join(" ")}A${end.toFixed(1)} ${end.toFixed(1)} 0 0 1 ${at(slot.slot + 1, end).join(" ")}L${at(slot.slot + 1, DIAL_FOOT).join(" ")}A${DIAL_FOOT} ${DIAL_FOOT} 0 0 0 ${at(slot.slot, DIAL_FOOT).join(" ")}Z`;
      return `<path${isTop(slot) ? ` class="hd-top"` : ""} d="${d}"><title>${slot.label}: ${slot.games} ${slot.games === 1 ? "game" : "games"}</title></path>`;
    })
    .join("");

  // The busiest moment of each stretch of play gets its time written next to it.
  const stretches = [];
  used.forEach((slot) => {
    const last = stretches[stretches.length - 1];
    if (last && slot.slot - last.end <= 2) {
      last.end = slot.slot;
      if (slot.games > last.peak.games) last.peak = slot;
    } else stretches.push({ end: slot.slot, peak: slot });
  });
  const peaks = stretches
    .map((stretch) => stretch.peak)
    .filter((slot) => slot.games >= 0.5 * max)
    .sort((a, b) => b.games - a.games)
    .slice(0, 2);
  const peakText = peaks
    .map((slot) => {
      const [side, y] = at(slot.slot + 0.5, 138).map(Number);
      const x = Math.max(-133, Math.min(133, side)); // the time stays inside the drawing
      return `<text x="${x.toFixed(0)}" y="${(y + 5).toFixed(0)}" text-anchor="${x < 0 ? "end" : "start"}">${slot.label}</text>`;
    })
    .join("");

  const hours = [[-71, 4, 9], [-61.5, -31.5, 10], [-35.5, -57.5, 11], [0, -67, 12], [35.5, -57.5, 13], [61.5, -31.5, 14], [71, 4, 15], [61.5, 39.5, 16], [35.5, 65.5, 17], [0, 75, 18], [-35.5, 65.5, 19], [-59, 39.5, "8/20"]]
    .map(([x, y, text]) => `<text x="${x}" y="${y}">${text}</text>`)
    .join("");

  const label = `Games by time of day. Busiest at ${peaks.map((slot) => `${slot.label} with ${slot.games} games`).join(" and at ")}.`;
  return `<svg class="hd" viewBox="-172 -134 344 268" role="img" aria-label="${escapeHtml(label)}"><circle class="hd-ring" r="84"/><circle class="hd-rim" r="130"/><g class="hd-h">${hours}</g><g class="hd-b">${bars}</g><g class="hd-p">${peakText}</g><g class="hd-m"><text class="hd-s" y="-19">Busiest</text><text class="hd-t" y="4">${busiest.label}</text><text class="hd-s" y="24">${busiest.games} ${busiest.games === 1 ? "game" : "games"}</text></g></svg>`;
}

/* ---------------------------------------------------------------- Elo, as a small line */

export function sparkline(points = []) {
  if (points.length < 2) return "";
  const min = Math.min(...points);
  const span = Math.max(...points) - min || 1;
  const step = 120 / (points.length - 1);
  const y = (value) => (27 - ((value - min) / span) * 24).toFixed(1);
  const line = points.map((value, index) => `${(index * step).toFixed(1)},${y(value)}`).join(" ");
  return `<svg class="spark" viewBox="0 0 120 30" preserveAspectRatio="none" aria-hidden="true"><polyline points="${line}"/><path d="M120 ${y(points[points.length - 1])}h.01"/></svg>`;
}

/* ---------------------------------------------------------------- Who was ahead */

const FLOW_GOAL = 3; // height of one goal of lead
const FLOW_WIDTH = 1000;
const FLOW_LAST = 12; // the room kept at the end, so the final lead always shows

export function whoWasAhead(progression = [], duration = 0) {
  const end = Math.max(Number(duration) || 0, progression[progression.length - 1]?.time || 0, 1);
  const x = (time) => ((time / end) * (FLOW_WIDTH - FLOW_LAST)).toFixed(1);
  const area = { b: "", r: "" };
  progression.forEach((step, index) => {
    const lead = step.blue_score - step.red_score;
    if (!lead) return;
    const height = Math.min(Math.abs(lead), 8) * FLOW_GOAL;
    const next = progression[index + 1];
    area[lead > 0 ? "b" : "r"] += `M${x(step.time)} 23v${lead > 0 ? -height : height}H${next ? x(next.time) : FLOW_WIDTH}V23z`;
  });
  return `<svg class="gr-f" viewBox="0 0 ${FLOW_WIDTH} 46" preserveAspectRatio="none" aria-hidden="true"><path class="z" d="M0 23H${FLOW_WIDTH}"/><path class="b" d="${area.b}"/><path class="r" d="${area.r}"/></svg>`;
}

/* ---------------------------------------------------------------- Profile */

// Two parts of one whole, drawn like the score: two blocks with a small gap. A part of nothing is left out.
export function splitBar(kind, first, second) {
  const part = (name, size) => (size > 0 ? `<i class="${name}" style="flex-grow:${size}"></i>` : "");
  return `<span class="bar" data-kind="${kind}">${part("bar-a", first)}${part("bar-b", second)}</span>`;
}

// WinBar: games won against games lost, with a mark at half
export const winBar = (wins, losses) => (wins + losses ? splitBar("won", wins, losses) : `<span class="bar" data-kind="none"><i></i></span>`);

// WinDial: won and lost as a half circle, the mark at the top is half of the games.
const RING = 90; // the middle of the ring, in a drawing of 200 by 100

export function winDial(title, { games, rate, big = false }) {
  const known = games > 0;
  const share = known ? Math.round(rate * 100) : 0;
  const count = known ? `of ${games} ${games === 1 ? "game" : "games"}` : "no games";
  const at = (percent, radius) => {
    const angle = (percent / 100) * Math.PI;
    return `${(100 - radius * Math.cos(angle)).toFixed(2)} ${(100 - radius * Math.sin(angle)).toFixed(2)}`;
  };
  const arc = (name, from, to) => (to > from ? `<path class="${name}" d="M${at(from, RING)}A${RING} ${RING} 0 0 1 ${at(to, RING)}"/>` : "");
  const ring = known
    ? arc("wm-w", 0, share) + arc("wm-l", share, 100) + (share > 0 && share < 100 ? `<path class="wm-x" d="M${at(share, RING - 12)}L${at(share, RING + 12)}"/>` : "")
    : arc("wm-e", 0, 100);
  return `<div class="wm-m${big ? " wm-a" : ""}"><span class="wm-n">${title}</span><span class="wm-g"><svg viewBox="0 0 200 100" aria-hidden="true">${ring}</svg><b>${known ? `${share}%` : "–"}</b></span><span class="wm-o">${count}</span></div>`;
}

// RoleBar: how the time was split between defense and attack
export function roleBar(defenseShare) {
  const defense = Math.round((defenseShare ?? 0.5) * 100);
  return `<div class="rl"><p class="rl-n"><span>${pocketIcon("defense")}<b>${defense}%</b> in defense</span><span><b>${100 - defense}%</b> in attack${pocketIcon("attack")}</span></p>${splitBar("role", defense, 100 - defense)}<p class="rl-d">Time spent in each position</p></div>`;
}

const MAP_WEEKS = 13;
const MAP_MOST_WEEKS = 26;

// Games in a day where each shade starts. One scale for everybody, so a shade always means the same number:
// over all players, each shade holds about a quarter of the days played.
const DAY_STEPS = [1, 2, 3, 5];
const dayShade = (games) => DAY_STEPS.filter((step) => games >= step).length;

// DaysPlayed: a column per week, a row per working day. A game at the weekend counts for its Friday.
// mountDaysPlayed names the day under the mouse.
export function daysPlayed(activity = [], season = null) {
  if (!activity.length) return "";
  const monday = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate() - ((date.getDay() + 6) % 7));
  const week = (date, count) => new Date(date.getFullYear(), date.getMonth(), date.getDate() + count * 7);
  const today = new Date();
  const end = season?.end_date && calendarDay(season.end_date) < today ? calendarDay(season.end_date) : today;
  const start = monday(calendarDay(season?.start_date || activity[0].date));
  let weeks = Math.round((monday(end) - start) / (7 * 86400000)) + 1;
  const first = weeks > MAP_MOST_WEEKS ? week(start, weeks - MAP_MOST_WEEKS) : start;
  weeks = Math.min(MAP_MOST_WEEKS, Math.max(MAP_WEEKS, weeks));

  const cells = new Map();
  activity.forEach((entry) => {
    const day = calendarDay(entry.date);
    const column = Math.round((monday(day) - first) / (7 * 86400000));
    const key = column * 5 + Math.min(4, (day.getDay() + 6) % 7);
    const cell = cells.get(key) || { games: 0, names: [] };
    cell.games += entry.games;
    cell.names.push(formatRelativeDay(day));
    cells.set(key, cell);
  });
  const days = [];
  for (let index = 0; index < weeks * 5; index += 1) {
    const cell = cells.get(index);
    const day = new Date(first.getFullYear(), first.getMonth(), first.getDate() + Math.floor(index / 5) * 7 + (index % 5));
    if (day > today && !cell) days.push(`<i class="f"></i>`);
    else days.push(`<i data-shade="${dayShade(cell?.games || 0)}" data-games="${cell ? plural(cell.games, "game") : "No games"}" data-day="${escapeHtml(cell ? cell.names.join(", ") : formatRelativeDay(day))}"></i>`);
  }

  // A month is named under its first week; the first one gives way when the next follows at once.
  const months = [];
  for (let column = 0; column < weeks; column += 1) {
    const sunday = new Date(first.getFullYear(), first.getMonth(), first.getDate() + column * 7 + 6);
    const label = formatDayMonth(sunday).split(" ")[1];
    if (months[months.length - 1]?.label !== label) months.push({ column, label });
  }
  const least = weeks > MAP_WEEKS ? 2 : 1;
  const names = months
    .filter((month, index) => (!months[index + 1] || months[index + 1].column - month.column >= least) && month.column < weeks - (least - 1))
    .map((month) => `<span style="grid-column:${month.column + 1}">${month.label}</span>`)
    .join("");
  const played = activity.length;
  const busiest = activity.reduce((best, entry) => (entry.games > best.games ? entry : best));
  return `<div class="gk" role="img" style="--weeks:${weeks}" aria-label="${escapeHtml(`${plural(played, "day")} with games. The busiest is ${formatRelativeDay(calendarDay(busiest.date))} with ${plural(busiest.games, "game")}.`)}"><div class="gk-t"><p>Days played</p><p class="gk-k">Less${[0, ...DAY_STEPS].map((step) => `<i data-shade="${dayShade(step)}"></i>`).join("")}More</p></div><div class="gk-c">${days.join("")}<span class="tip" hidden></span></div><div class="gk-m">${names}</div></div>`;
}

export function mountDaysPlayed(root) {
  const days = root.querySelector(".gk-c");
  if (!days) return;
  const tip = days.querySelector(".tip");
  const show = (event) => {
    const day = event.target.closest("i");
    if (!day) return; // between two days the last one stays
    tip.hidden = !day.dataset.games;
    if (tip.hidden) return;
    tip.innerHTML = `<b>${day.dataset.games}</b><small>${escapeHtml(day.dataset.day)}</small>`;
    const half = tip.offsetWidth / 2;
    tip.style.left = `${Math.min(days.clientWidth - half, Math.max(half, day.offsetLeft + day.offsetWidth / 2))}px`;
    tip.style.top = `${day.offsetTop - tip.offsetHeight - 6}px`;
  };
  days.addEventListener("pointerover", show);
  days.addEventListener("pointerdown", show);
  // After a tap it stays until the next tap somewhere else
  days.addEventListener("pointerleave", (event) => {
    if (event.pointerType === "mouse") tip.hidden = true;
  });
  root.addEventListener("pointerdown", (event) => {
    if (!days.contains(event.target)) tip.hidden = true;
  });
}
