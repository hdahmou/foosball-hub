from fastapi import FastAPI, HTTPException, status, APIRouter
from typing import List, Dict, Any
import psycopg2
from pydantic import BaseModel
import os
from db_operations import (
    add_game_db,
    add_player_db,
    get_actions_db,
    get_games_db,
    get_players_db
)
from message_parse import parse_game_string

from dotenv import load_dotenv

load_dotenv(dotenv_path=".env")

# Pydantic models for request/response validation
class Player(BaseModel):
    id: int
    name: str

class GameAction(BaseModel):
    date: str
    ids: List[int]
    actions: List[str]

class ErrorResponse(BaseModel):
    detail: str

# Create routers for different resource types
player_router = APIRouter(prefix="/v0/player", tags=["players"])
game_router = APIRouter(prefix="/v0/game", tags=["games"])

# Error handling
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

# Player routes
@player_router.get("/", response_model=List[Player])
async def get_players():
    """Get all players."""
    try:
        return get_players_db()
    except psycopg2.Error as e:
        handle_db_error(e)

@player_router.get("/{name}", response_model=Player)
async def add_player(name: str):
    """Add a new player."""
    try:
        player_id = add_player_db(name)
        return {"id": player_id, "name": name}
    except psycopg2.Error as e:
        handle_db_error(e)

# Game routes
@game_router.get("/player/{player_id}", response_model=List[Dict[str, Any]])
async def get_games(player_id: int):
    """Get games for a specific player."""
    try:
        return get_games_db(player_id)
    except psycopg2.Error as e:
        handle_db_error(e)

@game_router.get("/add/{message}", response_model=Dict[str, Any])
async def add_game(message: str):
    """Add a new game from message string."""
    secret_key = os.getenv("app_client_secret_key")
    try:
        parsed_game = parse_game_string(message, secret_key)
        return add_game_db(
            parsed_game["date"],
            parsed_game["ids"],
            parsed_game["actions"]
        )
    except psycopg2.Error as e:
        handle_db_error(e)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


# Action routes
@game_router.get("/actions/{game_id}", response_model=List[Dict[str, Any]])
async def get_actions(game_id: int):
    """Get actions for a specific game."""
    try:
        return get_actions_db(game_id)
    except psycopg2.Error as e:
        handle_db_error(e)

# Create main app
app = FastAPI(
    title="Game API",
    description="API for managing foosball_ranking app",
    version="0.1.0"
)

# Health check
@app.get("/", status_code=status.HTTP_200_OK)
async def health_check():
    """API health check endpoint."""
    return {"status": "healthy"}

# Include routers
app.include_router(player_router)
app.include_router(game_router)