import { request } from "./api.js";
import { face } from "./avatars.js";
import { $, $$, closeModal, openModal } from "./dom.js";
import { invalidateData, resetUserScopedState, setLeaguesFromMap, state } from "./state.js";

// The value of data-contact-email-link, if there is one, is the subject of the email.
export function syncContactLinks() {
  const email = state.contactEmail;
  $$("[data-contact-email-link]").forEach((link) => {
    const subject = link.dataset.contactEmailLink;
    if (email) {
      link.setAttribute("href", `mailto:${email}${subject ? `?subject=${encodeURIComponent(subject)}` : ""}`);
    } else {
      link.removeAttribute("href");
    }
  });
}

export function closeAccountMenu() {
  const dropdown = $("#accountDropdown");
  const btn = $("#accountMenuBtn");
  dropdown?.classList.add("hidden");
  btn?.setAttribute("aria-expanded", "false");
}

function remaskPasswords(ids) {
  ids.forEach((id) => {
    const input = document.getElementById(id);
    if (input) input.type = "password";
    const eyeBtn = $(`[data-toggle-pw="${id}"]`);
    if (eyeBtn) {
      eyeBtn.setAttribute("aria-label", "Show password");
      eyeBtn.setAttribute("aria-pressed", "false");
    }
  });
}

export function resetLoginModal() {
  $("#loginForm")?.reset();
  remaskPasswords(["loginPassword"]);
  $("#loginError")?.classList.add("hidden");
}

export function resetSetupForm() {
  $("#setupForm")?.reset();
  remaskPasswords(["setupAdminToken", "setupPassword", "setupPasswordConfirm"]);
  $("#setupError")?.classList.add("hidden");
}

let sessionInitialized = false;

export function applySession(mePayload, { needsSetup } = {}) {
  if (!mePayload) return;
  const prevUserId = state.authenticated && state.me ? Number(state.me.id) : null;
  const nextAuth = Boolean(mePayload.authenticated && mePayload.user);
  const nextUserId = nextAuth ? Number(mePayload.user.id) : null;
  if (sessionInitialized && prevUserId !== nextUserId) {
    resetUserScopedState();
  }
  sessionInitialized = true;

  if (mePayload.league_min_elo) setLeaguesFromMap(mePayload.league_min_elo);
  state.authenticated = nextAuth;
  if (nextAuth) {
    state.needsSetup = false;
  } else if (needsSetup !== undefined) {
    state.needsSetup = Boolean(needsSetup);
  }
  state.me = nextAuth ? mePayload.user : null;
  state.competitive = new Map(Object.entries(mePayload.competitive || {}));

  $("#signedInNav")?.classList.toggle("hidden", !state.authenticated);
  $("#headerRecordBtn")?.classList.toggle("hidden", !state.authenticated);
  $("#accountMenuWrap")?.classList.toggle("hidden", !state.authenticated);
  $("#signedOutActions")?.classList.toggle("hidden", state.authenticated || state.needsSetup);
  $("#menuAdminLink")?.classList.toggle("hidden", !state.me?.is_admin);
  // The leaderboard is between competitive players
  $("[data-stats-tab='ranking']")?.classList.toggle("hidden", state.authenticated && !state.me.is_competitive);

  if (state.authenticated && state.me) {
    const slot = $("#headerAvatarSlot");
    if (slot) {
      slot.innerHTML = face(state.me.username, { size: "sm" });
    }
    const nameEl = $("#menuUsername");
    if (nameEl) nameEl.textContent = state.me.username;
  } else {
    closeAccountMenu();
  }
  syncContactLinks();
}

export function openLogin() {
  resetLoginModal();
  openModal($("#loginModal"));
}

export function openAskAccount() {
  syncContactLinks();
  openModal($("#askAccountModal"));
}

export async function handleLoginSubmit(event, { onAfterAuth }) {
  event.preventDefault();
  const username = $("#loginUsername")?.value.trim() || "";
  const password = $("#loginPassword")?.value || "";
  const errEl = $("#loginError");
  const submitBtn = $("#loginSubmitBtn");
  errEl?.classList.add("hidden");
  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.innerHTML = "<span>Signing in…</span>";
  }

  try {
    const payload = await request("/web/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    applySession(payload);
    invalidateData();
    resetLoginModal();
    closeModal($("#loginModal"));
    if (onAfterAuth) await onAfterAuth();
  } catch (err) {
    if (errEl) {
      $("small", errEl).textContent = err.message || "Wrong name or password";
      errEl.classList.remove("hidden");
    }
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.innerHTML = "<span>Sign in</span>";
    }
  }
}

export async function handleSetupSubmit(event, { onAfterSetup }) {
  event.preventDefault();
  const adminToken = $("#setupAdminToken")?.value.trim() || "";
  const username = $("#setupUsername")?.value.trim() || "";
  const password = $("#setupPassword")?.value || "";
  const confirm = $("#setupPasswordConfirm")?.value || "";
  const errEl = $("#setupError");
  const submitBtn = $("#setupSubmitBtn");
  errEl?.classList.add("hidden");

  const showError = (msg) => {
    if (errEl) {
      $("span", errEl).textContent = msg;
      errEl.classList.remove("hidden");
    }
  };

  if (!username) {
    showError("Admin name cannot be empty");
    return;
  }
  if (password.length < 6) {
    showError("Password must be at least 6 characters");
    return;
  }
  if (password !== confirm) {
    showError("Passwords do not match");
    return;
  }

  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.innerHTML = "<span>Creating account…</span>";
  }

  try {
    const payload = await request("/web/setup", {
      method: "POST",
      body: JSON.stringify({ admin_token: adminToken, username, password }),
    });
    applySession(payload);
    invalidateData();
    resetSetupForm();
    if (onAfterSetup) await onAfterSetup();
  } catch (err) {
    showError(err.message || "Could not complete setup");
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.innerHTML = "<span>Create admin account</span>";
    }
  }
}

export async function handleSignOut({ onAfterSignOut }) {
  closeAccountMenu();
  resetUserScopedState();
  try {
    const payload = await request("/web/logout", { method: "POST" });
    applySession(payload);
  } catch (_) {
    applySession({ authenticated: false, user: null });
  }
  resetUserScopedState();
  if (onAfterSignOut) await onAfterSignOut();
}
