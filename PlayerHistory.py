import os
from datetime import datetime
from typing import Dict, List
from compure_elo import compute_new_elo
import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

load_dotenv(dotenv_path=".env")

db_params = {
    "dbname": os.getenv("dbname"),
    "user": os.getenv("dbuser"),
    "password": os.getenv("dbpassword"),
    "host": os.getenv("dbhost"),
    "port": os.getenv("dbport")
}


class PlayerHistory:
    def __init__(self):
        self.conn = psycopg2.connect(**db_params)
        self.conn.autocommit = False
    

    def close_connection(self):
        self.conn.close()


    def get_elo_per_player(self):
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
            ORDER BY elo_score DESC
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