from typing import Any, Dict, List, Optional

import psycopg2
import psycopg2.extras
from psycopg2.pool import SimpleConnectionPool

from CacheManager import CacheManager


class GameReader:
    """
    A class to read game data from a PostgreSQL database.
    Provides methods to retrieve game information, timelines, and summaries.
    """
    
    def __init__(self, db_pool: SimpleConnectionPool):
        """
        Initialize the GameReader with database connection parameters.
        
        Args:
            db_params: Dictionary containing PostgreSQL connection parameters
        """
        self.conn = db_pool.getconn()
        self.db_pool = db_pool
        self.cache_manager = CacheManager(db_pool)


    def close_connection(self):
        """
        Close the database connection.
        """
        # Release both the reader's own connection and the cache manager's connection
        self.db_pool.putconn(self.conn)
        if self.cache_manager:
            self.cache_manager.close_connection()


    def _get_cursor(self):
        """
        Get a cursor with dictionary factory.
        
        Returns:
            A database cursor that returns results as dictionaries
        """
        return self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)


    def _get_game_basic_info(self, game_id: int) -> Optional[Dict[str, Any]]:
        """
        Get basic information about a game.
        
        Args:
            game_id: The ID of the game
            
        Returns:
            Dictionary with game information or None if game doesn't exist
        """
        cursor = self._get_cursor()
        cursor.execute("""
            SELECT 
                g.id, 
                g.start_time, 
                gt.name as game_type,
                g.red_final_score, 
                g.blue_final_score,
                g.game_duration as duration
            FROM game g
            JOIN game_type gt ON g.fk_game_type = gt.id
            WHERE g.id = %s
        """, (game_id,))
        
        return cursor.fetchone()


    def _get_players_by_game(self, game_id: int) -> List[Dict[str, Any]]:
        """
        Get all players that participated in a game.
        
        Args:
            game_id: The ID of the game
            
        Returns:
            List of player information dictionaries
        """
        cursor = self._get_cursor()
        cursor.execute("""
            SELECT 
                p.id as player_id,
                p.username,
                pg.id as player_game_id,
                CASE WHEN p.is_competitive = false THEN NULL ELSE pg.elo_score END as elo_score,
                pg.side,
                pg.time_in_attack,
                pg.initial_position
            FROM player_game pg
            JOIN player p ON pg.fk_player = p.id
            WHERE pg.fk_game = %s
            ORDER BY pg.side, pg.initial_position
        """, (game_id,))
        
        return cursor.fetchall()


    def _get_game_actions(self, game_id: int) -> List[Dict[str, Any]]:
        """
        Get all actions performed during a game.
        
        Args:
            game_id: The ID of the game
            
        Returns:
            List of action information dictionaries
        """
        cursor = self._get_cursor()
        cursor.execute("""
            SELECT 
                a.offset_time,
                at.name as action_type,
                p.username,
                pg.side,
                a.position
            FROM action a
            JOIN player_game pg ON a.fk_player_game = pg.id
            JOIN player p ON pg.fk_player = p.id
            JOIN action_type at ON a.fk_action_type = at.id
            WHERE pg.fk_game = %s
            ORDER BY a.offset_time
        """, (game_id,))
        
        return cursor.fetchall()


    def _get_player_action_frequencies(self, player_game_id: int) -> Dict[str, Dict[str, int]]:
        """
        Get the frequency of each action type for a player in a game, broken down by position.
        
        Args:
            player_game_id: The ID of the player-game relationship
            
        Returns:
            Dictionary mapping action types to position frequencies: 
            {action_type: {"attack": count, "defense": count, "total": count}}
        """
        cursor = self._get_cursor()
        cursor.execute("""
            SELECT 
                at.name as action_type,
                a.position,
                COUNT(*) as count
            FROM action a
            JOIN action_type at ON a.fk_action_type = at.id
            WHERE a.fk_player_game = %s
            AND at.name != 'swap_players'
            GROUP BY at.name, a.position
        """, (player_game_id,))
        
        actions = cursor.fetchall()
        
        # Initialize the result dictionary
        result = {}
        
        # Process each action and position combination
        for action in actions:
            action_type = action["action_type"]
            position = action["position"]
            count = action["count"]
            
            # Initialize the action type entry if it doesn't exist
            if action_type not in result:
                result[action_type] = {
                    "attack": 0,
                    "defense": 0
                }
            
            # Update the counts
            if position:
                result[action_type][position] = count
        
        return result


    def _organize_players_by_team(self, players: List[Dict[str, Any]], include_action_frequencies: bool = False) -> Dict[str, List[Dict[str, Any]]]:
        """
        Organize players into red and blue teams.
        
        Args:
            players: List of player information dictionaries
            include_action_frequencies: Whether to include action frequency data
            
        Returns:
            Dictionary with 'red_team' and 'blue_team' lists
        """
        red_team = []
        blue_team = []
        
        for player in players:
            player_data = {
                "player_id": player["player_id"],
                "username": player["username"],
                "elo_score": player["elo_score"],
                "time_in_attack": player["time_in_attack"],
            }
            
            if include_action_frequencies and "player_game_id" in player:
                player_data["action_frequencies"] = self._get_player_action_frequencies(player["player_game_id"])
            
            if player["side"] == "red":
                red_team.append(player_data)
            else:
                blue_team.append(player_data)
                
        return {"red_team": red_team, "blue_team": blue_team}


    def get_game_timeline(self, game_id: int) -> Optional[Dict[str, Any]]:
        """
        Get a detailed timeline of a game including all actions.
        
        Args:
            game_id: The ID of the game
            
        Returns:
            Dictionary with game information and timeline or None if game doesn't exist
        """
        game_info = self._get_game_basic_info(game_id)
        if not game_info:
            return None
        
        players = self._get_players_by_game(game_id)
        teams = self._organize_players_by_team(players)
        actions = self._get_game_actions(game_id)
        
        # Build the timeline
        timeline = []
        for action in actions:
            timeline_item = {
                "time": action["offset_time"],
                "action_type": action["action_type"],
                "player_username": action["username"],
                "side": action["side"],
                "position": action["position"] or ""
            }
            timeline.append(timeline_item)
        
        # Prepare the response
        return {
            "game_id": game_info["id"],
            "start_time": game_info["start_time"],
            "game_type": game_info["game_type"],
            "final_score_red": game_info["red_final_score"],
            "final_score_blue": game_info["blue_final_score"],
            "red_team": teams["red_team"],
            "blue_team": teams["blue_team"],
            "timeline": timeline
        }

    def get_game_summary(self, game_id: int) -> Optional[Dict[str, Any]]:
        """
        Get a summary of a single game with player statistics.
        Uses cache when available to improve performance.
        
        Args:
            game_id: The ID of the game
                
        Returns:
            Dictionary with game summary information or None if game doesn't exist
        """
        # Try to get from cache first
        cached_summary = self.cache_manager.get_cached_game_summary(game_id)
        if cached_summary is not None:
            return cached_summary
        
        # If not in cache, compute the summary
        game_info = self._get_game_basic_info(game_id)
        if not game_info: 
            return None
        
        players = self._get_players_by_game(game_id)
        teams = self._organize_players_by_team(players, include_action_frequencies=True)
        
        # Format the game summary
        summary = {
            "game_id": game_info["id"],
            "date": game_info["start_time"],
            "game_type": game_info["game_type"],
            "red_score": game_info["red_final_score"],
            "blue_score": game_info["blue_final_score"],
            "duration_seconds": game_info["duration"],
            "red_team": teams["red_team"],
            "blue_team": teams["blue_team"],
        }
        
        # Store in cache for future use
        try:
            self.cache_manager.store_game_summary(game_id, summary)
        except Exception as e:
            # If cache storage fails, don't fail the request
            pass
        print(summary)
        return summary


    def get_all_games_summary(
        self,
        player_id: Optional[int] = None,
        page: Optional[int] = None,
        page_size: Optional[int] = None,
    ) -> List[Dict[str, Any] | None]:
        """
        Get summaries of games.

        Args:
            player_id: Optional ID of the player to filter games by.
            page: Optional page number (1-indexed) for pagination.
            page_size: Optional number of items per page. When provided, pagination
                is applied; otherwise all games are returned.
            
        Returns:
            List of game summary dictionaries
        """
        cursor = self._get_cursor()

        # Build base query and parameters dynamically
        query_parts = [
            "SELECT g.id",
            "FROM game g",
        ]
        params = []

        if player_id is not None:
            query_parts.append("JOIN player_game pg ON g.id = pg.fk_game")
            query_parts.append("WHERE pg.fk_player = %s")
            params.append(player_id)

        query_parts.append("ORDER BY g.start_time DESC")

        if page_size is not None:
            page_value = page if page is not None else 1
            offset = (page_value - 1) * page_size
            query_parts.append("LIMIT %s OFFSET %s")
            params.extend([page_size, offset])

        query = "\n".join(query_parts)
        cursor.execute(query, tuple(params))

        game_data = cursor.fetchall()
        print(game_data)
        games_summary = [self.get_game_summary(game["id"]) for game in game_data]

        return games_summary
