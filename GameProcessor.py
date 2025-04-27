import os
from datetime import datetime
from typing import Dict, List
from compure_elo import compute_new_elo
import psycopg2
import psycopg2.extras
from collections import Counter
from dotenv import load_dotenv

load_dotenv(dotenv_path=".env")

db_params = {
    "dbname": os.getenv("dbname"),
    "user": os.getenv("dbuser"),
    "password": os.getenv("dbpassword"),
    "host": os.getenv("dbhost"),
    "port": os.getenv("dbport")
}


def log_game_message(message: str) -> None:
    """Log the game message into a history table."""
    conn = psycopg2.connect(**db_params)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO user_message_history (message) VALUES (%s)",
        (message,)
    )
    conn.commit()
    cursor.close()
    conn.close()


class GameProcessor:
    def __init__(self):
        self.conn = psycopg2.connect(**db_params)
        self.conn.autocommit = False
        self.action_types = self._load_action_types()
    

    def close_connection(self):
        self.conn.close()


    def insert(self, game_type: str, game_date: datetime, game_actions: List[Dict], players_initial_position: List[Dict]):
        try:
            # Insert into game table
            game_id = self.insert_game_entry(game_type=game_type, game_date=game_date, game_actions=game_actions)
            # Insert into player_game 
            player_game_ids = self.insert_player_game_entries(game_id=game_id, players_initial_position=players_initial_position)
            # Create actions compatible array
            actions, in_team_position_time = self.get_game_timeline(
                game_actions=game_actions,
                player_game_ids=player_game_ids,
                players_initial_position=players_initial_position
            )
            # Insert into action table
            self.insert_actions(actions=actions)
            # Update player_game with the in_team_position_time
            self.update_player_game_in_team_position_time(in_team_position_time=in_team_position_time)
            self.conn.commit()
        except Exception as e:
            self.conn.rollback()
            raise e
        self.update_elo_scores(game_date)
        return game_id
        
    
    def update_elo_scores(self, from_datetime):
        dirty_history = self._get_dirty_history(from_datetime)
        updated_elo_scores = self._get_updated_elo_scores(dirty_history, from_datetime)
        try:
            cursor = self.conn.cursor()
            for player_game_id, new_elo in updated_elo_scores.items():
                cursor.execute(
                    "UPDATE player_game SET elo_score = %s WHERE id = %s",
                    (new_elo, player_game_id)
                )
            self.conn.commit()
        except Exception as e:
            self.conn.rollback()
            raise e
        

    def delete_game(self, game_id):
        # get the date of the game
        cursor = self.conn.cursor()
        cursor.execute("SELECT start_time FROM game WHERE id = %s", (game_id,))
        result = cursor.fetchone()
        # delete game_id
        try:
            cursor.execute("DELETE FROM game WHERE id = %s", (game_id,))
            self.conn.commit()
            self.update_elo_scores(from_datetime=result[0])
        except Exception as e:
            self.conn.rollback()
            raise e


    def _load_action_types(self):
        cursor = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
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
    

    def _calculate_scores(self, game_actions):
        red_score, blue_score = 0, 0
        for action in game_actions:
            action_name = action["name"]
            action_side = action["side"]
            
            actor_impact = self.action_types[action_name]["actor_impact"]
            other_impact = self.action_types[action_name]["other_impact"]
            red_score += actor_impact if action_side == "red" else other_impact
            blue_score += other_impact if action_side == "red" else actor_impact
        
        return red_score, blue_score
    
    
    def insert_game_entry(self, game_type, game_date, game_actions) -> int:
        try:
            red_score, blue_score = self._calculate_scores(game_actions=game_actions)
            cursor = self.conn.cursor()
            cursor.execute(
                "INSERT INTO game (start_time, fk_game_type, red_final_score, blue_final_score) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (game_date, game_type, red_score, blue_score)
            )
            return cursor.fetchone()[0]
        except Exception as e:
            self.conn.rollback()
            raise e
        

    def insert_player_game_entries(self, game_id: int, players_initial_position: List[Dict]) -> Dict:
        player_game_ids = {}
        cursor = self.conn.cursor()
        try:
            for player_info in players_initial_position:
                player_id = player_info["id"]
                cursor.execute(
                    "INSERT INTO player_game (fk_game, fk_player, side, elo_score, initial_position) "
                    "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                    (game_id, player_id, player_info["side"], -1, player_info["position"])
                )
                player_game_id = cursor.fetchone()[0]
                player_game_ids[player_id] = player_game_id
            return player_game_ids
        except Exception as e:
            self.conn.rollback()
            raise e
    

    def get_action_type_id(self, action_name):
        cursor = self.conn.cursor()
        cursor.execute("SELECT id FROM action_type WHERE name = %s", (action_name,))
        result = cursor.fetchone()
        if result:
            return result[0]
        raise ValueError(f"Action type '{action_name}' not found in the database")
    

    def get_game_timeline(self, game_actions, player_game_ids, players_initial_position):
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
    

    def insert_actions(self, actions):
        cursor = self.conn.cursor()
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
        

    def update_player_game_in_team_position_time(self, in_team_position_time):
        cursor = self.conn.cursor()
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


    def _get_dirty_history(self, from_datetime):
        cursor = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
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
        

    def _get_latest_elo(self, player_id, from_datetime):
        cursor = self.conn.cursor()
        cursor.execute("""
            SELECT pg.elo_score
            FROM player_game pg
            JOIN game g ON pg.fk_game = g.id
            WHERE pg.fk_player = %s AND g.start_time < %s
            ORDER BY g.start_time DESC
            LIMIT 1
        """, (player_id, from_datetime))
        
        result = cursor.fetchone()
        return result[0] if result else 1000
        

    def _get_updated_elo_scores(self, dirty_history, from_datetime):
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


"""     def _calculate_new_elo(self, player_elo, teammate_elo, opponent1_elo, opponent2_elo, team_score, opponent_score, k_factor=32):
        # Calculate team ELO averages
        team_elo = (player_elo + teammate_elo) / 2
        opponent_elo = (opponent1_elo + opponent2_elo) / 2
        # Calculate expected win probability using standard ELO formula
        expected_win_prob = 1 / (1 + 10**((opponent_elo - team_elo) / 400))
        # Determine actual result (1 for win, 0 for loss)
        actual_result = 1.0 if team_score > opponent_score else 0.0
        # Calculate score difference multiplier
        score_diff = abs(team_score - opponent_score)
        score_multiplier = 1.0 + (score_diff / 10.0)
        # Calculate ELO change
        elo_change = k_factor * (actual_result - expected_win_prob) * score_multiplier
        # Calculate and return new ELO
        new_elo = round(player_elo + elo_change)
        return new_elo """