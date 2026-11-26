#!/bin/sh
set -e
echo "[forge-market] waiting for database..."
python -m app.scripts.wait_for_db
echo "[forge-market] applying migrations (alembic upgrade head)..."
alembic upgrade head
echo "[forge-market] starting API"
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --proxy-headers
