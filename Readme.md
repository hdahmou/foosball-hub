# Foosball Hub

Dockerized FastAPI app with PostgreSQL persistence.

Python dependencies are managed with `uv` through:

```text
pyproject.toml
uv.lock
```

## Deploy

Create the local environment file, review secrets, then start the stack:

```shell
cp .env.example .env
docker compose up --build -d
```

Open the app:

```text
http://127.0.0.1:5000/
```

The stack starts:

- `db`: PostgreSQL
- `app`: FastAPI web app

PostgreSQL persists data on the host in:

```text
runtime/postgres/
```

If the DB container is deleted and recreated, the new container reuses that same directory. Data is lost only if `runtime/postgres/` is deleted or the volume path is changed.

## Develop

Same stack and database, with live reload:

```shell
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d
```

## First-Run Setup (Fresh Database)

When `runtime/postgres/` is empty, the app initializes the database schema and lookup rows (`game_type`, `action_type`) from `database/sql_db_creation.sql` and applies any pending SQL files in `database/migrations/`.

If no active admin exists yet, opening `http://127.0.0.1:5000/` shows an **Initial Setup** screen protected by `ADMIN_TOKEN` (from `.env`) to create the first admin account. Once the first admin is created, setup locks permanently and you can create Season 1 and players from `/admin`.

## Back Up The Running Database

Create a live compressed backup from the host shell without exposing PostgreSQL outside Docker:

```shell
mkdir -p backups
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip > "backups/foosball-$(date +%Y-%m-%d_%H-%M-%S).sql.gz"
```

## Restore A Backup

Use the helper script to restore any `.sql` or `.sql.gz` dump cleanly into the Docker database (stops `app`, resets `public`, loads the dump, and restarts `app` so pending migrations run automatically):

```shell
./scripts/restore_backup.sh backups/foosball-YYYY-MM-DD_HH-MM-SS.sql.gz
```

## Useful Commands

Install or refresh the local Python environment:

```shell
uv sync
```

Run the Python tests locally:

```shell
uv run python -m unittest discover -s tests
```

View service status:

```shell
docker compose ps
```

View logs:

```shell
docker compose logs -f app
docker compose logs -f db
```

Stop the stack:

```shell
docker compose down
```
