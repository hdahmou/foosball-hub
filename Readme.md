# Foosball Ranking API

A FastAPI-based web service for managing foosball games, player rankings, and statistics.

# Installation and Setup

## Prerequisites
- Python 3.7 or higher
- PostgreSQL database

## Installation Steps

1. **Create and activate virtual environment:**
   ```shell
   # Windows
   py -m venv .venv 
   .venv\Scripts\activate
   
   # Linux/macOS
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. **Install dependencies:**
   ```shell
   pip install -r requirements.txt
   ```

3. **Environment Variables:**
   Create a `.env` file in the project root with the following variables:
   ```env
   dbname=your_database_name
   dbuser=your_database_user
   dbpassword=your_database_password
   dbhost=your_database_host
   dbport=your_database_port
   app_client_secret_key=your_secret_key_for_encryption
   ```

4. **Start the server:**
   ```shell
   uvicorn --port 5000 --host 127.0.0.1 main:app --reload
   ```

5. **Access API Documentation:**
   - Interactive API docs: `http://127.0.0.1:5000/docs`
   - ReDoc documentation: `http://127.0.0.1:5000/redoc`

## Features

- **FastAPI Framework**: Modern, fast web framework for building APIs
- **Database Connection Pooling**: Efficient PostgreSQL connection management
- **Background Tasks**: Automated daily ping jobs
- **Caching System**: Performance optimization with cache management
- **Authentication**: Player login and password management
- **ELO Rating System**: Competitive player ranking
- **Game Timeline**: Detailed game action tracking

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
  **Returns:** `{"game_id": int}`

- **GET** `/v0/game/delete/{game_id}`  
  Delete a game by its ID.
  **Returns:** `{"message": "Game {game_id} deleted successfully"}`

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
  - `competitive`: Return only competitive players with their ELO scores

- **POST** `/v0/player/register`  
  Register a new player.  
  **Body:**  
  ```json
  {
    "username": "string",
    "is_competitive": bool,
    "password": "string"
  }
  ```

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

- **GET** `/v0/player/reset_password/{player_id}`  
  Reset a player's password (admin function).  
  **Returns:** New password information.

- **PUT** `/v0/player/update_competitive`  
  Update a player's competitive status.  
  **Body:**  
  ```json
  {
    "id": int,
    "is_competitive": bool
  }
  ```

## Cache Management Endpoints

- **DELETE** `/v0/cache/clear`  
  Clear all cache entries.  
  **Returns:** `{"message": "Cleared {count} cache entries"}`

- **POST** `/v0/cache/rebuild`  
  Rebuild the entire cache in the background.  
  **Returns:** `{"message": "Cache rebuild started in background. Check logs for progress."}`

## Health Check

- **GET** `/`  
  API health check endpoint.  
  **Returns:** `{"status": "healthy"}`

# Database schema
![batabase schema](./db/database_schema.png)