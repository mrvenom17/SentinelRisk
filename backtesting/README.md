# SentinelRisk v1.0 backtesting

The backtester replays historical windows through the **same** pipeline as live
operation (`pipeline/core.py`, `mode="backtest"`); `runner.py` contains no copy of
feature, gating, OCI or posture logic.

```bash
python run_backtest.py              # full_v1 -> reports/backtest_{results.json,summary.md,per_event.csv}
python run_backtest.py --ablation   # + reports/ablation_summary.md / ablation_results.json
python -m calibration.oci_weights   # OCI weight search, train/validation split -> data/calibration/oci_weights.json
python final_level_evaluation.py    # replay of validated_incidents.csv -> reports/final_level_evaluation.md
python backtesting/generate_case_study.py --node SUE-001   # markdown case study from backtest_results.json
```

## Ground truth (`ground_truth_events.json`)
25 windows: 23 documented disruptions and 2 negative controls
(`event_type` in `NO_DISRUPTION`, `NO_FAILURE`). Each window is
`confirmation_date - 30 d` … `confirmation_date + 10 d` for that node only.

## Scoring (`metrics.py`)
| Window type | Outcome |
|---|---|
| disruption, escalated to WATCH+ on or before `confirmation_date` | TRUE_POSITIVE (lead = confirmation − earliest escalation) |
| disruption, no escalation by `confirmation_date` | FALSE_NEGATIVE |
| control, NORMAL for the entire window | TRUE_NEGATIVE |
| control, any escalation in the window | FALSE_POSITIVE |

Precision, recall, F1, false-positive rate and miss rate are computed from these
counts. The report also gives the **escalated-day rate** for event windows vs control
windows: if the two are similar, window-level recall mostly reflects how often the
system escalates at all rather than event-specific skill.

## Data used in replay
- Weather: NASA POWER daily point data (cached per node-year in `data/cache/nasa_power/`).
- Telemetry: IMF PortWatch daily port calls / chokepoint transits from 2019-01-01
  (cached per port-year in `data/cache/portwatch/`). Earlier windows (HOU-001 2017,
  ADN-001 2018) have no telemetry and are scored on weather/OSINT only.
- OSINT: `data/gdelt_archive/<year>.parquet` and `data/rss_archive/<year>.parquet`,
  attributed to nodes by alias/country matching. The RSS archive only covers
  2025-2026 (RSS feeds expose recent items only), so historical windows use GDELT only.
- Baselines: the 730 days strictly before each window start (no look-ahead).

## Limitations (read before citing numbers)
- Two negative controls make the false-positive rate a very coarse estimate.
- Event-type-aware gating is off by default (`--event-type-aware-gate` turns it on);
  using the label's event type during replay would leak information.
- Ground-truth confirmation dates are approximate public-reporting dates.
