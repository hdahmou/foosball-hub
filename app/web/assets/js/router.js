import { loadAdmin } from "./admin.js";
import { $, $$, closeAllModals, escapeHtml } from "./dom.js";
import { closeGameModal } from "./game-modal.js";
import { loadHome, stopHomeReplay } from "./home.js";
import { loadRecord, stopRecordTimer } from "./record.js";
import { applySession, closeAccountMenu, openLogin, syncContactLinks } from "./session.js";
import { clearAdminCredentials, invalidateData, state } from "./state.js";
import { loadDuos } from "./stats-duos.js";
import { loadGames } from "./stats-games.js";
import { loadProfile } from "./stats-profile.js";
import { loadRanking } from "./stats-ranking.js";
import { loadSettings } from "./settings.js";
import { beginPageView, track } from "./telemetry.js";
import { toast } from "./ui.js";
import { isMe, monthYear, seasonLabel } from "./utils.js";

export function routeFromLocation() {
  const path = window.location.pathname.replace(/\/+$/, "");
  return path || "/";
}

export function navigate(route, options = {}) {
  const raw = String(route || "/");
  const [rawPath, inlineQuery] = raw.split("?");
  const normalized = rawPath === "/" || !rawPath ? "/" : `/${rawPath.replace(/^\/+/, "")}`;
  const query = options.query
    ? `?${new URLSearchParams(options.query).toString()}`
    : inlineQuery
      ? `?${inlineQuery}`
      : "";
  const url = `${normalized}${query}`;
  track("nav.click", { from: state.route, to: normalized });
  if (`${window.location.pathname}${window.location.search}` !== url) {
    window.history.pushState({}, "", url);
  }
  renderRoute(normalized, { resetScroll: true });
}

let pendingFocusMain = false;

function finalizeRoute(title) {
  if (title) document.title = `${title} · Foosball Hub`;
  const shouldFocusMain = pendingFocusMain;
  pendingFocusMain = false;
  if (shouldFocusMain && !$$(".modal-backdrop:not(.hidden)").length) {
    $("#mainContent")?.focus({ preventScroll: true });
  }
}

function typesetMath(root) {
  const mathJax = window.MathJax;
  if (!mathJax?.typesetPromise) return;
  mathJax.typesetPromise(root ? [root] : undefined).catch(() => {});
}

function setCurrent(link, current) {
  if (current) link.setAttribute("aria-current", "page");
  else link.removeAttribute("aria-current");
}

function syncHeaderNav(route) {
  $$("#signedInNav a").forEach((link) => {
    const target = link.getAttribute("data-route") || "/";
    setCurrent(link, target.startsWith("/stats") ? route.startsWith("/stats") : route === target);
  });
}

function populateSeasonSelect() {
  const select = $("#statsSeasonSelect");
  if (!select) return;
  const visible = state.seasons.filter((s) => s.status !== "scheduled");
  const current = visible.find((s) => s.status === "current");
  const options = [];
  if (current) options.push(`<option value="">This season</option>`);
  visible
    .filter((s) => s.status === "closed")
    .forEach((s) => {
      options.push(`<option value="${s.id}">${seasonLabel(s)}</option>`);
    });
  if (!options.length) options.push(`<option value="">No season</option>`);
  select.innerHTML = options.join("");
  select.value = state.selectedStatsSeasonId || "";
  // Phones have no room for two dates: there a finished season is named by its last month.
  const full = select.selectedOptions[0]?.textContent || "This season";
  const closed = visible.find((s) => String(s.id) === select.value);
  const short = closed ? escapeHtml(monthYear(closed.end_date)) : escapeHtml(full).replace(/^This /, "<i>This </i>");
  $("#statsSeasonLabel").innerHTML = `<span>${escapeHtml(full)}</span><span>${short}</span>`;
}

function syncSubnavTabs(selector, attr, activeKey) {
  $$(selector).forEach((tab) => {
    setCurrent(tab, tab.getAttribute(attr) === activeKey);
  });
}

let lastDay;

export async function renderRoute(
  route = routeFromLocation(),
  { force = false, resetScroll = false } = {}
) {
  const today = new Date().toISOString().slice(0, 10);
  if (lastDay !== today) {
    invalidateData();
    lastDay = today;
  }

  closeAccountMenu();
  closeGameModal();
  closeAllModals();
  stopHomeReplay();
  document.dispatchEvent(new CustomEvent("app:dismiss-popovers"));
  if (route !== "/record") {
    document.body.classList.remove("record-live-mode");
    stopRecordTimer();
  }

  // Normalize aliases
  if (route === "/stats") route = "/stats/me"; // the first tab
  if (route === "/stats/global") route = "/stats/ranking";
  if (route === "/stats/games") {
    route = "/games"; // where it was before
    window.history.replaceState({}, "", route);
  }
  if (route === "/admin") route = "/admin/players";

  if (route !== "/admin/players") {
    clearAdminCredentials();
  }

  state.route = route;
  beginPageView(route);
  syncHeaderNav(route);
  $$(".page-view").forEach((el) => el.classList.add("hidden"));

  pendingFocusMain = resetScroll;
  if (resetScroll) {
    window.scrollTo({ top: 0, left: 0, behavior: "auto" });
  }

  let preloadedHome = false;
  if (route !== "/elo" && route !== "/terms") {
    if (!state.homePayload && !state.authenticated) {
      await loadHome({ force: false, onSession: applySession }).catch(() => {});
      preloadedHome = Boolean(state.homePayload);
    }
    if (state.needsSetup) {
      $("#setupPage")?.classList.remove("hidden");
      finalizeRoute("Initial setup");
      $("#setupAdminToken")?.focus({ preventScroll: true });
      return;
    }
  }

  if (route === "/record") {
    $("#recordPage")?.classList.remove("hidden");
    await loadRecord({ force, onSession: applySession });
    finalizeRoute("Record a game");
    return;
  }

  if (route.startsWith("/stats") || route === "/games") {
    const games = route === "/games";
    $("#statsPage")?.classList.remove("hidden");
    $("#statsTitle").textContent = games ? "Games" : "Stats";
    $("#statsTitle").classList.toggle("sr", !games);
    $("#statsTabs").classList.toggle("hidden", games);
    if (!state.homePayload) {
      await loadHome({ force: false, onSession: applySession }).catch(() => {});
    }
    populateSeasonSelect();

    if (!state.authenticated) {
      const content = $("#statsContent");
      if (content) {
        content.innerHTML = `<section class="empty">
          <h2>Sign in to see the ${games ? "games" : "stats"}</h2>
          <p>${games ? "Every game of the season" : "Your profile, the leaderboard and duos"}</p>
          <button type="button" class="btn" data-stats-signin><span>Sign in</span></button>
        </section>`;
        content.querySelector("[data-stats-signin]")?.addEventListener("click", openLogin);
      }
      finalizeRoute(games ? "Games" : "Stats");
      return;
    }

    if (games) {
      await loadGames({ force });
      finalizeRoute("Games");
    } else if (route === "/stats/duos") {
      syncSubnavTabs("[data-stats-tab]", "data-stats-tab", "duos");
      await loadDuos({ force });
      finalizeRoute("Duos");
    } else if (route === "/stats/me" || route === "/stats/player") {
      const player = Number(new URLSearchParams(window.location.search).get("player")) || state.me?.id;
      const own = isMe(player);
      syncSubnavTabs("[data-stats-tab]", "data-stats-tab", own ? "me" : "");
      await loadProfile({ playerId: player, force });
      finalizeRoute(own ? "Profile" : state.profileData?.player?.username || "Player");
    } else if (!state.me?.is_competitive) {
      window.history.replaceState({}, "", "/stats/me");
      toast("The leaderboard is for competitive players");
      await renderRoute("/stats/me", { force, resetScroll });
      return;
    } else {
      syncSubnavTabs("[data-stats-tab]", "data-stats-tab", "ranking");
      await loadRanking({ force });
      finalizeRoute("Leaderboard");
    }
    return;
  }

  if (route === "/settings") {
    $("#settingsPage")?.classList.remove("hidden");
    const ok = await loadSettings({ onSession: applySession });
    if (!ok) {
      window.history.replaceState({}, "", "/");
      toast("Sign in to open settings.", "info", 2200);
      await renderRoute("/", { force: true, resetScroll: true });
      openLogin();
      return;
    }
    finalizeRoute("Settings");
    return;
  }

  if (route.startsWith("/admin")) {
    $("#adminPage")?.classList.remove("hidden");
    if (!state.homePayload) {
      await loadHome({ force: false, onSession: applySession }).catch(() => {});
    }
    const tab = route === "/admin/seasons" ? "seasons" : route === "/admin/games" ? "games" : "players";
    syncSubnavTabs("[data-admin-tab]", "data-admin-tab", tab);
    await loadAdmin(tab, { force, onSession: applySession });
    finalizeRoute("Admin");
    return;
  }

  if (route === "/elo") {
    const page = $("#eloPage");
    page?.classList.remove("hidden");
    if (!state.homePayload) await loadHome({ force: false, onSession: applySession }).catch(() => {});
    typesetMath(page);
    finalizeRoute("How Elo works");
    return;
  }

  if (route === "/terms") {
    $("#termsPage")?.classList.remove("hidden");
    if (!state.homePayload) await loadHome({ force: false, onSession: applySession }).catch(() => {});
    syncContactLinks();
    finalizeRoute("Terms of Use");
    return;
  }

  $("#homePage")?.classList.remove("hidden");
  await loadHome({ force: !preloadedHome, onSession: applySession });
  finalizeRoute("Home");
}

export async function refreshCurrentPage() {
  invalidateData();
  await renderRoute(state.route, { force: true });
}
