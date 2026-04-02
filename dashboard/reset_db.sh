#!/bin/bash
# Reset database - drops and recreates schema
# Use with caution - this deletes all data!

echo "⚠️  WARNING: This will delete all data in the sentinelgrid database!"
read -p "Are you sure? (yes/no): " confirm

if [ "$confirm" != "yes" ]; then
    echo "Aborted."
    exit 1
fi

# Detect PostgreSQL user
DB_USER="${DB_USER:-$USER}"
if ! psql -U "$DB_USER" -lqt 2>/dev/null | cut -d \| -f 1 | grep -qw sentinelgrid; then
    if psql -U postgres -lqt 2>/dev/null | cut -d \| -f 1 | grep -qw sentinelgrid; then
        DB_USER="postgres"
    fi
fi

echo "Dropping existing tables..."
psql -U "$DB_USER" -d sentinelgrid <<EOF
DROP VIEW IF EXISTS node_status CASCADE;
DROP VIEW IF EXISTS unacknowledged_alerts CASCADE;
DROP VIEW IF EXISTS current_postures CASCADE;
DROP TABLE IF EXISTS alerts CASCADE;
DROP TABLE IF EXISTS node_escalations CASCADE;
DROP TABLE IF EXISTS audit_log CASCADE;
DROP TABLE IF EXISTS node_postures CASCADE;
DROP TABLE IF EXISTS alert_rules CASCADE;
DROP TABLE IF EXISTS nodes CASCADE;
EOF

echo "Creating fresh schema..."
psql -U "$DB_USER" -d sentinelgrid < dashboard/db_schema.sql

echo "Syncing watchlist..."
python3 dashboard/sync_watchlist_to_db.py

echo "✅ Database reset complete!"
