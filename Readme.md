# Foosball Hub

A self-hosted web app for tracking 2v2 foosball games at work or in a club. Record games live from your phone, follow seasonal Elo rankings, check duo stats, and unlock achievements.

![Home screen](docs/screenshots/home.png)

## What's in it

| Record a game | Leaderboard |
| --- | --- |
| ![Live recorder](docs/screenshots/record.png) | ![Leaderboard](docs/screenshots/leaderboard.png) |
| Tap a player to score, long-press for special shots (gamelle, lob, own goal), swap positions, undo mistakes, or auto-balance teams. | Seasonal 2v2 Elo with five leagues (Wooden to Gold) and rank history over time. |

| Profile & achievements | Duos & records |
| --- | --- |
| ![Player profile](docs/screenshots/profile.png) | ![Duos and records](docs/screenshots/duos.png) |
| Elo curve, attack/defense win rates, activity calendar, best partners, toughest opponents, and seasonal badges. | Win/loss matrix for every pair, longest streaks, biggest comebacks, and fastest/longest games. |

Built with Python (FastAPI), PostgreSQL, vanilla JS + Vite, Tailwind CSS, and Docker Compose.

## Running it

Create `.env` from the example, set a `COOKIE_SECRET_KEY` (at least 32 bytes) and an `ADMIN_TOKEN`, then start it up:

```shell
cp .env.example .env
docker compose up --build -d
```

Open `http://127.0.0.1:5000/`. On an empty database, the app creates the tables and shows a setup screen where you use `ADMIN_TOKEN` to create the first admin account. Postgres data lives in `runtime/postgres/`.

For local development with live reload:

```shell
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d
```

## Backups

Take a compressed backup:

```shell
mkdir -p backups
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip > "backups/foosball-$(date +%Y-%m-%d_%H-%M-%S).sql.gz"
```

Restore a `.sql` or `.sql.gz` backup:

```shell
./scripts/restore_backup.sh backups/foosball-YYYY-MM-DD_HH-MM-SS.sql.gz
```
