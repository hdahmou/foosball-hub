from __future__ import annotations

import logging
import os
import sys
import time
from pathlib import Path

import psycopg2
from psycopg2.extensions import connection as PsycopgConnection

from app.core.config import get_settings


logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("bootstrap_database")

DEFAULT_SCHEMA_SQL = "/app/database/sql_db_creation.sql"
DEFAULT_BOOTSTRAP_DATA_SQL = "/app/database/bootstrap_data.sql"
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


def _restore_bootstrap_data(conn: PsycopgConnection) -> None:
    if _table_exists(conn, "player"):
        logger.info("Database already contains application tables")
        return

    schema_path = Path(os.getenv("SCHEMA_SQL", DEFAULT_SCHEMA_SQL))
    data_path = Path(os.getenv("BOOTSTRAP_DATA_SQL", DEFAULT_BOOTSTRAP_DATA_SQL))
    logger.info("Creating database schema from %s", schema_path)
    logger.info("Loading bootstrap data from %s", data_path)

    with conn.cursor() as cursor:
        cursor.execute(_read_executable_sql(schema_path))
        cursor.execute(_read_executable_sql(data_path))
    conn.commit()


def _assert_active_admin_exists(conn: PsycopgConnection) -> None:
    with conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM public.player WHERE is_active AND is_admin")
        if int(cursor.fetchone()[0]) > 0:
            logger.info("Admin account already exists")
            return

    raise RuntimeError("Bootstrap data must contain at least one active admin")


def main() -> int:
    conn = _connect_with_retries()
    try:
        _restore_bootstrap_data(conn)
        _assert_active_admin_exists(conn)
        return 0
    except Exception:
        conn.rollback()
        logger.exception("Database bootstrap failed")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
