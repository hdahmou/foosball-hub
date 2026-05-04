import unittest

from app.modules.games.encoder import STRICT_GAME_TYPE_ID, validate_live_actions
from app.modules.games.errors import InvalidMessageError


class LiveActionValidationTests(unittest.TestCase):
    def test_free_and_strict_games_require_side_to_reach_ten(self):
        for game_type in (0, STRICT_GAME_TYPE_ID):
            with self.subTest(game_type=game_type):
                with self.assertRaisesRegex(
                    InvalidMessageError,
                    "at least 10",
                ):
                    validate_live_actions(game_type=game_type, actions=_goal_actions(red=9, blue=8))

    def test_free_and_strict_games_reject_draws(self):
        for game_type in (0, STRICT_GAME_TYPE_ID):
            with self.subTest(game_type=game_type):
                with self.assertRaisesRegex(
                    InvalidMessageError,
                    "draw",
                ):
                    validate_live_actions(game_type=game_type, actions=_goal_actions(red=10, blue=10))

    def test_free_and_strict_games_accept_winning_scores_at_or_above_ten(self):
        for game_type in (0, STRICT_GAME_TYPE_ID):
            for red, blue in ((10, 9), (11, 10), (8, 10)):
                with self.subTest(game_type=game_type, red=red, blue=blue):
                    validate_live_actions(game_type=game_type, actions=_goal_actions(red=red, blue=blue))

    def test_strict_game_allows_actions_after_reaching_ten(self):
        actions = _goal_actions(red=10, blue=1)

        validate_live_actions(game_type=STRICT_GAME_TYPE_ID, actions=actions)


def _goal_actions(*, red: int, blue: int) -> list[dict[str, object]]:
    actions = []
    offset = 1
    for side, count in (("red", red), ("blue", blue)):
        for _ in range(count):
            actions.append(
                {
                    "name": "goal",
                    "side": side,
                    "position": "attack",
                    "offset_time": offset,
                }
            )
            offset += 1
    return actions


if __name__ == "__main__":
    unittest.main()
