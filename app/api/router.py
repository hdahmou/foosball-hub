from fastapi import APIRouter

from app.modules.cache.router import router as cache_router
from app.modules.games.router import router as game_router
from app.modules.logs.router import router as log_router
from app.modules.players.router import router as player_router
from app.modules.seasons.router import router as season_router


api_router = APIRouter(prefix="/v1")
api_router.include_router(game_router)
api_router.include_router(player_router)
api_router.include_router(season_router)
api_router.include_router(log_router)
api_router.include_router(cache_router)
