import os
from datetime import datetime
from typing import List, Dict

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

############################################
# Game oprations
############################################
def add_game_db(game_type, game_date, game_players, game_actions):
    try:
        with psycopg2.connect(**db_params) as conn:
            game_id = insert_game_and_actions(conn, game_type, game_date, game_players, game_actions)
            return {
                "id": game_id
            } | {
                "game_type": game_type,
                "date": game_date,
                "players": game_players,
                "actions": game_actions
            }
    except psycopg2.Error as e:
        return f"Database error: {e}"
    

def insert_game_and_actions(
    conn: psycopg2.extensions.connection,
    game_type: int,
    game_date: datetime,
    game_players: Dict, # keys are "rf", "rb", "bf", "bb" and values are player ids
    game_actions: List[Dict] # list of dicts, each containing offset_time and action_type_id
) -> int:
    try:
        # Create a cursor
        cursor = conn.cursor()
        
        # Insert the game record
        cursor.execute(
            """
            INSERT INTO public.game (
                start_time, 
                fk_rb, 
                fk_rf, 
                fk_bb, 
                fk_bf, 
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
        
        # Get the inserted game's ID
        game_id = cursor.fetchone()[0]
        
        # Insert all actions for this game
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
        
        # Commit the transaction
        conn.commit()
        
        return game_id
    
    except Exception as e:
        # Roll back the transaction in case of error
        conn.rollback()
        raise e
    
    finally:
        # Close the cursor
        if 'cursor' in locals():
            cursor.close()

############################################
# Player oprations
############################################
def add_player_db(name):
    try:
        with psycopg2.connect(**db_params) as conn:
            with conn.cursor() as cur:
                # Execute the query with parameters
                cur.execute("INSERT INTO Player (name) VALUES (%s) RETURNING id;", (name,))
                player_id = cur.fetchone()[0]
                conn.commit()
                return player_id
    except psycopg2.Error as e:
        conn.rollback()
        raise e


def get_players_db():
    try:
        with psycopg2.connect(**db_params) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, name FROM Player;")
                players = cur.fetchall()
                return [{"id": p[0], "name": p[1]} for p in players]
    except psycopg2.Error as e:
        conn.rollback()
        raise e