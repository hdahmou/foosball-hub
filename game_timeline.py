import os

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

def game_timeline(game_id: int):
    conn = psycopg2.connect(**db_params)
    cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    
    # Verify game exists
    cursor.execute("""
        SELECT g.id, g.start_time, gt.name as game_type, g.red_final_score, g.blue_final_score 
        FROM game g
        JOIN game_type gt ON g.fk_game_type = gt.id
        WHERE g.id = %s
    """, (game_id,))
    
    game_info = cursor.fetchone()
    if not game_info:
        conn.close()
        return None
    
    # Get players information
    cursor.execute("""
        SELECT 
            p.id as player_id,
            p.username,
            pg.initial_position,
            pg.elo_score,
            pg.side,
            pg.time_in_attack
        FROM player_game pg
        JOIN player p ON pg.fk_player = p.id
        WHERE pg.fk_game = %s
        ORDER BY pg.side, pg.initial_position
    """, (game_id,))
    
    players = cursor.fetchall()
    red_team = []
    blue_team = []
    # Organize players by team
    for player in players:
        player_data = {
            "player_id": player["player_id"],
            "username": player["username"],
            "initial_position": player["initial_position"],
            "elo_score": player["elo_score"],
            "time_in_attack": player["time_in_attack"],
        }
        
        if player["side"] == "red":
            red_team.append(player_data)
        else:
            blue_team.append(player_data)
    
    # Get all actions in the game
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
    
    actions = cursor.fetchall()
    
    # Build the timeline with running scores
    timeline = []
    
    for action in actions:
        actor_side = action["side"]
        action_type = action["action_type"]
        
        timeline_item = {
            "time": action["offset_time"],
            "action_type": action_type,
            "player_username": action["username"],
            "side": actor_side,
            "position": action["position"] or ""
        }
        timeline.append(timeline_item)
    
    # Prepare the response
    response = {
        "game_id": game_info["id"],
        "start_time": game_info["start_time"],
        "game_type": game_info["game_type"],
        "final_score_red": game_info["red_final_score"],
        "final_score_blue": game_info["blue_final_score"],
        "red_team": red_team,
        "blue_team": blue_team,
        "timeline": timeline
    }
    conn.close()
    return response


def get_all_games_summary():
    conn = psycopg2.connect(**db_params)
    cursor = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    
    # Get all games with their basic info
    cursor.execute("""
        SELECT 
            g.id, 
            g.start_time, 
            gt.name as game_type, 
            g.red_final_score, 
            g.blue_final_score,
            (SELECT MAX(a.offset_time) FROM action a 
            JOIN player_game pg ON a.fk_player_game = pg.id 
            WHERE pg.fk_game = g.id) as duration
        FROM game g
        JOIN game_type gt ON g.fk_game_type = gt.id
        ORDER BY g.start_time DESC
    """)
    
    games = cursor.fetchall()
    games_summary = []
    
    for game in games:
        game_id = game["id"]
        
        # Get players information for this game
        cursor.execute("""
            SELECT 
                p.id as player_id,
                p.username,
                pg.initial_position,
                pg.side,
                pg.time_in_attack,
                pg.elo_score
            FROM player_game pg
            JOIN player p ON pg.fk_player = p.id
            WHERE pg.fk_game = %s
            ORDER BY pg.side, pg.initial_position
        """, (game_id,))
        
        players = cursor.fetchall()
        red_team = []
        blue_team = []
        
        # Organize players by team
        for player in players:
            player_data = {
                "player_id": player["player_id"],
                "username": player["username"],
                "position": player["initial_position"],
                "time_in_attack": player["time_in_attack"],
                "elo_score": player["elo_score"]
            }
            
            if player["side"] == "red":
                red_team.append(player_data)
            else:
                blue_team.append(player_data)
        
        # Format the game summary
        game_summary = {
            "game_id": game["id"],
            "date": game["start_time"],
            "game_type": game["game_type"],
            "red_score": game["red_final_score"],
            "blue_score": game["blue_final_score"],
            "duration_seconds": game["duration"] if game["duration"] is not None else 0,
            "red_team": red_team,
            "blue_team": blue_team,
        }
        
        games_summary.append(game_summary)
    
    conn.close()
    return games_summary