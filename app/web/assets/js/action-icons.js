const ACTION_ICONS = {
  swap_players: "↔",
  gamelle_lob: "💫",
  lob_goal: "🛫",
  lob_gamelle: "🧨",
  gamelle: "💥",
  suicide_goal: "🤡",
  goal: "⚽",
};

export function actionIcon(actionType) {
  return ACTION_ICONS[actionType] || ACTION_ICONS.goal;
}
