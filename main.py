from fastapi import FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from message_parse import parse_game_string
from db_operations import add_game_db, add_player_db, get_players_db, get_games_db, get_actions_db
import psycopg2
from fastapi import status

app = FastAPI()

# status check
@app.get("/")
def hello():
    return FileResponse("ok.png")

# getters
@app.get("/v0/player/")
async def get_players():
    try:
        return get_players_db()
    except psycopg2.Error as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=e)



@app.get("/v0/games/{player_id}")
async def get_games(player_id: int):
    try:
        return get_games_db(int(player_id))
    except psycopg2.Error as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=e)
    

@app.get("/v0/actions/{game_id}")
async def get_actions(game_id: int):
    try:
        return get_actions_db(int(game_id))
    except psycopg2.Error as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=e)


# setters
@app.get("/v0/player/{name}")
async def add_player(name: str):
    try:
        return {
            "id":add_player_db(name),
            "name":name
            }
    except psycopg2.errors.UniqueViolation as e:
        return f"Player with name {name} already exists."
    except psycopg2.Error as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=e)
    

@app.get("/v0/game/{message}")
async def add_game(message: str):
    try:
        parsed_game = parse_game_string(message)
        date, ids, actions = parsed_game["date"], parsed_game["ids"], parsed_game["actions"]
        return add_game_db(date, ids, actions)
    except psycopg2.Error as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=e)