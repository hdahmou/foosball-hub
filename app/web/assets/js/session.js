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

export function resetLoginModal() {
  $("#loginForm")?.reset();
  const pwInput = $("#loginPassword");
  if (pwInput) pwInput.type = "password";
  const eyeBtn = $('[data-toggle-pw="loginPassword"]');
  if (eyeBtn) {
    eyeBtn.setAttribute("aria-label", "Show password");
    eyeBtn.setAttribute("aria-pressed", "false");
  }
  $("#loginError")?.classList.add("hidden");
}

let sessionInitialized = false;

export function applySession(mePayload) {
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
  state.me = nextAuth ? mePayload.user : null;
  state.competitive = new Map(Object.entries(mePayload.competitive || {}));

  $("#signedInNav")?.classList.toggle("hidden", !state.authenticated);
  $("#headerRecordBtn")?.classList.toggle("hidden", !state.authenticated);
  $("#accountMenuWrap")?.classList.toggle("hidden", !state.authenticated);
  $("#signedOutActions")?.classList.toggle("hidden", state.authenticated);
  $("#menuAdminLink")?.classList.toggle("hidden", !state.me?.is_admin);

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
