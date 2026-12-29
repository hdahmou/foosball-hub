import { request } from "./api.js";
import { $, $$, hideMessage, showMessage, escapeHtml } from "./dom.js";
import { applySessionPayload } from "./session.js";
import { invalidateSeasonData, state } from "./state.js";
import { setBusy, toast } from "./ui.js";
import { seasonLabel } from "./utils.js";
import { track } from "./telemetry.js";

const ADMIN_PLAYERS_PAGE_SIZE = 10;
const GENERATED_PASSWORD_LENGTH = 14;
const GENERATED_PASSWORD_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%";

function generatedPassword() {
  const values = new Uint32Array(GENERATED_PASSWORD_LENGTH);
  const cryptoApi = window.crypto || window.msCrypto;
  if (cryptoApi?.getRandomValues) cryptoApi.getRandomValues(values);
  else values.forEach((_, index) => { values[index] = Math.floor(Math.random() * GENERATED_PASSWORD_CHARS.length); });
  return Array.from(values, (value) => GENERATED_PASSWORD_CHARS[value % GENERATED_PASSWORD_CHARS.length]).join("");
}

export function refreshGeneratedAdminPassword({ select = false } = {}) {
  const input = $("#adminPlayerPassword");
  if (!input) return "";
  input.value = generatedPassword();
  if (select) {
    input.focus();
    input.select();
  }
  return input.value;
}

function seasonDateEditor(season, previous) {
  if (season.status !== "scheduled") return "";
  const earliest = new Date(previous?.status === "scheduled" ? previous.start_date : Date.now());
  earliest.setUTCDate(earliest.getUTCDate() + 1);
  const min = earliest.toISOString().slice(0, 10);
  const max = season.end_date ? `max="${escapeHtml(season.end_date)}"` : "";
  return `
    <details name="season-dates">
      <summary class="ghost-button small" aria-label="Edit start date for Season ${escapeHtml(season.id)}">Edit start date</summary>
      <form class="admin-form" data-season-id="${escapeHtml(season.id)}">
        <label>New start date (UTC)
          <input type="date" name="start_date" required value="${escapeHtml(season.start_date)}" min="${min}" ${max} />
        </label>
        ${previous ? `<small class="field-hint">Season ${escapeHtml(previous.id)} will end the day before this date.</small>` : ""}
        <div class="admin-actions-row">
          <button type="submit" class="primary-button small">Save date</button>
          <button type="reset" class="ghost-button small">Cancel</button>
        </div>
        <div class="message hidden" role="status"></div>
      </form>
    </details>
  `;
}

function renderSeasonList(seasons = []) {
  const container = $("#adminSeasonList");
  if (!container) return;
  if (!seasons.length) {
    container.innerHTML = `<div class="empty-state">No seasons yet.</div>`;
    return;
  }
  // Seasons arrive newest first, so the following row is the preceding season.
  container.innerHTML = seasons.map((season, index) => `
    <div class="admin-list-row">
      <strong>Season ${escapeHtml(season.id)}</strong>
      <small>${escapeHtml(seasonLabel(season))}</small>
      ${seasonDateEditor(season, seasons[index + 1])}
    </div>
  `).join("");
}

function renderPlayerRows(players = []) {
  const body = $("#adminPlayersBody");
  if (!body) return;
  const pageLabel = $("#adminPlayersPageLabel");
  const pageCount = Math.max(1, Math.ceil(players.length / ADMIN_PLAYERS_PAGE_SIZE));
  state.adminPlayersPage = Math.min(Math.max(1, Number(state.adminPlayersPage) || 1), pageCount);
  const start = (state.adminPlayersPage - 1) * ADMIN_PLAYERS_PAGE_SIZE;
  const pagePlayers = players.slice(start, start + ADMIN_PLAYERS_PAGE_SIZE);
  if (pageLabel) pageLabel.textContent = `Page ${state.adminPlayersPage} of ${pageCount}`;
  $$("[data-admin-players-page]").forEach((button) => {
    const direction = button.dataset.adminPlayersPage;
    button.disabled = direction === "prev" ? state.adminPlayersPage <= 1 : state.adminPlayersPage >= pageCount;
  });
  if (!players.length) {
    body.innerHTML = `<tr><td colspan="4" class="empty-state">No players yet.</td></tr>`;
    return;
  }
  body.innerHTML = pagePlayers.map((player) => {
    const isSelf = Number(player.id) === Number(state.me?.id);
    return `
      <tr>
        <td data-label="Player"><span class="admin-player-cell"><strong>${escapeHtml(player.username)}</strong><small>#${escapeHtml(player.id)}</small></span></td>
        <td data-label="Mode"><span class="admin-mode-pill ${player.is_competitive ? "competitive" : "casual"}">${player.is_competitive ? "Competitive" : "Casual"}</span></td>
        <td data-label="Role">
          <label class="compact-check">
            <input type="checkbox" data-admin-role-player="${escapeHtml(player.id)}" ${player.is_admin ? "checked" : ""} ${isSelf ? "disabled" : ""} />
            Admin
          </label>
        </td>
        <td data-label="Actions">
          <div class="admin-row-actions">
            <button type="button" class="ghost-button small" data-admin-reset-password="${escapeHtml(player.id)}">Reset password</button>
            <button type="button" class="danger-button small" data-admin-delete-player="${escapeHtml(player.id)}" data-admin-player-name="${escapeHtml(player.username)}">Delete</button>
          </div>
        </td>
      </tr>
    `;
  }).join("");
}

export function changeAdminPlayersPage(direction) {
  const players = state.adminDashboard?.players || [];
  const pageCount = Math.max(1, Math.ceil(players.length / ADMIN_PLAYERS_PAGE_SIZE));
  state.adminPlayersPage += direction === "next" ? 1 : -1;
  state.adminPlayersPage = Math.min(Math.max(1, state.adminPlayersPage), pageCount);
  renderPlayerRows(players);
  track("admin.players_page", { page: state.adminPlayersPage });
}

export function setAdminPanel(panel = "players") {
  const allowed = ["players", "seasons", "maintenance"];
  const normalized = allowed.includes(panel) ? panel : "players";
  state.adminPanel = normalized;
  $$("[data-admin-panel]").forEach((section) => {
    section.classList.toggle("hidden", section.dataset.adminPanel !== normalized);
  });
  $$("[data-admin-tab]").forEach((button) => {
    const active = button.dataset.adminTab === normalized;
    button.classList.toggle("active", active);
    button.setAttribute("aria-current", active ? "true" : "false");
  });
  track("admin.section_view", { section: normalized });
}

function applyAdminBootstrap(data) {
  if (data?.me) applySessionPayload(data.me);
  state.adminDashboard = data || null;
  state.loaded.admin = true;
}

export function renderAdminDashboard() {
  const locked = $("#adminLocked");
  const dashboard = $("#adminDashboard");
  const isAdmin = Boolean(state.me?.is_admin);
  locked?.classList.toggle("hidden", isAdmin);
  dashboard?.classList.toggle("hidden", !isAdmin);
  if (!isAdmin) return;

  setAdminPanel(state.adminPanel || "players");
  renderSeasonList(state.adminDashboard?.seasons || []);
  renderPlayerRows(state.adminDashboard?.players || []);
  if (!$("#adminPlayerPassword")?.value) refreshGeneratedAdminPassword();
}

export async function loadAdminDashboard({ force = false } = {}) {
  hideMessage("#adminMessage");
  if (state.loaded.admin && !force) {
    renderAdminDashboard();
    return Boolean(state.me?.is_admin);
  }
  try {
    const data = await request("/admin/api/bootstrap");
    applyAdminBootstrap(data);
    renderAdminDashboard();
    track("admin.view", { allowed: true });
    return true;
  } catch (error) {
    state.loaded.admin = false;
    renderAdminDashboard();
    showMessage("#adminLockedMessage", error.message || "Admin access required.", "error");
    track("admin.view", { allowed: false });
    return false;
  }
}

function mergeBootstrap(result) {
  if (result?.bootstrap) {
    applyAdminBootstrap(result.bootstrap);
    renderAdminDashboard();
  }
}

export async function submitAdminPlayer(event) {
  event.preventDefault();
  const form = event.target;
  const button = $("#adminCreatePlayerButton");
  hideMessage("#adminMessage");
  setBusy(button, true, "Creating…");
  try {
    const payload = {
      username: $("#adminPlayerUsername")?.value.trim(),
      password: $("#adminPlayerPassword")?.value || refreshGeneratedAdminPassword(),
      is_competitive: Boolean($("#adminPlayerCompetitive")?.checked),
      is_admin: Boolean($("#adminPlayerAdmin")?.checked),
    };
    const result = await request("/admin/api/players", { method: "POST", body: JSON.stringify(payload) });
    state.adminPlayersPage = 1;
    mergeBootstrap(result);
    form.reset();
    refreshGeneratedAdminPassword();
    showMessage("#adminMessage", result.message || "Player created.", "success");
    toast("Player created.", "success");
    track("admin.player_create", { player_id: result.player_id || null }, { flushNow: true });
  } catch (error) {
    showMessage("#adminMessage", `Could not create player: ${error.message}`, "error");
  } finally {
    setBusy(button, false);
  }
}

export async function deleteAdminPlayer(button) {
  const playerId = button?.dataset.adminDeletePlayer;
  if (!playerId) return;
  const playerName = button?.dataset.adminPlayerName || "this player";
  if (!window.confirm(`Deactivate ${playerName}? They will disappear from the app, but historical games will keep their stats.`)) return;
  hideMessage("#adminMessage");
  setBusy(button, true, "Deleting…");
  try {
    const result = await request(`/admin/api/players/${encodeURIComponent(playerId)}`, { method: "DELETE" });
    track("admin.player_delete", { player_id: Number(playerId), self_deleted: Boolean(result.self_deleted) }, { flushNow: true });
    if (result.self_deleted) {
      applySessionPayload(result.me);
      state.adminDashboard = null;
      state.loaded.admin = false;
      renderAdminDashboard();
      showMessage("#adminLockedMessage", result.message || "Your account was deactivated.", "info");
      toast("Your account was deactivated.", "info", 3200);
      return;
    }
    mergeBootstrap(result);
    showMessage("#adminMessage", result.message || "Player deactivated.", "success");
    toast("Player deactivated.", "success");
  } catch (error) {
    showMessage("#adminMessage", `Could not delete player: ${error.message}`, "error");
  } finally {
    setBusy(button, false);
  }
}

export async function submitAdminSeason(event) {
  event.preventDefault();
  const form = event.target;
  const seasonId = form.dataset.seasonId;
  const button = $('button[type="submit"]', form);
  const errorMessage = $(".message", form);
  const path = seasonId ? `/admin/api/seasons/${encodeURIComponent(seasonId)}/start-date` : "/admin/api/seasons";
  hideMessage("#adminMessage");
  hideMessage(errorMessage);
  setBusy(button, true, seasonId ? "Saving…" : "Creating…");
  try {
    const result = await request(path, {
      method: seasonId ? "PUT" : "POST",
      body: JSON.stringify({ start_date: form.elements.start_date.value }),
    });
    invalidateSeasonData();
    mergeBootstrap(result);
    if (!seasonId) form.reset();
    showMessage("#adminMessage", result.message, "success");
    toast(result.message, "success");
    track(seasonId ? "admin.season_reschedule" : "admin.season_create", { season_id: result.season.id }, { flushNow: true });
  } catch (error) {
    showMessage(errorMessage || "#adminMessage", error.message, "error");
  } finally {
    setBusy(button, false);
  }
}

export async function updateAdminRole(checkbox) {
  const playerId = checkbox?.dataset.adminRolePlayer;
  if (!playerId) return;
  const previous = !checkbox.checked;
  checkbox.disabled = true;
  hideMessage("#adminMessage");
  try {
    const result = await request(`/admin/api/players/${encodeURIComponent(playerId)}/admin-role`, {
      method: "PUT",
      body: JSON.stringify({ is_admin: Boolean(checkbox.checked) }),
    });
    mergeBootstrap(result);
    track("admin.role_update", { player_id: Number(playerId), is_admin: Boolean(checkbox.checked) }, { flushNow: true });
    showMessage("#adminMessage", result.message || "Admin role updated.", "success");
    toast("Admin role updated.", "success", 2400);
  } catch (error) {
    checkbox.checked = previous;
    showMessage("#adminMessage", `Could not update admin role: ${error.message}`, "error");
  } finally {
    checkbox.disabled = false;
  }
}

export async function resetAdminPassword(button) {
  const playerId = button?.dataset.adminResetPassword;
  if (!playerId) return;
  hideMessage("#adminMessage");
  setBusy(button, true, "Resetting…");
  try {
    const result = await request(`/admin/api/players/${encodeURIComponent(playerId)}/reset-password`, { method: "POST" });
    mergeBootstrap(result);
    track("admin.password_reset", { player_id: Number(playerId) }, { flushNow: true });
    const password = result.qr_code_content || "";
    $("#adminResetPasswordOutput")?.classList.remove("hidden");
    const output = $("#adminResetPasswordValue");
    if (output) output.value = password;
    showMessage("#adminMessage", result.message || "Password reset.", "success");
    toast("Password reset. Copy the new initial password now.", "success", 4200);
  } catch (error) {
    showMessage("#adminMessage", `Could not reset password: ${error.message}`, "error");
  } finally {
    setBusy(button, false);
  }
}

export async function submitDeleteGame(event) {
  event.preventDefault();
  const button = $("#adminDeleteGameButton");
  const input = $("#adminDeleteGameId");
  const gameId = input?.value;
  hideMessage("#adminMessage");
  setBusy(button, true, "Deleting…");
  try {
    const result = await request(`/admin/api/games/${encodeURIComponent(gameId)}`, { method: "DELETE" });
    mergeBootstrap(result);
    track("admin.game_delete", { game_id: Number(gameId) }, { flushNow: true });
    event.target.reset();
    showMessage("#adminMessage", result.message || "Game deleted.", "success");
    toast("Game deleted.", "success");
  } catch (error) {
    showMessage("#adminMessage", `Could not delete game: ${error.message}`, "error");
  } finally {
    setBusy(button, false);
  }
}
