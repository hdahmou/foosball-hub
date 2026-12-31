// EloCurve: the Elo of one player over the season, on the bands of the leagues.
// Every game, or every day played, is one step: weeks without a game take no room.
// Point at a step, or tap it, and a card shows the Elo and the games behind it. A click on a game opens it.
import { $, escapeHtml, unit } from "./dom.js";
import { gameRow } from "./game-row.js";
import { mountSeasonWindow, monthNames, pickTicks } from "./season-window.js";
import { state } from "./state.js";
import { formatRelativeDay, isoDayKey, leagueLabel, signedElo } from "./utils.js";

const EVERY_GAME = 40; // up to this many games each one gets its own dot, after that every day played
const WINDOW_DAYS = 30;
const EDGE = 8; // room between the card and the side of the window
const GRACE = 300; // the time to get from the chart to the card
// The mouse seems on its way to the card, but it rests this long at another point, or exactly on its dot.
const WAIT = 180;
const WAIT_ON_DOT = 90;
const DOT = 8; // the size of a dot to the mouse, from its middle

// One chart at a time has a card. A tap somewhere else closes it.
let closeCard = () => {};
document.addEventListener("pointerdown", (event) => event.target.closest(".ec-p") || closeCard());
document.addEventListener("app:dismiss-popovers", () => closeCard());

// series: the games, oldest first, each with the Elo after it
function readSeries(series, startingElo) {
  const start = { x: 0, elo: startingElo, label: "Start of the season" };
  const days = new Map();
  series.forEach((entry, index) => {
    const key = isoDayKey(entry.date);
    const day = days.get(key) || { key, first: index, change: 0, label: formatRelativeDay(entry.date), games: [] };
    day.elo = entry.elo_after;
    day.change += Number(entry.elo_delta || 0);
    day.games.push(entry);
    days.set(key, day);
  });
  const played = [...days.values()];
  if (series.length <= EVERY_GAME) {
    const points = series.map((entry, index) => ({ x: index + 1, elo: entry.elo_after, change: Number(entry.elo_delta || 0), label: formatRelativeDay(entry.date), games: [entry] }));
    // A day starts halfway between its first game and the last one before it.
    const ticks = played.map((day, index) => ({ x: index ? day.first + 0.5 : 0, key: day.key }));
    return { points: [start, ...points], ticks, least: 5, from: 0 };
  }
  const points = played.map((day, index) => ({ ...day, x: index + 1 }));
  return { points: [start, ...points], ticks: points, least: 5, from: Math.max(0, points.length - WINDOW_DAYS) };
}

function eloAt(points, x) {
  const next = points.findIndex((point) => point.x >= x);
  if (next <= 0) return points[next === 0 ? 0 : points.length - 1].elo;
  const [a, b] = [points[next - 1], points[next]];
  return a.elo + ((x - a.x) / (b.x - a.x)) * (b.elo - a.elo);
}

// Lines with a number: the leagues, and every 100 above them. Zoomed in on a few games there can be
// less than two of those in sight, then a finer step fills in. Nobody goes below the first league.
function linesBetween(min, max) {
  const leagues = state.eloLeagues.map(([, elo]) => elo).sort((a, b) => a - b);
  const top = leagues[leagues.length - 1];
  const every = (step, from) => {
    const found = [];
    for (let elo = Math.ceil(Math.max(min, from) / step) * step; elo < max; elo += step) found.push(elo);
    return found;
  };
  const main = leagues.filter((elo) => elo >= min && elo < max).concat(every(100, top + 1));
  for (const step of [50, 20, 10]) {
    if (main.length >= 2) break;
    const more = every(step, leagues[0]).filter((elo) => !main.includes(elo));
    if (main.length + more.length >= 2) main.push(...more);
  }
  return main.sort((a, b) => a - b);
}

// The scale fits the curve, with a little air above and below it.
// It never goes below the lowest Elo there is, and shows at least 40 Elo so small changes stay small.
function scale(values, lowest) {
  const low = Math.min(...values);
  const high = Math.max(...values);
  const air = Math.max(6, (high - low) * 0.11, (40 - (high - low)) / 2);
  const min = Math.max(Math.min(lowest, low), low - air);
  // An edge just above the lowest Elo would hide it for nothing.
  return { min: min - lowest <= air ? Math.min(lowest, min) : min, max: high + air };
}

// One game as on Home, or a line for each game of the day, the newest first as in every list.
function cardContent({ elo, change, label, games = [] }) {
  const one = games.length === 1;
  const rows = [...games].reverse().map((game) => gameRow(game, { last: one ? "" : "elo", cards: false })).join("");
  const delta = change === undefined ? "" : `<i data-tone="${change > 0 ? "up" : "down"}">${signedElo(change)}</i>`;
  return `<span class="ec-h"><b>${Math.round(elo)}</b>${delta}<small>${escapeHtml(label)}</small></span>${rows ? `<span class="${one ? "gc" : "ec-r"}">${rows}</span>` : ""}`;
}

// The card of the point nearest to the mouse or the finger. The mouse can go from the chart to the card.
function mountCard(plot) {
  const cursor = plot.querySelector(".ec-c");
  const card = plot.querySelector(".ec-g");
  const view = { points: [], close };
  let current = null;
  let start = null; // where the mouse was when it last was not on its way to the card
  let timer = null;

  function close() {
    window.clearTimeout(timer);
    current = null;
    cursor.hidden = card.hidden = true;
  }

  // Above or below the piece of the curve it hangs over, so the next points stay free. No room for that:
  // next to its own point, where the games scroll when there are too many. It never opens under the mouse
  // or the finger, so a tap on the chart cannot open a game by accident.
  function open(point, { x, y, touch }) {
    const box = plot.getBoundingClientRect();
    const gap = (touch ? 24 : 14) * unit();
    current = point;
    start = { x, y };
    cursor.hidden = card.hidden = false;
    cursor.style.left = `${point.left}px`;
    // Measured at the side of the window: sticking out of it would change the size of the page on a phone
    card.style.left = `${EDGE - box.left}px`;
    card.style.maxHeight = "";
    card.innerHTML = cardContent(point);
    const { offsetWidth: width, offsetHeight: height } = card;
    const left = Math.max(EDGE, Math.min(document.documentElement.clientWidth - EDGE - width, box.left + point.left - width / 2)) - box.left;
    // The bar at the top of the page stays there on a phone
    const ceiling = Math.max(0, $(".snav").getBoundingClientRect().bottom) + EDGE;
    const near = view.points.filter((other) => other.left > left - gap && other.left < left + width + gap);
    const clearOf = (points) => {
      const tops = points.map((other) => box.top + other.top);
      const above = Math.min(y, ...tops) - gap;
      const below = Math.max(y, ...tops) + gap;
      const [roomAbove, roomBelow] = [above - ceiling, window.innerHeight - EDGE - below];
      const up = height <= roomAbove || (height > roomBelow && roomAbove >= roomBelow);
      const shown = Math.min(height, up ? roomAbove : roomBelow);
      return { shown, top: (up ? above - shown : below) - box.top };
    };
    let spot = clearOf([...near, point]);
    if (spot.shown < height) spot = clearOf([point]);
    card.toggleAttribute("data-full", spot.shown < height);
    if (spot.shown < height) card.style.maxHeight = `${spot.shown}px`;
    card.style.left = `${left}px`;
    card.style.top = `${spot.top}px`;
  }

  // Between the place where the mouse started and the side of the card that is nearest to it
  function onTheWay({ x, y }) {
    const box = card.getBoundingClientRect();
    const part = (y - start.y) / ((box.top > start.y ? box.top : box.bottom) - start.y);
    return part > 0 && x >= start.x + (box.left - start.x) * part && x <= start.x + (box.right - start.x) * part;
  }

  function follow(event) {
    window.clearTimeout(timer);
    if (card.contains(event.target) || !view.points.length) return;
    const at = { x: event.clientX, y: event.clientY, touch: event.pointerType === "touch" };
    const box = plot.getBoundingClientRect();
    const px = at.x - box.left;
    const near = view.points.reduce((best, point) => (Math.abs(point.left - px) < Math.abs(best.left - px) ? point : best));
    const onDot = Math.hypot(near.left - px, near.top - (at.y - box.top)) < DOT * unit();
    const coming = current && !at.touch && onTheWay(at);
    if (near === current) {
      if (!coming) start = at;
    } else if (coming) timer = window.setTimeout(() => open(near, at), onDot ? WAIT_ON_DOT : WAIT);
    else open(near, at);
  }

  plot.addEventListener("pointermove", follow);
  plot.addEventListener("pointerdown", follow);
  // After a tap the card stays. A finger that scrolls the page did not ask for one.
  plot.addEventListener("pointerleave", (event) => {
    window.clearTimeout(timer);
    if (event.pointerType !== "touch") timer = window.setTimeout(close, GRACE);
  });
  plot.addEventListener("pointercancel", (event) => card.contains(event.target) || close());
  card.addEventListener("click", (event) => event.target.closest("[data-open-game]") && close());
  closeCard = close;
  return view;
}

export function mountEloCurve(host, series, startingElo) {
  const { points, ticks, least, from } = readSeries(series, startingElo);
  const first = 0;
  const last = points.length - 1;
  const leagues = [...state.eloLeagues].sort((a, b) => a[1] - b[1]);
  const view = { from, to: last };

  host.innerHTML = `<figure class="ec"><div class="ec-p"><div class="ec-s"></div><span class="ec-c" hidden></span><div class="dc ec-g" hidden></div></div><div class="ec-m" aria-hidden="true"></div></figure><div class="zw ec-w"></div>`;
  const plot = host.querySelector(".ec-p");
  const drawing = plot.querySelector(".ec-s");
  const axis = host.querySelector(".ec-m");
  const card = mountCard(plot);

  const paint = () => {
    const width = plot.clientWidth;
    const height = plot.clientHeight;
    if (!width) return;
    const u = unit();
    card.close();
    const span = view.to - view.from || 1;
    const toX = (x) => ((x - view.from) / span) * width;
    const shown = points.filter((point) => point.x >= view.from - 0.001 && point.x <= view.to + 0.001);
    const path = [
      { x: view.from, elo: eloAt(points, view.from) },
      ...points.filter((corner) => corner.x > view.from && corner.x < view.to),
      { x: view.to, elo: eloAt(points, view.to) },
    ];
    const { min, max } = scale(path.map((corner) => corner.elo), leagues[0][1]);
    const toY = (elo) => ((max - elo) / (max - min)) * height;
    const at = (x, elo) => `${toX(x).toFixed(1)} ${toY(elo).toFixed(1)}`;

    const bands = leagues
      .map(([key, low], index) => {
        const top = toY(Math.min(max, leagues[index + 1]?.[1] ?? Infinity));
        const bottom = toY(Math.max(min, index ? low : -Infinity));
        if (bottom <= 0 || top >= height || bottom - top < 1) return null;
        return `<rect class="ec-a" data-tier="${key}" y="${top.toFixed(1)}" width="${width}" height="${(bottom - top).toFixed(1)}"/>`;
      })
      .filter(Boolean);
    const inside = linesBetween(min, max);
    // The axis: the Elo a league starts at, with its name. A number too close to the one below it is left out.
    let free = Infinity;
    const labels = inside.map((elo) => {
      const y = toY(elo);
      if (y > free) return "";
      free = y - 17 * u;
      const league = leagues.find(([, low]) => low === elo)?.[0];
      return `<span class="ec-y" style="top:${y.toFixed(0)}px"${league ? ` data-tier="${league}"><b>${leagueLabel(league)}</b>` : ">"}<i>${elo}</i></span>`;
    });
    const names = pickTicks(ticks.map((tick) => ({ ...tick, px: toX(tick.x) })), width);
    const upright = names.filter((tick) => tick.px > 1 && tick.px < width - 1);
    const dots = shown.filter((point) => point.x > 0);

    drawing.innerHTML = `<svg width="${width}" height="${height}" role="img" aria-label="${escapeHtml(`Elo from ${Math.round(path[0].elo)} to ${Math.round(path[path.length - 1].elo)}`)}">
      ${bands.join("")}
      <path class="ec-v" d="${upright.map((tick) => `M${tick.px.toFixed(1)} 0V${height}`).join("")}"/>
      <path class="ec-e" d="${inside.map((elo) => `M0 ${toY(elo).toFixed(1)}H${width}`).join("")}"/>
      <path class="ec-l" d="M${path.map((corner) => at(corner.x, corner.elo)).join("L")}"/>
      <path class="ec-o" d="${dots.map((point) => `M${at(point.x, point.elo)}h0`).join("")}"/>
    </svg>
    ${labels.join("")}`;
    axis.innerHTML = names.map((tick) => `<span style="left:${Math.max(0, tick.px).toFixed(0)}px">${tick.text}</span>`).join("");
    card.points = shown.map((point) => ({ ...point, left: toX(point.x), top: toY(point.elo) }));
  };

  const seasonLine = (width, height) => {
    const values = points.map((point) => point.elo);
    const low = Math.min(...values);
    const range = Math.max(...values) - low || 1;
    const d = points
      .map((corner) => `${(((corner.x - first) / (last - first || 1)) * width).toFixed(1)} ${(height - 2 - ((corner.elo - low) / range) * (height - 4)).toFixed(1)}`)
      .join("L");
    return `<svg width="${width}" height="${height}"><path class="me" d="M${d}"/></svg>`;
  };
  const windowView = mountSeasonWindow(host.querySelector(".zw"), {
    first,
    last,
    from,
    to: last,
    least: Math.min(least, last - first),
    months: monthNames(ticks),
    draw: seasonLine,
    describe: (x) => (points.find((point) => point.x >= x) ?? points[points.length - 1]).label,
    onChange: (nextFrom, nextTo) => {
      view.from = nextFrom;
      view.to = nextTo;
      window.requestAnimationFrame(paint);
    },
  });
  paint();
  new ResizeObserver(() => {
    if (!host.isConnected) return;
    paint();
    windowView.paint();
  }).observe(host);
}
