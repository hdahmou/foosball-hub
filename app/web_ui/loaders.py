"""Load data for web and admin pages using one connection per group of queries."""

from __future__ import annotations

from typing import Any

from psycopg2.extensions import connection
from psycopg2.pool import ThreadedConnectionPool

from app.db.pool import db_connection
from app.modules.games.service import Service as GameService
from app.modules.players.service import Service as PlayerService
from app.modules.seasons.errors import NoSeasonError
from app.modules.seasons.service import Service as SeasonService
from app.web_ui.analytics import build_private_dashboard
from app.web_ui.presenters import serialize_season, session_payload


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


def load_bootstrap(
    db_pool: ThreadedConnectionPool,
    user: dict[str, Any] | None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """The home and recording pages always use the current season."""
    with db_connection(db_pool) as conn, GameService(conn=conn) as games:
        payload, players = load_seasons_and_players(conn, user)
        try:
            summaries = games.get_all_games_summary()
        except NoSeasonError:
            summaries = []
        return payload, players, summaries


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
