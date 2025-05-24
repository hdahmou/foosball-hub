import os
from typing import Any, Dict, List

import psycopg2
from dotenv import load_dotenv
from fastapi import APIRouter, FastAPI, HTTPException, Query, status, Depends
from psycopg2.pool import SimpleConnectionPool
from pydantic import BaseModel

from GameReader import GameReader
from GameWriter import GameWriter, log_game_message, update_game_message
from log_event import log_requested_ressource
from parse_game_message import parse_game_string
from PlayerHistory import PlayerHistory

############################################
# Load environment variables
#######################################
load_dotenv(dotenv_path=".env")
db_params = {
    "dbname": os.getenv("dbname"),
    "user": os.getenv("dbuser"),
    "password": os.getenv("dbpassword"),
    "host": os.getenv("dbhost"),
    "port": os.getenv("dbport")
}
db_pool = None

############################################
# Error handling
############################################
class ErrorResponse(BaseModel):
    detail: str

def handle_db_error(e: Exception) -> None:
    if isinstance(e, psycopg2.errors.UniqueViolation):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Resource already exists: {str(e)}"
        )
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=str(e)
    )

async def get_db_pool() -> SimpleConnectionPool:
    if global_db_pool is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection not available"
        )
    return global_db_pool

############################################
# Log routes
############################################
class RessourceLogger(BaseModel):
    id_player: int
    requested_ressource: str

log_router = APIRouter(prefix="/v0/log", tags=["logs"])

@log_router.post("/", status_code=status.HTTP_204_NO_CONTENT)
async def log_ressourse_accessed(log_data: RessourceLogger, db_pool: SimpleConnectionPool=Depends(get_db_pool)):
    try:
        log_requested_ressource(player_id=log_data.id_player, requested_ressource=log_data.requested_ressource, db_pool=db_pool)
        return 
    except psycopg2.Error as e:
        handle_db_error(e)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

############################################
# Game routes
############################################
game_router = APIRouter(prefix="/v0/game", tags=["games"])

@game_router.get("/add/{message}", response_model=Dict[str, int])
async def add_game(message: str, db_pool: SimpleConnectionPool=Depends(get_db_pool)):
    """Add a new game from message string."""
    secret_key = os.getenv("app_client_secret_key")
    game_processor = GameWriter(db_pool=db_pool)
    conn = db_pool.getconn()
    try:
        # This section is vulnerable to race conditions, a lock is used to prevent this
        cursor = conn.cursor()
        cursor.execute("SELECT pg_advisory_xact_lock(42)")
            # insert the game message into a history table
        message_id = log_game_message(message=message, db_pool=db_pool)
            # decrypt and decode the message
        parsed_game = parse_game_string(encrypted_message=message, secret_key=secret_key)
            # add the raw game to the database
        game_id = game_processor.insert(**parsed_game)
        update_game_message(message_id=message_id, game_id=game_id, db_pool=db_pool)
        # open the lock
        conn.commit()
        return {"game_id": game_id}
    except psycopg2.Error as e:
        handle_db_error(e)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )
    finally:
        game_processor.close_connection()
        db_pool.putconn(conn)


@game_router.get("/delete/{game_id}", response_model=Dict[str, Any])
async def delete_game(game_id: int, db_pool: SimpleConnectionPool=Depends(get_db_pool)):
    """Delete a game by ID."""
    game_processor = GameWriter(db_pool=db_pool)
    try:
        game_processor.delete_game(game_id=game_id)
        return {"message": f"Game {game_id} deleted successfully"}
    except psycopg2.Error as e:
        handle_db_error(e)
    finally:
        game_processor.close_connection()


@game_router.get("/timeline/{game_id}", response_model=Dict[str, Any])
async def get_game_timeline(game_id: int, db_pool: SimpleConnectionPool=Depends(get_db_pool)):
    game_reader = GameReader(db_pool=db_pool)
    try:
        response = game_reader.get_game_timeline(game_id=game_id)
        if response is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found")
        return response
    except psycopg2.Error as e:
        handle_db_error(e)
    finally:
        game_reader.close_connection()


@game_router.get("/summary/{game_id}", response_model=Dict[str, Any])
async def get_game_summary(game_id: int, db_pool: SimpleConnectionPool=Depends(get_db_pool)):
    game_reader = GameReader(db_pool=db_pool)
    try:
        response = game_reader.get_game_summary(game_id=game_id)
        if response is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Game not found")
        return response
    except psycopg2.Error as e:
        handle_db_error(e)
    finally:
        game_reader.close_connection()


@game_router.get("/history", response_model=List)
async def get_all_games(player_id: int = Query(None, description="Filter for player ID"), db_pool: SimpleConnectionPool=Depends(get_db_pool)):
    game_reader = None
    try:
        game_reader = GameReader(db_pool=db_pool)
        response = game_reader.get_all_games_summary(player_id=player_id)
        return response
    except psycopg2.Error as e:
        handle_db_error(e)
    finally:
        if game_reader:
            game_reader.close_connection()

############################################
# Player routes
############################################
class UserLogin(BaseModel):
    username: str
    password: str

class PlayerRegistration(BaseModel):
    username: str
    is_competitive: bool
    password: str

class PasswordUpdate(BaseModel):
    id: int
    current_password: str
    new_password: str

class CompetitiveStatusUpdate(BaseModel):
    id: int
    is_competitive: bool

player_router = APIRouter(prefix="/v0/player", tags=["players"])

@player_router.get("/", response_model=List)
async def get_history_players(competitive: bool = Query(False, description="Filter for competitive players only"), db_pool: SimpleConnectionPool=Depends(get_db_pool)):
    player_history = PlayerHistory(db_pool=db_pool)
    try:
        if competitive:
            players_list = player_history.get_players_elo()
        else:
            players_list = player_history.get_players()
        return players_list
    except psycopg2.Error as e:
        handle_db_error(e)
    finally:
        player_history.close_connection()


@player_router.post("/register", response_model=Dict)
async def register_player(player_data: PlayerRegistration, db_pool: SimpleConnectionPool=Depends(get_db_pool)):
    cleaned_username = player_data.username.strip()
    if not cleaned_username:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username cannot be empty")
    
    player_history = PlayerHistory(db_pool=db_pool)
    try:
        result = player_history.add_player(
            username=cleaned_username,
            is_competitive=player_data.is_competitive,
            password=player_data.password
        )
        if "error" in result:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result["error"])
        return result
    except psycopg2.Error as e:
        handle_db_error(e)
    finally:
        player_history.close_connection()


@player_router.post("/login", response_model=Dict)
async def login(login_data: UserLogin, db_pool: SimpleConnectionPool=Depends(get_db_pool)):
    player_history = PlayerHistory(db_pool=db_pool)
    try:
        result = player_history.check_user_password(username=login_data.username, password=login_data.password)
        if "error" in result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=result["error"])
        return result
    except psycopg2.Error as e:
        handle_db_error(e)
    finally:
        player_history.close_connection()


@player_router.put("/update_password", response_model=Dict)
async def update_password(data: PasswordUpdate, db_pool: SimpleConnectionPool=Depends(get_db_pool)):
    player_history = PlayerHistory(db_pool=db_pool)
    try:
        result = player_history.update_password(
            id=data.id,
            current_password=data.current_password,
            new_password=data.new_password
        )
        if "error" in result:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result["error"])
        return result
    except psycopg2.Error as e:
        handle_db_error(e)
    finally:
        player_history.close_connection()


@player_router.get("/reset_password/{player_id}", response_model=Dict)
async def reset_password(player_id: int, db_pool: SimpleConnectionPool=Depends(get_db_pool)):
    secret_key = os.getenv("app_client_secret_key")
    player_history = PlayerHistory(db_pool=db_pool)
    try:
        result = player_history.reset_password(player_id=player_id, secret_key=secret_key)
        if "error" in result:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result["error"])
        return result
    except psycopg2.Error as e:
        handle_db_error(e)
    finally:
        player_history.close_connection()


@player_router.put("/update_competitive", response_model=Dict)
async def update_competitive(data: CompetitiveStatusUpdate, db_pool: SimpleConnectionPool=Depends(get_db_pool)):
    player_history = PlayerHistory(db_pool=db_pool)
    try:
        result = player_history.update_competitive_status(
            id=data.id,
            is_competitive=data.is_competitive
        )
        if "error" in result:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result["error"])
        return result
    except psycopg2.Error as e:
        handle_db_error(e)
    finally:
        player_history.close_connection()

############################################
# Main handling
############################################
app = FastAPI(
    title="Game API",
    description="API for managing foosball_ranking app",
    version="0.1.0"
)

app.include_router(game_router)
app.include_router(player_router)
app.include_router(log_router)

@app.on_event("startup")
async def startup():
    global global_db_pool
    global_db_pool = SimpleConnectionPool(minconn=1, maxconn=10, **db_params)

@app.on_event("shutdown")
async def shutdown():
    global global_db_pool
    if global_db_pool:
        global_db_pool.closeall()
        global_db_pool = None
        print("Database connection pool closed.")

@app.get("/", status_code=status.HTTP_200_OK)
async def health_check():
    """API health check endpoint."""
    return {"status": "healthy"}