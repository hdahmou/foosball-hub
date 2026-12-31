// GameView: one game, goal by goal. The table and the list of goals show the same moment.
import { face } from "./avatars.js";
import { $, escapeHtml, unit } from "./dom.js";
import { ICONS, pocketIcon } from "./icons.js";
import { state } from "./state.js";
import { formatClock, isMe, playerTag, signedElo } from "./utils.js";
import { clearShot, digits, foosballTable, playShot, setDigits } from "./visuals.js";

const KINDS = {
  gamelle: "Gamelle",
  lob_goal: "Lob goal",
  lob_gamelle: "Lob gamelle",
  gamelle_lob: "Gamelle lob",
  suicide_goal: "Suicide goal",
};
const STEP = 3400; // between two goals
const SWITCH = 2100; // from a goal to the switch after it
const ROW = 38; // the lowest a row of the list gets

let fast = false; // double speed, kept for the next game
const pace = (time) => (fast ? time / 2 : time);

/* ---------------------------------------------------------------- Data */

const SIDES = ["blue", "red"];
const ROLES = ["attack", "defense"];

// Who stands where at the start
function startPositions(summary) {
  return Object.fromEntries(
    SIDES.map((side) => {
      const team = summary[`${side}_team`] || [];
      const attack = team.find((player) => player.initial_position === "attack") || team[0] || {};
      const defense = team.find((player) => player !== attack) || {};
      return [side, { attack, defense }];
    })
  );
}

// The goals, each with the score after it and who stood where
function goalsOf(detail, start) {
  let score = { blue: 0, red: 0 };
  return (detail.timeline?.timeline || [])
    .filter((event) => event.action_type !== "swap_players")
    .map((event) => {
      const before = score;
      score = { blue: Number(event.blue_score ?? before.blue), red: Number(event.red_score ?? before.red) };
      return {
        time: event.time,
        kind: event.action_type,
        side: event.side,
        position: event.position,
        id: event.player_id,
        name: event.player_username || "Player",
        // A suicide goal counts for the other team
        gain: event.action_type === "suicide_goal" ? (event.side === "blue" ? "red" : "blue") : event.side,
        score,
        changed: { blue: score.blue !== before.blue, red: score.red !== before.red },
        positions: event.positions || start,
      };
    });
}

/* ---------------------------------------------------------------- Parts */

const minus = (score) => String(score).replace("-", "−");

function person(player, side) {
  const name = player.username || "Player";
  const content = `<span class="gw-a">${face(name, { size: "xl" })}<span class="gw-i" data-side="${side}"></span></span><b>${escapeHtml(name)}</b>`;
  return playerTag(player.player_id, name, `class="gw-p" data-player="${player.player_id}"${isMe(player.player_id) ? ` data-me="yes"` : ""}`, content);
}

function strip(positions, side) {
  const role = (name) => `<span class="gw-r" data-at="${side}-${name}">${pocketIcon(name, { label: name === "attack" ? "Attack" : "Defense" })}</span>`;
  return `<div class="gw-s gw-${side}">${ROLES.map((name) => person(positions[side][name], side)).join("")}${ROLES.map(role).join("")}</div>`;
}

const COLUMNS = { "blue-defense": 1, "blue-attack": 2, "red-attack": 4, "red-defense": 5 };

// GoalList: one row per goal. Behind them, one block per stretch that a player stood in a role.
function goalList(goals) {
  const blocks = [];
  const switches = [];
  SIDES.forEach((side) => {
    let from = 0;
    for (let row = 1; row <= goals.length; row += 1) {
      const same = row < goals.length && goals[row].positions[side].attack.player_id === goals[from].positions[side].attack.player_id;
      if (same) continue;
      ROLES.forEach((role) => {
        const player = goals[from].positions[side][role];
        blocks.push(`<span class="ac-p" data-side="${side}"${isMe(player.player_id) ? ` data-me="yes"` : ""} style="grid-area:${from + 1}/${COLUMNS[`${side}-${role}`]}/${row + 1}"><span><b>${escapeHtml(player.username || "Player")}</b></span></span>`);
      });
      if (row < goals.length) {
        switches.push(`<span class="ac-w" data-row="${row}" style="grid-area:${row + 1}/${side === "blue" ? 1 : 4}">${ICONS.crossing}</span>`);
      }
      from = row;
    }
  });
  const rows = goals.map((goal, index) => {
    const column = COLUMNS[`${goal.side}-${goal.position}`] || (goal.side === "blue" ? 2 : 4);
    const kind = KINDS[goal.kind];
    const score = SIDES.map((side) => `<em${goal.changed[side] ? ` class="n"` : ""}>${minus(goal.score[side])}</em>`).join("–");
    return `<button class="ac-g" type="button" data-goal="${index}" data-side="${goal.side}" data-gain="${goal.gain}" style="grid-area:${index + 1}/${column}" aria-label="${escapeHtml(`${formatClock(goal.time)}, ${goal.name}, ${(kind || "Goal").toLowerCase()}, ${minus(goal.score.blue)} to ${minus(goal.score.red)}`)}"><b>${escapeHtml(goal.name)}${kind ? `<small>${kind}</small>` : ""}</b></button><span class="ac-s" data-side="${goal.side}" data-goal="${index}" style="grid-area:${index + 1}/3">${pocketIcon(goal.kind, { team: goal.side })}<b>${score}</b><small>${formatClock(goal.time)}</small></span>`;
  });
  const title = (role, right) => `<span${right ? ` data-side="red"` : ""}>${pocketIcon(role)}${role === "attack" ? "Attack" : "Defense"}</span>`;
  return `<section class="ac" aria-label="Goals"><div class="ac-t">${title("defense")}${title("attack")}<i></i>${title("attack", true)}${title("defense", true)}</div><div class="ac-v" style="--n:${goals.length}" tabindex="-1"><div class="ac-l">${blocks.join("")}${rows.join("")}${switches.join("")}<i class="ac-c"></i></div></div></section>`;
}

function eloChanges(summary, start) {
  const hasElo = (player) => player.elo_delta !== null && player.elo_delta !== undefined;
  if (!state.me?.is_competitive || !SIDES.some((side) => (summary[`${side}_team`] || []).some(hasElo))) return "";
  const cell = (side, role) => {
    const player = (summary[`${side}_team`] || []).find((item) => item.player_id === start[side][role].player_id);
    if (!player) return "";
    const name = escapeHtml(player.username);
    const delta = Math.round(Number(player.elo_delta));
    const change = hasElo(player) ? signedElo(player.elo_delta) : "Non-competitive";
    const tone = !hasElo(player) ? "none" : delta > 0 ? "up" : delta < 0 ? "down" : "flat";
    const content = `<span class="sr">${name}: </span>${face(player.username, { size: "xs" })}<em data-tone="${tone}">${change}</em>`;
    return playerTag(player.player_id, player.username, `class="el-p" data-at="${side}-${role}" title="${name}"`, content);
  };
  const cells = [cell("blue", "attack"), cell("red", "attack"), cell("blue", "defense"), cell("red", "defense")].join("");
  return `<div class="el"><h3>Elo changes</h3>${cells}</div>`;
}

// ReplayCover: lies over the game like the first picture of a video, until you press play.
function replayCover(title) {
  return `<button class="gw-cover" type="button"><span class="play">${ICONS.play}</span><b>${escapeHtml(title)}</b></button>`;
}

/* ---------------------------------------------------------------- View */

// header: what stands above the game. cover: a title that lies on top of the game until you press play.
// Returns a function that stops the replay.
export function mountGame(panel, detail, { header = "", cover = "" } = {}) {
  const summary = detail.summary || {};
  const start = startPositions(summary);
  const goals = goalsOf(detail, start);
  const elo = eloChanges(summary, start);
  const last = goals.length - 1;

  panel.innerHTML = `<article class="gw"${header ? "" : ` data-in="page"`}${elo ? "" : ` data-elo="no"`}${goals.length ? "" : ` data-goals="no"`}>${header}
    <div class="gw-m"><div class="gw-k">${digits(summary.blue_score ?? 0, "blue")}${goals.length ? `<div class="gw-c"><button class="play" type="button"></button><button class="gw-f" type="button" aria-label="Double speed">2×</button></div>` : "<span></span>"}${digits(summary.red_score ?? 0, "red")}</div>
    ${strip(start, "red")}${foosballTable()}${strip(start, "blue")}${elo}</div>${goals.length ? goalList(goals) : ""}${cover && goals.length ? replayCover(cover) : ""}</article>`;

  const table = $(".tbl", panel);
  const button = $(".play", panel);
  const speed = $(".gw-f", panel);
  const view = $(".ac-v", panel);
  const [blueDigits, redDigits] = panel.querySelectorAll(".dig");
  let at = last; // the goal on screen, -1 before the first one
  let playing = false;
  let timer = null;
  let popTimer = null;
  let row = ROW * unit(); // height of a row of the list

  const stand = (positions) => {
    SIDES.forEach((side) => {
      ROLES.forEach((role) => {
        const element = panel.querySelector(`.gw-p[data-player="${positions[side][role].player_id}"]`);
        if (element) element.dataset.at = `${side}-${role}`;
      });
    });
  };

  const pop = (goal) => {
    window.clearTimeout(popTimer);
    panel.querySelectorAll(".gw-p[data-on]").forEach((element) => element.removeAttribute("data-on"));
    if (!goal) return;
    const element = panel.querySelector(`.gw-p[data-player="${goal.id}"]`);
    if (!element) return;
    $(".gw-i", element).innerHTML = pocketIcon(goal.kind, { team: goal.side });
    element.dataset.on = "yes";
    popTimer = window.setTimeout(() => element.removeAttribute("data-on"), pace(1600));
  };

  // Keeps the goal on screen in view, a little below the middle
  const follow = (smooth) => {
    if (!view) return;
    const top = Math.max(0, at) * row - (view.clientHeight - row) * 0.6;
    view.scrollTo({ top: Math.round(top / row) * row, behavior: smooth ? "smooth" : "auto" });
  };

  const show = (index, { shot = true, smooth = true } = {}) => {
    at = index;
    const goal = goals[index];
    setDigits(blueDigits, goal ? goal.score.blue : 0);
    setDigits(redDigits, goal ? goal.score.red : 0);
    stand(goal ? goal.positions : start);
    const cursor = $(".ac-c", panel);
    if (cursor) {
      cursor.style.setProperty("--i", Math.max(0, index));
      cursor.hidden = index < 0;
    }
    clearShot(table);
    if (goal && shot) {
      playShot(table, { side: goal.side, position: goal.position, action: goal.kind, time: pace(1400) });
      pop(goal);
    } else pop(null);
    follow(smooth);
  };

  const label = () => {
    if (!button) return;
    button.innerHTML = playing ? ICONS.pause : ICONS.play;
    button.setAttribute("aria-label", playing ? "Pause the replay" : "Play the replay");
  };

  const stop = () => {
    window.clearTimeout(timer);
    playing = false;
    label();
  };

  const next = () => {
    if (at >= last) {
      stop();
      return;
    }
    show(at + 1);
    timer = window.setTimeout(() => {
      // The switch after a goal happens before the next one
      if (at < last) stand(goals[at + 1].positions);
      timer = window.setTimeout(next, pace(STEP - SWITCH));
    }, pace(SWITCH));
  };

  const play = () => {
    playing = true;
    label();
    if (at >= last) show(-1);
    timer = window.setTimeout(next, 600);
  };

  button?.addEventListener("click", () => (playing ? stop() : play()));

  // Under the cover nothing can be clicked or reached with Tab.
  const lid = $(".gw-cover", panel);
  const under = lid ? panel.querySelectorAll(".gw-m, .ac") : [];
  under.forEach((part) => (part.inert = true));
  lid?.addEventListener("click", () => {
    under.forEach((part) => (part.inert = false));
    lid.remove();
    play();
    button.focus({ preventScroll: true });
  });

  const showSpeed = () => {
    speed?.setAttribute("aria-pressed", String(fast));
    $(".gw", panel).style.setProperty("--pace", pace(1));
  };
  speed?.addEventListener("click", () => {
    fast = !fast;
    showSpeed();
    if (!playing || at >= last) return;
    window.clearTimeout(timer); // the new speed counts from now on
    timer = window.setTimeout(next, pace(STEP - SWITCH));
  });

  view?.addEventListener("click", (event) => {
    const goal = event.target.closest("[data-goal]");
    if (!goal) return;
    stop();
    show(Number(goal.dataset.goal));
  });

  // A switch sits on the line between two rows: it hides when one of them is out of sight.
  const hideCut = () => {
    view.querySelectorAll(".ac-w").forEach((icon) => {
      const line = Number(icon.dataset.row) * row;
      icon.hidden = line - row / 2 < view.scrollTop || line + row / 2 > view.scrollTop + view.clientHeight;
    });
  };
  view?.addEventListener("scroll", hideCut);

  // Whole rows only: the list shows as many as fit, and they fill the height.
  const fit = () => {
    if (!view) return;
    const height = view.clientHeight + 2;
    const rows = Math.min(goals.length, Math.max(1, Math.floor((height + 0.5) / (ROW * unit()))));
    row = Math.min(height / rows, 64 * unit());
    view.style.setProperty("--r", `${row}px`);
    follow(false);
    hideCut();
  };
  const watcher = view ? new ResizeObserver(fit) : null;
  watcher?.observe(view);

  label();
  showSpeed();
  fit();
  show(last, { shot: false, smooth: false });

  return () => {
    window.clearTimeout(timer);
    window.clearTimeout(popTimer);
    watcher?.disconnect();
    clearShot(table);
  };
}
