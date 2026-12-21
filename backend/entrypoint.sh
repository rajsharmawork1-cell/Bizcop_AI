#!/bin/sh
set -e

echo "Running database migrations..."
alembic upgrade head

if [ "${SEED_DEMO_DATA:-false}" = "true" ]; then
  echo "Seeding demo data (if not present)..."
  python -m app.db.seed
fi

echo "Starting BizScope AI FastAPI backend..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
