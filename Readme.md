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

## Fresh Database Bootstrap

When `runtime/postgres/` is empty, the app initializes the database from:

```text
database/sql_db_creation.sql
database/bootstrap_data.sql
```

`sql_db_creation.sql` creates the schema and lookup rows. `bootstrap_data.sql` contains app data, historical games, player rows, admin flags, and sequence values.

Startup fails if the restored data does not contain at least one active admin.

To rebuild local data from the bootstrap files:

```shell
docker compose down
rm -rf runtime/postgres
docker compose up --build -d
```

## Back Up The Running Database

Create a live backup from the host shell without exposing PostgreSQL outside Docker:

```shell
mkdir -p backups
docker compose exec -T db pg_dump -U foosball foosball > "backups/foosball-$(date +%Y-%m-%d_%H-%M-%S).sql"
```

## Restore A Backup

For a clean restore, start only PostgreSQL, restore the dump, then start the app. This avoids the app bootstrapping from `database/bootstrap_data.sql` before your backup is restored.

```shell
docker compose down
rm -rf runtime/postgres
docker compose up -d db
cat backups/foosball-YYYY-MM-DD_HH-MM-SS.sql | docker compose exec -T db psql -U foosball foosball
docker compose up --build -d app
```

## Refresh Fresh-Deploy Data

To make future fresh deployments start from the current database contents, regenerate only the data bootstrap file:

```shell
docker compose exec -T db pg_dump \
  --data-only \
  --no-owner \
  --no-privileges \
  --inserts \
  --rows-per-insert=100 \
  --exclude-table-data=public.action_type \
  --exclude-table-data=public.game_type \
  --exclude-table-data=public.schema_migration \
  -U foosball foosball \
  > database/bootstrap_data.sql
```

Keep `database/sql_db_creation.sql` as the schema source. It already seeds `action_type` and `game_type`, so those lookup rows (along with `schema_migration` records) are excluded from `bootstrap_data.sql`. Any pending SQL files in `database/migrations/` are applied automatically on app startup.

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
