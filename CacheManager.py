import json
import logging
from datetime import datetime
from typing import Any, Dict, Optional

import psycopg2
import psycopg2.extras
from psycopg2.pool import SimpleConnectionPool


class DateTimeEncoder(json.JSONEncoder):
    """Custom JSON encoder to handle datetime objects."""
    
    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        return super().default(obj)


class CacheManager:
    """
    A class to manage game summary cache operations.
    Provides methods to store, retrieve, and invalidate cached game summaries.
    """
    
    def __init__(self, db_pool: SimpleConnectionPool):
        """
        Initialize the CacheManager with database connection pool.
        
        Args:
            db_pool: A connection pool for PostgreSQL database connections
        """
        self.conn = db_pool.getconn()
        self.conn.autocommit = True
        self.db_pool = db_pool
    
    def close_connection(self):
        """
        Close the database connection.
        """
        self.db_pool.putconn(self.conn)

    def get_cached_game_summary(self, game_id: int) -> Optional[Dict[str, Any]]:
        """
        Retrieve a cached game summary if it exists.
        
        Args:
            game_id: The ID of the game
            
        Returns:
            Dictionary with cached game summary or None if not cached
        """
        try:
            cursor = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cursor.execute(
                "SELECT data FROM game_summary_cache WHERE game_id = %s",
                (game_id,)
            )
            result = cursor.fetchone()
            if result:
                return result["data"]
            else:
                return None
        except Exception as e:
            self.conn.rollback()
            raise e

    def store_game_summary(self, game_id: int, summary_data: Dict[str, Any]) -> None:
        """
        Store a game summary in the cache.
        
        Args:
            game_id: The ID of the game
            summary_data: The summary data to cache
        """
        try:
            cursor = self.conn.cursor()
            cursor.execute("""
                INSERT INTO game_summary_cache (game_id, data) 
                VALUES (%s, %s)
                ON CONFLICT (game_id) DO UPDATE SET data = EXCLUDED.data
            """, (game_id, json.dumps(summary_data, cls=DateTimeEncoder)))
            
            self.conn.commit()
        except Exception as e:
            self.conn.rollback()
            raise e

    def invalidate_cache_from_date(self, from_date: datetime) -> int:
        """
        Invalidate cache entries for all games from a specific date onwards.
        This is needed when ELO scores are recalculated due to new game insertion.
        
        Args:
            from_date: The date from which to invalidate cache entries
            
        Returns:
            Number of cache entries invalidated
        """
        try:
            cursor = self.conn.cursor()
            cursor.execute("""
                DELETE FROM game_summary_cache 
                WHERE game_id IN (
                    SELECT id FROM game WHERE start_time >= %s
                )
            """, (from_date,))
            
            deleted_count = cursor.rowcount
            self.conn.commit()
            return deleted_count
        except Exception as e:
            self.conn.rollback()
            raise e

    def invalidate_game_cache(self, game_id: int) -> bool:
        """
        Invalidate cache entry for a specific game.
        
        Args:
            game_id: The ID of the game to invalidate
            
        Returns:
            True if a cache entry was deleted, False if no entry existed
        """
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                "DELETE FROM game_summary_cache WHERE game_id = %s",
                (game_id,)
            )
            
            deleted = cursor.rowcount > 0
            self.conn.commit()
            return deleted
        except Exception as e:
            self.conn.rollback()
            raise e
    
    def clear_all_cache(self) -> int:
        """
        Clear all cache entries. Use with caution.
        
        Returns:
            Number of cache entries cleared
        """
        try:
            cursor = self.conn.cursor()
            cursor.execute("DELETE FROM game_summary_cache")
            
            deleted_count = cursor.rowcount
            self.conn.commit()
            return deleted_count
        except Exception as e:
            self.conn.rollback()
            raise e
