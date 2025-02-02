import os
from datetime import datetime
from typing import List, Tuple

import psycopg2
from dotenv import load_dotenv

load_dotenv(dotenv_path=".env")

id_position_map = {
    0: "RB",
    1: "RF",
    2: "BB",
    3: "BF"
}
db_params = {
    "dbname": os.getenv("dbname"),
    "user": os.getenv("dbuser"),
    "password": os.getenv("dbpassword"),
    "host": os.getenv("dbhost"),
    "port": os.getenv("dbport")
}

def insert_game_and_actions(
    conn: psycopg2.extensions.connection,
    game_date: datetime,
    player_ids: Tuple[int, int, int, int],
    actions: List[Tuple[int, str, str]]
) -> int:
    action_type_query = """
        SELECT name, id FROM ActionType 
        WHERE name = ANY(%s);
    """
    
    action_type_names = list(set(action[2] for action in actions))
    
    try:
        with conn.cursor() as cur:
            cur.execute(action_type_query, (action_type_names,))
            action_type_map = dict(cur.fetchall())
            
            missing_types = set(action_type_names) - set(action_type_map.keys())
            if missing_types:
                raise ValueError(f"Action types not found: {missing_types}")
            
            times, positions, action_types = zip(*actions)
            action_type_ids = [action_type_map[act_type] for act_type in action_types]
            
            query = """
                WITH new_game AS (
                    INSERT INTO Game (date, RB, RF, BB, BF)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id
                )
                INSERT INTO Action (time, position, game_id, action_type_id)
                SELECT 
                    time_value,
                    position_value,
                    (SELECT id FROM new_game),
                    action_type_id
                FROM unnest(
                    ARRAY[%s]::integer[],
                    ARRAY[%s]::varchar[],
                    ARRAY[%s]::integer[]
                ) AS t(time_value, position_value, action_type_id)
                RETURNING game_id;
            """
            
            cur.execute(query, (
                game_date,
                *player_ids,
                list(times),
                list(positions),
                action_type_ids
            ))
            game_id = cur.fetchone()[0]
            conn.commit()
            return game_id
            
    except psycopg2.Error as e:
        conn.rollback()
        raise e

    

def add_game_db(date, ids, actions):
    try:
        with psycopg2.connect(**db_params) as conn:
            game_id = insert_game_and_actions(conn, date, ids, actions)
            return {
                "id": game_id,
                "date": date,
                "ids": ids,
                "actions": actions
            }
    except psycopg2.Error as e:
        return f"Database error: {e}"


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
    

def get_games_db(player_id):
    try:
        with psycopg2.connect(**db_params) as conn:
            with conn.cursor() as cur:
                query = """
                    SELECT 
                        g.id, g.date, p1.name, p2.name, p3.name, p4.name
                    FROM Game g
                    JOIN Player p1 ON g.RB = p1.id
                    JOIN Player p2 ON g.RF = p2.id
                    JOIN Player p3 ON g.BB = p3.id
                    JOIN Player p4 ON g.BF = p4.id
                    WHERE g.RB = %s OR g.RF = %s OR g.BB = %s OR g.BF = %s;
                """
                cur.execute(query, (player_id, player_id, player_id, player_id))
                games = cur.fetchall()
                return [
                    {
                        "id": g[0],
                        "date": g[1],
                        "RB": g[2],
                        "RF": g[3],
                        "BB": g[4],
                        "BF": g[5]
                    }
                    for g in games
                ]
    except psycopg2.Error as e:
        conn.rollback()
        raise e
    

def get_actions_db(game_id):
    try:
        with psycopg2.connect(**db_params) as conn:
            with conn.cursor() as cur:
                query = """
                    SELECT 
                        a.time, a.position, at.name
                    FROM Action a
                    JOIN ActionType at ON a.action_type_id = at.id
                    WHERE a.game_id = %s;
                """
                cur.execute(query, (game_id,))
                actions = cur.fetchall()
                return [
                    {
                        "time": a[0],
                        "position": a[1],
                        "action_type": a[2]
                    }
                    for a in actions
                ]
    except psycopg2.Error as e:
        conn.rollback()
        raise e
