// SeasonWindow: the whole season as a small line, with a frame around the part shown in the chart above.
// Drag the frame or its two ends; arrow keys work too.
import { unit } from "./dom.js";
import { calendarDay, formatDayMonth } from "./utils.js";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTH_ROOM = 34; // what a month name needs

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

// first and last: the ends of the season on the chart's own scale. least: the narrowest part that can be shown.
// fixedEnd: the chart always runs to the newest day, only the start can move.
// draw(width, height): the line of the season. describe(x): a position in words, for screen readers.
export function mountSeasonWindow(host, { first, last, from, to, least = 1, months = [], fixedEnd = false, draw, describe, onChange }) {
  const span = last - first || 1;
  const view = { from, to };
  host.innerHTML = `<div class="zw-p">
      <div class="zw-d"></div><i class="zw-shade"></i><i class="zw-shade"></i>
      <div class="zw-w">
        <button class="zw-h zw-l" type="button" role="slider" aria-label="Start of the period" aria-valuemin="0" aria-valuemax="100"></button>
        ${fixedEnd ? "" : `<button class="zw-h zw-r" type="button" role="slider" aria-label="End of the period" aria-valuemin="0" aria-valuemax="100"></button>`}
      </div>
    </div>
    <div class="zw-m" aria-hidden="true"></div>`;
  const plot = host.querySelector(".zw-p");
  const frame = host.querySelector(".zw-w");
  const [left, right] = host.querySelectorAll(".zw-h");
  const [before, after] = host.querySelectorAll(".zw-shade");
  const percent = (x) => ((x - first) / span) * 100;

  const place = () => {
    frame.style.left = `${percent(view.from)}%`;
    frame.style.right = `${100 - percent(view.to)}%`;
    before.style.cssText = `left:0;width:${percent(view.from)}%`;
    after.style.cssText = `right:0;width:${100 - percent(view.to)}%`;
    [[left, view.from], [right, view.to]].forEach(([handle, x]) => {
      if (!handle) return;
      handle.setAttribute("aria-valuenow", String(Math.round(percent(x))));
      handle.setAttribute("aria-valuetext", describe(x));
    });
  };

  const paint = () => {
    const width = plot.clientWidth;
    if (!width) return;
    const room = MONTH_ROOM * unit();
    const line = host.querySelector(".zw-d");
    line.innerHTML = draw(width, line.clientHeight);
    // The first month is often a few days only: it gives way to the next one.
    const spots = months.map((month) => ({ ...month, px: (percent(month.x) / 100) * width }));
    host.querySelector(".zw-m").innerHTML = spots
      .filter((spot, index) => !spots[index + 1] || spots[index + 1].px - spot.px >= room)
      .map((spot) => `<span style="left:${Math.min(spot.px, width - room + 8 * unit()).toFixed(0)}px">${spot.label}</span>`)
      .join("");
  };

  const change = (nextFrom, nextTo) => {
    if (nextFrom === view.from && nextTo === view.to) return;
    view.from = nextFrom;
    view.to = nextTo;
    place();
    onChange(nextFrom, nextTo);
  };

  const move = (part, distance, start) => {
    if (part === "from") change(clamp(start.from + distance, first, view.to - least), view.to);
    else if (part === "to") change(view.from, clamp(start.to + distance, view.from + least, last));
    else {
      const shift = clamp(distance, first - start.from, last - start.to);
      change(start.from + shift, start.to + shift);
    }
  };

  plot.addEventListener("pointerdown", (event) => {
    if (event.button) return;
    const part = event.target === left || fixedEnd ? "from" : event.target === right ? "to" : event.target === frame ? "both" : "jump";
    const box = plot.getBoundingClientRect();
    const toUnits = (px) => (px / box.width) * span;
    if (fixedEnd && event.target !== left && event.target !== frame) change(clamp(first + toUnits(event.clientX - box.left), first, last - least), last);
    if (part === "jump") {
      const middle = first + toUnits(event.clientX - box.left);
      move("both", middle - (view.from + view.to) / 2, { ...view });
    }
    const start = { ...view };
    const startX = event.clientX;
    plot.setPointerCapture(event.pointerId);
    const drag = (next) => move(part === "jump" ? "both" : part, toUnits(next.clientX - startX), start);
    const stop = () => {
      plot.removeEventListener("pointermove", drag);
      plot.removeEventListener("pointerup", stop);
      plot.removeEventListener("pointercancel", stop);
    };
    plot.addEventListener("pointermove", drag);
    plot.addEventListener("pointerup", stop);
    plot.addEventListener("pointercancel", stop);
  });

  [[left, "from"], [right, "to"]].forEach(([handle, part]) => {
    handle?.addEventListener("keydown", (event) => {
      const steps = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -5, PageUp: 5, Home: -span, End: span };
      if (!(event.key in steps)) return;
      event.preventDefault();
      move(part, steps[event.key], { ...view });
    });
  });

  place();
  paint();
  return { paint };
}

/* ---------------------------------------------------------------- Dates on an axis */

// "13 Nov", or "Fri 13 Nov" when there is room. days: { x, key: "2026-11-13" }
const shortDay = (key) => formatDayMonth(calendarDay(key));
const longDay = (key) => `${WEEKDAYS[calendarDay(key).getDay()]} ${shortDay(key)}`;

function spread(labels, width, center) {
  const u = unit();
  let end = -Infinity;
  return labels.filter((label) => {
    const room = label.text.length * 7 * u;
    const start = center ? label.px - room / 2 : label.px;
    if (start < end + 14 * u || start + room > width + (center ? room / 2 : 4)) return false;
    end = start + room;
    return true;
  });
}

// Every day when all of them fit, else the first day played of each week, else as many of those as fit.
export function pickTicks(days, width, { center = false } = {}) {
  const inside = days.filter((day) => day.px >= -1 && day.px <= width + 1);
  const long = inside.map((day) => ({ ...day, text: longDay(day.key) }));
  if (spread(long, width, center).length === inside.length) return long;
  const short = inside.map((day) => ({ ...day, text: shortDay(day.key) }));
  if (spread(short, width, center).length === inside.length) return short;
  const week = (key) => Math.floor((calendarDay(key).getTime() / 86400000 + 3.5) / 7);
  return spread(short.filter((day, index) => !index || week(day.key) !== week(short[index - 1].key)), width, center);
}

export function monthNames(days) {
  return days
    .map((day, index) => ({ x: index ? day.x : 0, label: shortDay(day.key).split(" ")[1] }))
    .filter((month, index, all) => !index || month.label !== all[index - 1].label);
}
