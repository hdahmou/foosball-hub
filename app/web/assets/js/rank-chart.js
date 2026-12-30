// Rank over time: one line per player, ending at their row of the leaderboard next to it.
import { face } from "./avatars.js";
import { escapeHtml, unit } from "./dom.js";
import { mountSeasonWindow, monthNames, pickTicks } from "./season-window.js";
import { formatRelativeDay, isMe } from "./utils.js";
import { formStrip } from "./visuals.js";

const ROW = 46; // height of a row in the leaderboard
const EMPTY = 24; // height of a league without players
const WINDOW_DAYS = 26;
const FACE = 15; // the lines end behind the faces

// days: rank_over_time. rowOf(rank): the row where that rank is, also when it is folded away.
// emptyAbove: for every row, how many leagues without players stand above it.
export function mountRankChart(host, { days, emptyAbove, rowOf, players, selected, view, onSelect }) {
  const last = days.length - 1;
  const topOf = (index) => index * ROW + emptyAbove[index] * EMPTY;
  const full = topOf(emptyAbove.length - 1) + ROW;
  const names = new Map(players.map((player) => [Number(player.player_id), player.username]));
  const lines = new Map();
  days.forEach((day, x) => {
    day.standings.forEach((entry) => {
      const id = Number(entry.player_id);
      if (!names.has(id)) return;
      if (!lines.has(id)) lines.set(id, []);
      lines.get(id).push({ x, ...entry, played: (entry.results || []).length > 0 });
    });
  });
  const from = Math.min(view.from ?? Math.max(0, last - WINDOW_DAYS), Math.max(0, last - 1));
  let start = from;

  host.innerHTML = `<div class="rc-t">Rank over time</div>
    <div class="rc-p" style="height:${full / 16}rem"></div>
    <div class="rc-m" aria-hidden="true"></div>
    <div class="zw"></div>`;
  const plot = host.querySelector(".rc-p");
  const axis = host.querySelector(".rc-m");

  // Flat on a day without a change, a soft step to a new rank
  const path = (points, toX, toY) => {
    let d = "";
    points.forEach((point, index) => {
      const [x, y] = [toX(point.x), toY(point.rank)];
      const before = points[index - 1];
      if (!before) d = `M${x.toFixed(1)} ${y}`;
      else if (toY(before.rank) === y) d += `H${x.toFixed(1)}`;
      else {
        const left = Math.max(toX(before.x), x - 40 * unit());
        const middle = ((left + x) / 2).toFixed(1);
        d += `H${left.toFixed(1)}C${middle} ${toY(before.rank)} ${middle} ${y} ${x.toFixed(1)} ${y}`;
      }
    });
    return d;
  };
  const kind = (id) => (isMe(id) ? "rc-me" : id === selected ? "rc-on" : "");
  const order = [...lines.keys()].sort((a, b) => kind(a).length - kind(b).length);

  const paint = () => {
    const width = plot.clientWidth;
    if (!width) return;
    const u = unit();
    const height = full * u;
    const step = (width - FACE * u) / (last - start || 1);
    const toX = (x) => (x - start) * step;
    const toY = (rank) => (topOf(rowOf(rank)) + ROW / 2) * u;
    const ticks = pickTicks(days.map((day, x) => ({ x, key: day.date, px: Math.max(21 * u, toX(x)) })), width - FACE * u, { center: true });
    // A dot for every day with a game: always on your line and the picked one, on the others when you point at them
    const dots = (id) =>
      step >= 9
        ? `<path class="rc-o ${kind(id)}" data-id="${id}" d="${lines.get(id).filter((point) => point.played && point.x > start && point.x < last).map((point) => `M${toX(point.x).toFixed(1)} ${toY(point.rank)}h0`).join("")}"/>`
        : "";
    plot.innerHTML = `<svg width="${width}" height="${height}" role="img" aria-label="Rank of every player, day by day">
      <path class="rc-g" d="${ticks.filter((tick) => tick.px > 24 * u).map((tick) => `M${tick.px.toFixed(1)} 0V${height}`).join("")}"/>
      ${order.map((id) => `<path class="rc-l ${kind(id)}" data-id="${id}" d="${path(lines.get(id), toX, toY)}"/>${dots(id)}`).join("")}
      <circle class="rc-r" r="${7 * u}" hidden/>
    </svg><div class="dc" hidden></div>`;
    axis.innerHTML = ticks
      .filter((tick) => tick.px > 24 * u || start === 0)
      .map((tick) => `<span style="left:${tick.px.toFixed(0)}px">${tick.x === last ? newest() : tick.text}</span>`)
      .join("");

    const ring = plot.querySelector(".rc-r");
    const card = plot.querySelector(".dc");
    let near = null;
    const point = (id) => {
      if (id === near) return;
      plot.querySelectorAll(".rc-near").forEach((line) => line.classList.remove("rc-near"));
      near = id;
      if (near) plot.querySelectorAll(`[data-id="${near}"]`).forEach((line) => line.classList.add("rc-near"));
    };
    // The card: the games of that player on that day
    const show = (event) => {
      const box = plot.getBoundingClientRect();
      const x = Math.min(last, Math.max(Math.ceil(start), Math.round(start + (event.clientX - box.left) / step)));
      const y = (event.clientY - box.top) / u;
      const line = emptyAbove.findIndex((_, index) => y >= topOf(index) && y < topOf(index) + ROW);
      const entry = days[x].standings.find((item) => rowOf(item.rank) === line && names.has(Number(item.player_id)));
      point(entry ? Number(entry.player_id) : null);
      const played = near && (entry.results || []).length > 0;
      ring.toggleAttribute("hidden", !played);
      card.hidden = !played;
      if (!played) return;
      ring.setAttribute("cx", toX(x).toFixed(1));
      ring.setAttribute("cy", String(toY(entry.rank)));
      ring.dataset.kind = kind(near);
      card.innerHTML = `<div class="dc-h">${face(names.get(near), { size: "xs" })}<b>${escapeHtml(names.get(near))}</b><span>${formatRelativeDay(`${days[x].date}T12:00:00`)}</span></div>${formStrip(entry.results)}`;
      const left = Math.min(width - card.offsetWidth - 4, Math.max(0, toX(x) - card.offsetWidth / 2));
      const below = toY(entry.rank) + 18 * u;
      card.style.left = `${left}px`;
      card.style.top = `${below + card.offsetHeight <= height ? below : toY(entry.rank) - 18 * u - card.offsetHeight}px`;
    };
    plot.onpointermove = show;
    plot.onpointerleave = () => {
      point(null);
      ring.setAttribute("hidden", "");
      card.hidden = true;
    };
    plot.onclick = () => near && !isMe(near) && onSelect(near);
  };

  const newest = () => {
    const label = formatRelativeDay(`${days[last].date}T12:00:00`);
    return label === "Today" ? label : label === "Yesterday" ? label : label.split(" ").slice(1).join(" ");
  };

  const seasonLines = (width, height2) => {
    const most = Math.max(...players.map((player) => player.rank), 2);
    const d = (id) =>
      lines.get(id).map((point) => `${((point.x / (last || 1)) * width).toFixed(1)} ${(2 + ((point.rank - 1) / (most - 1)) * (height2 - 4)).toFixed(1)}`).join("L");
    return `<svg width="${width}" height="${height2}">${order.map((id) => `<path${isMe(id) ? ` class="me"` : ""} d="M${d(id)}"/>`).join("")}</svg>`;
  };

  const season = host.querySelector(".zw");
  const windowView = last > 1
    ? mountSeasonWindow(season, {
        first: 0,
        last,
        from,
        to: last,
        least: Math.min(4, last),
        months: monthNames(days.map((day, x) => ({ x, key: day.date }))),
        fixedEnd: true,
        draw: seasonLines,
        describe: (x) => formatRelativeDay(`${days[Math.round(x)].date}T12:00:00`),
        onChange: (next) => {
          start = view.from = next;
          window.requestAnimationFrame(paint);
        },
      })
    : null;
  paint();
  new ResizeObserver(() => {
    if (!host.isConnected) return;
    paint();
    windowView?.paint();
  }).observe(host);
}
