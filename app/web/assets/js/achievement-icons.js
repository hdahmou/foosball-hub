const DEFAULT_ICON = `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="9" r="5.5"/><path d="M8.5 14l-1.5 7 5-2.5 5 2.5-1.5-7"/></svg>`;

export const ACHIEVEMENT_ICONS = {
  first_win: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4h10v5a5 5 0 0 1-10 0V4Z"/><path d="M7 6H4v2a3 3 0 0 0 3 3M17 6h3v2a3 3 0 0 1-3 3M12 14v4M8 20h8"/></svg>`,
  wins_100: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l2.6 5.3 5.9.9-4.3 4.1 1 5.9L12 16.4 6.8 19.2l1-5.9-4.3-4.1 5.9-.9L12 3Z"/></svg>`,
  win_streak_10: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12.5 3c.5 3.2-2 4.8-2 7.5 0 1.4.9 2.5 2 2.5 1.4 0 2.5-1.3 2.5-3.2 2.1 1.6 3.5 3.9 3.5 6.4A6.5 6.5 0 0 1 5.5 16c0-3.3 2.2-6.1 4.5-8.4 1.1-1.1 2-2.7 2.5-4.6Z"/></svg>`,
  loss_streak_10: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v18M4.2 7.5l15.6 9M19.8 7.5l-15.6 9M9.5 5.2L12 7.5l2.5-2.3M9.5 18.8L12 16.5l2.5 2.3"/></svg>`,
  blitz: `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M13.5 2.5L5.5 13h6l-1 8.5L18.5 11h-6l1-8.5Z"/></svg>`,
  gamelles_3_game: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none"/></svg>`,
};

export function achievementIcon(name) {
  return ACHIEVEMENT_ICONS[name] || DEFAULT_ICON;
}
