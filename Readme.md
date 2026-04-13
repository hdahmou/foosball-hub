# Foosball Ranking API

FastAPI service for foosball games, player rankings, logs, and cache management.

## Requirements

- Python 3.11+
- PostgreSQL

## Setup

1. Create and activate a virtual environment:
   ```shell
   python3 -m venv .venv
   source .venv/bin/activate
   ```
2. Install dependencies:
   ```shell
   pip install -r requirements.txt
   ```
3. Create a `.env` file in the project root:
   ```env
   DB_NAME=your_database_name
   DB_USER=your_database_user
   DB_PASSWORD=your_database_password
   DB_HOST=your_database_host
   DB_PORT=your_database_port
   APP_CLIENT_SECRET_KEY=your_application_secret_key
   ADMIN_TOKEN=your_admin_token
   ALLOWED_WEBSITES=https://app.example.com,https://admin.example.com
   ```
4. Start the server:
   ```shell
   uvicorn --host 127.0.0.1 --port 5000 app.main:app --reload
   ```

## API docs

- Base API prefix: `/v1`
- Health check: `/`
- Swagger UI: `http://127.0.0.1:5000/docs`
- ReDoc: `http://127.0.0.1:5000/redoc`

Swagger and ReDoc are protected by `ADMIN_TOKEN`.

- Opening `/docs` or `/redoc` in a browser triggers a Basic auth prompt.
- Use any username.
- Use `ADMIN_TOKEN` as the password.
- For admin-protected endpoints inside Swagger, click `Authorize` and enter the same token for `x-admin-token`.

Swagger is the source of truth for endpoints, request bodies, and response schemas.

## Message format

Game ingestion uses a compact base64 payload:

```text
[YYMDHMS][ID1][ID2][ID3][ID4][T][Actions........]
|_______||____|____|____|___||_|________________|
    8      RF   RB   BF  BB   1   2  1 repeated
```

- `YYMDHMS`: timestamp
- `ID1..ID4`: player ids
- `T`: game type
- each action is encoded as `time + action type`

Example:

```text
fpDSKTEAvAiADAJAAAAAACEADEADEADEADEADEADEAEEAEEAEEAGB
```

## Database schema

![Database schema](./database_schema.png)
