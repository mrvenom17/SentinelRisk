# Case study: Suez Canal (SUE-001) — GROUNDING

Source: `backtesting/reports/backtest_results.json` (configuration `full_v1`, generated 2026-12-13T20:18:05.224709Z).
This is one event from the backtest, not a representative sample; see the global metrics below.

## Event
- Confirmation date: 2021-03-23
- Outcome: **TRUE_POSITIVE**
- First escalation: 2021-03-23 (lead time 0 days)
- Days escalated in window: 10 / 41
- Days with complete data (weather + telemetry): 100%
- Days with gate-confirmed OSINT: 7

## Daily timeline

| Date | Posture | OCI | Anomalous signals | OSINT confirmed | Data |
|---|---|---|---|---|---|
| 2021-02-21 | NORMAL | 0.864 | precipitation_mm |  | OK |
| 2021-02-22 | NORMAL | 0.864 | — |  | OK |
| 2021-02-23 | NORMAL | 0.875 | — |  | OK |
| 2021-02-24 | NORMAL | 0.887 | — |  | OK |
| 2021-02-25 | NORMAL | 0.896 | — |  | OK |
| 2021-02-26 | NORMAL | 0.914 | — |  | OK |
| 2021-02-27 | NORMAL | 0.888 | vessel_arrivals |  | OK |
| 2021-02-28 | NORMAL | 0.891 | vessel_arrivals |  | OK |
| 2021-03-01 | NORMAL | 0.894 | vessel_arrivals |  | OK |
| 2021-03-02 | NORMAL | 0.892 | — |  | OK |
| 2021-03-03 | NORMAL | 0.889 | — |  | OK |
| 2021-03-04 | NORMAL | 0.889 | — |  | OK |
| 2021-03-05 | NORMAL | 0.895 | — |  | OK |
| 2021-03-06 | NORMAL | 0.904 | — |  | OK |
| 2021-03-07 | NORMAL | 0.880 | precipitation_mm |  | OK |
| 2021-03-08 | NORMAL | 0.871 | precipitation_mm |  | OK |
| 2021-03-09 | NORMAL | 0.896 | precipitation_mm |  | OK |
| 2021-03-10 | NORMAL | 0.937 | precipitation_mm |  | OK |
| 2021-03-11 | NORMAL | 0.903 | — |  | OK |
| 2021-03-12 | NORMAL | 0.868 | — |  | OK |
| 2021-03-13 | NORMAL | 0.878 | — |  | OK |
| 2021-03-14 | NORMAL | 0.891 | — |  | OK |
| 2021-03-15 | NORMAL | 0.921 | — |  | OK |
| 2021-03-16 | NORMAL | 0.920 | — |  | OK |
| 2021-03-17 | NORMAL | 0.894 | precipitation_mm |  | OK |
| 2021-03-18 | NORMAL | 0.898 | precipitation_mm |  | OK |
| 2021-03-19 | NORMAL | 0.899 | precipitation_mm |  | OK |
| 2021-03-20 | NORMAL | 0.928 | — |  | OK |
| 2021-03-21 | NORMAL | 0.944 | precipitation_mm |  | OK |
| 2021-03-22 | NORMAL | 0.952 | precipitation_mm |  | OK |
| 2021-03-23 | WARNING | 0.918 | wind_speed_ms, precipitation_mm, vessel_arrivals |  | OK |
| 2021-03-24 | WATCH | 0.647 | wind_speed_ms, vessel_arrivals |  | OK |
| 2021-03-25 | WATCH | 0.619 | wind_speed_ms, vessel_arrivals | yes | OK |
| 2021-03-26 | WATCH | 0.600 | vessel_arrivals | yes | OK |
| 2021-03-27 | WATCH | 0.566 | vessel_arrivals | yes | OK |
| 2021-03-28 | WATCH | 0.565 | vessel_arrivals | yes | OK |
| 2021-03-29 | WARNING | 0.547 | vessel_arrivals | yes | OK |
| 2021-03-30 | WARNING | 0.626 | vessel_arrivals | yes | OK |
| 2021-03-31 | WARNING | 0.641 | vessel_arrivals | yes | OK |
| 2021-04-01 | WATCH | 0.660 | — |  | OK |
| 2021-04-02 | NORMAL | 0.859 | — |  | OK |

## Global backtest metrics (same run)
- Disruption events: 23, negative controls: 2
- TP 15 / FN 8 / TN 0 / FP 2
- Precision 0.882, Recall 0.652, F1 0.750, FPR 1.000

Lead times are descriptive of this historical replay only; SentinelRisk does not forecast events.
