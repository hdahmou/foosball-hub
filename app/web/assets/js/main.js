import { loadActionTypes } from "./actions.js";
import { $, closeModal } from "./dom.js";
import { closeGameModal, openGameModal } from "./game-modal.js";
import { initPlayerCards } from "./player-card.js";
import { setRecordLoginHandler } from "./record.js";
import { navigate, refreshCurrentPage, renderRoute, routeFromLocation } from "./router.js";
import {
  closeAccountMenu,
  handleLoginSubmit,
  handleSetupSubmit,
  handleSignOut,
  openAskAccount,
  openLogin,
  resetLoginModal,
} from "./session.js";
import { invalidateStatsCaches, state } from "./state.js";
import { initializeTelemetry } from "./telemetry.js";
import { toast } from "./ui.js";

const SITE_MAP_TARGET = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";

function bindGlobalEvents() {
  setRecordLoginHandler(openLogin);

  // SPA navigation links & global actions
  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-site-map-trigger]")) {
      window.open(SITE_MAP_TARGET, "_blank", "noopener,noreferrer");
      return;
    }

    const routeLink = event.target.closest("a[data-route]");
    if (routeLink && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
      event.preventDefault();
      navigate(routeLink.getAttribute("data-route") || "/");
      return;
    }

    const openGameBtn = event.target.closest("[data-open-game]");
    if (openGameBtn) {
      const gid = Number(openGameBtn.getAttribute("data-open-game"));
      if (gid) openGameModal(gid);
      return;
    }

    const pwEyeBtn = event.target.closest("[data-toggle-pw]");
    if (pwEyeBtn) {
      const targetId = pwEyeBtn.getAttribute("data-toggle-pw");
      const input = targetId ? document.getElementById(targetId) : null;
      if (input) {
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        pwEyeBtn.setAttribute("aria-label", show ? "Hide password" : "Show password");
        pwEyeBtn.setAttribute("aria-pressed", String(show));
      }
      return;
    }

    const closeModalBtn = event.target.closest("[data-close-modal]");
    if (closeModalBtn) {
      const id = closeModalBtn.getAttribute("data-close-modal");
      if (id) closeModal(document.getElementById(id));
      return;
    }

    // Close account dropdown when clicking outside
    if (!event.target.closest("#accountMenuWrap")) {
      closeAccountMenu();
    }
  });

  document.addEventListener("app:dismiss-popovers", () => {
    closeAccountMenu();
  });

  // Reset login form & remask password whenever the login dialog closes
  $("#loginModal")?.addEventListener("modal:close", resetLoginModal);

  // Backdrop click closes modals
  ["loginModal", "askAccountModal"].forEach((id) => {
    const modal = document.getElementById(id);
    modal?.addEventListener("click", (event) => {
      if (event.target === modal) closeModal(modal);
    });
  });
  $("#gameDetailModal")?.addEventListener("click", (event) => {
    if (event.target === event.currentTarget) closeGameModal();
  });

  // Header auth & menu
  $("#headerSignInBtn")?.addEventListener("click", openLogin);
  $("#askAccountBtn")?.addEventListener("click", openAskAccount);
  $("#accountMenuBtn")?.addEventListener("click", (event) => {
    event.stopPropagation();
    const dropdown = $("#accountDropdown");
    const btn = $("#accountMenuBtn");
    const willOpen = dropdown?.classList.contains("hidden");
    dropdown?.classList.toggle("hidden", !willOpen);
    btn?.setAttribute("aria-expanded", String(Boolean(willOpen)));
  });

  $("#loginForm")?.addEventListener("submit", (event) =>
    handleLoginSubmit(event, { onAfterAuth: refreshCurrentPage })
  );
  $("#setupForm")?.addEventListener("submit", (event) =>
    handleSetupSubmit(event, {
      onAfterSetup: () => {
        toast("Admin account created.", "info", 2600);
        return navigate("/admin/seasons");
      },
    })
  );
  $("#menuSignOutBtn")?.addEventListener("click", () =>
    handleSignOut({ onAfterSignOut: () => navigate("/") })
  );

  // Season selector in Stats subnav
  $("#statsSeasonSelect")?.addEventListener("change", (event) => {
    state.selectedStatsSeasonId = event.target.value || "";
    invalidateStatsCaches();
    renderRoute(state.route, { force: true });
  });

  window.addEventListener("popstate", () => {
    renderRoute(routeFromLocation());
  });
}

export async function init() {
  bindGlobalEvents();
  initPlayerCards();
  initializeTelemetry();
  await loadActionTypes().catch(() => {});
  await renderRoute(routeFromLocation(), { force: true });
}
