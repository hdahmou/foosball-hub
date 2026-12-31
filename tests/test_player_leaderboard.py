import unittest
from datetime import UTC, datetime
from unittest.mock import Mock, patch

from app.modules.players.repository import Repository
from app.modules.players.service import Service
from app.web_ui.router import balance_teams
from app.web_ui.schemas import BalanceRequest


class PlayerLeaderboardTests(unittest.TestCase):
    def test_profile_and_session_show_the_same_start_before_playing(self):
        service = Service.__new__(Service)
        repository = service.repository = Mock(spec=Repository)
        repository.get_season_for_date.return_value = {"id": 7}
        repository.list_seasons.return_value = [{"id": 8}, {"id": 7}, {"id": 6}, {"id": 2}]
        alice = {"id": 1, "username": "Alice", "is_competitive": True}
        repository.get_player_profile_meta.return_value = alice
        repository.get_players_elo.return_value = [{"player_id": 2, "username": "Bob", "elo_score": 1189.0}]
        repository.get_latest_elos.return_value = {}
        repository.get_peak_elos.return_value = {1: 1370}
        repository.list_player_profile_rows.return_value = []
        repository.list_player_profile_swap_rows.return_value = []
        repository.list_player_goal_counts.return_value = {}

        profile = service.get_player_profile(1)

        self.assertEqual(
            profile["ranking"],
            {
                "rank": None,
                "ranked_player_count": 1,
                "elo": 1195,
                "starting_elo": 1195.0,
                "peak_elo": 1195,
                "elo_history": [1195],
                "elo_series": [],
            },
        )
        self.assertEqual(service.get_player_current_elo(1), 1195)
        repository.get_peak_elos.assert_called_with(6, [1])
        repository.get_latest_season.assert_not_called()

    def test_profile_without_elo_is_the_same_as_for_a_non_competitive_player(self):
        def profile(is_competitive, **options):
            service = Service.__new__(Service)
            repository = service.repository = Mock(spec=Repository)
            repository.get_season_for_date.return_value = {"id": 7}
            repository.list_seasons.return_value = [{"id": 7}]
            repository.get_player_profile_meta.return_value = {
                "id": 1, "username": "Alice", "is_competitive": is_competitive,
            }
            repository.get_players_elo.return_value = [{"player_id": 1, "username": "Alice", "elo_score": 1189.0}]
            repository.get_latest_elos.return_value = {1: 1189.0}
            repository.get_peak_elos.return_value = {}
            repository.list_player_profile_rows.return_value = [
                {
                    "game_id": 5, "start_time": datetime(2026, 12, 22, 11, 20, tzinfo=UTC), "game_type": "free",
                    "duration_seconds": 300, "side": "red", "initial_position": "attack", "elo_score": 1189.0,
                    "player_score": 10, "opponent_score": 5, "teammate_id": 2, "teammate_username": "Bob",
                    "teammate_is_active": True, "opponent_id": opponent, "opponent_username": f"P{opponent}",
                    "opponent_is_active": True,
                }
                for opponent in (3, 4)
            ]
            repository.list_player_profile_swap_rows.return_value = []
            repository.list_player_goal_counts.return_value = {5: 4}
            return service.get_player_profile(1, **options)

        hidden = profile(True, show_elo=False)
        self.assertEqual(hidden, profile(False))
        self.assertEqual(hidden["record"], {"wins": 1, "losses": 0})
        self.assertIsNone(hidden["ranking"]["elo"])
        self.assertEqual(profile(True)["ranking"]["elo"], 1189.0)

    def test_explicit_leaderboard_uses_requested_season(self):
        service = Service.__new__(Service)
        repository = service.repository = Mock(spec=Repository)
        repository.get_season_by_id.return_value = {"id": 2}

        service.get_players_elo(season_id=2)

        repository.get_season_by_id.assert_called_once_with(2)
        repository.get_players_elo.assert_called_once_with(2)
        repository.get_season_for_date.assert_not_called()

    def test_balancing_uses_inherited_ratings_only_for_competitive_players(self):
        with patch("app.web_ui.router.PlayerService") as service:
            players = service.return_value.__enter__.return_value
            players.get_players.return_value = [
                {"id": pid, "username": str(pid), "is_competitive": pid != 4} for pid in range(1, 5)
            ]
            players.get_current_elos.return_value = {1: 1195, 2: 1100, 3: 1095}
            split = balance_teams(BalanceRequest(player_ids=[1, 2, 3, 4]), db_pool=Mock())
        players.get_current_elos.assert_called_once_with([1, 2, 3])
        self.assertEqual(split["difference"], 0)
        self.assertEqual([p["elo_score"] for p in split["red_team"]], [1195, 1000])

    def test_repository_leaderboard_requires_game_in_selected_season(self):
        repository = Repository.__new__(Repository)
        cursor = _RecordingCursor()
        repository.dict_cursor = lambda: cursor

        repository.get_players_elo(4)

        sql = _compact_sql(cursor.calls[0][0])
        self.assertIn("JOIN latest_games lg ON p.id = lg.fk_player", sql)
        self.assertNotIn("LEFT JOIN latest_games", sql)
        self.assertNotIn("COALESCE(lg.elo_score, 1000) AS elo_score", sql)
        self.assertEqual(cursor.calls[0][1], (4,))
        self.assertTrue(cursor.closed)


class _RecordingCursor:
    def __init__(self):
        self.calls = []
        self.closed = False

    def execute(self, statement, params=None):
        self.calls.append((statement, params))

    def fetchall(self):
        return []

    def close(self):
        self.closed = True


def _compact_sql(statement):
    return " ".join(statement.split())


if __name__ == "__main__":
    unittest.main()
