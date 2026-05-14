import { state } from "./state.js";

const dateFormatter = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

export function asNumber(value, fallback = 0) {
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
}

export function eloLeague(value) {
  const elo = Math.round(asNumber(value, 1000));
  if (elo >= 1350) return { key: "gold", label: "Gold" };
  if (elo >= 1200) return { key: "silver", label: "Silver" };
  if (elo >= 1100) return { key: "bronze", label: "Bronze" };
  if (elo >= 1050) return { key: "iron", label: "Iron" };
  return { key: "wooden", label: "Wooden" };
}

export function percentage(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  return `${Math.round(number * 100)}%`;
}

export function signedNumber(value) {
  const number = Math.round(asNumber(value));
  return number > 0 ? `+${number}` : String(number);
}

export function formatScorePair(left, right) {
  return `${left} : ${right}`;
}

export function plural(value, noun) {
  return `${value} ${noun}${Number(value) === 1 ? "" : "s"}`;
}

export function formatDuration(seconds) {
  if (seconds === null || seconds === undefined || seconds === "") return "—";
  const total = Math.max(0, Math.round(asNumber(seconds)));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  if (hours > 0) return `${hours}h ${String(minutes).padStart(2, "0")}m`;
  return `${minutes}:${String(secs).padStart(2, "0")}`;
}

export function formatClock(seconds) {
  const total = Math.max(0, Math.floor(asNumber(seconds)));
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

export function formatRelativeSeconds(seconds) {
  const total = Math.max(0, Math.round(asNumber(seconds)));
  return `${total}s`;
}

export function formatDate(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "—";
  return dateFormatter.format(date);
}

export function playerId(player) {
  return Number(player?.id ?? player?.player_id);
}

export function getPlayer(id) {
  const numericId = Number(id);
  return state.players.find((player) => playerId(player) === numericId)
    || state.privateDashboard?.players?.find((player) => playerId(player) === numericId)
    || state.privateDashboard?.competitive_players?.find((player) => playerId(player) === numericId)
    || state.privateDashboard?.leaderboard?.find((player) => playerId(player) === numericId)
    || { id: numericId, username: `Player ${numericId}` };
}

export function playerName(playerOrId) {
  if (typeof playerOrId === "object" && playerOrId !== null) {
    return String(playerOrId.username ?? playerOrId.name ?? `Player ${playerId(playerOrId)}`);
  }
  return playerName(getPlayer(playerOrId));
}

export function seasonLabel(season) {
  if (!season) return "Current season";
  return `${season.start_date || "?"}${season.end_date ? ` → ${season.end_date}` : " → now"}`;
}
