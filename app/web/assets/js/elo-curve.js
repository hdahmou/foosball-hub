// EloCurve: the Elo of one player over the season, on the bands of the leagues.
// Every game, or every day played, is one step: weeks without a game take no room.
import { escapeHtml, unit } from "./dom.js";
import { mountSeasonWindow, monthNames, pickTicks } from "./season-window.js";
import { state } from "./state.js";
import { formatRelativeDay, isoDayKey, leagueLabel, signedElo } from "./utils.js";

const EVERY_GAME = 40; // up to this many games each one gets its own dot, after that every day played
const WINDOW_DAYS = 30;

function readSeries(series, startingElo) {
  const start = { x: 0, elo: startingElo, label: "Start of the season" };
  const days = new Map();
  series.forEach((entry, index) => {
    const key = isoDayKey(entry.date);
    const day = days.get(key) || { key, first: index, change: 0, label: formatRelativeDay(entry.date) };
    day.elo = entry.elo_after;
    day.change += Number(entry.elo_delta || 0);
    days.set(key, day);
  });
  const played = [...days.values()];
  if (series.length <= EVERY_GAME) {
    const points = series.map((entry, index) => ({ x: index + 1, elo: entry.elo_after, change: Number(entry.elo_delta || 0), label: formatRelativeDay(entry.date) }));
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

export function mountEloCurve(host, series, startingElo) {
  const { points, ticks, least, from } = readSeries(series, startingElo);
  const first = 0;
  const last = points.length - 1;
  const leagues = [...state.eloLeagues].sort((a, b) => a[1] - b[1]);
  const view = { from, to: last };

  host.innerHTML = `<figure class="ec"><div class="ec-p"></div><div class="ec-m" aria-hidden="true"></div></figure><div class="zw ec-w"></div>`;
  const plot = host.querySelector(".ec-p");
  const axis = host.querySelector(".ec-m");

  const paint = () => {
    const width = plot.clientWidth;
    const height = plot.clientHeight;
    if (!width) return;
    const u = unit();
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
    const dots = shown.slice(0, -1).filter((point) => point.x > 0);
    const newest = shown[shown.length - 1];

    plot.innerHTML = `<svg width="${width}" height="${height}" role="img" aria-label="${escapeHtml(`Elo from ${Math.round(path[0].elo)} to ${Math.round(path[path.length - 1].elo)}`)}">
      ${bands.join("")}
      <path class="ec-v" d="${upright.map((tick) => `M${tick.px.toFixed(1)} 0V${height}`).join("")}"/>
      <path class="ec-e" d="${inside.map((elo) => `M0 ${toY(elo).toFixed(1)}H${width}`).join("")}"/>
      <path class="ec-l" d="M${path.map((corner) => at(corner.x, corner.elo)).join("L")}"/>
      <path class="ec-o" d="${dots.map((point) => `M${at(point.x, point.elo)}h0`).join("")}"/>
      ${newest ? `<path class="ec-d" d="M${at(newest.x, newest.elo)}h0"/>` : ""}
    </svg>
    ${labels.join("")}
    <span class="ec-c" hidden></span><span class="tip" hidden></span>`;
    axis.innerHTML = names.map((tick) => `<span style="left:${Math.max(0, tick.px).toFixed(0)}px">${tick.text}</span>`).join("");

    // The point under the finger or the mouse, in words
    const cursor = plot.querySelector(".ec-c");
    const tip = plot.querySelector(".tip");
    const show = (event) => {
      const px = event.clientX - plot.getBoundingClientRect().left;
      const near = shown.reduce((best, point) => (Math.abs(toX(point.x) - px) < Math.abs(toX(best.x) - px) ? point : best), shown[0]);
      if (!near) return;
      cursor.hidden = tip.hidden = false;
      cursor.style.left = `${toX(near.x)}px`;
      tip.innerHTML = `<b>${Math.round(near.elo)}</b>${near.change === undefined ? "" : ` <i data-tone="${near.change > 0 ? "up" : "down"}">${signedElo(near.change)}</i>`}<small>${escapeHtml(near.label)}</small>`;
      const half = tip.offsetWidth / 2;
      tip.style.left = `${Math.min(width - half, Math.max(half, toX(near.x)))}px`;
      const above = toY(near.elo) - tip.offsetHeight - 14 * u;
      tip.style.top = `${above >= 0 ? above : toY(near.elo) + 14 * u}px`;
    };
    const hide = () => {
      cursor.hidden = tip.hidden = true;
    };
    plot.onpointermove = show;
    plot.onpointerdown = show;
    plot.onpointerleave = hide;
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
