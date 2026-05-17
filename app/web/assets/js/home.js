import { $, $$, escapeHtml, hideMessage, setText, showMessage } from "./dom.js";
import { applySessionPayload, renderSession } from "./session.js";
import { asNumber, formatDuration, percentage, plural } from "./utils.js";
import { renderHourlyDistributionChart, renderWinnerChart } from "./charts.js";

import { request } from "./api.js";
import { state } from "./state.js";
import { bindSpecialNumberTooltips, refreshSpecialNumberTooltips, specialNumberMarkup } from "./special-numbers.js";
import { toast } from "./ui.js";
import { track } from "./telemetry.js";

const HOME_CHARTS = [
  { eyebrow: "Side split", title: "Which side is cooking?", render: (charts) => renderWinnerChart(charts, "#homeChart") },
  { eyebrow: "Start times", title: "When do people play?", render: (charts) => renderHourlyDistributionChart(charts, "#homeChart") },
];

function stopFactsAutoScroll() {
  // The gossip list is intentionally user-controlled now. No automatic scroll:
  // it was too easy for it to fight normal page scrolling.
}

function metricCard(label, value, detail = "") {
  return `<div class="metric-card"><span>${escapeHtml(label)}</span><strong>${specialNumberMarkup(value)}</strong><small>${escapeHtml(detail)}</small></div>`;
}

function skeletonMetricCards() {
  const grid = $("#homeMetricGrid");
  if (grid) {
    grid.innerHTML = Array.from({ length: 5 }, () => `
      <div class="metric-card skeleton" aria-hidden="true">
        <span>Loading</span><strong>000</strong><small>Loading current season</small>
      </div>
    `).join("");
  }
  const facts = $("#publicFacts");
  if (facts) {
    facts.innerHTML = Array.from({ length: 4 }, () => `
      <div class="fact-item" aria-hidden="true">
        <div class="skeleton-line medium"></div>
        <div class="skeleton-line short" style="margin-top: 10px"></div>
      </div>
    `).join("");
  }
}

function factItemMarkup(fact, { duplicate = false } = {}) {
  const ariaHidden = duplicate ? ' aria-hidden="true"' : "";
  return `<div class="fact-item"${ariaHidden}><strong>${escapeHtml(fact.label)} · ${escapeHtml(fact.value)}</strong><span>${escapeHtml(fact.detail)}</span></div>`;
}

function renderFacts(selector, facts = []) {
  const container = $(selector);
  if (!container) return;
  stopFactsAutoScroll();
  container.classList.toggle("auto-scroll", facts.length > 4);
  container.removeAttribute("tabindex");
  container.removeAttribute("aria-label");
  if (!facts.length) {
    container.innerHTML = `<div class="fact-item"><strong>No table gossip yet</strong><span>Record a few games first.</span></div>`;
    return;
  }
  const items = facts.map((fact) => factItemMarkup(fact)).join("");
  container.innerHTML = items;
  if (facts.length > 4) {
    container.tabIndex = 0;
    container.setAttribute("aria-label", "Anonymous table gossip. Scroll up and down for more items.");
  }
}

function renderContact() {
  const email = state.contactEmail || "";
  $$("[data-contact-email-link]").forEach((link) => {
    if (!email) {
      link.removeAttribute("href");
      link.textContent = "Email the admin";
      return;
    }
    link.href = `mailto:${encodeURIComponent(email)}`;
    link.textContent = link.id === "contactEmailLink" ? `Email ${email}` : email;
  });
}

export function submitContact(event) {
  event.preventDefault();
  track("home.contact_submit", { route: state.route }, { flushNow: true });
  const email = state.contactEmail || "";
  if (!email) {
    showMessage("#publicStatsMessage", "Contact email is not configured.", "error");
    return;
  }
  const subject = $("#contactSubject")?.value || "Foosball Hub question";
  const body = $("#contactBody")?.value || "";
  track("home.contact_mailto_opened", {}, { flushNow: true });
  window.location.href = `mailto:${encodeURIComponent(email)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}

export function renderHomeStats(publicStats = {}) {
  const metrics = publicStats.metrics || {};
  const games = asNumber(metrics.games_tracked);
  const totalPoints = asNumber(metrics.goals_tracked ?? metrics.total_points);
  const playerCount = asNumber(metrics.player_count);
  const avgDuration = metrics.average_duration_seconds;

  const heroGames = $("#heroGamesCount");
  if (heroGames) heroGames.textContent = plural(games, "game");

  const heroFact = $("#heroFunFact");
  if (heroFact) {
    heroFact.textContent = metrics.points_per_minute
      ? `${Math.round(metrics.points_per_minute * 10) / 10} points per minute.`
      : "Record a match to populate the stats.";
  }

  const metricGrid = $("#homeMetricGrid");
  if (metricGrid) {
    bindSpecialNumberTooltips();
    metricGrid.innerHTML = [
      metricCard("Games", games, "Saved in the current season"),
      metricCard("Goals", totalPoints, "All recorded scoring events"),
      metricCard("Players", playerCount || "—", "More players means more fun!"),
      metricCard("Average time", avgDuration ? formatDuration(avgDuration) : "—", "Typical match length"),
      metricCard("Strict games", percentage(metrics.strict_share), "Recorded as strict games"),
    ].join("");
    refreshSpecialNumberTooltips(metricGrid);
  }

  renderFacts("#publicFacts", publicStats.facts || []);
  renderHomeChart(publicStats.charts || {});
}

function renderHomeChart(charts = state.publicStats?.charts || {}) {
  const index = Math.max(0, Math.min(HOME_CHARTS.length - 1, asNumber(state.homeChartIndex)));
  state.homeChartIndex = index;
  const current = HOME_CHARTS[index];
  setText("#homeChartEyebrow", current.eyebrow);
  setText("#homeChartTitle", current.title);
  setText("#homeChartPage", `${index + 1} / ${HOME_CHARTS.length}`);
  current.render(charts);
}

export async function changeHomeChart(direction) {
  const delta = direction === "prev" ? -1 : 1;
  state.homeChartIndex = (state.homeChartIndex + delta + HOME_CHARTS.length) % HOME_CHARTS.length;
  track("home.chart_switch", { index: state.homeChartIndex });
  renderHomeChart();
  await loadHomeBootstrap({ force: true, silent: true });
}

export async function loadHomeBootstrap({ force = false, silent = false } = {}) {
  if (state.loaded.home && !force) return;
  if (!silent) hideMessage("#publicStatsMessage");
  if (!silent) skeletonMetricCards();
  try {
    const data = await request("/web/home");
    applySessionPayload(data.me);
    state.seasons = data.seasons || [];
    state.publicStats = data.public_stats || {};
    state.contactEmail = data.contact_email || state.contactEmail;
    renderContact();
    renderHomeStats(state.publicStats);
    state.loaded.home = true;
  } catch (error) {
    if (!silent) {
      showMessage("#publicStatsMessage", `Could not load current-season table stats: ${error.message}`, "error");
      toast("Could not load public stats.", "error");
    }
    renderSession(error);
  }
}
