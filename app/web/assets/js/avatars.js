import { $$, escapeHtml } from "./dom.js";
import { state } from "./state.js";

const PALETTE = [
  "#5AD2F4", "#74E06A", "#E8559A", "#4B86FF", "#FF5147",
  "#FFC93C", "#A78BFA", "#2DD4BF", "#FB923C", "#F472B6",
];

function hashString(input) {
  let h = 2166136261;
  for (let i = 0; i < input.length; i += 1) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function fallbackIdenticonInner(seed) {
  const h = hashString(seed);
  const fg = PALETTE[h % PALETTE.length];
  const fg2 = PALETTE[(h >>> 4) % PALETTE.length];
  const cells = [];
  for (let row = 0; row < 5; row += 1) {
    for (let col = 0; col < 3; col += 1) {
      const bit = (h >>> ((row * 3 + col) % 28)) & 1;
      if (!bit) continue;
      const fill = (row + col) % 2 === 0 ? fg : fg2;
      const x1 = 16 + col * 13;
      const x2 = 16 + (4 - col) * 13;
      const y = 16 + row * 13;
      cells.push(`<rect x="${x1}" y="${y}" width="12" height="12" rx="2" fill="${fill}"/>`);
      if (x2 !== x1) {
        cells.push(`<rect x="${x2}" y="${y}" width="12" height="12" rx="2" fill="${fill}"/>`);
      }
    }
  }
  return `<rect width="96" height="96" fill="#F4F7FB"/>${cells.join("")}`;
}

function avatarSeed(seed) {
  return `foosball:${String(seed || "unknown").trim().toLowerCase()}`;
}

const drawn = new Map();
let waiting = 0;
let gaveUp = false;

// The pattern as SVG markup, or null while the library is still loading.
function pattern(seed) {
  if (drawn.has(seed)) return drawn.get(seed);
  let inner = null;
  if (window.jdenticon?.toSvg) inner = window.jdenticon.toSvg(seed, 96).replace(/^<svg[^>]*>|<\/svg>$/g, "");
  else if (gaveUp) inner = fallbackIdenticonInner(seed);
  if (inner) drawn.set(seed, inner);
  return inner;
}

// Faces drawn before the library arrived stay plain until it does.
function waitForLibrary() {
  if (waiting) return;
  let tries = 0;
  waiting = window.setInterval(() => {
    tries += 1;
    gaveUp = tries > 25;
    if (!window.jdenticon?.toSvg && !gaveUp) return;
    window.clearInterval(waiting);
    waiting = 0;
    $$("svg[data-avatar-seed]").forEach((element) => {
      element.insertAdjacentHTML("beforeend", pattern(element.dataset.avatarSeed));
      delete element.dataset.avatarSeed;
    });
  }, 120);
}

// Face: a player's pattern. It always stands next to the name, so screen readers skip it.
// Competitive players see a ring around every face: yellow for a competitive player, light gray
// for a non-competitive one, light blue around their own.
export function face(name, { size = "", me = false, attributes = "" } = {}) {
  const competitive = state.competitive.get(name);
  const own = me || (competitive && name === state.me?.username);
  const known = !own && competitive !== undefined;
  const seed = `foosball:${String(name || "unknown").trim().toLowerCase()}`;
  const inner = pattern(seed);
  if (!inner) waitForLibrary();
  return `<svg class="fc"${size ? ` data-size="${size}"` : ""}${own ? ` data-me="yes"` : known ? ` data-competitive="${competitive ? "yes" : "no"}"` : ""}${inner ? "" : ` data-avatar-seed="${escapeHtml(seed)}"`} viewBox="0 0 96 96" width="96" height="96" aria-hidden="true"${attributes}>${known ? `<title>${competitive ? "Competitive" : "Non-competitive"}</title>` : ""}${inner || ""}</svg>`;
}
