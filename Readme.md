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
                12         2RB  2RF  2BB  2BF   1  2 (repeated)
                digits         digits each      |  |
                                                |  `- Action Type (A-Z)
                                                `- Time (3 digits for seconds since game start)
```

Example: `secretkey23041509300001020304001AA051CC100BB102AA`

# Available endpoints

- GET `/` - Health check
- GET `/v0/player/` - Get all players
- GET `/v0/player/{name}` - Add a new player
- GET `/v0/game/player/{player_id}` - Get games for a player
- GET `/v0/game/add/{message}` - Add a new game
- GET `/v0/game/actions/{game_id}` - Get actions for a game

# Database schema
![batabase schema](./database_schema.JPG)