import { request } from "./api.js";
import { $, $$, hideMessage, showMessage, openModal, closeModal, escapeHtml, setText } from "./dom.js";
import { avatarSvg, refreshAvatars } from "./avatars.js";
import { state } from "./state.js";
import { formatDate, playerName, roundedElo } from "./utils.js";
import { leagueBadge, setBusy, toast } from "./ui.js";
import { track } from "./telemetry.js";

let onSessionChanged = async () => {};
let competitiveTimer;

export function setSessionChangeHandler(handler) {
  onSessionChanged = typeof handler === "function" ? handler : async () => {};
}

export function renderSession(error = null) {
  const pill = $("#sessionPill");
  if (pill) {
    pill.className = `status-pill ${error ? "bad" : state.authenticated ? "good" : "muted"}`;
    const elo = state.me?.is_competitive ? roundedElo(state.me?.current_elo) : null;
    if (error) {
      pill.textContent = "Connection issue";
    } else if (state.authenticated) {
      const eloLabel = elo === null ? "" : ` · ${elo} ELO`;
      pill.innerHTML = `<span class="status-text">Signed in as ${escapeHtml(state.me?.username)}${escapeHtml(eloLabel)}</span>${leagueBadge(elo, "league-badge-small")}`;
    } else {
      pill.textContent = "Public view";
    }
  }
  $("#loginButton")?.classList.toggle("hidden", state.authenticated);
  $("#logoutButton")?.classList.toggle("hidden", !state.authenticated);
  $$('[data-private-nav]').forEach((link) => link.classList.toggle("hidden", !state.authenticated));
  $$('[data-admin-nav]').forEach((link) => link.classList.toggle("hidden", !state.authenticated || !state.me?.is_admin));
}

export function applySessionPayload(me) {
  state.authenticated = Boolean(me?.authenticated);
  state.me = me?.user || null;
  state.eloLeagues = Object.entries(me?.league_min_elo ?? {}).sort((a, b) => b[1] - a[1]);
  renderSession();
}

export function openLogin() {
  track("auth.login_open", { route: state.route });
  hideMessage("#loginMessage");
  openModal($("#loginModal"));
  setTimeout(() => $("#loginUsername")?.focus(), 40);
}

export function closeLogin() {
  closeModal($("#loginModal"));
}

export async function submitLogin(event) {
  event.preventDefault();
  hideMessage("#loginMessage");
  const username = $("#loginUsername")?.value.trim();
  const password = $("#loginPassword")?.value;
  const button = $("#loginSubmitButton");
  setBusy(button, true, "Signing in…");
  try {
    const data = await request("/web/login", { method: "POST", body: JSON.stringify({ username, password }) });
    applySessionPayload(data);
    track("auth.login_success", { player_id: state.me?.id || null }, { flushNow: true });
    closeLogin();
    toast(`Signed in as ${state.me?.username || "player"}.`, "success");
    await onSessionChanged();
  } catch (error) {
    track("auth.login_failure", { reason: "invalid_or_error" }, { flushNow: true });
    showMessage("#loginMessage", error.message, "error");
  } finally {
    setBusy(button, false);
  }
}

export async function logout() {
  track("auth.logout", { player_id: state.me?.id || null }, { flushNow: true });
  try { await request("/web/logout", { method: "POST" }); } catch (_) { /* keep UI moving */ }
  state.authenticated = false;
  state.me = null;
  state.privateDashboard = null;
  state.adminDashboard = null;
  state.loaded.private = false;
  state.loaded.admin = false;
  renderSession();
  toast("Signed out.", "info", 2200);
  await onSessionChanged();
}

export function setSettingsPanel(panel = "competitive") {
  const normalized = panel === "password" ? "password" : "competitive";
  state.settingsPanel = normalized;
  $$('[data-settings-panel]').forEach((section) => {
    section.classList.toggle("hidden", section.dataset.settingsPanel !== normalized);
  });
  $$('[data-settings-tab]').forEach((button) => {
    const active = button.dataset.settingsTab === normalized;
    button.classList.toggle("active", active);
    if (active) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  });
  track("settings.section_view", { section: normalized });
}

export function renderAccountPanel() {
  const identity = $("#accountIdentity");
  if (identity) {
    const elo = state.me?.is_competitive ? roundedElo(state.me?.current_elo) : null;
    const status = state.me?.is_competitive ? "Competitive ranking enabled" : "Casual mode";
    identity.innerHTML = state.me
      ? `
        <div class="account-mini">
          ${avatarSvg(playerName(state.me), "avatar account-avatar")}
          <span class="account-copy">
            <strong>${escapeHtml(state.me.username)}</strong>
            <span>${escapeHtml(status)}</span>
          </span>
          ${elo === null ? "" : `<span class="account-elo"><strong>${elo}</strong><span>ELO</span>${leagueBadge(elo, "league-badge-small")}</span>`}
        </div>
      `
      : `<div class="empty-state">Sign in first.</div>`;
    refreshAvatars(identity);
  }

  renderCompetitiveToggle();
}

function renderCompetitiveToggle() {
  clearTimeout(competitiveTimer);
  const toggle = $("#competitiveToggle");
  if (!toggle) return;
  const days = state.me?.competitive_cooldown_days;
  const availableAt = state.me?.competitive_available_at;
  const remaining = availableAt ? Date.parse(availableAt) - Date.now() : 0;
  toggle.checked = Boolean(state.me?.is_competitive);
  toggle.disabled = !state.authenticated || !days || remaining > 0;
  if (!toggle.disabled) toggle.removeAttribute("aria-disabled");
  if (remaining > 0) {
    setText("#competitiveHint", `You can change this setting again on ${formatDate(availableAt)}.`);
    competitiveTimer = setTimeout(renderCompetitiveToggle, remaining + 1);
  } else {
    setText("#competitiveHint", days ? `After each change, you’ll need to wait ${days} days to switch again.` : "");
  }
}

export async function loadAccountSettings() {
  hideMessage("#accountMessage");
  try {
    const data = await request("/web/me");
    applySessionPayload(data);
  } catch (error) {
    renderSession(error);
  }

  const locked = $("#settingsLocked");
  const dashboard = $("#settingsDashboard");
  locked?.classList.add("hidden");
  dashboard?.classList.toggle("hidden", !state.authenticated);
  if (state.authenticated) {
    renderAccountPanel();
    setSettingsPanel(state.settingsPanel || "competitive");
  }
  track("settings.view", { authenticated: state.authenticated });
  return state.authenticated;
}

export async function submitCompetitiveToggle(event) {
  if (!state.authenticated) return;
  const toggle = event.target;
  toggle.disabled = true;
  hideMessage("#accountMessage");
  try {
    const data = await request("/web/account/competitive", {
      method: "PUT",
      body: JSON.stringify({ is_competitive: Boolean(toggle.checked) }),
    });
    applySessionPayload(data.me);
    track("account.competitive_change", { enabled: Boolean(toggle.checked) }, { flushNow: true });
    renderAccountPanel();
    showMessage("#accountMessage", toggle.checked ? "Competitive mode enabled." : "Competitive mode disabled.", "success");
    toast(toggle.checked ? "Competitive mode enabled." : "Competitive mode disabled.", "success", 2400);
    await onSessionChanged({ keepRoute: true });
  } catch (error) {
    track("ui.error", { context: "account.competitive_change" });
    // Another tab may already have changed the setting and started a cooldown.
    await loadAccountSettings();
    showMessage("#accountMessage", `Could not update competitive mode: ${error.message}`, "error");
  }
}

export async function submitPasswordChange(event) {
  event.preventDefault();
  if (!state.authenticated) return;
  const currentPassword = $("#currentPasswordInput")?.value || "";
  const newPassword = $("#newPasswordInput")?.value || "";
  const confirmPassword = $("#confirmPasswordInput")?.value || "";
  const button = $("#passwordSubmitButton");
  hideMessage("#accountMessage");

  if (newPassword !== confirmPassword) {
    showMessage("#accountMessage", "The new password confirmation does not match.", "error");
    return;
  }

  setBusy(button, true, "Updating…");
  try {
    const result = await request("/web/account/password", {
      method: "PUT",
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    });
    event.target.reset();
    track("account.password_change_success", {}, { flushNow: true });
    showMessage("#accountMessage", result.message || "Password updated successfully.", "success");
    toast("Password changed.", "success", 2400);
  } catch (error) {
    track("account.password_change_failure", { reason: "rejected_or_error" }, { flushNow: true });
    showMessage("#accountMessage", `Could not change password: ${error.message}`, "error");
  } finally {
    setBusy(button, false);
  }
}
