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
python run_backtest.py --min-consecutive-days 2             # alert only after 2 consecutive non-NORMAL days
python scripts/audit_controls.py                            # read-only audit -> reports/control_audit.md
```

## Ground truth (`ground_truth_events.json`)
46 windows: 23 documented disruptions (`onset_type` gradual 11 / acute 12) and 23 negative
controls (`NO_DISRUPTION`, `NO_FAILURE`, `CONTROL_NORMAL`, `CONTROL_WEATHER_STRESS`; the 21
`CONTROL_*` windows are author-selected, 2019–2024, unverified against operating logs).
Each window is `confirmation_date - 30 d` … `confirmation_date + 10 d` for that node only.

## Scoring (`metrics.py`)
| Window type | Outcome |
|---|---|
| gradual disruption, escalated to WATCH+ within [T−30 d, T] | TRUE_POSITIVE, else FALSE_NEGATIVE |
| acute disruption, escalated to WATCH+ within [T−3 d, T+3 d] | TRUE_POSITIVE, else FALSE_NEGATIVE |
| control, NORMAL for the entire 41-day window | TRUE_NEGATIVE |
| control, any escalation in the window | FALSE_POSITIVE |

`detection_offset_days` = first alert day inside the scoring window − T (negative = early).
Persistence rule k (default 1): an alert triggers on the k-th consecutive non-NORMAL day and stays
active for the rest of that streak (no look-ahead). `--ablation` reports k = 1, 2, 3 by re-scoring
the same timelines.
Metrics are stratified by onset type (recall, mean/median offset). Specificity = TN / (TN + FP).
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
- Control windows are author-selected; 23 controls still leave wide uncertainty on FPR.
- Event-type-aware gating is off by default (`--event-type-aware-gate` turns it on);
  using the label's event type during replay would leak information.
- Ground-truth confirmation dates are approximate public-reporting dates.
