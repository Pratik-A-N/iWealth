#!/bin/bash
set -e

echo "[entrypoint] Starting iWealth backend boot sequence"

# Step 1 — run Alembic migrations
echo "[entrypoint] Step 1: running Alembic migrations"
alembic -c app/db/migrations/alembic.ini upgrade head

# Step 2 — seed static + historical data
echo "[entrypoint] Step 2: running seed.py"
python seed.py

# Step 3 — compute metrics + AI explanations (stubs in M1; full in M3/M5)
echo "[entrypoint] Step 3: running runner.py"
python runner.py

# Step 4 — start API server
echo "[entrypoint] Step 4: starting uvicorn"
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
