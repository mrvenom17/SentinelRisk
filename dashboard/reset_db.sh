#!/bin/bash
# Drop and recreate the SentinelRisk schema, then re-sync the watchlist.
# Uses DATABASE_URL (or DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD) like the app.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "WARNING: this deletes ALL dashboard data (postures, alerts, escalations, audit log)."
read -r -p "Type 'yes' to continue: " confirm
[ "$confirm" = "yes" ] || { echo "Aborted."; exit 1; }

python3 - <<'PY'
from config.load_env import load_environment
load_environment()
from dashboard.db import get_connection, apply_schema
conn = get_connection()
with conn.cursor() as cur:
    cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
conn.commit()
apply_schema(conn)
from dashboard.sync_watchlist_to_db import sync_watchlist_to_db
print(f"Synced {sync_watchlist_to_db(conn)} nodes")
PY
echo "Database reset complete."
