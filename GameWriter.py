import os
from collections import Counter
from datetime import datetime
from typing import Any, Dict, List, Tuple

import psycopg2
import psycopg2.extras
from psycopg2.pool import SimpleConnectionPool

from compute_elo import compute_new_elo
from CacheManager import CacheManager


def log_game_message(message: str, db_pool) -> int:
    """
    Log a game message into the history table and return the inserted row's ID.
    
    Args:
        message: The message to log
        conn: Database connection object
    Returns:
        The ID of the inserted row
    """
    conn = db_pool.getconn()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO user_message_history (message) VALUES (%s) RETURNING id",
        (message,)
    )
    row_id = cursor.fetchone()[0]
    conn.commit()
    cursor.close()
    db_pool.putconn(conn)
    return row_id


def update_game_message(message_id: int, game_id: int, db_pool) -> None:
    """
    Update a game message in the history table.
    
    Args:
        message_id: The ID of the message to update
        game_id: The Id of the assiociated game
        conn: Database connection object
    """
    conn = db_pool.getconn()
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE user_message_history SET game_id = %s WHERE id = %s",
        (game_id, message_id)
    )
    conn.commit()
    cursor.close()
    db_pool.putconn(conn)


class GameWriter:
    """
    A class to write game data to a PostgreSQL database.
    Provides methods to insert, update, and delete game information.
    """
    
    def __init__(self, db_pool: SimpleConnectionPool):
        """
        Initialize the GameWriter with database connection parameters.
        
        Args:
            db_pool: A connection pool for PostgreSQL database connections
        """
        self.conn = db_pool.getconn()
        self.db_pool = db_pool
        self.conn.autocommit = False
        self.action_types = self._load_action_types()
        self.cache_manager = CacheManager(db_pool)


    def close_connection(self):
        """
        Close the database connection.
        """
        self.db_pool.putconn(self.conn)


    def insert(self, game_type: str, game_date: datetime, game_actions: List[Dict[str, Any]], players_initial_position: List[Dict[str, Any]]) -> int:
        """
        Insert a new game into the database along with all related data.
        
        Args:
            game_type: The type of the game
            game_date: The start time of the game
            game_actions: List of actions performed during the game
            players_initial_position: Initial positions of players
            
        Returns:
            The ID of the inserted game
        """
        try:
            # Insert into game table
            game_id = self._insert_game_entry(
                game_type=game_type, 
                game_date=game_date, 
                game_actions=game_actions, 
                game_duration=game_actions[-1]["offset_time"]
            )
            
            # Insert into player_game 
            player_game_ids = self._insert_player_game_entries(
                game_id=game_id, 
                players_initial_position=players_initial_position
            )
            
            # Create actions compatible array
            actions, in_team_position_time = self._get_game_timeline(
                game_actions=game_actions,
                player_game_ids=player_game_ids,
                players_initial_position=players_initial_position
            )
            
            # Insert into action table
            self._insert_actions(actions=actions)
            
            # Update player_game with the in_team_position_time
            self._update_player_game_in_team_position_time(in_team_position_time=in_team_position_time)
            
            self.conn.commit()
        except Exception as e:
            self.conn.rollback()
            raise e
            
        # Update ELO scores and invalidate cache for affected games
        self._update_elo_scores(game_date)
        # Invalidate cache for all games from this date onwards (due to ELO recalculation)
        try:
            self.cache_manager.invalidate_cache_from_date(game_date)
        except Exception:
            # If cache invalidation fails, don't fail the request
            pass
        return game_id


    def delete_game(self, game_id: int) -> None:
        """
        Delete a game and update ELO scores for all subsequent games.
        
        Args:
            game_id: The ID of the game to delete
        """
        # Get the date of the game
        cursor = self.conn.cursor()
        cursor.execute("SELECT start_time FROM game WHERE id = %s", (game_id,))
        result = cursor.fetchone()
        
        # Delete game
        try:
            cursor.execute("DELETE FROM game WHERE id = %s", (game_id,))
            cursor.execute("UPDATE user_message_history SET game_id = NULL WHERE game_id = %s", (game_id,))
            self.conn.commit()
            self._update_elo_scores(from_datetime=result[0])
            # Invalidate cache for all games from this date onwards (due to ELO recalculation)
            try:
                self.cache_manager.invalidate_cache_from_date(result[0])
            except Exception:
                # If cache invalidation fails, don't fail the request
                pass
        except Exception as e:
            self.conn.rollback()
            raise e


    def _get_cursor(self):
        """
        Get a cursor with dictionary factory.
        
        Returns:
            A database cursor that returns results as dictionaries
        """
        return self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)


    def _load_action_types(self) -> Dict[str, Dict[str, Any]]:
        """
        Load all action types from the database.
        
        Returns:
            Dictionary mapping action names to their properties
        """
        cursor = self._get_cursor()
        cursor.execute("""
            SELECT id, name, actor_team_score_impact, other_team_score_impact 
            FROM action_type
        """)
        
        action_types = {}
        for row in cursor.fetchall():
            action_types[row["name"]] = {
                "id": row["id"],
                "actor_impact": row["actor_team_score_impact"], 
                "other_impact": row["other_team_score_impact"]
            }
        return action_types


    def _calculate_scores(self, game_actions: List[Dict[str, Any]]) -> Tuple[int, int]:
        """
        Calculate the final scores based on game actions.
        
        Args:
            game_actions: List of actions performed during the game
            
        Returns:
            Tuple containing (red_score, blue_score)
        """
        red_score, blue_score = 0, 0
        for action in game_actions:
            action_name = action["name"]
            action_side = action["side"]
            
            actor_impact = self.action_types[action_name]["actor_impact"]
            other_impact = self.action_types[action_name]["other_impact"]
            red_score += actor_impact if action_side == "red" else other_impact
            blue_score += other_impact if action_side == "red" else actor_impact
        
        return red_score, blue_score


    def _insert_game_entry(self, game_type: str, game_date: datetime, game_actions: List[Dict[str, Any]], game_duration: int) -> int:
        """
        Insert a new game entry into the database.
        
        Args:
            game_type: The type of the game
            game_date: The start time of the game
            game_actions: List of actions performed during the game
            game_duration: The duration of the game in seconds
            
        Returns:
            The ID of the inserted game
        """
        try:
            red_score, blue_score = self._calculate_scores(game_actions=game_actions)
            cursor = self.conn.cursor()
            cursor.execute(
                "INSERT INTO game (start_time, fk_game_type, red_final_score, blue_final_score, game_duration) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (game_date, game_type, red_score, blue_score, game_duration)
            )
            return cursor.fetchone()[0]
        except Exception as e:
            self.conn.rollback()
            raise e


    def _insert_player_game_entries(self, game_id: int, players_initial_position: List[Dict[str, Any]]) -> Dict[int, int]:
        """
        Insert player-game relationship entries.
        
        Args:
            game_id: The ID of the game
            players_initial_position: Initial positions of players
            
        Returns:
            Dictionary mapping player IDs to player_game IDs
        """
        player_game_ids = {}
        cursor = self._get_cursor()
        try:
            for player_info in players_initial_position:
                player_id = player_info["id"]
                cursor.execute(
                    "INSERT INTO player_game (fk_game, fk_player, side, elo_score, initial_position) "
                    "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                    (game_id, player_id, player_info["side"], -1, player_info["position"])
                )
                player_game_id = cursor.fetchone()["id"]
                player_game_ids[player_id] = player_game_id
            return player_game_ids
        except Exception as e:
            self.conn.rollback()
            raise e


    def _get_action_type_id(self, action_name: str) -> int:
        """
        Get the ID of an action type by name.
        
        Args:
            action_name: The name of the action type
            
        Returns:
            The ID of the action type
            
        Raises:
            ValueError: If the action type is not found
        """
        cursor = self._get_cursor()
        cursor.execute("SELECT id FROM action_type WHERE name = %s", (action_name,))
        result = cursor.fetchone()
        if result:
            return result[0]
        raise ValueError(f"Action type '{action_name}' not found in the database")


    def _get_game_timeline(self, game_actions: List[Dict[str, Any]], player_game_ids: Dict[int, int], players_initial_position: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[int, List[str]]]:
        """
        Process game actions and generate a timeline.
        
        Args:
            game_actions: List of actions performed during the game
            player_game_ids: Mapping of player IDs to player_game IDs
            players_initial_position: Initial positions of players
            
        Returns:
            Tuple containing (processed_actions, in_team_position_time)
        """
        # Initialize player positions
        player_positions = {}
        for player in players_initial_position:
            player_id = player["id"]
            player_positions[player_id] = {
                "side": player["side"],
                "position": player["position"],
                "player_game_id": player_game_ids[player_id]
            }
        
        processed_actions = []
        in_team_position_time = {}

        # Initialize in_team_position_time with player_game_ids as keys
        for player_id, player_game_id in player_game_ids.items():
            in_team_position_time[player_game_id] = []
        
        for action in game_actions:
            action_name = action["name"]
            action_side = action["side"]
            action_position = action["position"]
            offset_time = action["offset_time"]
            
            # Handle special case: player swaps
            if action_name == "swap_players":
                # Find the players on the specified side and swap their positions
                players_on_side = [pid for pid, pos in player_positions.items() if pos["side"] == action_side]
                
                # Swap positions of the first two players on the side
                pos1 = player_positions[players_on_side[0]]["position"]
                pos2 = player_positions[players_on_side[1]]["position"]
                player_positions[players_on_side[0]]["position"] = pos2
                player_positions[players_on_side[1]]["position"] = pos1
                
                # Add the swap action to the list
                actor_player_id = next(pid for pid, pos in player_positions.items() if (pos["side"] == action_side) and (pos["position"] == "attack"))
                processed_actions.append({
                    "offset_time": offset_time,
                    "fk_action_type": self.action_types["swap_players"]["id"],
                    "position": None,
                    "fk_player_game": player_positions[actor_player_id]["player_game_id"]
                })
                continue
            
            # For other action types, find the player who performed the action
            for player_id, position_info in player_positions.items():
                if (position_info["side"] == action_side) and (position_info["position"] == action_position):
                    processed_actions.append({
                        "offset_time": offset_time,
                        "fk_action_type": self.action_types[action_name]["id"],
                        "position": action_position,
                        "fk_player_game": position_info["player_game_id"]
                    })
                    break
            
            # Record positions for all players at this time point
            for player_id, position_info in player_positions.items():
                player_game_id = position_info["player_game_id"]
                in_team_position_time[player_game_id].append(position_info["position"])
        
        return processed_actions, in_team_position_time


    def _insert_actions(self, actions: List[Dict[str, Any]]) -> None:
        """
        Insert game actions into the database.
        
        Args:
            actions: List of processed actions to insert
        """
        cursor = self._get_cursor()
        try:
            for action in actions:
                cursor.execute(
                    "INSERT INTO action (offset_time, fk_action_type, position, fk_player_game) "
                    "VALUES (%s, %s, %s, %s)",
                    (
                        action["offset_time"],
                        action["fk_action_type"],
                        action["position"],
                        action["fk_player_game"]
                    )
                )
        except Exception as e:
            self.conn.rollback()
            raise e


    def _update_player_game_in_team_position_time(self, in_team_position_time: Dict[int, List[str]]) -> None:
        """
        Update player-game entries with position time statistics.
        
        Args:
            in_team_position_time: Dictionary mapping player_game IDs to lists of positions
        """
        cursor = self._get_cursor()
        try:
            for player_game_id, positions in in_team_position_time.items():
                total_positions = len(positions)
                position_counter = Counter(positions)
                attack_frequency = position_counter.get("attack", 0) / total_positions
                defense_frequency = position_counter.get("defense", 0) / total_positions
                cursor.execute(
                    "UPDATE player_game SET time_in_attack = %s, time_in_defense = %s WHERE id = %s",
                    (attack_frequency, defense_frequency, player_game_id)
                )
        except Exception as e:
            self.conn.rollback()
            raise e


    def _update_elo_scores(self, from_datetime: datetime) -> None:
        """
        Update ELO scores for games after a specific datetime.
        
        Args:
            from_datetime: The datetime from which to start updating ELO scores
        """
        dirty_history = self._get_dirty_history(from_datetime)
        updated_elo_scores = self._get_updated_elo_scores(dirty_history, from_datetime)
        cursor = self._get_cursor()
        try:
            for player_game_id, new_elo in updated_elo_scores.items():
                cursor.execute(
                    "UPDATE player_game SET elo_score = %s WHERE id = %s",
                    (new_elo, player_game_id)
                )
            self.conn.commit()
        except Exception as e:
            self.conn.rollback()
            raise e


    def _get_dirty_history(self, from_datetime: datetime) -> Dict[int, Dict[str, Any]]:
        """
        Get history of games that need ELO score recalculation.
        
        Args:
            from_datetime: The datetime from which to get games
            
        Returns:
            Dictionary of games that need ELO recalculation
        """
        cursor = self._get_cursor()
        cursor.execute("""
            SELECT 
                g.id AS game_id, 
                g.start_time,
                g.red_final_score, 
                g.blue_final_score,
                pg.id AS player_game_id,
                pg.fk_player AS player_id,
                pg.side
            FROM game g
            JOIN player_game pg ON g.id = pg.fk_game
            WHERE g.start_time >= %s
            ORDER BY g.start_time ASC
        """, (from_datetime,))
        games_data = cursor.fetchall()

        dirty_history = {}
        for row in games_data:
            game_id = row["game_id"]
            game_time = row["start_time"]
            red_score = row["red_final_score"]
            blue_score = row["blue_final_score"]
            player_game_id = row["player_game_id"]
            player_id = row["player_id"]
            side = row["side"]
            
            if game_id not in dirty_history:
                dirty_history[game_id] = {
                    'time': game_time,
                    'red_score': red_score,
                    'blue_score': blue_score,
                    'red_team': [],
                    'blue_team': [],
                    'player_games': {}
                }
            
            # Add player to the appropriate team
            if side == 'red':
                dirty_history[game_id]['red_team'].append(player_id)
            else:  # side == 'blue'
                dirty_history[game_id]['blue_team'].append(player_id)
                
            # Store player_game_id for later updates
            dirty_history[game_id]['player_games'][player_id] = player_game_id
        
        return dirty_history
    
    def _get_latest_elo(self, player_id: int, from_datetime: datetime) -> int:
        """
        Get the latest ELO score for a player before a specific datetime.
        
        Args:
            player_id: The ID of the player
            from_datetime: The datetime before which to find the latest ELO
            
        Returns:
            The player's latest ELO score or 1000 if no previous score exists
        """
        cursor = self._get_cursor()
        cursor.execute("""
            SELECT pg.elo_score as latest_elo
            FROM player_game pg
            JOIN game g ON pg.fk_game = g.id
            WHERE pg.fk_player = %s AND g.start_time < %s
            ORDER BY g.start_time DESC
            LIMIT 1
        """, (player_id, from_datetime))
        
        result = cursor.fetchone()
        return result["latest_elo"] if result else 1000


    def _get_updated_elo_scores(self, dirty_history: Dict[int, Dict[str, Any]], from_datetime: datetime) -> Dict[int, float]:
        """
        Calculate updated ELO scores for all affected games.
        
        Args:
            dirty_history: Dictionary of games that need ELO recalculation
            from_datetime: The datetime from which to start recalculation
            
        Returns:
            Dictionary mapping player_game IDs to new ELO scores
        """
        updated_elo_scores = {}  # {player_game_id: new_elo_score}
        player_current_elo = {}  # Keep track of each player's current ELO
        
        for game_id, game_data in sorted(dirty_history.items(), key=lambda x: x[1]['time']):
            red_score = game_data['red_score']
            blue_score = game_data['blue_score']
            red_team = game_data['red_team']
            blue_team = game_data['blue_team']
            player_games = game_data['player_games']
            
            # Get current ELO for each player (either from our tracking or from database)
            player_elos = {}
            for player_id in red_team + blue_team:
                if player_id in player_current_elo:
                    player_elos[player_id] = player_current_elo[player_id]
                else:
                    player_elos[player_id] = self._get_latest_elo(player_id, from_datetime)

            teams_data = [
                {'team': red_team, 'score': red_score, 'opponent_team': blue_team, 'opponent_score': blue_score},
                {'team': blue_team, 'score': blue_score, 'opponent_team': red_team, 'opponent_score': red_score}
            ]
            
            for team_info in teams_data:
                team = team_info['team']
                score = team_info['score']
                opponent_team = team_info['opponent_team']
                opponent_score = team_info['opponent_score']
                
                for player_id in team:
                    teammate_id = [p for p in team if p != player_id][0]
                    new_elo = compute_new_elo(
                        player_elos[player_id],
                        player_elos[teammate_id],
                        player_elos[opponent_team[0]],
                        player_elos[opponent_team[1]],
                        score,
                        opponent_score
                    )
                    new_elo = float(new_elo)
                    player_game_id = player_games[player_id]
                    updated_elo_scores[player_game_id] = new_elo
                    player_current_elo[player_id] = new_elo
                    
        return updated_elo_scores