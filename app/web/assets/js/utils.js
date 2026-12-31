import { state } from "./state.js";

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const pad = (num) => String(num).padStart(2, "0");

// The server sends times in UTC, with or without the "Z" at the end.
function toDate(value) {
  if (value instanceof Date) return value;
  const text = String(value ?? "");
  const bare = /^\d{4}-\d{2}-\d{2}T[\d:.]+$/.test(text);
  return new Date(bare ? `${text}Z` : text);
}

function asNumber(value, fallback = 0) {
  const num = Number(value);
  return Number.isFinite(num) ? num : fallback;
}

export function roundedElo(value) {
  if (value === null || value === undefined || value === "") return null;
  const num = Number(value);
  return Number.isFinite(num) ? Math.round(num) : null;
}

export function ordinal(n) {
  const num = Number(n);
  if (!Number.isFinite(num) || num <= 0) return "–";
  const mod100 = num % 100;
  if (mod100 >= 11 && mod100 <= 13) return `${num}th`;
  const mod10 = num % 10;
  if (mod10 === 1) return `${num}st`;
  if (mod10 === 2) return `${num}nd`;
  if (mod10 === 3) return `${num}rd`;
  return `${num}th`;
}

export function signedElo(value) {
  if (value === null || value === undefined) return "";
  const num = Math.round(Number(value));
  if (!Number.isFinite(num)) return "";
  if (num > 0) return `+${num}`;
  if (num < 0) return `−${Math.abs(num)}`;
  return "0";
}

export function percentage(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return "–";
  return `${Math.round(num * 100)}%`;
}

export function plural(count, singular, pluralWord = `${singular}s`) {
  return `${count} ${Number(count) === 1 ? singular : pluralWord}`;
}

export function formatClock(seconds) {
  const total = Math.max(0, Math.floor(asNumber(seconds)));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

export function formatDurationWords(seconds) {
  if (seconds === null || seconds === undefined) return "–";
  const total = Math.max(0, Math.round(asNumber(seconds)));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  if (mins === 0) return `${secs} sec`;
  if (secs === 0) return `${mins} min`;
  return `${mins} min ${secs} sec`;
}

// "11 h 17 min", "2 h" or "45 min"; from 100 hours on without the minutes
export function formatHours(seconds) {
  const total = Math.max(1, Math.round(asNumber(seconds) / 60));
  const hours = Math.floor(total / 60);
  const mins = hours < 100 ? total % 60 : 0;
  return [hours ? `${hours} h` : "", mins ? `${mins} min` : ""].filter(Boolean).join(" ");
}

export function isoDayKey(value) {
  if (!value) return "";
  const date = toDate(value);
  if (Number.isNaN(date.valueOf())) return String(value).slice(0, 10);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

function dayMonth(date, { year = date.getFullYear() !== new Date().getFullYear() } = {}) {
  return `${date.getDate()} ${MONTHS[date.getMonth()]}${year ? ` ${date.getFullYear()}` : ""}`;
}

// "Today", "Yesterday", "Thu 17 Dec"
export function formatRelativeDay(value) {
  if (!value) return "–";
  const date = toDate(value);
  if (Number.isNaN(date.valueOf())) return String(value);
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  if (isoDayKey(date) === isoDayKey(new Date())) return "Today";
  if (isoDayKey(date) === isoDayKey(yesterday)) return "Yesterday";
  return `${DAYS[date.getDay()]} ${dayMonth(date)}`;
}

// "Today", "Yesterday" or "17 Dec", where a weekday is too long
export function formatShortDay(value) {
  const day = formatRelativeDay(value);
  return day.includes(" ") ? formatDayMonth(value) : day;
}

// "Thu 17 Dec at 16:42"
export function formatGameDateTime(value) {
  if (!value) return "–";
  const date = toDate(value);
  if (Number.isNaN(date.valueOf())) return String(value);
  return `${DAYS[date.getDay()]} ${dayMonth(date)} at ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

// "17 Dec", with the year only when it is not this one
export function formatDayMonth(value) {
  if (!value) return "–";
  const date = toDate(value);
  return Number.isNaN(date.valueOf()) ? String(value) : dayMonth(date);
}

// A calendar day ("2026-09-25"), not a moment: the same in every time zone
export function calendarDay(value) {
  const [year, month, day] = String(value ?? "").slice(0, 10).split("-").map(Number);
  return new Date(year, month - 1, day);
}

// "25 Sep 2026"
export function formatFullDate(value) {
  if (!value) return "Not set";
  const date = calendarDay(value);
  return Number.isNaN(date.valueOf()) ? String(value) : dayMonth(date, { year: true });
}

// "Mon 4 Jan", with the year when asked or when it is not this one
export function formatWeekday(value, options) {
  const date = calendarDay(value);
  return Number.isNaN(date.valueOf()) ? String(value) : `${DAYS[date.getDay()]} ${dayMonth(date, options)}`;
}

export function formatCooldownRemaining(availableAt) {
  if (!availableAt) return null;
  const ms = new Date(availableAt).getTime() - Date.now();
  if (!Number.isFinite(ms) || ms <= 0) return null;
  const totalHours = Math.ceil(ms / (1000 * 60 * 60));
  const days = Math.floor(totalHours / 24);
  const hours = totalHours % 24;
  if (days > 0 && hours > 0) return `${plural(days, "day")} ${plural(hours, "hour")}`;
  if (days > 0) return plural(days, "day");
  return plural(Math.max(1, hours), "hour");
}

// Groups of four: the gaps are drawn, so a copied password has no spaces
export function passwordGroups(pw) {
  return String(pw || "").match(/.{1,4}/g) || [];
}

// "Dec 2025"
export function monthYear(value) {
  const day = calendarDay(value);
  return `${MONTHS[day.getMonth()]} ${day.getFullYear()}`;
}

export function seasonLabel(season) {
  if (!season || season.status === "current") return "This season";
  const start = calendarDay(season.start_date);
  const end = calendarDay(season.end_date);
  const sameYear = start.getFullYear() === end.getFullYear();
  return `${dayMonth(start, { year: !sameYear })} – ${dayMonth(end, { year: true })}`;
}

export function leagueLabel(key) {
  const name = String(key || "wooden");
  return name[0].toUpperCase() + name.slice(1);
}

export function playerId(player) {
  return Number(player?.id ?? player?.player_id);
}

export function isMe(id) {
  return Boolean(state.me?.id && Number(id) === Number(state.me.id));
}

// Where a click on a player goes. Empty for visitors, and for a player who left: the server calls them REDACTED.
export function playerRoute(id, name) {
  if (isMe(id)) return "/stats/me";
  return state.authenticated && Number(id) && name !== "REDACTED" ? `/stats/player?player=${Number(id)}` : "";
}

// Marks a name or a face of another player, so pointing at it opens their card (player-card.js).
export function cardFor(id, name) {
  return !isMe(id) && playerRoute(id, name) ? ` data-card="${Number(id)}"` : "";
}

// A player who stands on their own: a link to their page, or the same without a link.
export function playerTag(id, name, attributes, content, tag = "span") {
  const route = playerRoute(id, name);
  return route ? `<a ${attributes} href="${route}" data-route="${route}"${cardFor(id, name)}>${content}</a>` : `<${tag} ${attributes}>${content}</${tag}>`;
}
