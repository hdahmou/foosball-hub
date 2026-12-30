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
        self.assertIn('href="/elo" data-route="/elo">How Elo works</a>', index_html)
        self.assertIn('https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml.js', index_html)
        self.assertIn('if (route === "/elo")', router_js)
        self.assertIn('const page = $("#eloPage");', router_js)
        self.assertIn('page?.classList.remove("hidden");', router_js)
        self.assertIn('typesetMath(page);', router_js)
        self.assertIn('finalizeRoute("How Elo works")', router_js)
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
            "\\text{change} = 20 \\times (\\text{result} - P(\\text{win})) \\times \\text{margin multiplier} + \\text{beginner bonus}",
            "score gap is capped at <code>13</code>",
            "players below <code>1050</code> cannot lose Elo",
            "<code>+10</code> up to <code>1050</code>",
            "<code>+5</code> above <code>1050</code>",
            "<code>+3</code> above <code>1100</code>",
            "<code>+0</code> above <code>1200</code>",
            "recalculate rankings in chronological order",
        ):
            self.assertIn(text, compact_html)

    def test_terms_of_use_keep_all_their_sections(self):
        index_html = (ROOT / "app" / "web" / "index.html").read_text()
        terms = index_html[index_html.index('id="termsPage"'):]

        self.assertEqual(
            re.findall(r"<h2>(.*?)</h2>", terms)[:10],
            [
                "1. Service Overview",
                "2. Acceptance and Eligibility",
                "3. User Responsibilities",
                "4. Administration and Moderation",
                "5. Availability, Accuracy, and Liability",
                "6. Intellectual Property",
                "7. Personal Data",
                "8. Changes to the Service or Terms",
                "9. Governing Law",
                "10. Contact",
            ],
        )


class WebRedesignedUiTests(unittest.TestCase):
    def test_record_quit_asks_before_dropping_the_game(self):
        index_html = (ROOT / "app" / "web" / "index.html").read_text()
        record_js = (ROOT / "app" / "web" / "assets" / "js" / "record.js").read_text()
        styles_css = (ROOT / "app" / "web" / "assets" / "styles.css").read_text()

        self.assertIn('id="confirmModal"', index_html)
        self.assertIn('data-quit-game', record_js)
        self.assertIn('data-do="quit"', record_js)
        self.assertIn('Quit without saving', record_js)
        self.assertIn('.modal-actions', styles_css)

    def test_record_prompts_to_save_at_target_and_reverses_sides_on_save(self):
        record_js = (ROOT / "app" / "web" / "assets" / "js" / "record.js").read_text()

        self.assertIn("Math.max(prevScores.blue, prevScores.red) < STRICT_TARGET", record_js)
        self.assertIn("Math.max(nextScores.blue, nextScores.red) >= STRICT_TARGET", record_js)
        self.assertIn("Keep playing", record_js)
        self.assertIn("state.recordSetup.blue_attack = game.initial.red_attack;", record_js)
        self.assertIn("state.recordSetup.red_attack = game.initial.blue_attack;", record_js)

    def test_record_supports_auto_switch_and_trims_trailing_swaps(self):
        record_js = (ROOT / "app" / "web" / "assets" / "js" / "record.js").read_text()

        self.assertIn("if (scored && game.autoSwap?.[side])", record_js)
        self.assertIn('while (active.length && active[active.length - 1].name === "swap_players") active.pop();', record_js)

    def test_doop_tokens_and_responsive_pages_are_wired(self):
        index_html = (ROOT / "app" / "web" / "index.html").read_text()
        styles_css = (ROOT / "app" / "web" / "assets" / "styles.css").read_text()
        router_js = (ROOT / "app" / "web" / "assets" / "js" / "router.js").read_text()

        for token in ("--color-ground", "--color-accent", "--color-team-blue", "--color-team-red", "--color-win", "--color-loss"):
            self.assertIn(token, styles_css)

        for route in ("/stats/ranking", "/stats/duos", "/stats/me", 'data-route="/games"', "/admin/players", "/admin/seasons", "/admin/games", "data-site-map-trigger"):
            self.assertIn(route, index_html)

        for handler in ("loadRanking", "loadDuos", "loadGames", "loadProfile", "loadHome", "loadRecord", "loadSettings", "loadAdmin"):
            self.assertIn(handler, router_js)

    def test_vite_build_pipeline_replaces_manual_cache_busting(self):
        package = json.loads((ROOT / "package.json").read_text())
        vite_config = (ROOT / "vite.config.mjs").read_text()
        dockerfile = (ROOT / "docker" / "Dockerfile").read_text()
        web_sources = [
            ROOT / "app" / "web" / "index.html",
            ROOT / "app" / "web" / "assets" / "app.js",
            *sorted((ROOT / "app" / "web" / "assets" / "js").glob("*.js")),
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


if __name__ == "__main__":
    unittest.main()
