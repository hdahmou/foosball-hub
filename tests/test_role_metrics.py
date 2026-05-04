import unittest

from app.modules.games.role_metrics import build_role_usage_by_player_game


class RoleMetricsTests(unittest.TestCase):
    def test_no_swaps_uses_initial_roles_for_full_duration(self):
        usage = build_role_usage_by_player_game(
            players=[
                {"player_game_id": 11, "side": "red", "initial_position": "attack"},
                {"player_game_id": 12, "side": "red", "initial_position": "defense"},
            ],
            actions=[],
            duration_seconds=100,
        )

        self.assertEqual(usage[11]["attack_share"], 1.0)
        self.assertEqual(usage[12]["attack_share"], 0.0)
        self.assertEqual(usage[11]["attack_seconds"], 100.0)
        self.assertEqual(usage[12]["defense_seconds"], 100.0)

    def test_swap_uses_elapsed_time_from_swap_forward(self):
        usage = build_role_usage_by_player_game(
            players=[
                {"player_game_id": 11, "side": "red", "initial_position": "attack"},
                {"player_game_id": 12, "side": "red", "initial_position": "defense"},
            ],
            actions=[{"action_id": 1, "action_type": "swap_players", "side": "red", "offset_time": 30}],
            duration_seconds=100,
        )

        self.assertEqual(usage[11]["attack_share"], 0.3)
        self.assertEqual(usage[12]["attack_share"], 0.7)
        self.assertEqual(usage[11]["attack_seconds"], 30.0)
        self.assertEqual(usage[11]["defense_seconds"], 70.0)

    def test_multiple_actions_at_same_timestamp_add_no_fake_time(self):
        usage = build_role_usage_by_player_game(
            players=[
                {"player_game_id": 11, "side": "red", "initial_position": "attack"},
                {"player_game_id": 12, "side": "red", "initial_position": "defense"},
            ],
            actions=[
                {"action_id": 1, "action_type": "swap_players", "side": "red", "offset_time": 30},
                {"action_id": 2, "action_type": "goal", "side": "red", "offset_time": 30},
                {"action_id": 3, "action_type": "swap_players", "side": "red", "offset_time": 30},
            ],
            duration_seconds=100,
        )

        self.assertEqual(usage[11]["attack_seconds"], 100.0)
        self.assertEqual(usage[11]["defense_seconds"], 0.0)

    def test_zero_duration_is_neutral(self):
        usage = build_role_usage_by_player_game(
            players=[{"player_game_id": 11, "side": "red", "initial_position": "attack"}],
            actions=[],
            duration_seconds=0,
        )

        self.assertEqual(usage[11]["attack_share"], 0.5)
        self.assertEqual(usage[11]["defense_share"], 0.5)
        self.assertEqual(usage[11]["attack_seconds"], 0.0)
        self.assertEqual(usage[11]["defense_seconds"], 0.0)


if __name__ == "__main__":
    unittest.main()
