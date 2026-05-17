import unittest
from pydantic import ValidationError

from app.modules.games.action_catalog import ActionCatalog, ActionType
from app.modules.games.errors import InvalidMessageError
from app.web_ui.router import StandardGameRequest, _standard_game_to_live_game


class WebStandardGameFormatTests(unittest.TestCase):
    def test_standard_game_request_maps_to_internal_live_shape(self):
        request = StandardGameRequest(
            started_at="2026-05-01T20:15:00Z",
            game_type="strict",
            duration_seconds=642,
            teams={
                "red": {"attack": 12, "defense": 7},
                "blue": {"attack": 3, "defense": 9},
            },
            actions=[
                {"type": "goal", "side": "red", "position": "attack", "player_id": 12, "offset_seconds": 34},
                {"type": "swap_players", "side": "blue", "offset_seconds": 211},
            ],
        )

        live = _standard_game_to_live_game(request)

        self.assertEqual(live.red_attack_id, 12)
        self.assertEqual(live.red_defense_id, 7)
        self.assertEqual(live.blue_attack_id, 3)
        self.assertEqual(live.blue_defense_id, 9)
        self.assertEqual(live.game_type, 1)
        self.assertEqual(live.actions[0].name, "goal")
        self.assertEqual(live.actions[0].offset_time, 34)
        self.assertEqual(live.actions[1].name, "swap_players")
        self.assertIsNone(live.actions[1].position)

    def test_standard_scoring_action_requires_position(self):
        request = StandardGameRequest(
            game_type="free",
            duration_seconds=60,
            teams={
                "red": {"attack": 1, "defense": 2},
                "blue": {"attack": 3, "defense": 4},
            },
            actions=[{"type": "goal", "side": "red", "offset_seconds": 10}],
        )
        live = _standard_game_to_live_game(request)
        catalog = ActionCatalog([ActionType(id=2, name="goal", actor_impact=1, other_impact=0)])

        with self.assertRaisesRegex(InvalidMessageError, "Scoring actions require a position"):
            catalog.validate_live_actions(
                game_type=live.game_type,
                actions=[action.model_dump() for action in live.actions],
            )

    def test_standard_game_request_requires_four_unique_players(self):
        with self.assertRaises(ValidationError):
            StandardGameRequest(
                game_type="free",
                duration_seconds=60,
                teams={
                    "red": {"attack": 1, "defense": 2},
                    "blue": {"attack": 3, "defense": 1},
                },
                actions=[{"type": "goal", "side": "red", "position": "attack", "offset_seconds": 10}],
            )


if __name__ == "__main__":
    unittest.main()
