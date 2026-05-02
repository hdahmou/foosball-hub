import { state } from "./state.js";

const ENDPOINT = "/web/events";
const SESSION_KEY = "foosballHub.telemetry.session.v1";
const MAX_BATCH_SIZE = 20;
const MAX_QUEUE_SIZE = 120;
const FLUSH_DELAY_MS = 900;

const SENSITIVE_KEYS = ["password", "token", "secret", "cookie", "credential", "authorization", "email", "username", "name"];

let flushTimer = null;
let failureCount = 0;
let queue = [];
let lastPageRoute = null;
let pageViewId = createId();

function createId() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  const random = Math.random().toString(36).slice(2);
  return `${Date.now().toString(36)}-${random}`;
}

function sessionId() {
  try {
    let value = window.sessionStorage.getItem(SESSION_KEY);
    if (!value) {
      value = createId();
      window.sessionStorage.setItem(SESSION_KEY, value);
    }
    return value;
  } catch (_) {
    return "session-storage-unavailable";
  }
}

function routeFromDom() {
  const path = window.location.pathname.replace(/\/+$/, "");
  if (!path || path === "/app") return "/";
  if (path.startsWith("/app/")) return `/${path.slice(5)}`;
  return state.route || "/";
}

function clientInfo() {
  return {
    route: state.route || routeFromDom(),
    session_id: sessionId(),
    page_view_id: pageViewId,
    viewport_width: window.innerWidth,
    viewport_height: window.innerHeight,
    language: navigator.language || null,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || null,
    referrer: document.referrer || null,
  };
}


function cleanKey(key) {
  return String(key || "property")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, "_")
    .replace(/[^a-z0-9._-]/g, "")
    .slice(0, 80) || "property";
}

function isSensitive(key) {
  return SENSITIVE_KEYS.some((part) => key.includes(part));
}

function sanitizeValue(value, depth = 0) {
  if (depth > 3) return String(value ?? "").slice(0, 120);
  if (value === null || value === undefined || typeof value === "boolean") return value ?? null;
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (typeof value === "string") return value.trim().slice(0, 240);
  if (Array.isArray(value)) return value.slice(0, 16).map((item) => sanitizeValue(item, depth + 1));
  if (typeof value === "object") {
    return Object.fromEntries(Object.entries(value).slice(0, 30).map(([rawKey, rawValue]) => {
      const key = cleanKey(rawKey);
      return [key, isSensitive(key) ? "[redacted]" : sanitizeValue(rawValue, depth + 1)];
    }));
  }
  return String(value).slice(0, 240);
}

function sanitizeProperties(properties = {}) {
  return typeof properties === "object" && properties !== null ? sanitizeValue(properties) : {};
}

function sendPayload(events, useBeacon = false) {
  if (!events.length) return Promise.resolve(false);

  const payload = {
    sent_at: new Date().toISOString(),
    client: clientInfo(),
    events,
  };
  const body = JSON.stringify(payload);

  if (useBeacon && navigator.sendBeacon) {
    const blob = new Blob([body], { type: "application/json" });
    const accepted = navigator.sendBeacon(ENDPOINT, blob);
    return Promise.resolve(accepted);
  }

  return fetch(ENDPOINT, {
    method: "POST",
    credentials: "same-origin",
    keepalive: useBeacon,
    headers: { "Content-Type": "application/json" },
    body,
  }).then((response) => response.ok).catch(() => false);
}

function scheduleFlush() {
  if (flushTimer) return;
  const delay = Math.min(15000, FLUSH_DELAY_MS * (failureCount + 1));
  flushTimer = window.setTimeout(() => flushTelemetry(), delay);
}

export function track(eventName, properties = {}, options = {}) {
  if (!eventName) return;

  const event = {
    name: String(eventName).trim().toLowerCase(),
    occurred_at: new Date().toISOString(),
    route: state.route || routeFromDom(),
    session_id: sessionId(),
    page_view_id: pageViewId,
    properties: sanitizeProperties(properties),
  };

  queue.push(event);
  if (queue.length > MAX_QUEUE_SIZE) queue = queue.slice(queue.length - MAX_QUEUE_SIZE);

  if (options.flushNow || queue.length >= MAX_BATCH_SIZE) flushTelemetry({ useBeacon: options.useBeacon });
  else scheduleFlush();
}


export async function flushTelemetry({ useBeacon = false } = {}) {
  if (flushTimer) {
    window.clearTimeout(flushTimer);
    flushTimer = null;
  }
  if (!queue.length) return;

  const batch = queue.splice(0, MAX_BATCH_SIZE);
  const sent = await sendPayload(batch, useBeacon);
  if (sent) failureCount = 0;
  else if (!useBeacon) {
    failureCount += 1;
    queue = [...batch, ...queue].slice(0, MAX_QUEUE_SIZE);
  }
  if (queue.length && !useBeacon) scheduleFlush();
}

export function beginPageView(route) {
  const normalized = route || routeFromDom();
  if (lastPageRoute === normalized) return;
  lastPageRoute = normalized;
  pageViewId = createId();
  track("page.view", {}, { flushNow: true });
}

export function initializeTelemetry() {
  track("app.start", { route: routeFromDom() });

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") flushTelemetry({ useBeacon: true });
  });
  window.addEventListener("pagehide", () => flushTelemetry({ useBeacon: true }));
}
