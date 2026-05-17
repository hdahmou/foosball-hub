import { $ } from "./dom.js";
import { afterNextPaint } from "./ui.js";
import { asNumber, eloLeague } from "./utils.js";

const chartInstances = new Map();
const pendingOptions = new Map();
const pendingHandlers = new Map();
const retryCounts = new Map();
let resizeObserver = null;
let retryTimer = null;

function escapeTooltipHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[char]));
}

function cssVar(name, fallback) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

function chartColors() {
  return {
    text: cssVar("--ink-soft", "#d8deea"),
    muted: cssVar("--ink-muted", "#9aa6bd"),
    line: cssVar("--line", "rgba(255,255,255,.16)"),
    red: cssVar("--red", "#f76770"),
    blue: cssVar("--blue", "#58b8f6"),
    amber: cssVar("--amber", "#f4c95d"),
    green: cssVar("--green", "#67d391"),
    surface: cssVar("--surface", "#101827"),
    surfaceRaised: cssVar("--surface-raised", "#172033"),
  };
}

function ensureResizeObserver() {
  if (resizeObserver || !window.ResizeObserver) return resizeObserver;
  resizeObserver = new ResizeObserver((entries) => {
    for (const entry of entries) {
      const key = entry.target.id ? `#${entry.target.id}` : entry.target;
      const instance = chartInstances.get(key);
      if (instance?.resize) afterNextPaint(() => instance.resize(), 1);
    }
  });
  return resizeObserver;
}

function isRenderable(element) {
  if (!element || !element.isConnected) return false;
  const rect = element.getBoundingClientRect();
  return rect.width > 10 && rect.height > 10 && getComputedStyle(element).display !== "none";
}

function scheduleRetry(selector) {
  const attempts = retryCounts.get(selector) || 0;
  if (attempts >= 32) return;
  retryCounts.set(selector, attempts + 1);
  if (retryTimer) return;
  retryTimer = window.setTimeout(() => {
    retryTimer = null;
    for (const [pendingSelector, optionFactory] of [...pendingOptions]) chart(pendingSelector, optionFactory, pendingHandlers.get(pendingSelector) || {});
  }, attempts < 6 ? 120 : 320);
}

export function resizeCharts() {
  chartInstances.forEach((instance) => {
    if (instance?.resize) afterNextPaint(() => instance.resize(), 1);
  });
}

export function replayCharts() {
  for (const [selector, optionFactory] of [...pendingOptions]) chart(selector, optionFactory, pendingHandlers.get(selector) || {});
  resizeCharts();
}

export function clearChart(selector, fallbackHtml = "") {
  const element = typeof selector === "string" ? $(selector) : selector;
  if (!element) return;
  const key = typeof selector === "string" ? selector : element;
  const instance = chartInstances.get(key);
  if (instance?.dispose) instance.dispose();
  chartInstances.delete(key);
  pendingOptions.delete(selector);
  pendingHandlers.delete(selector);
  retryCounts.delete(selector);
  element.innerHTML = fallbackHtml;
}

export function chart(selector, optionOrFactory, handlers = {}) {
  const element = typeof selector === "string" ? $(selector) : selector;
  if (!element) return;

  pendingOptions.set(selector, optionOrFactory);
  pendingHandlers.set(selector, handlers || {});

  if (!window.echarts || !isRenderable(element)) {
    scheduleRetry(selector);
    return;
  }

  retryCounts.delete(selector);
  const key = typeof selector === "string" ? selector : element;
  if (!chartInstances.has(key)) {
    const instance = window.echarts.init(element, null, { renderer: "svg" });
    chartInstances.set(key, instance);
    ensureResizeObserver()?.observe(element);
  }

  const option = typeof optionOrFactory === "function" ? optionOrFactory(chartColors()) : optionOrFactory;
  const instance = chartInstances.get(key);
  instance.setOption(option, true);
  const eventHandlers = {
    click: "onClick",
    mouseover: "onMouseOver",
    mouseout: "onMouseOut",
    globalout: "onGlobalOut",
  };
  for (const [eventName, handlerName] of Object.entries(eventHandlers)) {
    instance.off(eventName);
    if (handlers[handlerName]) {
      instance.on(eventName, (params) => handlers[handlerName](params, instance));
    }
  }
  afterNextPaint(() => instance.resize(), 2);
  return instance;
}

export function renderWinnerChart(charts, selector = "#winnerChart") {
  const winnerSplit = charts?.winner_split || {};
  const winnerColors = {
    "Red side": "#ff4b5d",
    "Blue side": "#12aeea",
    "Draw": "#f4c95d",
    "No games": "#9aa6bd",
  };
  const winnerData = [
    { name: "Red side", value: asNumber(winnerSplit.red) },
    { name: "Blue side", value: asNumber(winnerSplit.blue) },
    { name: "Draw", value: asNumber(winnerSplit.draw) },
  ].filter((item) => item.value > 0);

  chart(selector, (colors) => ({
    tooltip: { trigger: "item" },
    legend: { bottom: 0, textStyle: { color: colors.muted } },
    color: ["#ff4b5d", "#12aeea", "#f4c95d"],
    series: [{
      name: "Wins",
      type: "pie",
      radius: ["48%", "72%"],
      center: ["50%", "44%"],
      avoidLabelOverlap: true,
      label: { color: colors.text, formatter: "{b}" },
      labelLine: { lineStyle: { color: colors.line } },
      emphasis: {
        disabled: true,
        scale: false,
      },
      blur: {
        itemStyle: { opacity: 1 },
      },
      data: (winnerData.length ? winnerData : [{ name: "No games", value: 1 }]).map((item) => {
        const color = winnerColors[item.name] || winnerColors["No games"];
        return {
          ...item,
          itemStyle: { color },
          emphasis: { itemStyle: { color, opacity: 1, shadowBlur: 0 } },
        };
      }),
    }],
  }));
}

export function renderHourlyDistributionChart(charts, selector = "#homeChart") {
  const rows = charts?.hourly_distribution || [];
  const allPoints = Array.from({ length: 48 }, (_, slot) => {
    const row = rows.find((item) => Number(item.slot ?? (Number(item.hour) * 2 + Math.floor(asNumber(item.minute) / 30))) === slot);
    return { slot, hour: Math.floor(slot / 2), minute: (slot % 2) * 30, games: asNumber(row?.games) };
  });
  const recordedSlots = allPoints.filter((point) => point.games > 0).map((point) => point.slot);
  if (!recordedSlots.length) {
    clearChart(selector, `<div class="empty-state compact">No games in this season yet.</div>`);
    return;
  }
  const firstSlot = recordedSlots.length ? Math.min(...recordedSlots) : 0;
  const lastSlot = recordedSlots.length ? Math.max(...recordedSlots) : 47;
  const points = allPoints.filter((point) => point.slot >= firstSlot && point.slot <= lastSlot);
  const barColor = "#f4c95d";

  chart(selector, (colors) => ({
    tooltip: {
      trigger: "axis",
      formatter: (items = []) => {
        const item = Array.isArray(items) ? items[0] : items;
        const point = points[item?.dataIndex || 0] || points[0] || { hour: 0, minute: 0 };
        const startMinutes = point.hour * 60 + point.minute;
        const endMinutes = (startMinutes + 30) % (24 * 60);
        const endHour = Math.floor(endMinutes / 60);
        const endMinute = endMinutes % 60;
        const games = asNumber(item?.value);
        return `${String(point.hour).padStart(2, "0")}:${String(point.minute).padStart(2, "0")}-${String(endHour).padStart(2, "0")}:${String(endMinute).padStart(2, "0")}<br/><strong>${games}</strong> game${games === 1 ? "" : "s"}`;
      },
    },
    grid: { left: 36, right: 14, top: 18, bottom: 34 },
    xAxis: {
      type: "category",
      data: points.map((point) => `${String(point.hour).padStart(2, "0")}:${String(point.minute).padStart(2, "0")}`),
      axisLabel: { color: colors.muted, interval: points.length > 16 ? 1 : 0 },
      axisLine: { lineStyle: { color: colors.line } },
      axisTick: { alignWithLabel: true },
    },
    yAxis: {
      type: "value",
      minInterval: 1,
      axisLabel: { color: colors.muted },
      axisLine: { lineStyle: { color: colors.line } },
      splitLine: { lineStyle: { color: colors.line } },
    },
    series: [{
      name: "Games",
      type: "bar",
      data: points.map((point) => point.games),
      barMaxWidth: 18,
      itemStyle: {
        color: barColor,
        borderRadius: [6, 6, 0, 0],
      },
      emphasis: {
        itemStyle: {
          color: barColor,
          opacity: 1,
          shadowBlur: 0,
        },
      },
      blur: {
        itemStyle: { opacity: 1 },
      },
    }],
  }));
}

export function renderProfileChart(history = [], games = [], onGamePointClick = null) {
  const element = $("#profileChart");
  if (!history?.length) {
    clearChart("#profileChart", `<div class="empty-state compact">No competitive ELO timeline for this player.</div>`);
    return;
  }

  const values = history.map((value) => Math.round(asNumber(value, 1000)));
  const chronologicalGames = [...(games || [])].reverse();
  const points = values.map((value, index) => ({
    value,
    game_id: index === 0 ? null : chronologicalGames[index - 1]?.game_id ?? null,
    label: index === 0 ? "Start" : `G${index}`,
  }));

  chart("#profileChart", (colors) => ({
    tooltip: {
      trigger: "axis",
      formatter: (items = []) => {
        const item = Array.isArray(items) ? items[0] : items;
        const data = item?.data || {};
        const league = eloLeague(data.value);
        const leagueMarkup = `<span class="league-badge league-${escapeTooltipHtml(league.key)} league-badge-tooltip">${escapeTooltipHtml(league.label)}</span>`;
        const suffix = data.game_id ? "<br/>Click to open game details" : "";
        return `${data.label || item?.axisValue || "Game"}: <strong>${data.value}</strong> ELO ${leagueMarkup}${suffix}`;
      },
    },
    grid: { left: 48, right: 16, top: 20, bottom: 36 },
    xAxis: {
      type: "category",
      data: points.map((point) => point.label),
      axisLabel: { color: colors.muted },
      axisLine: { lineStyle: { color: colors.line } },
    },
    yAxis: {
      type: "value",
      scale: true,
      min: ({ min, max }) => {
        const spread = Math.max(20, max - min);
        return Math.floor(min - spread * 0.18);
      },
      max: ({ min, max }) => {
        const spread = Math.max(20, max - min);
        return Math.ceil(max + spread * 0.18);
      },
      axisLabel: { color: colors.muted },
      axisLine: { lineStyle: { color: colors.line } },
      splitLine: { lineStyle: { color: colors.line } },
    },
    series: [{
      name: "ELO",
      type: "line",
      smooth: true,
      symbolSize: 9,
      lineStyle: { width: 4, color: colors.amber },
      itemStyle: { color: colors.amber },
      areaStyle: { opacity: 0.12, color: colors.amber },
      data: points,
    }],
  }), {
    onClick: (params) => {
      const gameId = params?.data?.game_id;
      if (gameId && typeof onGamePointClick === "function") onGamePointClick(gameId);
    },
  });
}
function networkPlayerId(player) {
  return String(player?.id ?? player?.player_id ?? player?.username);
}

function networkPlayerName(player) {
  return String(player?.username || `Player ${networkPlayerId(player)}`);
}

function networkGameLabel(games) {
  return `${games} game${games === 1 ? "" : "s"}`;
}

function networkPercentLabel(value, total) {
  return total ? `${Math.round((value / total) * 100)}%` : "—";
}

function networkLinkTooltip(row, mode) {
  const [first, second] = row.players;
  const firstName = networkPlayerName(first);
  const secondName = networkPlayerName(second);
  const games = asNumber(row.games);
  if (mode === "both") {
    const withGames = asNumber(row.with_games);
    const againstGames = asNumber(row.against_games);
    return `${escapeTooltipHtml(firstName)} + ${escapeTooltipHtml(secondName)}<br/>${networkGameLabel(games)} · ${withGames} with · ${againstGames} against<br/>${networkPercentLabel(withGames, games)} with · ${networkPercentLabel(againstGames, games)} against`;
  }
  if (mode === "against") {
    const winsByPlayer = row.wins_by_player || {};
    const firstWins = asNumber(winsByPlayer[networkPlayerId(first)]);
    const secondWins = asNumber(winsByPlayer[networkPlayerId(second)]);
    return `${escapeTooltipHtml(firstName)} vs ${escapeTooltipHtml(secondName)}<br/>${networkGameLabel(games)} · ${escapeTooltipHtml(firstName)} ${firstWins}W · ${escapeTooltipHtml(secondName)} ${secondWins}W<br/>${escapeTooltipHtml(firstName)} ${networkPercentLabel(firstWins, games)} · ${escapeTooltipHtml(secondName)} ${networkPercentLabel(secondWins, games)}`;
  }
  const wins = asNumber(row.wins);
  const losses = Math.max(0, games - wins);
  return `${escapeTooltipHtml(firstName)} + ${escapeTooltipHtml(secondName)}<br/>${networkGameLabel(games)} · ${wins}W · ${losses}L<br/>${networkPercentLabel(wins, games)} win rate`;
}

function networkTooltipTitle(row, mode) {
  return networkLinkTooltip(row, mode)
    .replace(/<br\s*\/?>/g, "\n")
    .replace(/<[^>]*>/g, "")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, "\"")
    .replace(/&#39;/g, "'");
}

const NETWORK_CENTER_X = 500;
const NETWORK_CENTER_Y = 340;

function networkNodeLabelPosition(node) {
  const cos = Math.cos(node.angle);
  const sin = Math.sin(node.angle);
  const labelRadius = node.layoutRadius + 52;
  return {
    x: NETWORK_CENTER_X + cos * labelRadius,
    y: NETWORK_CENTER_Y + sin * labelRadius,
    anchor: cos > 0.18 ? "start" : cos < -0.18 ? "end" : "middle",
  };
}

function networkPath(source, target) {
  const midX = (source.x + target.x) / 2;
  const midY = (source.y + target.y) / 2;
  const controlX = NETWORK_CENTER_X + (midX - NETWORK_CENTER_X) * 0.35;
  const controlY = NETWORK_CENTER_Y + (midY - NETWORK_CENTER_Y) * 0.35;
  return `M ${source.x.toFixed(1)} ${source.y.toFixed(1)} Q ${controlX.toFixed(1)} ${controlY.toFixed(1)} ${target.x.toFixed(1)} ${target.y.toFixed(1)}`;
}

function positionNetworkNodes(nodes) {
  const count = Math.max(1, nodes.length);
  const radius = count <= 10 ? 235 : 255;
  const startAngle = -Math.PI / 2;
  return nodes.map((node, index) => {
    const angle = startAngle + (index * Math.PI * 2) / count;
    return {
      ...node,
      angle,
      layoutRadius: radius,
      x: NETWORK_CENTER_X + Math.cos(angle) * radius,
      y: NETWORK_CENTER_Y + Math.sin(angle) * radius,
    };
  });
}

function bindNetworkSvgInteractions(element, nodes, links, onNodeClick) {
  const nodeById = new Map(nodes.map((node) => [String(node.id), node]));
  const adjacentIds = new Map(nodes.map((node) => [String(node.id), new Set([String(node.id)])]));
  for (const link of links) {
    adjacentIds.get(String(link.source))?.add(String(link.target));
    adjacentIds.get(String(link.target))?.add(String(link.source));
  }
  const tooltip = document.createElement("div");
  tooltip.className = "network-tooltip";
  element.appendChild(tooltip);

  const hideTooltip = () => {
    tooltip.classList.remove("visible");
    tooltip.textContent = "";
  };

  const moveTooltip = (event) => {
    const rect = element.getBoundingClientRect();
    tooltip.style.left = `${event.clientX - rect.left + 12}px`;
    tooltip.style.top = `${event.clientY - rect.top + 12}px`;
  };

  const showTooltip = (event, text) => {
    tooltip.textContent = text || "";
    moveTooltip(event);
    tooltip.classList.toggle("visible", Boolean(text));
  };

  const applyHover = (nodeId = "") => {
    const activeIds = nodeId ? adjacentIds.get(String(nodeId)) || new Set([String(nodeId)]) : null;
    element.querySelectorAll(".network-node").forEach((nodeElement) => {
      const id = nodeElement.getAttribute("data-node-id") || "";
      nodeElement.classList.toggle("is-dimmed", Boolean(activeIds && !activeIds.has(id)));
    });
    element.querySelectorAll(".network-link").forEach((linkElement) => {
      const source = linkElement.getAttribute("data-source") || "";
      const target = linkElement.getAttribute("data-target") || "";
      linkElement.classList.toggle("is-dimmed", Boolean(nodeId && source !== String(nodeId) && target !== String(nodeId)));
    });
  };

  element.querySelectorAll(".network-node").forEach((nodeElement) => {
    const nodeId = String(nodeElement.getAttribute("data-node-id") || "");
    nodeElement.addEventListener("mouseenter", (event) => {
      const node = nodeById.get(nodeId);
      applyHover(nodeId);
      showTooltip(event, node?.tooltip || "");
    });
    nodeElement.addEventListener("focus", () => applyHover(nodeId));
    nodeElement.addEventListener("mousemove", moveTooltip);
    nodeElement.addEventListener("mouseleave", () => {
      applyHover();
      hideTooltip();
    });
    nodeElement.addEventListener("blur", () => applyHover());
    nodeElement.addEventListener("click", () => {
      const node = nodeById.get(nodeId);
      if (node && typeof onNodeClick === "function") onNodeClick(node);
    });
    nodeElement.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      event.preventDefault();
      const node = nodeById.get(nodeId);
      if (node && typeof onNodeClick === "function") onNodeClick(node);
    });
  });

  element.querySelectorAll(".network-link").forEach((linkElement) => {
    linkElement.addEventListener("mouseenter", (event) => {
      showTooltip(event, linkElement.getAttribute("data-tooltip") || "");
    });
    linkElement.addEventListener("mousemove", moveTooltip);
    linkElement.addEventListener("mouseleave", hideTooltip);
  });
}

export function renderPartnershipNetworkChart(rows = [], { mode = "with", focusedNodeId = null, onNodeClick = null } = {}) {
  const links = (rows || [])
    .filter((row) => Array.isArray(row.players) && row.players.length === 2 && asNumber(row.games) > 0)
    .sort((a, b) => asNumber(b.games) - asNumber(a.games));

  const element = $("#partnershipNetworkChart");
  if (!element) return;
  const colors = chartColors();
  const nodeMap = new Map();
  for (const row of links) {
    const strength = asNumber(row.games);
    for (const player of row.players) {
      const id = networkPlayerId(player);
      const existing = nodeMap.get(id) || {
        id,
        name: networkPlayerName(player),
        value: 0,
        symbolSize: 34,
      };
      existing.value += strength;
      existing.symbolSize = Math.max(38, Math.min(70, 30 + Math.sqrt(existing.value) * 4.4));
      nodeMap.set(id, existing);
    }
  }

  if (!nodeMap.size) {
    clearChart("#partnershipNetworkChart", `<div class="empty-state compact">${mode === "against" ? "No opponent links yet" : "No relationships yet"}</div>`);
    return;
  }

  clearChart("#partnershipNetworkChart");
  const nodes = positionNetworkNodes([...nodeMap.values()].sort((a, b) => b.value - a.value || a.name.localeCompare(b.name)));
  nodes.forEach((node) => {
    const label = mode === "with" ? "teammate interaction" : mode === "against" ? "opponent interaction" : "relationship interaction";
    node.tooltip = `${node.name}\n${node.value} ${label}${node.value === 1 ? "" : "s"}`;
  });
  const nodeById = new Map(nodes.map((node) => [String(node.id), node]));
  const graphLinks = links.map((row) => {
    const [first, second] = row.players;
    const source = String(networkPlayerId(first));
    const target = String(networkPlayerId(second));
    const games = asNumber(row.games);
    return {
      source,
      target,
      value: games,
      color: mode === "against" ? colors.red : mode === "both" ? colors.green : colors.muted,
      width: Math.max(1.5, Math.min(9, 1 + Math.sqrt(games) * 1.7)),
      opacity: Math.max(0.22, Math.min(0.72, 0.18 + games / 18)),
      title: networkTooltipTitle(row, mode),
    };
  }).filter((link) => nodeById.has(link.source) && nodeById.has(link.target));

  const linkMarkup = graphLinks.map((link) => {
    const source = nodeById.get(link.source);
    const target = nodeById.get(link.target);
    return `
      <path class="network-link"
        data-source="${escapeTooltipHtml(link.source)}"
        data-target="${escapeTooltipHtml(link.target)}"
        data-tooltip="${escapeTooltipHtml(link.title)}"
        d="${networkPath(source, target)}"
        style="stroke:${escapeTooltipHtml(link.color)};stroke-width:${link.width.toFixed(2)};opacity:${link.opacity.toFixed(2)}"></path>
    `;
  }).join("");

  const nodeMarkup = nodes.map((node) => {
    const label = networkNodeLabelPosition(node);
    const focused = String(node.id) === String(focusedNodeId || "");
    return `
      <g class="network-node${focused ? " is-focused" : ""}"
        data-node-id="${escapeTooltipHtml(node.id)}"
        transform="translate(${node.x.toFixed(1)} ${node.y.toFixed(1)})"
        role="button"
        tabindex="0"
        aria-label="${escapeTooltipHtml(node.name)}">
        <circle r="${(node.symbolSize / 2).toFixed(1)}"></circle>
        <text x="${(label.x - node.x).toFixed(1)}" y="${(label.y - node.y).toFixed(1)}" text-anchor="${label.anchor}" dominant-baseline="middle">${escapeTooltipHtml(node.name)}</text>
      </g>
    `;
  }).join("");

  element.innerHTML = `
    <svg class="network-svg" viewBox="0 0 1000 680" role="img" aria-label="Relationship network">
      <g class="network-links">${linkMarkup}</g>
      <g class="network-nodes">${nodeMarkup}</g>
    </svg>
  `;
  bindNetworkSvgInteractions(element, nodes, graphLinks, onNodeClick);
}
