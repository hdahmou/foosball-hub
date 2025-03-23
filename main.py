from fastapi import FastAPI, HTTPException, status, APIRouter
from typing import Dict, Any
import psycopg2
from pydantic import BaseModel
import os
from db_operations import (
    add_game_db
)
from message_parse import parse_game_string, decript_message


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

############################################
# Game routes
############################################
game_router = APIRouter(prefix="/v0/game", tags=["games"])

@game_router.get("/add/{message}", response_model=Dict[str, Any])
async def add_game(message: str):
    """Add a new game from message string."""
    secret_key = os.getenv("app_client_secret_key")
    try:
        b64_decripted_message = decript_message(encripted_message=message, secret_key=secret_key)
        parsed_game = parse_game_string(b64_message=b64_decripted_message)
        return add_game_db(**parsed_game)
    except psycopg2.Error as e:
        handle_db_error(e)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

############################################
# Main handling
############################################
app = FastAPI(
    title="Game API",
    description="API for managing foosball_ranking app",
    version="0.1.0"
)

app.include_router(game_router)
@app.get("/", status_code=status.HTTP_200_OK)
async def health_check():
    """API health check endpoint."""
    return {"status": "healthy"}