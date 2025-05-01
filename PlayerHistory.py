import os
from typing import Dict, List

import psycopg2
import psycopg2.extras

class PlayerHistory:
    def __init__(self, db_params):
        self.conn = psycopg2.connect(**db_params)
        self.conn.autocommit = False
    

    def close_connection(self):
        self.conn.close()


    def get_players(self) -> List[Dict]:
        cursor = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        query = "SELECT id, username FROM player WHERE is_active = true AND is_competitive = true ORDER BY username ASC" 
        cursor.execute(query)
        players = cursor.fetchall()
        cursor.close()
        return players


    def get_players_elo(self) -> List[Dict]:
        # for each player get the last elo score per time
        cursor = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        query = """
            WITH latest_games AS (
                SELECT 
                    pg.fk_player,
                    pg.elo_score,
                    g.start_time,
                    ROW_NUMBER() OVER (PARTITION BY pg.fk_player ORDER BY g.start_time DESC) as rn
                FROM player_game pg
                JOIN game g ON pg.fk_game = g.id
            )
            SELECT 
                p.id as player_id,
                p.username,
                COALESCE(lg.elo_score, 1000) as elo_score
            FROM player p
            LEFT JOIN latest_games lg ON p.id = lg.fk_player AND lg.rn = 1
            WHERE p.is_active = true and p.is_competitive = true
            ORDER BY elo_score DESC, p.username ASC
        """
        cursor.execute(query)
        elo_per_player = []
        for row in cursor.fetchall():
            elo_per_player.append({
                'player_id': row["player_id"],
                'username': row['username'], 
                'elo_score': row['elo_score']
            })
        cursor.close()
        return elo_per_player