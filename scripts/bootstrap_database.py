from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

import psycopg2
from psycopg2.extensions import connection as PsycopgConnection

from app.core.config import get_settings
from app.modules.achievements.service import Service as AchievementService


logger = logging.getLogger("bootstrap_database")

DEFAULT_SCHEMA_SQL = "/app/database/sql_db_creation.sql"
MIGRATION_LOCK_ID = 43
CONNECT_RETRIES = int(os.getenv("DB_BOOTSTRAP_RETRIES", "60"))
CONNECT_DELAY_SECONDS = float(os.getenv("DB_BOOTSTRAP_RETRY_SECONDS", "2"))


def _connect_with_retries() -> PsycopgConnection:
    settings = get_settings()
    last_error: Exception | None = None
    for attempt in range(1, CONNECT_RETRIES + 1):
        try:
            conn = psycopg2.connect(**settings.db_params)
            conn.autocommit = False
            return conn
        except psycopg2.OperationalError as exc:
            last_error = exc
            logger.info("Waiting for database (%s/%s)", attempt, CONNECT_RETRIES)
            time.sleep(CONNECT_DELAY_SECONDS)
    raise RuntimeError("Database did not become available") from last_error


def _table_exists(conn: PsycopgConnection, table_name: str) -> bool:
    with conn.cursor() as cursor:
        cursor.execute("SELECT to_regclass(%s) IS NOT NULL", (f"public.{table_name}",))
        return bool(cursor.fetchone()[0])


def _read_executable_sql(path: Path) -> str:
    with path.open("r", encoding="utf-8") as file:
        return "\n".join(
            line
            for line in file
            if not line.lstrip().startswith("\\")
        )


def _ensure_schema(conn: PsycopgConnection) -> None:
    if _table_exists(conn, "player"):
        logger.info("Database already contains application tables")
        return

    schema_path = Path(os.getenv("SCHEMA_SQL", DEFAULT_SCHEMA_SQL))
    logger.info("Creating database schema from %s", schema_path)

    with conn.cursor() as cursor:
        cursor.execute(_read_executable_sql(schema_path))
    conn.commit()


def _migrations_dir() -> Path:
    configured = os.getenv("MIGRATIONS_DIR")
    if configured:
        return Path(configured)
    schema_path = Path(os.getenv("SCHEMA_SQL", DEFAULT_SCHEMA_SQL))
    return schema_path.parent / "migrations"


def _apply_migrations(conn: PsycopgConnection, migrations_dir: Path | None = None) -> list[str]:
    directory = migrations_dir or _migrations_dir()
    if not directory.is_dir():
        logger.info("No migrations directory found at %s", directory)
        return []

    migration_files = sorted(directory.glob("*.sql"))
    if not migration_files:
        return []

    applied_now: list[str] = []
    with conn.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK_ID,))
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS public.schema_migration (
                filename text PRIMARY KEY,
                applied_at timestamp with time zone NOT NULL DEFAULT now()
            )
            """
        )
        cursor.execute("SELECT filename FROM public.schema_migration")
        already_applied = {str(row[0]) for row in cursor.fetchall()}

        for migration_path in migration_files:
            if migration_path.name in already_applied:
                continue

            sql = _read_executable_sql(migration_path).strip()
            logger.info("Applying database migration %s", migration_path.name)
            if sql:
                cursor.execute(sql)
            cursor.execute(
                "INSERT INTO public.schema_migration (filename) VALUES (%s)",
                (migration_path.name,),
            )
            applied_now.append(migration_path.name)

    conn.commit()
    return applied_now


def _sync_achievements(conn: PsycopgConnection) -> int:
    unlocked = AchievementService(conn=conn).backfill_all()
    if unlocked:
        logger.info("Synced achievements (%s newly unlocked)", unlocked)
    return unlocked


def _log_admin_state(conn: PsycopgConnection) -> bool:
    with conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM public.player WHERE is_active AND is_admin")
        has_admin = int(cursor.fetchone()[0]) > 0

    if has_admin:
        logger.info("Admin account already exists")
    else:
        logger.info("No active admin found; first-run web setup is enabled")
    return has_admin


def main() -> int:
    conn = _connect_with_retries()
    try:
        _ensure_schema(conn)
        _apply_migrations(conn)
        _sync_achievements(conn)
        _log_admin_state(conn)
        return 0
    except Exception:
        conn.rollback()
        logger.exception("Database bootstrap failed")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    sys.exit(main())
