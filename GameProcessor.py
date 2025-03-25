import os
from datetime import datetime
from typing import List, Dict, Tuple

import psycopg2
from dotenv import load_dotenv

load_dotenv(dotenv_path=".env")

db_params = {
    "dbname": os.getenv("dbname"),
    "user": os.getenv("dbuser"),
    "password": os.getenv("dbpassword"),
    "host": os.getenv("dbhost"),
    "port": os.getenv("dbport")
}

class GameProcessor:
    def __init__(self):
        self.conn = psycopg2.connect(**db_params)
        self.conn.autocommit = False


    def insert_raw_game(self, game_type, game_date, game_players, game_actions) -> int:
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                """
                INSERT INTO public.game (
                    start_time, 
                    fk_rb_init, 
                    fk_rf_init, 
                    fk_bb_init, 
                    fk_bf_init, 
                    fk_game_type
                ) VALUES (%s, %s, %s, %s, %s, %s) 
                RETURNING id
                """,
                (
                    game_date,
                    game_players["rb"],
                    game_players["rf"],
                    game_players["bb"],
                    game_players["bf"],
                    game_type
                )
            )
            
            game_id = cursor.fetchone()[0]
            for action in game_actions:
                cursor.execute(
                    """
                    INSERT INTO public.action (
                        offset_time, 
                        fk_action_type, 
                        fk_game
                    ) VALUES (%s, %s, %s)
                    """,
                    (
                        action["offset_time"],
                        action["action_type_id"],
                        game_id
                    )
                )
            self.conn.commit()
            return game_id
    
        except Exception as e:
            self.conn.rollback()
            raise e
        

    def _get_game_history(self, game_id: int) -> Dict:
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT 
                    g.id, 
                    g.start_time, 
                    gt.name as game_type,
                    g.fk_rb_init as rb_player,
                    g.fk_rf_init as rf_player,
                    g.fk_bb_init as bb_player,
                    g.fk_bf_init as bf_player
                FROM game g
                JOIN game_type gt ON g.fk_game_type = gt.id
                WHERE g.id = %s
            """, (game_id,))
            
            game_info = cur.fetchone()
            
            cur.execute("""
                SELECT 
                    a.id, 
                    a.offset_time, 
                    at.name as action_name, 
                    at.actor_position,
                    at.blue_score_change,
                    at.red_score_change
                FROM action a
                JOIN action_type at ON a.fk_action_type = at.id
                WHERE a.fk_game = %s
                ORDER BY a.offset_time
            """, (game_id,))
            
            actions = cur.fetchall()
            
            return {
                'game_id': game_info[0],
                'start_time': game_info[1],
                'game_type': game_info[2],
                'initial_players': {
                    'rb': game_info[3],
                    'rf': game_info[4],
                    'bb': game_info[5],
                    'bf': game_info[6]
                },
                'actions': [
                    {
                        'id': action[0],
                        'offset_time': action[1],
                        'action_name': action[2],
                        'actor_position': action[3],
                        'blue_score_change': action[4],
                        'red_score_change': action[5]
                    } for action in actions
                ]
            }


    def process_game_history(self, game_id: int) -> Tuple[Dict, List[Dict]]:
        game_details = self._get_game_history(game_id)
        game_score = {'blue': 0, 'red': 0}
        player_positions = game_details['initial_players'].copy()
        last_swap_time = {'last_time_r_swap': 0, 'last_time_b_swap': 0}
        player_score = {player: 0 for player in player_positions.values()}
        player_time_forward = {player: 0 for player in player_positions.values()}

        for action in game_details['actions'][1:-1]:
            # update game score
            game_score['blue'] += action['blue_score_change']
            game_score['red'] += action['red_score_change']
            if action['actor_position']:
                # update player scores
                current_actor = player_positions[action['actor_position']]
                player_score[current_actor] += action['blue_score_change'] + action['red_score_change']
            elif action['action_name'].lower().startswith('swap'):
                # update players positions and time forward
                swap_side = action['action_name'].lower().split('swap')[1][0] # b or r
                player_positions[swap_side + 'f'], player_positions[swap_side + 'b'] = player_positions[swap_side + 'b'], player_positions[swap_side + 'f']
                player_time_forward[player_positions[swap_side + 'f']] = action['offset_time'] - last_swap_time['last_time_' + swap_side + '_swap']
                last_swap_time['last_time_' + swap_side + '_swap'] = action['offset_time']

        # update time forward for end of game
        player_time_forward[player_positions['bf']] = game_details['actions'][-1]['offset_time'] - last_swap_time['last_time_b_swap']
        player_time_forward[player_positions['rf']] = game_details['actions'][-1]['offset_time'] - last_swap_time['last_time_r_swap']

        game_history = {
            "game_id": game_details['game_id'],
            "blue_score": game_score['blue'],
            "red_score": game_score['red'],
            "duration": game_details['actions'][-1]['offset_time'],
        }

        players_history = [
            {
                "player_id": player,
                "cumulative_score": player_score[player],
                "time_forward": player_time_forward[player],
                "elo_score": 1000
            } for player in player_score
        ]

        return game_history, players_history
    
    def close_connection(self):
        self.conn.close()