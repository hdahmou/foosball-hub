// Settings: Competitive mode and the password.
import { request } from "./api.js";
import { $, escapeHtml, openConfirm } from "./dom.js";
import { ICONS } from "./icons.js";
import { invalidateData, state } from "./state.js";
import { pageError, pageLoading, setBusy, toast } from "./ui.js";
import { formatCooldownRemaining, ordinal, roundedElo } from "./utils.js";

const SHORTEST_PASSWORD = 6;
let countdown = null;

export async function loadSettings({ onSession = null } = {}) {
  const root = $("#settingsContent");
  if (!root) return false;
  if (!root.childElementCount) pageLoading(root);
  try {
    const session = await request("/web/me");
    if (onSession) onSession(session);
    if (!session?.authenticated || !session.user) return false;
    state.settingsAccount = session.user;
    root.innerHTML = `<div class="wrap set"><section id="competitiveSetting" class="cs"></section>${passwordSetting()}</div>`;
    drawCompetitive(onSession);
    bindPassword($("#passwordForm"));
  } catch (err) {
    pageError(root, err, () => loadSettings({ onSession }));
  }
  return true;
}

/* ---------------------------------------------------------------- Competitive mode */

function drawCompetitive(onSession) {
  const root = $("#competitiveSetting");
  const user = state.settingsAccount;
  if (!root || !user) return;
  const on = Boolean(user.is_competitive);
  const wait = formatCooldownRemaining(user.competitive_available_at);
  const values = !on
    ? [["No Elo", "Shown when you switch on"], ["No rank", "You are not on the leaderboard"]]
    : [
        [`${roundedElo(user.current_elo) ?? 1000} Elo`, "Changes after every game"],
        user.rank ? [`${ordinal(user.rank)} place`, `of ${user.ranked_player_count} on the leaderboard`] : ["No rank", "Play a game to get one"],
      ];

  root.innerHTML = `<h2 id="competitiveTitle">Competitive mode</h2>
    <button class="sw" type="button" role="switch" aria-checked="${on}" aria-labelledby="competitiveTitle"${wait ? " disabled" : ""}><i>${ICONS.lock}</i></button>
    <p class="cs-r">${wait ? `<b>${escapeHtml(wait)}</b> until you can switch again` : `You can switch once every ${user.competitive_cooldown_days || 7} days.`}</p>
    <p class="cs-d">See your level as an Elo score and how you rank against others.</p>
    ${values.map(([value, text]) => `<p class="cs-v"${on && !value.startsWith("No ") ? "" : ` data-off="yes"`}><b>${escapeHtml(value)}</b><span>${escapeHtml(text)}</span></p>`).join("")}`;
  $(".sw", root).addEventListener("click", () => switchCompetitive(!on, onSession));

  // The countdown goes on while the page is open
  window.clearTimeout(countdown);
  if (wait) countdown = window.setTimeout(() => drawCompetitive(onSession), 60_000);
}

async function switchCompetitive(on, onSession) {
  const days = state.settingsAccount.competitive_cooldown_days || 7;
  const sure = await openConfirm({
    title: on ? "Switch on Competitive mode?" : "Switch off Competitive mode?",
    lines: on
      ? ["Other players see your Elo and your rank.", `You can't switch it back off for ${days} days.`]
      : ["Your Elo and your rank are hidden.", `You can't switch it back on for ${days} days.`],
    confirmLabel: on ? "Switch on" : "Switch off",
  });
  if (!sure) return;
  const button = $("#competitiveSetting .sw");
  if (button) button.style.pointerEvents = "none";
  try {
    const answer = await request("/web/account/competitive", { method: "PUT", body: JSON.stringify({ is_competitive: on }) });
    invalidateData();
    if (answer.me) {
      if (onSession) onSession(answer.me);
      state.settingsAccount = answer.me.user;
    }
  } catch (err) {
    toast(err.message, "error");
  }
  drawCompetitive(onSession);
}

/* ---------------------------------------------------------------- Password */

function passwordField({ id, label, rule = "", autocomplete }) {
  return `<label class="fld"><span class="fld-l"><b>${label}</b>${rule ? `<small>${rule}</small>` : ""}</span><span class="fld-b"><input id="${id}" type="password" autocomplete="${autocomplete}" /><button class="fld-eye" type="button" data-toggle-pw="${id}" aria-label="Show password" aria-pressed="false">${ICONS.eye}</button></span><span class="fld-e hidden" role="alert">${ICONS.warn}<small></small></span></label>`;
}

function passwordSetting() {
  return `<form id="passwordForm" class="pw" novalidate>
    <h2>Password</h2>
    <input type="text" name="username" autocomplete="username" value="${escapeHtml(state.settingsAccount.username || "")}" class="hidden" />
    ${passwordField({ id: "currentPassword", label: "Current password", autocomplete: "current-password" })}
    ${passwordField({ id: "newPassword", label: "New password", rule: `${SHORTEST_PASSWORD} characters or more`, autocomplete: "new-password" })}
    <div class="pw-b"><button class="btn" type="submit" data-tone="secondary" disabled><span>Change password</span></button><p class="pw-ok hidden" role="status">${ICONS.check}Password changed</p></div>
  </form>`;
}

function bindPassword(form) {
  const current = $("#currentPassword", form);
  const next = $("#newPassword", form);
  const submit = $("button[type=submit]", form);
  const done = $(".pw-ok", form);

  const showError = (input, text) => {
    const line = $(".fld-e", input.closest(".fld"));
    $("small", line).textContent = text;
    line.classList.toggle("hidden", !text);
    input.setAttribute("aria-invalid", String(Boolean(text)));
  };
  const showDone = (yes) => {
    done.classList.toggle("hidden", !yes);
    submit.classList.toggle("hidden", yes);
  };

  form.addEventListener("input", (event) => {
    showDone(false);
    showError(event.target, "");
    submit.disabled = !current.value || next.value.length < SHORTEST_PASSWORD;
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (submit.disabled) return;
    setBusy(submit, true, "Changing…");
    try {
      await request("/web/account/password", { method: "PUT", body: JSON.stringify({ current_password: current.value, new_password: next.value }) });
      setBusy(submit, false);
      form.reset();
      submit.disabled = true;
      showDone(true);
    } catch (err) {
      setBusy(submit, false);
      if (/current password/i.test(err.message)) {
        showError(current, "Wrong password. Forgot it? Ask an admin.");
        current.focus();
      } else showError(next, err.message);
    }
  });
}
