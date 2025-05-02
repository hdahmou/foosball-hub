# To install dependencies (and start the server)
```shell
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

# Available Endpoints

## Game Endpoints

- **GET** `/v0/game/add/{message}`  
  Add a new game from an encoded message string.

- **GET** `/v0/game/delete/{game_id}`  
  Delete a game by its ID.

- **GET** `/v0/game/timeline/{game_id}`  
  Get a detailed timeline of a game by its ID.

- **GET** `/v0/game/summary/{game_id}`  
  Get a summary of a game by its ID.

- **GET** `/v0/game/history`  
  Get summaries of all games.  
  **Optional Query Parameter:**  
  - `player_id`: Filter by player ID.

## Player Endpoints

- **GET** `/v0/player`  
  Get a list of active players.
  **Optional Query Parameter:**
  - `competitive`: return only competitive players with their ELO scores

- **POST** `/v0/player/login`  
  Log in a player.  
  **Body:**  
  ```json
  {
    "username": "string",
    "password": "string"
  }
  ```

- **PUT** `/v0/player/update_password`  
  Update a player's password.  
  **Body:**  
  ```json
  {
    "id": int,
    "current_password": "string",
    "new_password": "string"
  }
  ```

- **PUT** `/v0/player/update_competitive`  
  Update a player's competitive status.  
  **Body:**  
  ```json
  {
    "id": int,
    "is_competitive": true
  }
  ```

## Health Check

- **GET** `/`  
  API health check endpoint.

# Database schema
![batabase schema](./db/database_schema.JPG)