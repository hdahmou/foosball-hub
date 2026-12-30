import unittest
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
