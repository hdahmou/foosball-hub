import unittest
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.admin.router import router as admin_router
from app.modules.games.action_catalog import ActionCatalog, ActionType
from app.modules.games.service import Service as GameService
from app.modules.players.auth import verify_password
from app.modules.players.service import Service as PlayerService
from app.web_ui.analytics import build_anonymized_replay, build_score_progression
from app.web_ui.presenters import serialize_admin_player, serialize_admin_season
from app.web_ui.router import router as web_router
from app.web_ui.security import optional_web_user, require_admin_user, require_web_user
from app.web_ui.stats_views import build_duos_view, build_home_private_view, build_ranking_view


def _catalog() -> ActionCatalog:
    return ActionCatalog([
        ActionType(2, "goal", 1, 0),
        ActionType(3, "gamelle", 0, -1),
        ActionType(4, "lob_goal", 2, 0),
        ActionType(5, "lob_gamelle", 2, -1),
        ActionType(6, "gamelle_lob", 1, -2),
        ActionType(7, "suicide_goal", 0, 1),
        ActionType(8, "swap_players", 0, 0),
    ])


def _sample_game(
    game_id: int,
    when: str,
    *,
    red_team: list[tuple[int, str, float | None]],
    blue_team: list[tuple[int, str, float | None]],
    red_score: int,
    blue_score: int,
    duration: int = 300,
    role_usage: dict[int, dict[str, float]] | None = None,
) -> dict:
    usage = role_usage or {}
    return {
        "game_id": game_id,
        "date": datetime.fromisoformat(when),
        "game_type": "free",
        "red_score": red_score,
        "blue_score": blue_score,
        "duration_seconds": duration,
        "red_team": [
            {
                "player_id": pid,
                "username": name,
                "elo_score": elo,
                "initial_position": "attack" if idx == 0 else "defense",
                "role_usage": usage.get(
                    pid,
                    {"attack_share": 0.6, "defense_share": 0.4, "attack_seconds": 180.0, "defense_seconds": 120.0},
                ),
            }
            for idx, (pid, name, elo) in enumerate(red_team)
        ],
        "blue_team": [
            {
                "player_id": pid,
                "username": name,
                "elo_score": elo,
                "initial_position": "attack" if idx == 0 else "defense",
                "role_usage": usage.get(
                    pid,
                    {"attack_share": 0.3, "defense_share": 0.7, "attack_seconds": 90.0, "defense_seconds": 210.0},
                ),
            }
            for idx, (pid, name, elo) in enumerate(blue_team)
        ],
    }


class ScoreProgressionAndReplayTests(unittest.TestCase):
    def test_score_progression_tracks_all_scoring_action_types_and_skips_swaps(self):
        actions = [
            {"offset_time": 10, "action_type": "goal", "side": "red"},
            {"offset_time": 20, "action_type": "swap_players", "side": "red"},
            {"offset_time": 30, "action_type": "gamelle", "side": "blue"},
            {"offset_time": 45, "action_type": "lob_goal", "side": "blue"},
            {"offset_time": 60, "action_type": "suicide_goal", "side": "red"},
        ]
        progression = build_score_progression(actions, _catalog())

        self.assertEqual(progression, [
            {"time": 10, "blue_score": 0, "red_score": 1},
            {"time": 30, "blue_score": 0, "red_score": 0},
            {"time": 45, "blue_score": 2, "red_score": 0},
            {"time": 60, "blue_score": 3, "red_score": 0},
        ])

    def test_anonymized_replay_omits_player_identities(self):
        game_info = {
            "id": 42,
            "start_time": datetime(2026, 12, 18, 13, 15),
            "game_type": "free",
            "duration": 240,
            "red_final_score": 10,
            "blue_final_score": 4,
        }
        actions = [
            {
                "offset_time": 12,
                "action_type": "goal",
                "side": "red",
                "position": "attack",
                "player_id": 1,
                "username": "Arthur",
            },
            {
                "offset_time": 30,
                "action_type": "swap_players",
                "side": "red",
                "position": None,
                "player_id": 1,
                "username": "Arthur",
            },
        ]

        replay = build_anonymized_replay(game_info, actions, _catalog())

        self.assertEqual(replay["red_score"], 10)
        self.assertEqual(replay["blue_score"], 4)
        self.assertEqual(len(replay["events"]), 2)
        for event in replay["events"]:
            self.assertNotIn("player_id", event)
            self.assertNotIn("username", event)
            self.assertNotIn("player_username", event)
        self.assertEqual(replay["events"][0]["red_score"], 1)
        self.assertIsNone(replay["events"][1]["position"])


class HomeRankingAndDuosViewTests(unittest.TestCase):
    def setUp(self):
        # Newest first, matching repository order.
        self.games = [
            _sample_game(
                3,
                "2026-12-18T16:15:00",
                red_team=[(1, "Arthur", 1020.0), (2, "Toan", 1040.0)],
                blue_team=[(3, "Antoine", 990.0), (4, "Celia", None)],
                red_score=10,
                blue_score=8,
                duration=200,
            ),
            _sample_game(
                2,
                "2026-12-17T13:15:00",
                red_team=[(1, "Arthur", 1010.0), (2, "Toan", 1030.0)],
                blue_team=[(3, "Antoine", 1000.0), (4, "Celia", None)],
                red_score=10,
                blue_score=9,
                duration=600,
            ),
            _sample_game(
                1,
                "2026-12-10T13:00:00",
                red_team=[(1, "Arthur", 990.0), (3, "Antoine", 1015.0)],
                blue_team=[(2, "Toan", 1015.0), (4, "Celia", None)],
                red_score=4,
                blue_score=10,
                duration=400,
            ),
        ]
        self.competitive = [
            {"player_id": 2, "username": "Toan", "elo_score": 1040.0},
            {"player_id": 1, "username": "Arthur", "elo_score": 1020.0},
            {"player_id": 3, "username": "Antoine", "elo_score": 990.0},
        ]
        self.starts = {1: 1000.0, 2: 1000.0, 3: 1000.0}

    def test_home_private_view_for_competitive_player(self):
        view = build_home_private_view(
            user={"id": 1, "username": "Arthur", "is_competitive": True},
            games=self.games,
            competitive_players=self.competitive,
            starting_elos=self.starts,
            has_previous_season=False,
        )

        personal = view["personal"]
        self.assertEqual(personal["rank"], 2)
        self.assertEqual(personal["ranked_player_count"], 3)
        self.assertEqual(personal["player_ahead"], {"player_id": 2, "username": "Toan", "elo_gap": 20.0})
        self.assertEqual(personal["current_elo"], 1020.0)
        self.assertEqual(personal["peak_elo"], 1020.0)
        self.assertEqual(personal["elo_sparkline"], [1000.0, 990.0, 1010.0, 1020.0])
        self.assertEqual(personal["last_10_results"], ["L", "W", "W"])
        self.assertEqual([game["game_id"] for game in personal["last_10_games"]], [game["game_id"] for game in reversed(self.games)])
        self.assertEqual(view["latest_games"]["all"][0]["viewer_elo_delta"], 10.0)
        self.assertEqual(view["elo_movers"]["window_play_days"], 3)
        self.assertEqual([g["username"] for g in view["elo_movers"]["biggest_gains"]], ["Toan", "Arthur"])
        self.assertEqual([d["username"] for d in view["elo_movers"]["biggest_drops"]], ["Antoine"])
        self.assertIsNone(view["elo_movers"]["current_user"])

    def test_home_private_view_for_non_competitive_player(self):
        view = build_home_private_view(
            user={"id": 4, "username": "Celia", "is_competitive": False},
            games=self.games,
            competitive_players=self.competitive,
            starting_elos=self.starts,
            has_previous_season=False,
        )

        self.assertFalse(view["personal"]["is_competitive"])
        self.assertEqual(view["personal"]["games_played"], 3)
        self.assertEqual(view["personal"]["dominant_role"], "defense")
        self.assertAlmostEqual(view["personal"]["dominant_role_share"], 0.7)
        self.assertEqual(view["personal"]["last_10_results"], ["W", "L", "L"])
        self.assertIsNone(view["elo_movers"])
        self.assertIsNone(view["latest_games"]["all"][0]["viewer_elo_delta"])

    def test_home_offers_more_games_only_when_there_are_more(self):
        def games(with_arthur: int, without: int) -> list[dict]:
            ids = [1] * with_arthur + [9] * without
            return [
                _sample_game(
                    number,
                    f"2026-12-10T{23 - number:02d}:00:00",
                    red_team=[(pid, f"P{pid}", None), (2, "Toan", None)],
                    blue_team=[(3, "Antoine", None), (4, "Celia", None)],
                    red_score=10,
                    blue_score=5,
                )
                for number, pid in enumerate(ids, start=1)
            ]

        for with_arthur, without, expected in [
            (3, 0, {"all": False, "mine": False}),
            (5, 0, {"all": False, "mine": False}),
            (5, 1, {"all": True, "mine": False}),
            (6, 0, {"all": True, "mine": True}),
        ]:
            with self.subTest(with_arthur=with_arthur, without=without):
                view = build_home_private_view(
                    user={"id": 1, "username": "Arthur", "is_competitive": False},
                    games=games(with_arthur, without),
                    competitive_players=[],
                    starting_elos={},
                    has_previous_season=False,
                )
                self.assertEqual(view["latest_games"]["has_more"], expected)

    def test_ranking_view_builds_daily_rank_over_time_with_transitions_and_results(self):
        view = build_ranking_view(
            games=self.games,
            competitive_players=self.competitive,
            starting_elos=self.starts,
        )

        self.assertEqual([p["username"] for p in view["players"]], ["Toan", "Arthur", "Antoine"])
        self.assertEqual(view["players"][1]["last_5_results"], ["L", "W", "W"])
        self.assertEqual([d["date"] for d in view["rank_over_time"]], ["2026-12-10", "2026-12-17", "2026-12-18"])

        day2 = {row["player_id"]: row for row in view["rank_over_time"][1]["standings"]}
        # Arthur rose from 3rd (990) to 2nd (1010, +20 Elo) on Dec 17 with a win.
        self.assertEqual(day2[1]["prev_rank"], 3)
        self.assertEqual(day2[1]["rank"], 2)
        self.assertEqual(day2[1]["daily_elo_delta"], 20.0)
        self.assertEqual(day2[1]["results"], ["W"])

    def test_duos_view_computes_records_including_biggest_comeback_and_duo_streak(self):
        progressions = {
            2: [
                {"time": 10, "blue_score": 8, "red_score": 2},
                {"time": 500, "blue_score": 9, "red_score": 10},
            ],
            3: [{"time": 10, "blue_score": 0, "red_score": 10}],
            1: [{"time": 10, "blue_score": 10, "red_score": 4}],
        }
        view = build_duos_view(
            games=self.games,
            progressions_by_game_id=progressions,
            elo_deltas_by_game_id={3: {1: 10.0}, 2: {1: 20.0}, 1: {1: -10.0}},
            viewer_id=1,
            viewer_is_competitive=True,
        )

        records = view["records"]
        self.assertEqual(records["longest_winning_streak"]["streak_length"], 2)
        self.assertEqual(records["longest_winning_streak"]["start_date"], "2026-12-17")
        self.assertEqual(records["longest_winning_streak"]["end_date"], "2026-12-18")
        self.assertEqual(records["biggest_win"]["margin"], 6)
        self.assertEqual(records["biggest_win"]["game"]["game_id"], 1)
        self.assertEqual(records["biggest_comeback"]["deficit"], 6)
        self.assertEqual(records["biggest_comeback"]["from_winner_score"], 2)
        self.assertEqual(records["biggest_comeback"]["from_loser_score"], 8)
        self.assertEqual(records["biggest_comeback"]["game"]["game_id"], 2)
        self.assertEqual(records["fastest_game"]["game_id"], 3)
        self.assertEqual(records["longest_game"]["game_id"], 2)

        arthur_toan = next(row for row in view["together"] if row["player_ids"] == [1, 2])
        self.assertEqual(arthur_toan["wins"], 2)
        self.assertEqual(arthur_toan["losses"], 0)
        self.assertEqual(arthur_toan["last_10_results"], ["W", "W"])
        self.assertTrue(view["shows_wins"])

    def test_duos_view_sends_non_competitive_viewers_only_numbers_of_games(self):
        view = build_duos_view(
            games=self.games,
            progressions_by_game_id={},
            elo_deltas_by_game_id={},
            viewer_id=1,
            viewer_is_competitive=False,
        )

        self.assertFalse(view["shows_wins"])
        for row in view["together"] + view["against"]:
            self.assertEqual(set(row), {"player_ids", "games"})
        arthur_toan = next(row for row in view["together"] if row["player_ids"] == [1, 2])
        self.assertEqual(arthur_toan["games"], 2)
        self.assertIsNone(view["records"]["longest_winning_streak"])
        self.assertIsNotNone(view["records"]["longest_game"])


class PlayerProfileEnhancementsTests(unittest.TestCase):
    def test_profile_enforces_10_game_threshold_tracks_goals_activity_and_elo_deltas(self):
        rows = []
        for idx in range(1, 13):
            teammate_id = 2 if idx <= 10 else 3
            teammate_name = "Toan" if idx <= 10 else "Bob"
            rows.append({
                "game_id": idx,
                "start_time": datetime(2026, 12, 1 + (idx // 4), 13, idx),
                "game_type": "free",
                "duration_seconds": 300,
                "side": "red",
                "initial_position": "attack",
                "player_score": 10 if idx <= 8 else 6,
                "opponent_score": 5 if idx <= 8 else 10,
                "elo_score": 1000.0 + idx * 5.0,
                "teammate_id": teammate_id,
                "teammate_username": teammate_name,
                "teammate_is_active": True,
                "opponent_id": 4,
                "opponent_username": "Antoine",
                "opponent_is_active": True,
            })

        goal_counts = {idx: idx % 5 + 1 for idx in range(1, 13)}
        profile = PlayerService._build_player_profile(
            player_meta={"id": 1, "username": "Arthur", "is_competitive": True, "is_admin": False},
            rank=2,
            ranked_player_count=13,
            starting_elo=1000.0,
            profile_rows=rows,
            swap_rows=[],
            goal_counts=goal_counts,
        )

        self.assertEqual(profile["ranking"]["rank"], 2)
        self.assertEqual(profile["ranking"]["ranked_player_count"], 13)
        self.assertEqual(profile["ranking"]["peak_elo"], 1060.0)
        self.assertEqual(len(profile["ranking"]["elo_series"]), 12)
        self.assertEqual(profile["ranking"]["elo_series"][0]["elo_delta"], 5.0)
        # Every step of the Elo chart shows its game. The names come from the lists of people.
        newest = profile["ranking"]["elo_series"][-1]
        self.assertEqual((newest["side"], newest["initial_position"]), ("red", "attack"))
        self.assertEqual((newest["player_score"], newest["opponent_score"]), (6, 10))
        self.assertEqual((newest["teammate_id"], newest["opponent_ids"]), (3, [4]))
        self.assertLessEqual({3}, {person["player"]["id"] for person in profile["partners"]["all"]})
        self.assertLessEqual({4}, {person["player"]["id"] for person in profile["opponents"]["all"]})
        self.assertEqual(profile["goals"]["max_in_game"], 5)
        self.assertEqual(profile["goals"]["total"], sum(goal_counts.values()))
        self.assertEqual(profile["partners"]["min_games_required"], 5)
        # Bob only has 2 games (< 5), so Toan (10 games) is best & worst eligible partner.
        self.assertEqual(profile["partners"]["best"]["player"]["username"], "Toan")
        self.assertEqual(profile["partners"]["best"]["wins"], 8)
        self.assertEqual(profile["partners"]["best"]["losses"], 2)
        self.assertEqual(len(profile["partners"]["all"]), 2)
        self.assertTrue(profile["daily_activity"])
        self.assertEqual(profile["games"][0]["goals_scored"], goal_counts[12])
        self.assertEqual(profile["games"][0]["elo_delta"], 5.0)


class NewRoutesHttpTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(web_router)
        app.include_router(admin_router)
        app.state.settings = SimpleNamespace(
            cookie_secret_key="test-key" * 4,
            contact_email="admin@example.test",
        )
        app.state.db_pool = Mock()
        app.state.action_catalog = _catalog()
        self.user = {"id": 1, "username": "Arthur", "is_competitive": True, "is_admin": True}
        app.dependency_overrides[require_web_user] = lambda: self.user
        app.dependency_overrides[require_admin_user] = lambda: self.user
        app.dependency_overrides[optional_web_user] = lambda: self.user
        self.client = self.enterContext(TestClient(app))
        self.enterContext(patch("app.web_ui.router.log_server_event"))

    def test_private_games_rejects_more_than_four_player_filters(self):
        response = self.client.get("/web/private/games?player_ids=1&player_ids=2&player_ids=3&player_ids=4&player_ids=5")
        self.assertEqual(response.status_code, 400)

    def test_private_ranking_duos_and_games_routes_delegate_cleanly(self):
        with patch("app.web_ui.router.load_ranking_payload", return_value={"players": [], "rank_over_time": []}):
            res = self.client.get("/web/private/ranking")
            self.assertEqual(res.status_code, 200)
            self.assertIn("rank_over_time", res.json())

        with patch("app.web_ui.router.load_duos_payload", return_value={"players": [], "together": [], "against": [], "records": {}}):
            res = self.client.get("/web/private/duos")
            self.assertEqual(res.status_code, 200)
            self.assertIn("records", res.json())

        with patch(
            "app.web_ui.router.load_games_page_payload",
            return_value={"season_id": 1, "games": [], "matching_players": [], "total_count": 0, "has_more": False},
        ) as loader:
            res = self.client.get("/web/private/games?player_ids=1&player_ids=2&limit=10&offset=5")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(loader.call_args.kwargs["player_ids"], [1, 2])
            self.assertEqual(loader.call_args.kwargs["limit"], 10)
            self.assertEqual(loader.call_args.kwargs["offset"], 5)

    def test_leaderboard_is_only_for_competitive_players(self):
        self.user["is_competitive"] = False
        with (
            patch("app.web_ui.router.load_ranking_payload") as ranking,
            patch("app.web_ui.router.load_private_dashboard") as dashboard,
            patch("app.web_ui.router.load_duos_payload", return_value={}),
        ):
            self.assertEqual(self.client.get("/web/private/ranking").status_code, 403)
            self.assertEqual(self.client.get("/web/private/dashboard").status_code, 403)
            self.assertEqual(self.client.get("/web/private/duos").status_code, 200)
        ranking.assert_not_called()
        dashboard.assert_not_called()

    def test_admin_create_player_generates_one_time_password_when_omitted(self):
        with (
            patch("app.admin.router.db_connection") as db_conn,
            patch.object(PlayerService, "create_player", return_value={"player_id": 99, "password": "generated-secret"}) as create,
            patch("app.admin.router._admin_bootstrap_payload", return_value={"players": [], "seasons": []}),
        ):
            db_conn.return_value.__enter__.return_value = Mock()
            res = self.client.post("/admin/api/players", json={"username": "Zoe", "is_competitive": True})

        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertEqual(body["player_id"], 99)
        self.assertEqual(body["password"], "generated-secret")
        create.assert_called_once_with(username="Zoe", is_competitive=True, password=None, is_admin=False)

    def test_player_service_create_player_hashes_generated_password(self):
        service = PlayerService.__new__(PlayerService)
        repo = Mock()
        repo.get_player_id_by_username.return_value = None
        repo.create_player.return_value = 55
        service.repository = repo

        created = service.create_player(username="Zoe", is_competitive=True, is_admin=False)

        self.assertEqual(created["player_id"], 55)
        saved_hash = repo.create_player.call_args.kwargs["password_hash"]
        self.assertTrue(verify_password(created["password"], saved_hash))

    def test_admin_games_list_and_lookup_endpoints(self):
        sample = _sample_game(
            953,
            "2026-12-18T13:00:00",
            red_team=[(1, "Arthur", 1290.0), (2, "RemiJ", 1247.0)],
            blue_team=[(3, "Antoine", 1367.0), (4, "Ilona", 1078.0)],
            red_score=10,
            blue_score=8,
        )
        with patch.object(
            GameService,
            "list_admin_games",
            return_value={"games": [sample], "total_count": 1, "has_more": False},
        ):
            res = self.client.get("/admin/api/games?limit=10&offset=0")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["games"][0]["game_id"], 953)
            self.assertFalse(res.json()["has_more"])

        with patch.object(GameService, "get_admin_game", return_value=sample):
            res = self.client.get("/admin/api/games/953")
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["game"]["game_id"], 953)

        with patch.object(GameService, "get_admin_game", return_value=None):
            res = self.client.get("/admin/api/games/8410")
            self.assertEqual(res.status_code, 404)

    def test_admin_serializers_include_activity_group_and_season_counts(self):
        current = serialize_admin_player({
            "id": 1, "username": "Arthur", "is_competitive": True, "is_admin": False,
            "last_game_at": datetime(2026, 12, 18, 12, 0), "played_current_season": True,
        })
        past = serialize_admin_player({
            "id": 2, "username": "Oscar", "is_competitive": False, "is_admin": False,
            "last_game_at": datetime(2025, 5, 18, 12, 0), "played_current_season": False,
        })
        never = serialize_admin_player({
            "id": 3, "username": "Anais", "is_competitive": False, "is_admin": False,
            "last_game_at": None, "played_current_season": False,
        })
        self.assertEqual(current["activity_group"], "current_season")
        self.assertEqual(past["activity_group"], "past_seasons")
        self.assertEqual(never["activity_group"], "never_played")
        self.assertIsNone(never["last_game_at"])

        season = serialize_admin_season({
            "id": 2,
            "start_date": date(2025, 5, 1),
            "end_date": date(2025, 9, 20),
            "games_count": 542,
            "players_count": 23,
        })
        self.assertEqual(season["games_count"], 542)
        self.assertEqual(season["players_count"], 23)


class GameServiceEnhancementsTests(unittest.TestCase):
    def test_elo_deltas_use_previous_game_or_season_start(self):
        service = GameService.__new__(GameService)
        repo = Mock()
        repo.list_elo_transitions_for_games.return_value = [
            {"game_id": 10, "player_id": 1, "elo_score": 1012.5, "prev_elo_score": 1000.0},
            {"game_id": 10, "player_id": 2, "elo_score": 1205.0, "prev_elo_score": None},
        ]
        repo.list_seasons.return_value = [{"id": 3}, {"id": 2}, {"id": 1}]
        repo.get_peak_elos.return_value = {2: 1250.0}
        service.repository = repo

        deltas = service.get_elo_deltas_for_games(3, [10])

        # Player 2 peaked at Silver (1250) in season 2 -> starts at 1195 -> +10.0 delta.
        self.assertEqual(deltas, {10: {1: 12.5, 2: 10.0}})
        repo.get_peak_elos.assert_called_once_with(2, [2])

    def test_game_timeline_includes_running_scores_and_hides_non_competitive_deltas(self):
        service = GameService.__new__(GameService)
        service.action_catalog = _catalog()
        repo = Mock()
        repo.get_game_basic_info.return_value = {
            "id": 50,
            "season_id": 1,
            "start_time": datetime(2026, 12, 18, 13, 0),
            "game_type": "free",
            "red_final_score": 2,
            "blue_final_score": 0,
            "duration": 90,
        }
        repo.get_players_by_game.return_value = [
            {
                "player_id": 1, "username": "Arthur", "is_active": True, "is_competitive": True,
                "player_game_id": 101, "elo_score": 1015.0, "side": "red", "initial_position": "attack",
            },
            {
                "player_id": 2, "username": "Celia", "is_active": True, "is_competitive": False,
                "player_game_id": 102, "elo_score": 1015.0, "side": "red", "initial_position": "defense",
            },
            {
                "player_id": 3, "username": "Antoine", "is_active": True, "is_competitive": True,
                "player_game_id": 103, "elo_score": 985.0, "side": "blue", "initial_position": "attack",
            },
            {
                "player_id": 4, "username": "Toan", "is_active": True, "is_competitive": True,
                "player_game_id": 104, "elo_score": 985.0, "side": "blue", "initial_position": "defense",
            },
        ]
        repo.get_game_actions.return_value = [
            {"offset_time": 10, "action_type": "lob_goal", "player_id": 1, "username": "Arthur", "is_active": True, "side": "red", "position": "attack"},
            {"offset_time": 20, "action_type": "swap_players", "player_id": 1, "username": "Arthur", "is_active": True, "side": "red", "position": None},
        ]
        repo.list_elo_transitions_for_games.return_value = [
            {"game_id": 50, "player_id": 1, "elo_score": 1015.0, "prev_elo_score": 1000.0},
            {"game_id": 50, "player_id": 2, "elo_score": 1015.0, "prev_elo_score": 1000.0},
            {"game_id": 50, "player_id": 3, "elo_score": 985.0, "prev_elo_score": 1000.0},
            {"game_id": 50, "player_id": 4, "elo_score": 985.0, "prev_elo_score": 1000.0},
        ]
        service.repository = repo

        detail = service.get_game_timeline(50)

        red_by_id = {p["player_id"]: p for p in detail["red_team"]}
        self.assertEqual(red_by_id[1]["elo_delta"], 15.0)
        self.assertIsNone(red_by_id[2]["elo_delta"])
        self.assertIsNone(red_by_id[2]["elo_score"])
        self.assertEqual(detail["timeline"][0]["red_score"], 2)
        self.assertEqual(detail["timeline"][0]["blue_score"], 0)
        self.assertEqual(detail["timeline"][1]["red_score"], 2)
        self.assertEqual(detail["timeline"][1]["blue_score"], 0)

    def test_game_detail_loads_summary_and_timeline_in_single_pass(self):
        service = GameService.__new__(GameService)
        service.action_catalog = _catalog()
        repo = Mock()
        repo.get_game_basic_info.return_value = {
            "id": 50, "season_id": 1, "start_time": datetime(2026, 12, 18, 13, 0),
            "game_type": "free", "red_final_score": 10, "blue_final_score": 8, "duration": 180,
        }
        repo.get_players_by_game.return_value = [
            {
                "player_id": 1, "username": "Arthur", "is_active": True, "is_competitive": True,
                "player_game_id": 101, "elo_score": 1015.0, "side": "red", "initial_position": "attack",
            },
        ]
        repo.get_game_actions.return_value = [
            {"offset_time": 10, "action_type": "goal", "player_id": 1, "username": "Arthur", "is_active": True, "side": "red", "position": "attack"},
        ]
        repo.list_action_frequency_rows_by_game_ids.return_value = [
            {"game_id": 50, "player_game_id": 101, "action_type": "goal", "position": "attack", "count": 1},
        ]
        repo.list_elo_transitions_for_games.return_value = [
            {"game_id": 50, "player_id": 1, "elo_score": 1015.0, "prev_elo_score": 1000.0},
        ]
        service.repository = repo

        detail = service.get_game_detail(50)

        self.assertEqual(detail["summary"]["red_team"][0]["action_frequencies"]["goal"]["attack"], 1)
        self.assertEqual(detail["summary"]["red_team"][0]["elo_delta"], 15.0)
        self.assertEqual(detail["timeline"]["timeline"][0]["red_score"], 1)
        repo.get_game_basic_info.assert_called_once_with(50)
        repo.get_players_by_game.assert_called_once_with(50)
        repo.get_game_actions.assert_called_once_with(50)
        repo.list_action_frequency_rows_by_game_ids.assert_called_once_with([50])
        repo.list_elo_transitions_for_games.assert_called_once_with(1, [50])


if __name__ == "__main__":
    unittest.main()
