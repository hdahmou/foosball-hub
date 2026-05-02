#!/usr/bin/env sh
set -eu

APP_PYTHON="${APP_PYTHON:-/app/.venv/bin/python}"
APP_UVICORN="${APP_UVICORN:-/app/.venv/bin/uvicorn}"

"$APP_PYTHON" -m scripts.bootstrap_database
exec "$APP_UVICORN" app.main:app --host 0.0.0.0 --port "${PORT:-5000}"
