import logging

from psycopg2.pool import SimpleConnectionPool

from app.modules.cache.service import Service as CacheService
from app.modules.games.service import Service as GameService


logger = logging.getLogger(__name__)


def rebuild_cache_task(db_pool: SimpleConnectionPool) -> None:
    game_service = GameService(db_pool)
    cache_service = CacheService(db_pool)

    try:
        cache_service.clear_all_cache()
        game_ids = game_service.list_game_ids()

        for game_id in game_ids:
            try:
                game_service.get_game_summary(game_id)
            except Exception:
                logger.exception("Failed to cache game %s", game_id)

        logger.info("Cache rebuild completed for %s games", len(game_ids))
    except Exception:
        logger.exception("Cache rebuild failed")
    finally:
        game_service.close()
        cache_service.close()
