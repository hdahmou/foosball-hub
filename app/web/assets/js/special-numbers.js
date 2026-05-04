import { escapeHtml } from "./dom.js";

const SPECIAL_NUMBER_MESSAGES = new Map([
  [7, "Lucky seven. The table approves."],
  [10, "Ten out of ten. No notes."],
  [21, "Blackjack energy. Don't bust."],
  [42, "The answer to life, the universe, and this table."],
  [67, "Six-seven. If you know, you know."],
  [100, "Keep it 100. Perfect table energy."],
]);

let tooltipElement = null;
let tooltipTarget = null;
let isBound = false;

function specialNumberForValue(value) {
  const text = String(value ?? "").trim();
  const match = text.match(/^(\d+)%?$/);
  if (!match) return null;
  const number = Number(match[1]);
  return SPECIAL_NUMBER_MESSAGES.has(number) ? number : null;
}

function ensureTooltip() {
  if (tooltipElement?.isConnected) return tooltipElement;
  tooltipElement = document.createElement("div");
  tooltipElement.className = "special-number-tooltip";
  tooltipElement.setAttribute("role", "tooltip");
  document.body.appendChild(tooltipElement);
  return tooltipElement;
}

function moveTooltip(event) {
  if (!tooltipElement || !tooltipElement.classList.contains("visible")) return;
  const padding = 12;
  const offset = 14;
  const rect = tooltipElement.getBoundingClientRect();
  const viewportWidth = document.documentElement.clientWidth;
  const viewportHeight = document.documentElement.clientHeight;
  let left = event.clientX + offset;
  let top = event.clientY + offset;
  if (left + rect.width + padding > viewportWidth) left = Math.max(padding, event.clientX - rect.width - offset);
  if (top + rect.height + padding > viewportHeight) top = Math.max(padding, event.clientY - rect.height - offset);
  tooltipElement.style.left = `${left}px`;
  tooltipElement.style.top = `${top}px`;
}

function placeTooltipNearElement(element) {
  if (!tooltipElement) return;
  const padding = 12;
  const offset = 10;
  const targetRect = element.getBoundingClientRect();
  const tooltipRect = tooltipElement.getBoundingClientRect();
  const viewportWidth = document.documentElement.clientWidth;
  const viewportHeight = document.documentElement.clientHeight;
  let left = targetRect.left + (targetRect.width - tooltipRect.width) / 2;
  let top = targetRect.bottom + offset;
  left = Math.max(padding, Math.min(left, viewportWidth - tooltipRect.width - padding));
  if (top + tooltipRect.height + padding > viewportHeight) top = Math.max(padding, targetRect.top - tooltipRect.height - offset);
  tooltipElement.style.left = `${left}px`;
  tooltipElement.style.top = `${top}px`;
}

function showTooltip(target, event = null) {
  const message = target?.dataset?.specialNumberMessage || "";
  if (!message) return;
  const tooltip = ensureTooltip();
  tooltipTarget = target;
  tooltip.textContent = message;
  tooltip.classList.add("visible");
  if (event) moveTooltip(event);
  else placeTooltipNearElement(target);
}

function hideTooltip() {
  if (!tooltipElement) return;
  tooltipElement.classList.remove("visible");
  tooltipElement.textContent = "";
  tooltipTarget = null;
}

function closestSpecialNumber(event) {
  const target = event.target instanceof Element ? event.target.closest("[data-special-number-message]") : null;
  return target instanceof HTMLElement ? target : null;
}

export function specialNumberMarkup(value) {
  const number = specialNumberForValue(value);
  const display = escapeHtml(value);
  if (number === null) return display;
  const message = SPECIAL_NUMBER_MESSAGES.get(number);
  return `<span class="special-number" tabindex="0" data-special-number="${number}" data-special-number-message="${escapeHtml(message)}" aria-label="${display}. ${escapeHtml(message)}">${display}</span>`;
}

export function bindSpecialNumberTooltips() {
  if (isBound) return;
  isBound = true;
  document.addEventListener("mouseover", (event) => {
    const target = closestSpecialNumber(event);
    if (!target || target === tooltipTarget) return;
    showTooltip(target, event);
  });
  document.addEventListener("mousemove", (event) => {
    if (closestSpecialNumber(event) === tooltipTarget) moveTooltip(event);
  });
  document.addEventListener("mouseout", (event) => {
    const target = closestSpecialNumber(event);
    const relatedTarget = event.relatedTarget instanceof Node ? event.relatedTarget : null;
    if (!target || target.contains(relatedTarget)) return;
    hideTooltip();
  });
  document.addEventListener("focusin", (event) => {
    const target = closestSpecialNumber(event);
    if (target) showTooltip(target);
  });
  document.addEventListener("focusout", (event) => {
    if (closestSpecialNumber(event)) hideTooltip();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") hideTooltip();
  });
}

export function refreshSpecialNumberTooltips(root = document) {
  if (tooltipTarget && (!tooltipTarget.isConnected || !root.contains(tooltipTarget))) hideTooltip();
}
