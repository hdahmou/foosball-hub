// The icons of the app. Pocket icons are pictures from one sheet (styles: PocketIcon);
// the small line icons below take the color of the text next to them.

export function pocketIcon(name, { team = "", label = "" } = {}) {
  const a11y = label ? `role="img" aria-label="${label}"` : `aria-hidden="true"`;
  return `<span class="pi" data-icon="${name}"${team ? ` data-team="${team}"` : ""} ${a11y}></span>`;
}

// Two paths that go down and trade places, each with a dark edge so it shows on every color.
const crossing = (() => {
  const path = (from, to) => `<path d="M${from} 2.3V4.8C${from} 15 ${to} 15 ${to} 22.8V23.6"/>`;
  const head = (x) => `<path class="cx-head" d="M${x} 28.4L${x - 3.8} 22.8H${x + 3.8}Z"/>`;
  const [left, right] = [5.4, 30.6];
  const down = path(left, right) + head(right);
  const over = path(right, left) + head(left);
  return `<svg viewBox="0 0 36 30" role="img" aria-label="Switched roles"><title>Switched roles</title><g class="cx-edge">${down}${over}</g><g class="cx-under">${down}</g><g class="cx-edge">${path(right, left)}</g><g>${over}</g></svg>`;
})();

export const ICONS = {
  crossing,
  // The only arrow in the app: it opens something in place.
  chevron: `<svg class="chev" viewBox="0 0 10 6" aria-hidden="true"><path d="M1 1l4 4 4-4"/></svg>`,
  plus: `<svg class="btn-ic" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2.5v11M2.5 8h11"/></svg>`,
  play: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5v14l11-7Z"/></svg>`,
  pause: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 4h4.5v16H6zM13.5 4H18v16h-4.5z"/></svg>`,
  close: `<svg class="btn-ic" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 3l10 10M13 3L3 13"/></svg>`,
  check: `<svg class="tick" viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10.5l4 4 8-9"/></svg>`,
  search: `<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M9 15A6 6 0 1 0 9 3a6 6 0 0 0 0 12ZM13.5 13.5 17 17"/></svg>`,
  warn: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="12"/><path d="M12 5.5v8M12 18v.01"/></svg>`,
  lock: `<svg viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2.4" y="5.2" width="7.2" height="4.9" rx="1"/><path d="M4 5.2V3.7a2 2 0 0 1 4 0v1.5"/></svg>`,
  date: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16v14H4zM4 10h16M8 3v4M16 3v4"/></svg>`,
  newPlayer: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9.5 11.5a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM2.5 20.500c0-3.900 3.100-6.500 7-6.500 1.500 0 2.900.4 4 1.100M18 14v7M14.500 17.500h7"/></svg>`,
  eye: `<svg class="off" viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg><svg class="on" viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7ZM4 4l16 16"/><circle cx="12" cy="12" r="3"/></svg>`,
};
