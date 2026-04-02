# SentinelGrid Backtesting Engine

## Purpose

The backtesting engine evaluates historical performance of the Level-4 SentinelGrid system **without changing any live logic**. It replays the existing pipeline (ingestion → features → OCI → posture → decision → explanation) on historical periods and compares results against known disruption events.

## Key Constraints

- **NO tuning** of thresholds during backtest
- **NO retraining** of models
- **NO optimization** for metrics
- Backtesting is **read-only** with respect to system logic
- Metrics computed on **decisions/postures**, not raw anomalies or OCI

## Usage

### Step 1: Pre-Ingest GDELT Archive (One-Time Setup)

Before running backtests, pre-fetch GDELT historical data:

```bash
python scripts/fetch_gdelt_archive.py --years 15
```

This will:
- Fetch GDELT articles for the last 15 years
- Save to `data/gdelt_archive/` as parquet files (one per year)
- Enable deterministic backtesting without API rate limits

**Note**: This is a one-time job that may take several hours. The archive enables deterministic backtesting.

### Step 2: Run Backtest

```bash
python run_backtest.py
```

This will:
1. Load ground truth events from `backtesting/ground_truth_events.json`
2. Replay SentinelGrid pipeline for each event (T-30 to T+10 days)
3. Use local GDELT archive (no API calls, deterministic results)
4. Compute metrics (precision, recall, F1, lead time)
5. Generate reports in `backtesting/reports/`

### Programmatic Usage

```python
from backtesting.runner import BacktestRunner

runner = BacktestRunner(
    config_path="config/settings.yaml",
    ground_truth_path="backtesting/ground_truth_events.json"
)

results = runner.run_backtest(output_dir="backtesting/reports")
```

## Ground Truth Events

Ground truth events are defined in `backtesting/ground_truth_events.json`:

```json
[
  {
    "node_id": "PORT_LA",
    "event_type": "CONGESTION",
    "start_date": "2021-09-15",
    "confirmation_date": "2021-09-28",
    "end_date": "2021-10-20"
  }
]
```

Fields:
- `node_id`: Port/node identifier (must match watchlist)
- `event_type`: Type of disruption (e.g., "CONGESTION", "PORT_DISRUPTION")
- `start_date`: Earliest credible onset (YYYY-MM-DD)
- `confirmation_date`: When disruption was publicly acknowledged (YYYY-MM-DD)
- `end_date`: Resolution date (YYYY-MM-DD, optional)

## Backtest Logic

For each ground-truth event:

1. **Replay Window**: T-30 days → T+10 days (relative to confirmation_date)
2. **Record Escalations**:
   - First escalation to WATCH
   - First escalation to WARNING
   - First escalation to CRITICAL
3. **Classify Outcome**:
   - **True Positive**: System escalated ≥ WATCH before confirmation_date
   - **False Negative**: No escalation before confirmation_date
   - **False Positive**: Escalation with no ground-truth event (computed at aggregate level)

## Lead Time Calculation

For true positives:

```
lead_time_days = confirmation_date - first_escalation_date
```

The engine reports:
- Mean lead time
- Median lead time
- Distribution (min / max)

## Metrics

The engine computes:

- **Precision**: TP / (TP + FP)
- **Recall**: TP / (TP + FN)
- **F1-Score**: 2 * (precision * recall) / (precision + recall)
- **False Positive Rate**: FP / (FP + TN)
- **Miss Rate**: FN / (TP + FN)
- **Lead Time Statistics**: Mean, median, min, max

## Outputs

The engine generates three reports:

1. **backtest_results.json**: Complete results in JSON format
2. **backtest_summary.md**: Human-readable Markdown summary
3. **backtest_per_event.csv**: Per-event results with columns:
   - node_id
   - event_type
   - first_watch_date
   - first_warning_date
   - first_critical_date
   - confirmation_date
   - lead_time_days
   - outcome

## Data Sources

The backtester uses the same historical data sources as the live system:

- **Weather**: NASA POWER (historical weather data)
- **OSINT**: 
  - **GDELT**: Historical disruption events from **local archive** (`data/gdelt_archive/`) for backtesting
    - Pre-ingested via `scripts/fetch_gdelt_archive.py` (one-time setup)
    - Deterministic results, no API rate limits
    - Confidence: 0.4 (first media signal)
  - **RSS Feeds**: Port authority RSS feeds (confidence 0.6) - configured in `config/rss_feeds.yaml`
    - Robust parsing: skips broken entries, doesn't drop entire feeds
    - Aggressive timestamp normalization
  - **Port Closures**: Validated incident reports from `validated_incidents.csv`
- **Satellite EO**: Sentinel-1 / Sentinel-2 archives (activity proxies)
- **AIS**: 
  - **Primary**: MarineSIa API (historical aggregated AIS data)
  - **Fallback**: AISStream (real-time snapshot if MarineSIa unavailable)
  - **Simulated**: Fallback data if both APIs unavailable (for testing)

All OSINT sources flow through the OSINT gating layer for multi-source confirmation before affecting OCI.

## Success Criteria

The engine can answer:

- "Did SentinelGrid flag this disruption early?"
- "How early?"
- "How often did it overreact?"
- "Where does it miss?"

The goal is **evidence, not performance inflation**.

## Module Structure

```
backtesting/
├── __init__.py
├── runner.py              # Main backtest orchestrator
├── metrics.py             # Metrics computation
├── lead_time.py           # Lead time calculation
├── ground_truth_events.json  # Ground truth dataset
└── reports/               # Output directory
    ├── backtest_results.json
    ├── backtest_summary.md
    └── backtest_per_event.csv

data/
└── gdelt_archive/         # Pre-ingested GDELT data (one-time fetch)
    ├── 2010.parquet
    ├── 2011.parquet
    └── ...
```

## GDELT Archive Setup

The backtesting engine uses a **local GDELT archive** instead of API calls for:
- **Deterministic results**: Same data every run
- **No rate limits**: No API failures during backtesting
- **Faster execution**: Local file reads vs API calls

### Fetching the Archive

Run once before backtesting:

```bash
python scripts/fetch_gdelt_archive.py --years 15 --output data/gdelt_archive
```

This fetches GDELT articles for maritime/port keywords and saves them as parquet files (one per year).

### Archive Structure

Each year file contains:
- `timestamp`: Article publication date
- `title`: Article title
- `url`: Article URL
- `source`: News source
- `domain`: Source domain
- `seendate`: GDELT seendate

The backtesting engine automatically uses the archive when available.
