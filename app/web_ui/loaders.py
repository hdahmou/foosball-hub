"""Load data for web and admin pages using one shared connection per request."""

from __future__ import annotations

from itertools import chain
from typing import Any

from psycopg2.extensions import connection
from psycopg2.pool import ThreadedConnectionPool

from app.db.pool import db_connection
from app.modules.achievements.service import Service as AchievementService
from app.modules.games.action_catalog import ActionCatalog
from app.modules.games.service import Service as GameService
from app.modules.players.service import Service as PlayerService
from app.modules.seasons.errors import NoSeasonError
from app.modules.seasons.service import Service as SeasonService
from app.web_ui.analytics import (
    build_anonymized_replay,
    build_private_dashboard,
    build_public_stats,
    build_score_progression,
)
from app.web_ui.presenters import (
    as_int,
    player_id,
    serialize_admin_player,
    serialize_admin_season,
    serialize_season,
    session_payload,
)
from app.web_ui.stats_views import (
    build_duos_view,
    build_home_private_view,
    build_ranking_view,
    compute_season_elo_deltas,
    serialize_game_row,
)


def load_seasons_and_players(
    conn: connection,
    user: dict[str, Any] | None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    with SeasonService(conn=conn) as seasons, PlayerService(conn=conn) as players:
        payload = {
            "me": session_payload(conn=conn, user=user),
            "seasons": [serialize_season(season) for season in seasons.list_seasons()],
        }
        return payload, players.get_players()


def load_admin_bootstrap(
    conn: connection,
    user: dict[str, Any],
) -> dict[str, Any]:
    with SeasonService(conn=conn) as seasons, PlayerService(conn=conn) as players:
        raw_seasons = seasons.list_seasons_with_stats()
        serialized_seasons = [serialize_admin_season(season) for season in raw_seasons]
        current_season = next(
            (season for season in serialized_seasons if season["status"] == "current"),
            None,
        )
        current_season_id = current_season["id"] if current_season is not None else None
        raw_players = players.get_players_with_activity(current_season_id)
        return {
            "me": session_payload(conn=conn, user=user),
            "seasons": serialized_seasons,
            "players": [serialize_admin_player(player) for player in raw_players],
        }


def load_bootstrap(
    db_pool: ThreadedConnectionPool,
    user: dict[str, Any] | None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """The recording setup page always uses the current season."""
    with db_connection(db_pool) as conn, GameService(conn=conn) as games:
        payload, players = load_seasons_and_players(conn, user)
        try:
            summaries = games.get_all_games_summary()
        except NoSeasonError:
            summaries = []
        return payload, players, summaries


def _competitive_ids_for_games(
    games: list[dict[str, Any]],
    *,
    extra_players: list[dict[str, Any]] = (),
    extra_ids: tuple[int, ...] = (),
) -> list[int]:
    ids = {player_id(player) for player in extra_players}
    ids.update(extra_ids)
    for game in games:
        for participant in chain(game.get("red_team") or [], game.get("blue_team") or []):
            if participant.get("elo_score") is not None:
                ids.add(player_id(participant))
    return sorted(ids)


def load_home_payload(
    db_pool: ThreadedConnectionPool,
    user: dict[str, Any] | None,
    *,
    contact_email: str,
    action_catalog: ActionCatalog | None = None,
    time_zone: str | None = None,
) -> dict[str, Any]:
    with (
        db_connection(db_pool) as conn,
        SeasonService(conn=conn) as season_service,
        PlayerService(conn=conn) as player_service,
        GameService(conn=conn, action_catalog=action_catalog) as game_service,
    ):
        needs_setup = user is None and not player_service.has_active_admin()
        me = session_payload(conn=conn, user=user)
        serialized_seasons = [serialize_season(season) for season in season_service.list_seasons()]

        has_active_season = True
        try:
            games = game_service.get_all_games_summary()
        except NoSeasonError:
            games = []
            has_active_season = False

        latest_replay = None
        if games:
            latest = game_service.get_latest_game_with_actions()
            if latest is not None:
                latest_info, latest_actions = latest
                latest_replay = build_anonymized_replay(latest_info, latest_actions, action_catalog)

        public_stats = build_public_stats(games, latest_game_replay=latest_replay, time_zone=time_zone)

        home_private = None
        if user is not None:
            competitive_players: list[dict[str, Any]] = []
            starting_elos: dict[int, float] = {}
            if has_active_season:
                competitive_players = player_service.get_players_elo()
                competitive_ids = _competitive_ids_for_games(
                    games,
                    extra_players=competitive_players,
                    extra_ids=(int(user["id"]),) if user.get("is_competitive") else (),
                )
                if competitive_ids:
                    starting_elos = player_service.get_starting_elos(competitive_ids)

            has_previous_season = any(s["status"] == "closed" for s in serialized_seasons)
            home_private = build_home_private_view(
                user=user,
                games=games,
                competitive_players=competitive_players,
                starting_elos=starting_elos,
                has_previous_season=has_previous_season,
            )

        return {
            "me": me,
            "needs_setup": needs_setup,
            "seasons": serialized_seasons,
            "public_stats": public_stats,
            "home": home_private,
            "contact_email": contact_email,
        }


def load_private_dashboard(db_pool: ThreadedConnectionPool, season_id: int | None) -> dict[str, Any]:
    with (
        db_connection(db_pool) as conn,
        PlayerService(conn=conn) as player_service,
        GameService(conn=conn) as game_service,
    ):
        players = player_service.get_players()
        competitive_players = player_service.get_players_elo(season_id=season_id)
        games = game_service.get_all_games_summary(season_id=season_id)

    return build_private_dashboard(
        players=players,
        competitive_players=competitive_players,
        games=games,
    )


def load_ranking_payload(
    db_pool: ThreadedConnectionPool,
    season_id: int | None,
) -> dict[str, Any]:
    with (
        db_connection(db_pool) as conn,
        PlayerService(conn=conn) as player_service,
        GameService(conn=conn) as game_service,
    ):
        competitive_players = player_service.get_players_elo(season_id=season_id)
        games = game_service.get_all_games_summary(season_id=season_id)
        competitive_ids = _competitive_ids_for_games(
            games,
            extra_players=competitive_players,
        )
        starting_elos = (
            player_service.get_starting_elos(competitive_ids, season_id=season_id)
            if competitive_ids
            else {}
        )

    return build_ranking_view(
        games=games,
        competitive_players=competitive_players,
        starting_elos=starting_elos,
    )


def load_duos_payload(
    db_pool: ThreadedConnectionPool,
    season_id: int | None,
    *,
    user: dict[str, Any],
    action_catalog: ActionCatalog | None,
) -> dict[str, Any]:
    with (
        db_connection(db_pool) as conn,
        PlayerService(conn=conn) as player_service,
        GameService(conn=conn, action_catalog=action_catalog) as game_service,
    ):
        games = game_service.get_all_games_summary(season_id=season_id)
        game_ids = [as_int(game.get("game_id")) for game in games]
        actions_by_game = game_service.get_scoring_actions_by_game_ids(game_ids)
        progressions = {
            gid: build_score_progression(actions_by_game.get(gid, []), action_catalog)
            for gid in game_ids
        }
        competitive_ids = _competitive_ids_for_games(games)
        starting_elos = (
            player_service.get_starting_elos(competitive_ids, season_id=season_id)
            if competitive_ids
            else {}
        )
        elo_deltas = compute_season_elo_deltas(games, starting_elos)

    return build_duos_view(
        games=games,
        progressions_by_game_id=progressions,
        elo_deltas_by_game_id=elo_deltas,
        viewer_id=int(user["id"]),
        viewer_is_competitive=bool(user.get("is_competitive")),
    )


def load_games_page_payload(
    db_pool: ThreadedConnectionPool,
    season_id: int | None,
    *,
    user: dict[str, Any],
    player_ids: list[int] | None,
    limit: int,
    offset: int,
    action_catalog: ActionCatalog | None,
) -> dict[str, Any]:
    with (
        db_connection(db_pool) as conn,
        GameService(conn=conn, action_catalog=action_catalog) as game_service,
    ):
        page = game_service.list_games_page(
            season_id=season_id,
            player_ids=player_ids,
            limit=limit,
            offset=offset,
        )
        games = page["games"]
        game_ids = [as_int(game.get("game_id")) for game in games]
        actions_by_game = game_service.get_scoring_actions_by_game_ids(game_ids)
        elo_deltas = game_service.get_elo_deltas_for_games(page["season_id"], game_ids)

    viewer_id = int(user["id"])
    viewer_is_competitive = bool(user.get("is_competitive"))
    serialized_games = [
        serialize_game_row(
            game,
            score_progression=build_score_progression(
                actions_by_game.get(as_int(game.get("game_id")), []),
                action_catalog,
            ),
            elo_deltas=elo_deltas.get(as_int(game.get("game_id"))),
            viewer_id=viewer_id,
            viewer_is_competitive=viewer_is_competitive,
        )
        for game in games
    ]
    return {
        "season_id": page["season_id"],
        "games": serialized_games,
        "matching_players": page["matching_players"],
        "total_count": page["total_count"],
        "has_more": page["has_more"],
    }


def load_player_card_payload(
    db_pool: ThreadedConnectionPool,
    target_player_id: int,
    *,
    season_id: int | None,
) -> dict[str, Any]:
    with (
        db_connection(db_pool) as conn,
        PlayerService(conn=conn) as player_service,
        AchievementService(conn=conn) as achievement_service,
    ):
        card = player_service.get_player_card(target_player_id, season_id=season_id)
        card["achievements"] = achievement_service.get_unlocked(target_player_id, int(card["season_id"]))
        return card


def _games_together(people: dict[str, Any]) -> dict[str, Any]:
    """The people of a profile with only the number of games, most games first."""
    games = [{"player": row["player"], "match_count": row["match_count"]} for row in people["all"]]
    return {"all": sorted(games, key=lambda row: (-row["match_count"], row["player"]["username"]))}


def load_player_profile_payload(
    db_pool: ThreadedConnectionPool,
    target_player_id: int,
    *,
    user: dict[str, Any],
    season_id: int | None,
    action_catalog: ActionCatalog | None,
    limit: int | None = None,
    offset: int = 0,
) -> dict[str, Any]:
    with (
        db_connection(db_pool) as conn,
        PlayerService(conn=conn) as player_service,
        GameService(conn=conn, action_catalog=action_catalog) as game_service,
    ):
        # Elo and rank are between competitive players: the others get everybody's page without them.
        profile = player_service.get_player_profile(
            target_player_id,
            season_id=season_id,
            show_elo=bool(user.get("is_competitive")),
        )

        # Who wins with whom is for competitive players, as in Duos. Everybody sees it on their own page.
        profile["shows_wins"] = bool(user.get("is_competitive")) or target_player_id == int(user["id"])
        if not profile["shows_wins"]:
            profile["partners"] = _games_together(profile["partners"])
            profile["opponents"] = _games_together(profile["opponents"])

        all_games = profile["games"]
        total_games = len(all_games)

        if limit is not None:
            paged_games = all_games[offset : offset + limit]
            has_more = offset + len(paged_games) < total_games
        else:
            paged_games = all_games
            has_more = False

        game_ids = [as_int(game.get("game_id")) for game in paged_games]
        actions_by_game = game_service.get_scoring_actions_by_game_ids(game_ids)
        for game in paged_games:
            gid = as_int(game.get("game_id"))
            game["score_progression"] = build_score_progression(
                actions_by_game.get(gid, []),
                action_catalog,
            )

        profile["games"] = paged_games
        profile["games_pagination"] = {
            "total_count": total_games,
            "limit": limit,
            "offset": offset,
            "has_more": has_more,
        }
        resolved_season_id = profile.get("season_id")
        if resolved_season_id is not None:
            profile["achievements"] = AchievementService(conn=conn).get_player_season_achievements(
                target_player_id,
                int(resolved_season_id),
            )
        else:
            profile["achievements"] = []
        return profile


def load_game_detail_payload(
    db_pool: ThreadedConnectionPool,
    game_id: int,
    *,
    action_catalog: ActionCatalog | None,
) -> dict[str, Any] | None:
    with (
        db_connection(db_pool) as conn,
        GameService(conn=conn, action_catalog=action_catalog) as game_service,
    ):
        return game_service.get_game_detail(game_id=game_id)
