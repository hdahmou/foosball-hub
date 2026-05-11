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
        self.assertIn('/assets/app.js?v=portrait-landscape-fullscreen-20260511', index_html)
        self.assertIn('./js/main.js?v=portrait-landscape-fullscreen-20260511', app_js)
        self.assertIn('./router.js?v=pagination-rank-list-20260511', main_js)
        self.assertIn(".math-display", styles_css)

    def test_elo_page_explains_formula_facts(self):
        index_html = (ROOT / "app" / "web" / "index.html").read_text()
        compact_html = " ".join(index_html.split())

        for text in (
            "Competitive players start around <code>1000</code>",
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


if __name__ == "__main__":
    unittest.main()
