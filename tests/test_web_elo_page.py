import json
import re
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class WebEloPageTests(unittest.TestCase):
    def test_elo_page_is_wired_into_static_app(self):
        main_py = (ROOT / "app" / "main.py").read_text()
        index_html = (ROOT / "app" / "web" / "index.html").read_text()
        app_js = (ROOT / "app" / "web" / "assets" / "app.js").read_text()
        styles_css = (ROOT / "app" / "web" / "assets" / "styles.css").read_text()
        main_js = (ROOT / "app" / "web" / "assets" / "js" / "main.js").read_text()
        router_js = (ROOT / "app" / "web" / "assets" / "js" / "router.js").read_text()

        self.assertIn('@app.get("/elo", include_in_schema=False)', main_py)
        self.assertIn('<section id="eloPage" class="page-view hidden">', index_html)
        self.assertIn('<a href="/elo" data-route="/elo">How ELO works</a>', index_html)
        self.assertIn('https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml.js', index_html)
        self.assertIn('if (route === "/elo")', router_js)
        self.assertIn('const page = $("#eloPage");', router_js)
        self.assertIn('page?.classList.remove("hidden");', router_js)
        self.assertIn('typesetMath(page);', router_js)
        self.assertIn('finalizeRoute("How ELO works")', router_js)
        self.assertIn('<link rel="stylesheet" href="/assets/styles.css" />', index_html)
        self.assertIn('<script src="/assets/app.js" type="module"></script>', index_html)
        self.assertIn('import { init } from "./js/main.js";', app_js)
        self.assertIn('from "./router.js";', main_js)
        self.assertIn(".math-display", styles_css)
        self.assertIn("WEB_DIST_DIR", main_py)
        self.assertIn("WEB_SERVE_DIR", main_py)
        self.assertIn("WEB_INDEX_FILE", main_py)

    def test_elo_page_explains_formula_facts(self):
        index_html = (ROOT / "app" / "web" / "index.html").read_text()
        compact_html = " ".join(index_html.split())

        for text in (
            "New players start at <code>1000</code>",
            "From Season 3 onward",
            "Silver and Gold at <code>1195</code>",
            "P(\\text{win}) = \\frac{1}{1 + 10^{-\\Delta / 400}}",
            "\\text{change} = 20 \\times (\\text{result} - P(\\text{win}))",
            "score gap is capped at <code>13</code>",
            "players below <code>1050</code>",
            "<code>+10</code> up to <code>1050</code>",
            "<code>+5</code> above",
            "<code>+3</code> above <code>1100</code>",
            "<code>+0</code> above",
            "recalculate rankings in chronological order",
        ):
            self.assertIn(text, compact_html)


class WebRecordPageTests(unittest.TestCase):
    def test_cancel_game_requires_confirmation_modal(self):
        index_html = (ROOT / "app" / "web" / "index.html").read_text()
        main_js = (ROOT / "app" / "web" / "assets" / "js" / "main.js").read_text()
        record_js = (ROOT / "app" / "web" / "assets" / "js" / "record.js").read_text()
        styles_css = (ROOT / "app" / "web" / "assets" / "styles.css").read_text()

        self.assertIn('id="cancelGameModal"', index_html)
        self.assertIn('aria-describedby="cancelGameSummary"', index_html)
        self.assertIn('id="keepRecordingButton"', index_html)
        self.assertIn('id="confirmCancelGameButton"', index_html)
        self.assertIn('$("#cancelGameButton")?.addEventListener("click", openCancelGameConfirmation);', main_js)
        self.assertIn('if (confirmCancelGame()) exitRecorderFullscreen();', main_js)
        self.assertIn('export function openCancelGameConfirmation()', record_js)
        self.assertIn('export function confirmCancelGame()', record_js)
        self.assertIn('.modal-actions', styles_css)

    def test_record_page_prompts_to_save_when_target_is_reached(self):
        index_html = (ROOT / "app" / "web" / "index.html").read_text()
        main_js = (ROOT / "app" / "web" / "assets" / "js" / "main.js").read_text()
        record_js = (ROOT / "app" / "web" / "assets" / "js" / "record.js").read_text()

        self.assertIn('id="saveGamePromptModal"', index_html)
        self.assertIn('aria-describedby="saveGamePromptSummary"', index_html)
        self.assertIn('id="keepScoringButton"', index_html)
        self.assertIn('id="confirmSaveGameButton"', index_html)
        self.assertIn("function shouldPromptToSave(game, previousScores, nextScores)", record_js)
        self.assertIn("previousHighScore < STRICT_TARGET", record_js)
        self.assertIn("nextHighScore >= STRICT_TARGET", record_js)
        self.assertIn("game.savePromptShown = true;", record_js)
        self.assertIn("openSaveGamePrompt();", record_js)
        self.assertIn('$("#saveGamePromptModal")?.addEventListener("click"', main_js)
        self.assertIn('$("#keepScoringButton")?.addEventListener("click", closeSaveGamePrompt);', main_js)
        self.assertIn('$("#confirmSaveGameButton")?.addEventListener("click", async () => {', main_js)

    def test_successful_save_reverses_setup_colors_by_default(self):
        record_js = (ROOT / "app" / "web" / "assets" / "js" / "record.js").read_text()

        self.assertIn("function reverseSetupTeamColorsAfterSave()", record_js)
        self.assertIn('setSetupValue("red_attack", ids.blue_attack);', record_js)
        self.assertIn('setSetupValue("red_defense", ids.blue_defense);', record_js)
        self.assertIn('setSetupValue("blue_attack", ids.red_attack);', record_js)
        self.assertIn('setSetupValue("blue_defense", ids.red_defense);', record_js)
        self.assertIn("reverseSetupTeamColorsAfterSave();", record_js)

    def test_record_page_supports_auto_switch_after_points(self):
        index_html = (ROOT / "app" / "web" / "index.html").read_text()
        main_js = (ROOT / "app" / "web" / "assets" / "js" / "main.js").read_text()
        record_js = (ROOT / "app" / "web" / "assets" / "js" / "record.js").read_text()
        styles_css = (ROOT / "app" / "web" / "assets" / "styles.css").read_text()

        self.assertIn('id="blueAutoSwapToggle"', index_html)
        self.assertIn('id="redAutoSwapToggle"', index_html)
        self.assertIn("setup-auto-switch-panel", index_html)
        self.assertIn("auto-switch-control blue", index_html)
        self.assertIn('id="swapSettingsPopover"', index_html)
        self.assertIn("bindSwapLongPress();", main_js)
        self.assertIn("openSwapSettings(side);", main_js)
        self.assertIn('event.target.closest("[data-live-auto-swap]")', main_js)
        self.assertIn("toggleAutoSwapAfterPoint(autoSwapToggle.dataset.liveAutoSwap, autoSwapToggle.checked);", main_js)
        self.assertIn("autoSwapAfterPoint: setupAutoSwapSettings()", record_js)
        self.assertIn("appendAutoSwapActions(game, delta, action.offset_time);", record_js)
        self.assertIn('appendSwapAction(game, "red", offset, "auto_after_point")', record_js)
        self.assertIn('appendSwapAction(game, "blue", offset, "auto_after_point")', record_js)
        self.assertIn("function actionsForSave(game)", record_js)
        self.assertIn('while (actions[actions.length - 1]?.name === "swap_players") actions.pop();', record_js)
        self.assertIn("actions: actions.map((action) => ({", record_js)
        self.assertIn("[...game.actions].reverse()", record_js)
        self.assertNotIn("function actionLogEntries", record_js)
        self.assertIn("const removed = game.actions.pop();", record_js)
        self.assertIn('return `${time} · ${action.side} swapped roles`;', record_js)
        self.assertNotIn("auto-switched", record_js)
        self.assertIn("export function toggleAutoSwapAfterPoint", record_js)
        self.assertIn(".setup-auto-switch-panel", styles_css)
        self.assertIn(".auto-switch-chip", styles_css)
        self.assertIn(".swap-toggle-row", styles_css)
        self.assertIn(".swap-settings-popover", styles_css)

    def test_game_detail_scorelines_handle_negative_scores(self):
        utils_js = (ROOT / "app" / "web" / "assets" / "js" / "utils.js").read_text()
        stats_js = (ROOT / "app" / "web" / "assets" / "js" / "stats.js").read_text()

        self.assertIn("function formatScorePair(left, right)", utils_js)
        self.assertIn("return `${left} : ${right}`;", utils_js)
        self.assertIn("formatScorePair(game.red_score, game.blue_score)", stats_js)
        self.assertIn("formatScorePair(game.player_score, game.opponent_score)", stats_js)
        self.assertIn("score_after: formatScorePair(red, blue)", stats_js)
        self.assertIn("${escapeHtml(formatScorePair(redScore, blueScore))}", stats_js)
        self.assertIn('from "./utils.js";', stats_js)

    def test_home_charts_refresh_public_stats(self):
        home_js = (ROOT / "app" / "web" / "assets" / "js" / "home.js").read_text()
        router_js = (ROOT / "app" / "web" / "assets" / "js" / "router.js").read_text()

        self.assertIn("export async function changeHomeChart(direction)", home_js)
        self.assertIn("await loadHomeBootstrap({ force: true, silent: true });", home_js)
        self.assertIn('$("#homePage")?.classList.remove("hidden");', router_js)
        self.assertIn("await loadHomeBootstrap({ force: true });", router_js)

    def test_vite_build_pipeline_replaces_manual_cache_busting(self):
        package = json.loads((ROOT / "package.json").read_text())
        vite_config = (ROOT / "vite.config.mjs").read_text()
        dockerfile = (ROOT / "docker" / "Dockerfile").read_text()
        web_sources = [
            ROOT / "app" / "web" / "index.html",
            ROOT / "app" / "web" / "assets" / "app.js",
            ROOT / "app" / "web" / "assets" / "js" / "main.js",
            ROOT / "app" / "web" / "assets" / "js" / "router.js",
            ROOT / "app" / "web" / "assets" / "js" / "stats.js",
            ROOT / "app" / "web" / "assets" / "js" / "record.js",
            ROOT / "app" / "web" / "assets" / "js" / "home.js",
        ]

        self.assertEqual("npm run build:css && vite build", package["scripts"]["build"])
        self.assertIn("vite --host 0.0.0.0", package["scripts"]["dev"])
        self.assertIn('root: "app/web"', vite_config)
        self.assertIn('outDir: "dist"', vite_config)
        self.assertIn("manifest: true", vite_config)
        self.assertIn("FROM node:24-slim AS web-build", dockerfile)
        self.assertIn("RUN npm run build", dockerfile)
        self.assertIn("COPY --from=web-build /app/app/web/dist ./app/web/dist", dockerfile)
        for source in web_sources:
            self.assertIsNone(re.search(r'["\'](?:\.{1,2}/|/assets/)[^"\']+\?v=', source.read_text()), str(source))

    def test_game_detail_history_snapshots_do_not_use_nested_side_dots(self):
        stats_js = (ROOT / "app" / "web" / "assets" / "js" / "stats.js").read_text()
        styles_input_css = (ROOT / "app" / "web" / "assets" / "styles.input.css").read_text()
        styles_css = (ROOT / "app" / "web" / "assets" / "styles.css").read_text()

        self.assertNotIn("side-swatch", stats_js)
        self.assertNotIn("red-event-list", stats_js)
        self.assertNotIn("blue-event-list", stats_js)
        self.assertNotIn(".red .side-swatch", styles_input_css)
        self.assertNotIn(".blue .side-swatch", styles_input_css)
        self.assertNotIn("side-swatch", styles_css)


if __name__ == "__main__":
    unittest.main()
