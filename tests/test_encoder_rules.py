import unittest

from app.modules.games.encoder import STRICT_GAME_TYPE_ID, validate_live_actions
from app.modules.games.errors import InvalidMessageError


class LiveActionValidationTests(unittest.TestCase):
    def test_free_game_allows_negative_scores(self):
        validate_live_actions(
            game_type=0,
            actions=[
                {"name": "gamelle", "side": "red", "position": "attack", "offset_time": 1},
            ],
        )

    def test_strict_game_allows_overshoot_to_complete(self):
        actions = [
            {"name": "goal", "side": "red", "position": "attack", "offset_time": second}
            for second in range(1, 10)
        ]
        actions.append(
            {"name": "lob_goal", "side": "red", "position": "attack", "offset_time": 10}
        )

        validate_live_actions(game_type=STRICT_GAME_TYPE_ID, actions=actions)

    def test_strict_game_rejects_actions_after_reaching_target(self):
        actions = [
            {"name": "lob_goal", "side": "red", "position": "attack", "offset_time": second}
            for second in range(1, 6)
        ]
        actions.append(
            {"name": "goal", "side": "red", "position": "attack", "offset_time": 6}
        )

        with self.assertRaisesRegex(
            InvalidMessageError,
            "Strict games stop immediately",
        ):
            validate_live_actions(game_type=STRICT_GAME_TYPE_ID, actions=actions)


if __name__ == "__main__":
    unittest.main()
