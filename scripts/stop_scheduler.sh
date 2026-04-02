#!/bin/bash
# SentinelGrid Scheduler Stop Script
# Stops the running scheduler daemon gracefully

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PID_FILE="$PROJECT_ROOT/logs/scheduler_daemon.pid"

if [ ! -f "$PID_FILE" ]; then
    echo "Scheduler daemon is not running (PID file not found)"
    exit 1
fi

PID=$(cat "$PID_FILE")

if ! ps -p "$PID" > /dev/null 2>&1; then
    echo "Scheduler daemon is not running (process not found)"
    rm -f "$PID_FILE"
    exit 1
fi

echo "Stopping scheduler daemon (PID: $PID)..."
kill "$PID"

# Wait for graceful shutdown
for i in {1..10}; do
    if ! ps -p "$PID" > /dev/null 2>&1; then
        echo "Scheduler daemon stopped successfully"
        rm -f "$PID_FILE"
        exit 0
    fi
    sleep 1
done

# If still running, force kill
if ps -p "$PID" > /dev/null 2>&1; then
    echo "Force killing scheduler daemon..."
    kill -9 "$PID"
    rm -f "$PID_FILE"
    echo "Scheduler daemon force stopped"
else
    rm -f "$PID_FILE"
    echo "Scheduler daemon stopped"
fi
