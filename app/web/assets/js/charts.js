import { $ } from "./dom.js";
import { asNumber } from "./utils.js";
import { afterNextPaint } from "./ui.js";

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
  if (handlers.onClick) {
    instance.off("click");
    instance.on("click", handlers.onClick);
  } else {
    instance.off("click");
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
        const suffix = data.game_id ? "<br/>Click to open game details" : "";
        return `${data.label || item?.axisValue || "Game"}: <strong>${data.value}</strong> ELO${suffix}`;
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

function networkLinkTooltip(row, mode) {
  const [first, second] = row.players;
  const firstName = networkPlayerName(first);
  const secondName = networkPlayerName(second);
  const games = asNumber(row.games);
  if (mode === "both") {
    const withGames = asNumber(row.with_games);
    const againstGames = asNumber(row.against_games);
    return `${escapeTooltipHtml(firstName)} + ${escapeTooltipHtml(secondName)}<br/>${games} total game${games === 1 ? "" : "s"}<br/>${withGames} with · ${againstGames} against`;
  }
  if (mode === "against") {
    const winsByPlayer = row.wins_by_player || {};
    const firstWins = asNumber(winsByPlayer[networkPlayerId(first)]);
    const secondWins = asNumber(winsByPlayer[networkPlayerId(second)]);
    return `${escapeTooltipHtml(firstName)} vs ${escapeTooltipHtml(secondName)}<br/>${games} opposed game${games === 1 ? "" : "s"}<br/>${escapeTooltipHtml(firstName)} ${firstWins}W · ${escapeTooltipHtml(secondName)} ${secondWins}W`;
  }
  const wins = asNumber(row.wins);
  const winRate = Number(row.win_rate);
  const record = `${wins}–${Math.max(0, games - wins)}`;
  const label = Number.isFinite(winRate) ? `${Math.round(winRate * 100)}% win rate` : `${wins} wins`;
  return `${escapeTooltipHtml(firstName)} + ${escapeTooltipHtml(secondName)}<br/>${games} shared game${games === 1 ? "" : "s"}<br/>${escapeTooltipHtml(record)} · ${escapeTooltipHtml(label)}`;
}

export function renderPartnershipNetworkChart(rows = [], { mode = "with", focusedNodeId = null, onNodeClick = null } = {}) {
  const links = (rows || [])
    .filter((row) => Array.isArray(row.players) && row.players.length === 2 && asNumber(row.games) > 0)
    .sort((a, b) => asNumber(b.games) - asNumber(a.games));

  chart("#partnershipNetworkChart", (colors) => {
    const nodeMap = new Map();
    for (const row of links) {
      const strength = asNumber(row.games);
      for (const player of row.players) {
        const id = networkPlayerId(player);
        const existing = nodeMap.get(id) || {
          id,
          name: networkPlayerName(player),
          value: 0,
          symbolSize: 20,
        };
        existing.value += strength;
        existing.symbolSize = Math.max(20, Math.min(44, 18 + Math.sqrt(existing.value) * 4.2));
        nodeMap.set(id, existing);
      }
    }

    const data = [...nodeMap.values()].sort((a, b) => b.value - a.value || a.name.localeCompare(b.name));
    const labelIds = new Set(data.slice(0, 18).map((node) => node.id));
    if (focusedNodeId) labelIds.add(String(focusedNodeId));
    const graphLinks = links.map((row) => {
      const [first, second] = row.players;
      const games = asNumber(row.games);
      const lineColor = mode === "against" ? colors.red : mode === "both" ? colors.green : colors.muted;
      return {
        source: networkPlayerId(first),
        target: networkPlayerId(second),
        value: games,
        lineStyle: {
          width: Math.max(1.5, Math.min(9, 1 + Math.sqrt(games) * 1.7)),
          opacity: Math.max(0.22, Math.min(0.72, 0.18 + games / 18)),
          color: lineColor,
        },
        tooltip: { formatter: networkLinkTooltip(row, mode) },
      };
    });

    return {
      tooltip: { trigger: "item" },
      animationDurationUpdate: 500,
      series: [{
        type: "graph",
        layout: "circular",
        circular: { rotateLabel: false },
        roam: true,
        draggable: false,
        edgeSymbol: ["none", "none"],
        data: data.length ? data.map((node) => ({
          ...node,
          itemStyle: String(node.id) === String(focusedNodeId || "") ? { borderColor: colors.green, borderWidth: 4 } : undefined,
          label: { show: labelIds.has(node.id), position: "right", distance: 5 },
        })) : [{ id: "empty", name: mode === "against" ? "No opponent links yet" : "No relationships yet", value: 1, symbolSize: 44, label: { show: true } }],
        links: graphLinks,
        label: {
          color: colors.text,
          fontSize: 12,
          fontWeight: 800,
          overflow: "truncate",
          width: 92,
          formatter: "{b}",
        },
        itemStyle: {
          color: colors.surfaceRaised,
          borderColor: colors.amber,
          borderWidth: 2,
          shadowBlur: 8,
          shadowColor: "rgba(0,0,0,.22)",
        },
        lineStyle: { curveness: 0.18 },
        emphasis: {
          focus: "adjacency",
          label: { show: true },
          lineStyle: { opacity: 0.95 },
        },
      }],
    };
  }, {
    onClick: (params) => {
      if (params?.dataType === "node" && typeof onNodeClick === "function") onNodeClick(params.data);
    },
  });
}
