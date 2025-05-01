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
[YYMDHMS][ID1][ID2][ID3][ID4][T][Actions........]
|_______||____|____|____|___||_|________________|
    8      RF   RB   BF  BB   1   2  1 (repeated)
                2 each            |  |
                                  |  `- Action Type
                                  `- Time
```
The message is codded on Base64
Example: `fpDSKTEAvAiADAJAAAAAACEADEADEADEADEADEADEAEEAEEAEEAGB`

# Available endpoints

- GET `/` - Health check
- GET `/v0/game/add/{message}` - Add a new game
- GET `/v0/game/timeline/{id_game}` - Get timeline of game
- GET `/v0/game/summary/{id_game}` - Get summary of game
- GET `/v0/game/history` - Get summary of all games
- GET `/v0/player?competitive=[False|True]` - Get list of active players, if competitive flag is set to True get only the competitive ones with their elo score, the lists are ordered by elo, then by name

# Database schema
![batabase schema](./database_schema.JPG)