#!/bin/bash
# SentinelGrid Scheduler Startup Script
# Starts the scheduler daemon in the background

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PID_FILE="$PROJECT_ROOT/logs/scheduler_daemon.pid"
LOG_FILE="$PROJECT_ROOT/logs/scheduler_daemon.log"

# Create logs directory if it doesn't exist
mkdir -p "$PROJECT_ROOT/logs"

# Check if scheduler is already running
if [ -f "$PID_FILE" ]; then
    PID=$(cat "$PID_FILE")
    if ps -p "$PID" > /dev/null 2>&1; then
        echo "Scheduler daemon is already running (PID: $PID)"
        echo "To stop it, run: kill $PID"
        exit 1
    else
        # PID file exists but process is dead, remove it
        rm -f "$PID_FILE"
    fi
fi

# Start the scheduler daemon
cd "$PROJECT_ROOT"
echo "Starting SentinelGrid scheduler daemon..."
echo "Log file: $LOG_FILE"
echo "PID file: $PID_FILE"

# Run in background and save PID
nohup python3 "$SCRIPT_DIR/scheduler_daemon.py" > "$LOG_FILE" 2>&1 &
DAEMON_PID=$!

# Save PID
echo $DAEMON_PID > "$PID_FILE"

# Wait a moment to check if it started successfully
sleep 2

if ps -p "$DAEMON_PID" > /dev/null 2>&1; then
    echo "Scheduler daemon started successfully (PID: $DAEMON_PID)"
    echo "To stop it, run: kill $DAEMON_PID"
    echo "Or use: ./scripts/stop_scheduler.sh"
    echo ""
    echo "To view logs: tail -f $LOG_FILE"
else
    echo "Failed to start scheduler daemon"
    rm -f "$PID_FILE"
    exit 1
fi
