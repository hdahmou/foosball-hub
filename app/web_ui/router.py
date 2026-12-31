from __future__ import annotations

from datetime import UTC, datetime
from math import ceil
from typing import Any

import psycopg2
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from psycopg2.pool import ThreadedConnectionPool

from app.api.dependencies import get_action_catalog, get_db_pool, get_settings
from app.core.config import Settings
from app.core.exceptions import handle_db_error
from app.db.pool import db_connection
from app.modules.games.action_catalog import ActionCatalog
from app.modules.games.elo import DEFAULT_ELO
from app.modules.games.errors import InvalidMessageError
from app.modules.games.service import Service as GameService
from app.modules.logs.schemas import TelemetryBatchRequest
from app.modules.logs.service import Service as LogService, log_server_event
from app.modules.players.errors import (
    AuthenticationError,
    CompetitiveCooldownError,
    DuplicateUsernameError,
    NotFoundError as PlayerNotFoundError,
    SetupAlreadyCompletedError,
    ValidationError,
)
from app.modules.players.service import Service as PlayerService
from app.modules.seasons.errors import NoSeasonError, NotFoundError as SeasonNotFoundError
from app.modules.seasons.service import Service as SeasonService
from app.web_ui.analytics import best_balanced_split
from app.web_ui.loaders import (
    load_bootstrap,
    load_duos_payload,
    load_game_detail_payload,
    load_games_page_payload,
    load_home_payload,
    load_player_card_payload,
    load_player_profile_payload,
    load_private_dashboard,
    load_ranking_payload,
)
from app.web_ui.presenters import (
    account_payload,
    serialize_players_for_setup,
    serialize_season,
    session_payload,
)
from app.web_ui.schemas import (
    BalanceRequest,
    StandardGameRequest,
    WebCompetitiveRequest,
    WebLoginRequest,
    WebPasswordRequest,
    WebSetupRequest,
)
from app.web_ui.security import (
    clear_session_cookie,
    optional_web_user,
    require_competitive_user,
    require_web_user,
    set_session_cookie,
)


router = APIRouter(prefix="/web", tags=["web-ui"])

MAX_GAME_FILTER_PLAYERS = 4


# ---------------------------------------------------------------------------
# Session, telemetry & account settings
# ---------------------------------------------------------------------------


@router.get("/me")
def me(
    user: dict[str, Any] | None = Depends(optional_web_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    if user is None:
        return session_payload(user=None)
    try:
        with db_connection(db_pool) as conn, PlayerService(conn=conn) as players:
            available_at = players.get_competitive_available_at(int(user["id"]))
            return account_payload(conn, user, available_at)
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.post("/setup", status_code=status.HTTP_201_CREATED)
def initial_setup(
    setup_data: WebSetupRequest,
    response: Response,
    request: Request,
    settings: Settings = Depends(get_settings),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    authorized = settings.is_valid_admin_token(setup_data.admin_token)
    try:
        with db_connection(db_pool) as conn, PlayerService(conn=conn) as players:
            user = players.create_initial_admin(
                username=setup_data.username,
                password=setup_data.password,
                authorized=authorized,
            )
            payload = session_payload(conn=conn, user=user)
    except SetupAlreadyCompletedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except DuplicateUsernameError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)

    set_session_cookie(request, response, player_id=int(user["id"]), secret=settings.cookie_secret_key)
    log_server_event(
        db_pool=db_pool,
        request=request,
        user=user,
        name="audit.initial_setup_complete",
    )
    return payload


@router.post("/login")
def login(
    login_data: WebLoginRequest,
    response: Response,
    request: Request,
    settings: Settings = Depends(get_settings),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        with db_connection(db_pool) as conn, PlayerService(conn=conn) as players:
            user = players.login(login_data.username, login_data.password)
            payload = session_payload(conn=conn, user=user)
    except (PlayerNotFoundError, AuthenticationError):
        log_server_event(
            db_pool=db_pool,
            request=request,
            user=None,
            name="audit.login_failure",
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")
    except psycopg2.Error as exc:
        handle_db_error(exc)

    set_session_cookie(request, response, player_id=int(user["id"]), secret=settings.cookie_secret_key)
    log_server_event(
        db_pool=db_pool,
        request=request,
        user=user,
        name="audit.login_success",
    )
    return payload


@router.post("/logout")
def logout(request: Request, response: Response) -> dict[str, Any]:
    clear_session_cookie(request, response)
    return session_payload(user=None)


@router.post("/events", status_code=status.HTTP_202_ACCEPTED)
def record_product_events(
    batch: TelemetryBatchRequest,
    request: Request,
    user: dict[str, Any] | None = Depends(optional_web_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, int]:
    """Accept batched first-party product telemetry from the bundled website.

    Events are structured and validated so the UI can track intent-level actions
    without leaking passwords, names, tokens, or arbitrary DOM text. The player
    id is derived from the signed HttpOnly session cookie when available.
    """
    try:
        with LogService(db_pool) as logs:
            accepted = logs.log_telemetry_batch(batch, user=user, request=request)
        return {"accepted": accepted}
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.put("/account/competitive")
def update_my_competitive_status(
    data: WebCompetitiveRequest,
    user: dict[str, Any] = Depends(require_web_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        with db_connection(db_pool) as conn, PlayerService(conn=conn) as players:
            available_at = players.update_competitive_status(
                player_id=int(user["id"]),
                is_competitive=data.is_competitive,
            )
            updated_user = {**user, "is_competitive": data.is_competitive}
            return {
                "message": "Competitive status updated successfully",
                "me": account_payload(conn, updated_user, available_at),
            }
    except CompetitiveCooldownError as exc:
        remaining = (exc.available_at - datetime.now(UTC)).total_seconds()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(max(1, ceil(remaining)))},
        ) from exc
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.put("/account/password")
def update_my_password(
    data: WebPasswordRequest,
    user: dict[str, Any] = Depends(require_web_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, str]:
    try:
        with PlayerService(db_pool) as players:
            players.update_password(
                player_id=int(user["id"]),
                current_password=data.current_password,
                new_password=data.new_password,
            )
        return {"message": "Password updated successfully"}
    except AuthenticationError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


# ---------------------------------------------------------------------------
# Public / bootstrap pages
# ---------------------------------------------------------------------------


@router.get("/action-types")
def action_types(
    action_catalog: ActionCatalog = Depends(get_action_catalog),
) -> dict[str, Any]:
    return action_catalog.to_web_payload()


@router.get("/home")
def home_bootstrap(
    tz: str | None = Query(default=None, max_length=64),
    user: dict[str, Any] | None = Depends(optional_web_user),
    settings: Settings = Depends(get_settings),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
    action_catalog: ActionCatalog = Depends(get_action_catalog),
) -> dict[str, Any]:
    try:
        return load_home_payload(
            db_pool,
            user,
            contact_email=settings.contact_email,
            action_catalog=action_catalog,
            time_zone=tz,
        )
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.get("/record/bootstrap")
def record_bootstrap(
    user: dict[str, Any] | None = Depends(optional_web_user),
    settings: Settings = Depends(get_settings),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    contact_email = getattr(settings, "contact_email", "")
    try:
        if user is None:
            with SeasonService(db_pool) as seasons:
                return {
                    "me": session_payload(user=None),
                    "seasons": [serialize_season(season) for season in seasons.list_seasons()],
                    "players": [],
                    "contact_email": contact_email,
                }

        payload, players, games = load_bootstrap(db_pool, user)
        return {
            **payload,
            "players": serialize_players_for_setup(players, games),
            "contact_email": contact_email,
        }
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


# ---------------------------------------------------------------------------
# Private stats (Profile, Ranking, Duos, Games, One game)
# ---------------------------------------------------------------------------


@router.get("/private/dashboard")
def private_dashboard(
    request: Request,
    season_id: int | None = Query(None),
    user: dict[str, Any] = Depends(require_competitive_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        dashboard = load_private_dashboard(db_pool, season_id)
        log_server_event(
            db_pool=db_pool,
            request=request,
            user=user,
            name="audit.private_dashboard_access",
            properties={"season_id": season_id or "current"},
        )
        return dashboard
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.get("/private/ranking")
def private_ranking(
    request: Request,
    season_id: int | None = Query(None),
    user: dict[str, Any] = Depends(require_competitive_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        payload = load_ranking_payload(db_pool, season_id)
        log_server_event(
            db_pool=db_pool,
            request=request,
            user=user,
            name="audit.ranking_access",
            properties={"season_id": season_id or "current"},
        )
        return payload
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.get("/private/duos")
def private_duos(
    request: Request,
    season_id: int | None = Query(None),
    user: dict[str, Any] = Depends(require_web_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
    action_catalog: ActionCatalog = Depends(get_action_catalog),
) -> dict[str, Any]:
    try:
        payload = load_duos_payload(
            db_pool,
            season_id,
            user=user,
            action_catalog=action_catalog,
        )
        log_server_event(
            db_pool=db_pool,
            request=request,
            user=user,
            name="audit.duos_access",
            properties={"season_id": season_id or "current"},
        )
        return payload
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.get("/private/games")
def private_games_list(
    request: Request,
    season_id: int | None = Query(None),
    player_ids: list[int] | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: dict[str, Any] = Depends(require_web_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
    action_catalog: ActionCatalog = Depends(get_action_catalog),
) -> dict[str, Any]:
    unique_player_ids = list(dict.fromkeys(player_ids or []))
    if len(unique_player_ids) > MAX_GAME_FILTER_PLAYERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"You can filter by at most {MAX_GAME_FILTER_PLAYERS} players",
        )

    try:
        payload = load_games_page_payload(
            db_pool,
            season_id,
            user=user,
            player_ids=unique_player_ids or None,
            limit=limit,
            offset=offset,
            action_catalog=action_catalog,
        )
        log_server_event(
            db_pool=db_pool,
            request=request,
            user=user,
            name="audit.games_list_access",
            properties={
                "season_id": season_id or "current",
                "filter_count": len(unique_player_ids),
                "offset": offset,
            },
        )
        return payload
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.get("/private/games/{game_id}/detail")
def private_game_detail(
    game_id: int,
    request: Request,
    user: dict[str, Any] = Depends(require_web_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
    action_catalog: ActionCatalog = Depends(get_action_catalog),
) -> dict[str, Any]:
    try:
        detail = load_game_detail_payload(db_pool, game_id, action_catalog=action_catalog)
        if detail is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found")
        log_server_event(
            db_pool=db_pool,
            request=request,
            user=user,
            name="audit.game_detail_access",
            properties={"game_id": game_id},
        )
        return detail
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.get("/private/players/{player_id}/card", dependencies=[Depends(require_web_user)])
def player_card(
    player_id: int,
    season_id: int | None = Query(None),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        return load_player_card_payload(db_pool, player_id, season_id=season_id)
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


@router.get("/private/players/{player_id}/profile")
def player_profile(
    player_id: int,
    request: Request,
    season_id: int | None = Query(None),
    limit: int | None = Query(None, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: dict[str, Any] = Depends(require_web_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
    action_catalog: ActionCatalog = Depends(get_action_catalog),
) -> dict[str, Any]:
    try:
        profile = load_player_profile_payload(
            db_pool,
            player_id,
            user=user,
            season_id=season_id,
            action_catalog=action_catalog,
            limit=limit,
            offset=offset,
        )
        log_server_event(
            db_pool=db_pool,
            request=request,
            user=user,
            name="audit.player_profile_access",
            properties={
                "player_id": player_id,
                "profile_player_id": player_id,
                "season_id": season_id or "current",
            },
        )
        return profile
    except PlayerNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)


# ---------------------------------------------------------------------------
# Game recording & team balancing
# ---------------------------------------------------------------------------


@router.post("/balance", dependencies=[Depends(require_web_user)])
def balance_teams(
    request_data: BalanceRequest,
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
) -> dict[str, Any]:
    try:
        with PlayerService(db_pool) as players:
            active = {row["id"]: row for row in players.get_players()}
            missing = [pid for pid in request_data.player_ids if pid not in active]
            if missing:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown players: {missing}")
            selected = [active[pid] for pid in request_data.player_ids]
            competitive_ids = [p["id"] for p in selected if p["is_competitive"]]
            ratings = players.get_current_elos(competitive_ids) if competitive_ids else {}
    except (SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)

    return best_balanced_split([
        {**player, "elo_score": ratings.get(player["id"], DEFAULT_ELO)} for player in selected
    ])


@router.post("/games/standard", status_code=status.HTTP_201_CREATED)
def add_standard_game(
    game: StandardGameRequest,
    user: dict[str, Any] = Depends(require_web_user),
    db_pool: ThreadedConnectionPool = Depends(get_db_pool),
    action_catalog: ActionCatalog = Depends(get_action_catalog),
) -> dict[str, Any]:
    try:
        message = game.to_live_game().encode()
        with GameService(db_pool, action_catalog=action_catalog) as games:
            game_id = games.add_game(message, registered_by_player_id=int(user["id"]))
            unlocked = games.last_unlocked_achievements
        return {
            "game_id": game_id,
            "encoded_message": message,
            "unlocked_achievements": unlocked,
        }
    except (InvalidMessageError, SeasonNotFoundError, NoSeasonError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    except psycopg2.Error as exc:
        handle_db_error(exc)
