import unittest
from datetime import date, datetime
from unittest.mock import Mock, call, patch

from app.modules.games.elo import build_updated_elo_scores, compute_new_elo, get_starting_elos, resolve_elos
from app.modules.games.repository import Repository as GameRepository
from app.modules.games.service import Service as GameService
from app.modules.seasons.errors import ValidationError
from app.modules.seasons.repository import Repository as SeasonRepository
from app.modules.seasons.service import Service as SeasonService


class SeasonalEloTests(unittest.TestCase):
    def test_first_two_seasons_always_start_at_1000_regardless_of_ids(self):
        repository = Mock(spec=SeasonRepository)
        repository.list_seasons.return_value = [{"id": 31}, {"id": 18}, {"id": 5}]

        for season_id in (5, 18):
            with self.subTest(season_id=season_id):
                self.assertEqual(get_starting_elos(repository, season_id, [1, 2]), {1: 1000, 2: 1000})
        repository.get_peak_elos.assert_not_called()

    def test_current_scores_skip_previous_season_lookup(self):
        repository = Mock(spec=SeasonRepository)
        repository.get_latest_elos.return_value = {1: 1020.3, 2: 1130.75}

        self.assertEqual(resolve_elos(repository, 31, [1, 2]), {1: 1020.3, 2: 1130.75})
        repository.list_seasons.assert_not_called()
        repository.get_peak_elos.assert_not_called()

    def test_skipped_season_does_not_carry_an_older_peak_forward(self):
        repository = Mock(spec=SeasonRepository)
        repository.list_seasons.return_value = [{"id": 31}, {"id": 18}, {"id": 5}]
        repository.get_peak_elos.return_value = {}

        self.assertEqual(get_starting_elos(repository, 31, [1]), {1: 1000})
        repository.get_peak_elos.assert_called_once_with(18, [1])

    def test_replay_reads_updated_peaks_from_each_preceding_season(self):
        service = GameService.__new__(GameService)
        repository = service.repository = Mock(spec=GameRepository)
        repository.get_game_context.return_value = {"fk_season": 18, "start_time": datetime(2026, 2, 1)}
        repository.list_seasons.return_value = [{"id": 44}, {"id": 31}, {"id": 18}, {"id": 5}]
        starts = {31: datetime(2026, 3, 1), 44: datetime(2026, 4, 1)}
        repository.get_earliest_game_start_time_in_season.side_effect = starts.get
        repository.list_elo_history_rows.side_effect = [
            [], _game_rows(starts[31], red=4, blue=10), _game_rows(starts[44]),
        ]
        repository.get_latest_elos.side_effect = [{}, {}]
        # Each later season has one match, so its saved scores become the next peaks.
        peaks = {1: 1201}
        repository.get_peak_elos.return_value = peaks
        repository.update_player_game_elo_scores.side_effect = peaks.update

        service.delete_game(75)

        # A Silver peak in S2 gives 1195 in S3. Losing that match means a
        # Bronze peak for S3 and therefore a start of 1095 for S4.
        self.assertEqual(peaks[1], compute_new_elo(1095, 1000, 1000, 1000, 10, 4))
        self.assertEqual(repository.get_peak_elos.call_args_list, [
            call(18, [1, 2, 3, 4]), call(31, [1, 2, 3, 4]),
        ])

    def test_replay_uses_pre_match_scores_and_only_fetches_missing_players_peaks(self):
        repository = Mock(spec=SeasonRepository)
        repository.list_seasons.return_value = [{"id": 31}, {"id": 18}, {"id": 5}]
        start = datetime(2026, 5, 1)
        repository.list_elo_history_rows.return_value = _game_rows(start)
        repository.get_latest_elos.return_value = {1: 1073.4}
        repository.get_peak_elos.return_value = {2: 1355, 3: 1170}

        scores = build_updated_elo_scores(repository, 31, start)

        repository.get_latest_elos.assert_called_once_with(31, [1, 2, 3, 4], start)
        repository.get_peak_elos.assert_called_once_with(18, [2, 3, 4])
        self.assertEqual(scores, {
            1: compute_new_elo(1073.4, 1195, 1095, 1000, 10, 4),
            2: compute_new_elo(1195, 1073.4, 1095, 1000, 10, 4),
            3: compute_new_elo(1095, 1000, 1073.4, 1195, 4, 10),
            4: compute_new_elo(1000, 1095, 1073.4, 1195, 4, 10),
        })

    def test_replay_carries_ratings_between_games_when_partners_change(self):
        repository = Mock(spec=SeasonRepository)
        start = datetime(2026, 5, 1)
        first = _game_rows(start)
        second = _game_rows(datetime(2026, 5, 2), red=3, blue=10)
        # A backdated game can have a higher ID than the game that follows it.
        for row in first:
            row["game_id"] = 20
        for row in second:
            row["side"] = "red" if row["player_id"] in (1, 3) else "blue"
            row["player_game_id"] += 4
        repository.list_elo_history_rows.return_value = first + second
        repository.get_latest_elos.return_value = dict.fromkeys(range(1, 5), 1000)

        updates = build_updated_elo_scores(repository, 31, start)

        winner = compute_new_elo(1000, 1000, 1000, 1000, 10, 4)
        loser = compute_new_elo(1000, 1000, 1000, 1000, 4, 10)
        self.assertEqual(updates, {
            1: winner, 2: winner, 3: loser, 4: loser,
            5: compute_new_elo(winner, loser, winner, loser, 3, 10),
            6: compute_new_elo(winner, loser, winner, loser, 10, 3),
            7: compute_new_elo(loser, winner, winner, loser, 3, 10),
            8: compute_new_elo(loser, winner, winner, loser, 10, 3),
        })

    def test_backdated_season_moves_games_before_reading_previous_peaks(self):
        service = SeasonService.__new__(SeasonService)
        repository = service.repository = Mock(spec=SeasonRepository)
        start = datetime(2026, 5, 1)
        repository.get_latest_season.return_value = {"id": 18, "start_date": date(2026, 1, 1)}
        repository.insert_season.return_value = {"id": 31}
        repository.list_seasons.return_value = [{"id": 31}, {"id": 18}, {"id": 5}]
        repository.get_earliest_game_start_time_in_season.return_value = start
        repository.list_elo_history_rows.return_value = _game_rows(start)
        repository.get_latest_elos.return_value = {}
        repository.get_peak_elos.return_value = {1: 1200}

        service.create_season(start.date())

        calls = repository.method_calls
        self.assertLess(
            calls.index(call.reassign_games_to_season_from_date(start_date=start.date(), season_id=31)),
            calls.index(call.get_peak_elos(18, [1, 2, 3, 4])),
        )
        scores = repository.update_player_game_elo_scores.call_args.args[0]
        self.assertEqual(scores[1], compute_new_elo(1195, 1000, 1000, 1000, 10, 4))
        self.assertEqual(calls[-1], call.commit())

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


def _game_rows(start, red=10, blue=4):
    return [
        {
            "game_id": 1, "start_time": start, "red_final_score": red, "blue_final_score": blue,
            "player_id": pid, "player_game_id": pid, "side": "red" if pid <= 2 else "blue",
        }
        for pid in range(1, 5)
    ]


if __name__ == "__main__":
    unittest.main()
