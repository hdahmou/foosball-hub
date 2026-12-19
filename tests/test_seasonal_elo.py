import unittest
from datetime import date
from unittest.mock import Mock, call, patch

from app.modules.games.repository import Repository as GameRepository
from app.modules.seasons.errors import ValidationError
from app.modules.seasons.repository import Repository as SeasonRepository
from app.modules.seasons.service import Service as SeasonService


class SeasonalEloTests(unittest.TestCase):
    def test_games_and_seasons_take_the_same_transaction_lock(self):
        for repository_type in (GameRepository, SeasonRepository):
            with self.subTest(repository=repository_type):
                conn = Mock()
                with repository_type(conn=conn) as repository:
                    repository.acquire_advisory_lock()

                cursor = conn.cursor.return_value
                cursor.execute.assert_called_once_with("SELECT pg_advisory_xact_lock(%s)", (42,))
                cursor.close.assert_called_once_with()

    def test_invalid_season_rolls_back_locked_transaction(self):
        service = SeasonService.__new__(SeasonService)
        service.repository = Mock(spec=SeasonRepository)
        start = date(2026, 5, 1)
        service.repository.get_latest_season.return_value = {"start_date": start}

        with self.assertRaises(ValidationError):
            service.create_season(start)

        self.assertEqual(
            service.repository.method_calls,
            [call.acquire_advisory_lock(), call.get_latest_season(), call.rollback()],
        )

    def test_elo_update_uses_one_statement_even_above_default_page_size(self):
        conn = Mock()
        scores = {key: 1000.5 + key for key in range(1, 102)}
        with SeasonRepository(conn=conn) as repository, patch("psycopg2.extras.execute_values") as execute:
            repository.update_player_game_elo_scores(scores)

        execute.assert_called_once()
        cursor, sql, rows = execute.call_args.args
        self.assertIs(cursor, conn.cursor.return_value)
        self.assertEqual(
            " ".join(sql.split()),
            "UPDATE player_game AS pg SET elo_score = v.elo_score "
            "FROM (VALUES %s) AS v(id, elo_score) WHERE pg.id = v.id",
        )
        self.assertEqual(list(rows), list(scores.items()))
        self.assertEqual(execute.call_args.kwargs["page_size"], len(scores))
        cursor.close.assert_called_once_with()

    def test_empty_elo_update_skips_database(self):
        conn = Mock()
        with SeasonRepository(conn=conn) as repository, patch("psycopg2.extras.execute_values") as execute:
            repository.update_player_game_elo_scores({})

        conn.cursor.assert_not_called()
        execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
