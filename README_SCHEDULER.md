# SentinelGrid Automatic Scheduler

The SentinelGrid scheduler daemon automatically updates all nodes every 6 hours with the latest operational intelligence data.

## Quick Start

### Start the Scheduler

```bash
# Option 1: Use the startup script (recommended)
./scripts/start_scheduler.sh

# Option 2: Run directly
python3 scripts/scheduler_daemon.py

# Option 3: Run with custom interval (e.g., every 4 hours)
python3 scripts/scheduler_daemon.py --interval 4.0
```

### Stop the Scheduler

```bash
# Option 1: Use the stop script
./scripts/stop_scheduler.sh

# Option 2: Find and kill the process
ps aux | grep scheduler_daemon
kill <PID>
```

## How It Works

1. **Initial Update**: Runs immediately when started (unless `--no-initial` flag is used)
2. **Scheduled Updates**: Runs every 6 hours (configurable via `--interval`)
3. **Data Range**: Fetches last 7 days of data up to current time (ensures latest data)
4. **All Nodes**: Updates all 32 watchlist nodes automatically
5. **Error Handling**: Continues running even if individual updates fail

## Logs

- **Scheduler logs**: `logs/scheduler_daemon.log`
- **Pipeline logs**: `pipeline_run.log`
- **PID file**: `logs/scheduler_daemon.pid`

View logs in real-time:
```bash
tail -f logs/scheduler_daemon.log
tail -f pipeline_run.log
```

## Configuration

### Update Interval

Default is 6 hours. To change:

```bash
# Run with custom interval (e.g., every 3 hours)
python3 scripts/scheduler_daemon.py --interval 3.0

# Or every 12 hours
python3 scripts/scheduler_daemon.py --interval 12.0
```

### Skip Initial Update

To wait for the first scheduled interval before running:

```bash
python3 scripts/scheduler_daemon.py --no-initial
```

## Running as a Service (Linux/macOS)

### Using systemd (Linux)

Create `/etc/systemd/system/sentinelgrid-scheduler.service`:

```ini
[Unit]
Description=SentinelGrid Scheduler Daemon
After=network.target

[Service]
Type=simple
User=your-username
WorkingDirectory=/path/to/SentinelRisk
ExecStart=/usr/bin/python3 /path/to/SentinelRisk/scripts/scheduler_daemon.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Then:
```bash
sudo systemctl enable sentinelgrid-scheduler
sudo systemctl start sentinelgrid-scheduler
sudo systemctl status sentinelgrid-scheduler
```

### Using launchd (macOS)

Create `~/Library/LaunchAgents/com.sentinelgrid.scheduler.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.sentinelgrid.scheduler</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/python3</string>
        <string>/path/to/SentinelRisk/scripts/scheduler_daemon.py</string>
    </array>
    <key>WorkingDirectory</key>
    <string>/path/to/SentinelRisk</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>/path/to/SentinelRisk/logs/scheduler_daemon.log</string>
    <key>StandardErrorPath</key>
    <string>/path/to/SentinelRisk/logs/scheduler_daemon.log</string>
</dict>
</plist>
```

Then:
```bash
launchctl load ~/Library/LaunchAgents/com.sentinelgrid.scheduler.plist
launchctl start com.sentinelgrid.scheduler
```

## What Gets Updated

Every 6 hours, the scheduler:

1. **Fetches Latest Data**:
   - Weather data (NASA POWER) - last 7 days
   - AIS data (MarineSIa primary, AISStream fallback) - latest available
   - OSINT data (GDELT + RSS feeds) - latest articles
   - Port closure notices - latest incidents

2. **Processes All Nodes**:
   - All 32 watchlist nodes
   - Computes OCI (Operational Conditions Index)
   - Determines posture (NORMAL/WATCH/WARNING/CRITICAL)
   - Generates briefs and alerts

3. **Updates Dashboard**:
   - Syncs briefs to PostgreSQL database
   - Updates node statuses on map
   - Generates alerts for significant changes

## Monitoring

Check if scheduler is running:
```bash
ps aux | grep scheduler_daemon
```

Check last update time:
```bash
tail -20 logs/scheduler_daemon.log | grep "UPDATE CYCLE"
```

View recent updates:
```bash
tail -50 logs/scheduler_daemon.log
```

## Troubleshooting

### Scheduler Not Running

1. Check if process exists: `ps aux | grep scheduler_daemon`
2. Check logs: `tail -50 logs/scheduler_daemon.log`
3. Restart: `./scripts/stop_scheduler.sh && ./scripts/start_scheduler.sh`

### Updates Failing

1. Check pipeline logs: `tail -100 pipeline_run.log`
2. Verify API keys in `.env` file
3. Check network connectivity
4. Verify database connection (if using PostgreSQL)

### High CPU/Memory Usage

- Normal: Pipeline runs every 6 hours
- Each update takes 1-5 minutes depending on data volume
- If consistently high, check for stuck processes

## Manual Update

To run a manual update without waiting for the scheduler:

```bash
python3 scripts/run_pipeline_all_nodes.py
```

This runs once and exits (doesn't start the scheduler).
