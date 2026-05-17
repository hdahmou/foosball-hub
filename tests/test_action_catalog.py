import unittest

from app.modules.games.action_catalog import ActionCatalog, ActionType
from app.web_ui.router import action_types


class ActionCatalogTests(unittest.TestCase):
    def test_gamelle_lob_web_payload_uses_db_impact(self):
        catalog = ActionCatalog(
            [
                ActionType(id=6, name="gamelle_lob", actor_impact=1, other_impact=-2),
            ]
        )

        payload = catalog.to_web_payload()

        self.assertEqual(
            payload["action_types"][0],
            {
                "id": 6,
                "name": "gamelle_lob",
                "label": "Gamelle lob",
                "short": "+1 / -2 other",
                "detail": "Score impact +1 / -2 other",
                "actor": 1,
                "other": -2,
                "is_scoring": True,
            },
        )

    def test_action_types_route_returns_cached_catalog_payload(self):
        catalog = ActionCatalog(
            [
                ActionType(id=2, name="goal", actor_impact=1, other_impact=0),
            ]
        )

        self.assertEqual(action_types(catalog), catalog.to_web_payload())


if __name__ == "__main__":
    unittest.main()
