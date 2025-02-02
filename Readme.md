# To install dependencies (and run the server)
```
py -m venv .venv 

.venv\Scripts\activate

pip install -r requirements.txt

# add the environment variables

uvicorn --port 5000 --host 127.0.0.1 main:app --reload
```

# Message format
```
[Secret Key][YYMMDDHHMMSS][ID1][ID2][ID3][ID4][Actions.........]
            |____________||____|____|____|___||________________|
                12          2     2   2    2    3  1  1 (repeated)
                digits         digits each      |  |  |
                                                |  |  `- Action Type (A-Z)
                                                |  `- Position (0-3: RB,RF,BB,BF)
                                                `- Time (3 digits for seconds since game start)
```

Example: `secretkey230415093000010203040012A0510C1002B1023A`

# Available endpoints

- GET `/` - Health check
- GET `/v0/player/` - Get all players
- GET `/v0/player/{name}` - Add a new player
- GET `/v0/game/player/{player_id}` - Get games for a player
- GET `/v0/game/add/{message}` - Add a new game
- GET `/v0/game/actions/{game_id}` - Get actions for a game

# Database schema
![batabase schema](./database_schema.JPG)