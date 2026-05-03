import unittest

from app.modules.players.repository import Repository


class PlayerLeaderboardTests(unittest.TestCase):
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
