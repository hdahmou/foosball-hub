import unittest

from app.modules.games.action_catalog import ActionCatalog, ActionType
from app.modules.games.encoder import STRICT_GAME_TYPE_ID
from app.modules.games.errors import InvalidMessageError


class LiveActionValidationTests(unittest.TestCase):
    def setUp(self):
        self.catalog = _test_catalog()

    def test_free_and_strict_games_require_side_to_reach_ten(self):
        for game_type in (0, STRICT_GAME_TYPE_ID):
            with self.subTest(game_type=game_type):
                with self.assertRaisesRegex(
                    InvalidMessageError,
                    "at least 10",
                ):
                    self.catalog.validate_live_actions(game_type=game_type, actions=_goal_actions(red=9, blue=8))

    def test_free_and_strict_games_reject_draws(self):
        for game_type in (0, STRICT_GAME_TYPE_ID):
            with self.subTest(game_type=game_type):
                with self.assertRaisesRegex(
                    InvalidMessageError,
                    "draw",
                ):
                    self.catalog.validate_live_actions(game_type=game_type, actions=_goal_actions(red=10, blue=10))

    def test_free_and_strict_games_accept_winning_scores_at_or_above_ten(self):
        for game_type in (0, STRICT_GAME_TYPE_ID):
            for red, blue in ((10, 9), (11, 10), (8, 10)):
                with self.subTest(game_type=game_type, red=red, blue=blue):
                    self.catalog.validate_live_actions(game_type=game_type, actions=_goal_actions(red=red, blue=blue))

    def test_strict_game_allows_actions_after_reaching_ten(self):
        actions = _goal_actions(red=10, blue=1)

        self.catalog.validate_live_actions(game_type=STRICT_GAME_TYPE_ID, actions=actions)

    def test_gamelle_lob_uses_catalog_impact(self):
        actions = [
            {"name": "gamelle_lob", "side": "red", "position": "attack", "offset_time": 1},
            *_goal_actions(red=9, blue=0, offset_start=2),
        ]

        self.catalog.validate_live_actions(game_type=0, actions=actions)


def _goal_actions(*, red: int, blue: int, offset_start: int = 1) -> list[dict[str, object]]:
    actions = []
    offset = offset_start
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


def _test_catalog():
    return ActionCatalog(
        [
            ActionType(id=2, name="goal", actor_impact=1, other_impact=0),
            ActionType(id=3, name="gamelle", actor_impact=0, other_impact=-1),
            ActionType(id=4, name="lob_goal", actor_impact=2, other_impact=0),
            ActionType(id=5, name="lob_gamelle", actor_impact=2, other_impact=-1),
            ActionType(id=6, name="gamelle_lob", actor_impact=1, other_impact=-2),
            ActionType(id=7, name="suicide_goal", actor_impact=0, other_impact=1),
            ActionType(id=8, name="swap_players", actor_impact=0, other_impact=0),
        ]
    )


if __name__ == "__main__":
    unittest.main()
