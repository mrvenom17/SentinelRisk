# SentinelGrid (Level-4)

**A defensible geo-intelligence system that monitors critical infrastructure nodes and assesses current risk conditions using real data sources.**

SentinelGrid Level-4 monitors a watchlist of critical infrastructure nodes (ports, industrial facilities, logistics hubs) using:
- Real weather data (NASA POWER)
- Port activity metrics (AIS aggregation)
- Satellite-derived surface/port activity proxies (Sentinel-1/2)
- OSINT signals (gated with multi-source confirmation)
- Port-day aggregation cache (normalized metrics only)

The system computes an Operational Conditions Index (OCI) with configurable, calibrated weights and assigns standardized decision postures (NORMAL/WATCH/WARNING/CRITICAL) using explicit rule-based logic that distinguishes busy vs failing operations.

**Use Case**: Infrastructure risk condition assessment for supply chain monitoring.

## What It Does

SentinelGrid Level-4 monitors critical infrastructure nodes from a watchlist (~300-600 nodes) and assesses current risk conditions. The system uses:
- **Real Weather Data**: NASA POWER API (wind, precipitation, temperature)
- **Port Activity Metrics**: AIS aggregation (arrivals, departures, vessels in port, at anchor)
- **Satellite EO Proxies**: Sentinel-1/2 derived surface/port activity proxies (NOT ship detection)
- **OSINT Signals**: GDELT events and closure notices (gated with multi-source confirmation)
- **Port-Day Aggregation Cache**: Normalized metrics per port per day (counts, deltas, persistence only)
- **OCI (Operational Conditions Index)**: Proxy metric with configurable, calibrated weights
- **Rule-Based Decisions**: Explicit posture assignment decoupled from anomaly detection

**NO PREDICTIONS**: The system describes current risk conditions only. It does NOT predict future events or measure economic activity.

**Level-4 Upgrades**:
- Port-day aggregation cache normalizes all inputs
- OSINT gating requires multi-source confirmation
- Configurable OCI weights with calibration
- Rule-based decision layer (anomaly detection ≠ decisions)
- Operational load metrics distinguish busy vs failing

## Key Features

- **Watchlist-Based**: Only monitors critical infrastructure nodes (no global grid)
- **Real Data Sources**: NASA POWER weather, GDELT events (no synthetic data)
- **OCI Metric**: Operating favorability index (not economic volume)
- **Standardized Postures**: NORMAL/WATCH/WARNING/CRITICAL based on explicit criteria
- **Empirically Calibrated**: TP/FP/FN metrics from historical disruption evaluation
- **Conservative Claims**: NO prediction language, only current condition assessment
- **Auditable Logic**: All thresholds in config, no black-box ML

## System Architecture (Level-4)

```
Watchlist → Data Sources → Port-Day Cache → OSINT Gate → OCI → Decision Layer → Brief

1. Watchlist: Critical infrastructure nodes (300-600 nodes)
2. Ingest: Real weather (NASA POWER), AIS, satellite proxies, OSINT
3. Port-Day Cache: Aggregate all sources to {port, date} records (metrics only)
4. OSINT Gate: Multi-source confirmation, persistence, cross-signal concurrence
5. Spatial: H3 indexing ONLY for watchlist nodes
6. Temporal: Rolling windows → historical baselines
7. Features: OCI computation with configurable, calibrated weights
8. Anomaly Detection: Isolation Forest flags anomalies (signal only)
9. Decision Layer: Rule-based posture assignment (NORMAL/WATCH/WARNING/CRITICAL)
10. Calibration: OCI weight calibration + TP/FP/FN evaluation
11. Output: Decision briefs with posture, OCI, reasoning, latency, confidence
```

See `docs/SYSTEM_DIAGRAM.md` for detailed architecture.

## Installation

```bash
# Clone repository
git clone <repository-url>
cd SentinelRisk

# Install dependencies
pip install -r requirements.txt
```

## Quick Start

```bash
# Run analysis for last 30 days
python main.py --days 30

# Analyze specific region
python main.py --region "Southeast Asia Shipping Corridor" --days 60

# Specify date range
python main.py --start-date 2024-01-01 --end-date 2024-01-31
```

## Output Format

Intelligence briefs are generated in `output/` directory:

- **JSON**: Machine-readable format with full signal details
- **Markdown**: Human-readable reports
- **CSV**: Tabular format for analysis

Each brief contains:
- **Region**: H3 cell identifier
- **Risk Type**: Infrastructure risk classification
- **Confidence**: LOW / MEDIUM / HIGH
- **Posture**: NORMAL / WATCH / WARNING / CRITICAL
- **OCI**: Operational Conditions Index (0-1)
- **Signals**: Contributing anomalies with z-scores
- **Explanation**: Human-readable causality chain
- **Decision Hint**: Actionable guidance

## Example Brief (Level-3)

```json
{
  "node_id": "SIN-001",
  "node_name": "Singapore Port",
  "location": "1.2897, 103.8501",
  "posture": "WARNING",
  "oci": 0.35,
  "confidence": "HIGH",
  "signals": [
    {
      "signal": "wind_anomaly",
      "zscore": -2.8,
      "anomaly_level": "strong"
    },
    {
      "signal": "precipitation_mm",
      "zscore": 2.5,
      "anomaly_level": "strong"
    }
  ],
  "contributing_signals": ["wind_anomaly", "precipitation_mm"],
  "explanation": "Node SIN-001 currently shows abnormal wind patterns (-2.8σ, strong anomaly) combined with extreme precipitation (2.5σ, strong anomaly), diverging from its 3-year seasonal baseline. The convergence of these anomalies indicates infrastructure disruption conditions are present. This pattern has been observed in historical disruption events, but does not predict future occurrences.",
  "baseline_comparison": "Current conditions diverge from 3-year seasonal baseline. Wind speed 2.8σ below normal, precipitation 2.5σ above normal.",
  "timestamp": "2024-01-15T12:00:00"
}
```

## Case Study

**Event**: Singapore Port congestion (March 2021)  
**Condition Escalation**: System detected posture transition from NORMAL to WATCH  
**Signals**: 5 converging anomalies (weather + trade)  
**Impact**: Enabled proactive supply chain adjustments

**Note**: This is a historical observation, not a predictive capability demonstration.

See `docs/CASE_STUDY.md` for full case study.

## Configuration

All system parameters are defined in `config/settings.yaml`:
- H3 spatial resolution
- Time windows (7d, 30d, 90d)
- Anomaly thresholds (1.5σ weak, 2.5σ strong)
- Risk logic (min signals, lookback window)
- Signal categories and risk type mapping

**Never hardcode values** - all thresholds must be in config.

## Data Sources (Level-4)

**Real, public, legally accessible data only:**

- **Weather**: NASA POWER API (wind, precipitation, temperature) - FREE, no authentication
- **AIS/Port Activity**: Port-level AIS aggregation (arrivals, departures, vessels) - Aggregated metrics only
- **Satellite EO**: Sentinel-1/2 derived surface/port activity proxies - Google Earth Engine (FREE with account)
- **OSINT**: GDELT events, port closure notices - FREE, public (gated with multi-source confirmation)
- **Infrastructure Nodes**: OpenStreetMap (harbour, industrial, logistics tags) - FREE, public

**Key Principle**: All collectors write aggregated metrics (counts, deltas, persistence) to port-day cache.
NO raw tracks, images, or individual records stored.

**Disabled (require authentication/not available):**
- Trade volume data (replaced by OCI)
- Social media APIs (require authentication)
- Financial market APIs (require authentication)

See individual ingest modules in `ingest/` for API integration details.

## Calibration (Level-3)

Empirical calibration using historical disruptions:

```python
from backtest.calibration import CalibrationEngine

# Load calibration engine
calibration = CalibrationEngine()

# Evaluate performance
metrics = calibration.evaluate_performance(risk_flags_df)

# Calibrate thresholds
optimal = calibration.calibrate_thresholds(risk_flags_df)

# Generate report
calibration.generate_calibration_report(metrics, "output/calibration_report.md")
```

**Ground Truth**: `backtest/historical_disruptions.csv` - Manual catalog of known disruptions (node_id, date, event_type, source_url)

**Metrics**: True Positives, False Positives, False Negatives, Precision, Recall, F1

**Note**: Lead time is reported as a descriptive statistic only (days from detection to documented event). This is NOT a predictive capability.

## Core Principles (Level-4)

1. **Real data sources only** - no synthetic data generators
2. **Watchlist-based scope** - only monitor critical infrastructure nodes (300-600 nodes)
3. **Port-day aggregation** - all inputs normalized to {port, date} records (metrics only)
4. **OSINT gating** - multi-source confirmation required (no single-source noise)
5. **Configurable OCI weights** - calibrated during validation, logged to reports
6. **Decoupled decisions** - anomaly detection (signal) ≠ decision (posture)
7. **Rule-based logic** - explicit posture rules, fully auditable
8. **Operational load awareness** - distinguishes busy vs failing operations
9. **NO predictions** - only current risk condition assessment
10. **Empirical calibration** - OCI weight calibration + TP/FP/FN metrics
11. **Conservative language** - no absolute certainty or future event claims
12. **Transparent latency** - data latency, confidence, posture reasoning surfaced in dashboard

See `RULES.md` for complete principles.

## Operational Load vs Failure

SentinelGrid distinguishes between:
- **Busy but healthy operations**: High vessel count with healthy flow continuity
- **Stressed but functioning operations**: High load with elevated wait but flow intact
- **Genuinely failing operations**: Flow degradation or collapse

### Key Metrics

**Load Index**: `current_vessels_in_port / seasonal_median_vessels`
- High load (≥1.5x) alone does NOT indicate failure
- Context modifier only

**Flow Index**: `rolling_departures / rolling_arrivals` (7-day window)
- Flow continuity acts as alarm suppressor
- Healthy flow (≥0.8) means operations are functioning even if busy
- Flow degradation (<0.7) indicates operational stress

**Wait Pressure**: `(current_wait_time - baseline_wait_time) / std`
- Can raise posture to WATCH level
- Alone cannot trigger WARNING or CRITICAL
- Enforces: "congestion ≠ failure"

### Posture Logic

- **NORMAL**: Load normal OR (high-load + strong flow)
- **WATCH**: High load + elevated wait + flow intact
- **WARNING**: High load + elevated wait + flow degrading + persistence
- **CRITICAL**: Flow collapse OR official closure

**Congestion alone does NOT cause alerts** - only when combined with flow degradation or other stress signals.

## Project Structure

```
sentinelgrid/
├── README.md
├── RULES.md
├── config/              # Configuration files
├── ingest/              # Data ingestion modules
├── spatial/             # H3 indexing and aggregation
├── temporal/            # Windowing and baselines
├── features/            # Anomaly scoring and drift
├── intelligence/        # Risk flags and signal fusion
├── reasoning/           # Explanations and confidence
├── output/              # Brief generation
├── backtest/            # Historical validation
├── docs/                # Documentation
└── main.py              # Pipeline orchestrator
```

## Development

### Adding New Data Sources

1. Create ingest module in `ingest/`
2. Follow pattern: fetch → normalize → validate
3. No analysis in ingest layer
4. Add to `main.py` pipeline

### Modifying Thresholds

**Always modify `config/settings.yaml`** - never hardcode in logic files.

### Verification

Run core verification:
```bash
python verify_core.py
```

## Logging

All pipeline steps log to:
- Console (stdout)
- `sentinelgrid.log` file

No silent failures - every step reports status.

## License

See LICENSE file for details.

## Contributing

**Before making changes, read `RULES.md`.**

All contributions must:
- Follow the core principles
- Use config files for parameters
- Maintain explainability
- Include logging
- Pass validation

---

**SentinelGrid**: Weak signals + space + time → condition escalation detection + explanation
