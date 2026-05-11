import { $, $$ } from "./dom.js";
import { replayCharts } from "./charts.js?v=root-routes-20260504";
import { refreshAvatars } from "./avatars.js";
import { loadAdminDashboard } from "./admin.js?v=admin-password-table-20260511";
import { loadHomeBootstrap } from "./home.js?v=root-routes-20260504";
import { loadRecordBootstrap, renderRecordPreview } from "./record.js?v=action-reactions-20260511";
import { loadPrivateDashboard, populateStatsSeasonSelect, renderPrivateLocked, setStatsPanel } from "./stats.js?v=pagination-rank-list-20260511";
import { loadAccountSettings, openLogin } from "./session.js?v=account-card-layout-20260511";
import { state } from "./state.js";
import { afterNextPaint, refreshFocusableState, toast } from "./ui.js";
import { beginPageView, track } from "./telemetry.js";

export function routeFromLocation() {
  const path = window.location.pathname.replace(/\/+$/, "");
  return path || "/";
}

function queryToString(query) {
  if (!query) return "";
  if (typeof query === "string") return query ? `?${query.replace(/^\?/, "")}` : "";
  const params = new URLSearchParams();
  Object.entries(query).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  });
  const text = params.toString();
  return text ? `?${text}` : "";
}

export function navigate(route, options = {}) {
  const normalized = route === "/" ? "/" : `/${String(route).replace(/^\/+/, "")}`;
  const url = `${normalized === "/" ? "/" : normalized}${queryToString(options.query)}`;
  track("nav.click", { from: state.route, to: normalized });
  if (`${window.location.pathname}${window.location.search}` !== url) window.history.pushState({}, "", url);
  renderRoute(normalized);
}

function renderNav() {
  $$('[data-route]').forEach((link) => {
    const route = link.getAttribute("data-route") || "/";
    const active = route === state.route || (route === "/stats/global" && state.route.startsWith("/stats"));
    link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
}

function finalizeRoute(title) {
  if (title) document.title = `${title} · Foosball Hub`;
  afterNextPaint(() => {
    refreshAvatars();
    replayCharts();
    refreshFocusableState();
  }, 2);
}

function typesetMath(root) {
  const mathJax = window.MathJax;
  if (!mathJax?.typesetPromise) return;
  mathJax.typesetPromise(root ? [root] : undefined).catch(() => {});
}

export async function renderRoute(route = routeFromLocation(), { force = false } = {}) {
  if (route === "/stats") route = "/stats/global";
  const requestedPlayer = new URLSearchParams(window.location.search).get("player");
  if (route === "/stats/player" && requestedPlayer) state.pendingProfileId = requestedPlayer;
  state.route = route;
  beginPageView(route);
  renderNav();
  $$('.page-view').forEach((page) => page.classList.add("hidden"));
  document.body.classList.toggle("record-mode", route === "/record");
  if (route !== "/record") document.body.classList.remove("record-live-mode");

  if (route === "/record") {
    $("#recordPage")?.classList.remove("hidden");
    await loadRecordBootstrap({ force });
    renderRecordPreview();
    finalizeRoute("Add game");
    return;
  }

  if (route.startsWith("/stats")) {
    const panel = route === "/stats/player" ? "player" : "global";
    $("#statsPage")?.classList.remove("hidden");
    await loadHomeBootstrap({ force: false, silent: true });
    populateStatsSeasonSelect();
    if (state.authenticated) await loadPrivateDashboard({ force, panel });
    else renderPrivateLocked();
    setStatsPanel(panel);
    finalizeRoute(panel === "player" ? "Player profile" : "League Dashboard");
    return;
  }

  if (route === "/admin") {
    const canShowAdmin = await loadAdminDashboard({ force });
    if (!canShowAdmin) {
      $("#adminPage")?.classList.remove("hidden");
      finalizeRoute("Admin");
      return;
    }
    $("#adminPage")?.classList.remove("hidden");
    finalizeRoute("Admin");
    return;
  }

  if (route === "/settings") {
    const canShowSettings = await loadAccountSettings();
    if (!canShowSettings) {
      window.history.replaceState({}, "", "/");
      state.route = "/";
      renderNav();
      $("#homePage")?.classList.remove("hidden");
      await loadHomeBootstrap({ force: false });
      toast("Sign in to open settings.", "info", 2400);
      openLogin();
      finalizeRoute("Home");
      return;
    }
    $("#settingsPage")?.classList.remove("hidden");
    finalizeRoute("Settings");
    return;
  }

  if (route === "/terms") {
    $("#termsPage")?.classList.remove("hidden");
    await loadHomeBootstrap({ force: false, silent: true });
    finalizeRoute("Terms of Use");
    return;
  }

  if (route === "/elo") {
    const page = $("#eloPage");
    page?.classList.remove("hidden");
    await loadHomeBootstrap({ force: false, silent: true });
    typesetMath(page);
    finalizeRoute("How ELO works");
    return;
  }

  $("#homePage")?.classList.remove("hidden");
  await loadHomeBootstrap({ force });
  finalizeRoute("Home");
}

export async function refreshCurrentPage() {
  state.loaded.home = false;
  state.loaded.record = false;
  state.loaded.private = false;
  state.loaded.admin = false;
  await renderRoute(state.route, { force: true });
}
