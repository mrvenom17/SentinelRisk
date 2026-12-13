# Case study: Suez Canal (SUE-001) — GROUNDING

Source: `backtesting/reports/backtest_results.json` (configuration `full_v1`, generated 2026-12-13T20:32:55.808836Z).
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
| 2021-02-21 | NORMAL | 0.964 | precipitation_mm |  | OK |
| 2021-02-22 | NORMAL | 0.964 | — |  | OK |
| 2021-02-23 | NORMAL | 0.975 | — |  | OK |
| 2021-02-24 | NORMAL | 0.987 | — |  | OK |
| 2021-02-25 | NORMAL | 0.996 | — |  | OK |
| 2021-02-26 | NORMAL | 1.000 | — |  | OK |
| 2021-02-27 | NORMAL | 0.988 | vessel_arrivals |  | OK |
| 2021-02-28 | NORMAL | 0.991 | vessel_arrivals |  | OK |
| 2021-03-01 | NORMAL | 0.994 | vessel_arrivals |  | OK |
| 2021-03-02 | NORMAL | 0.992 | — |  | OK |
| 2021-03-03 | NORMAL | 0.989 | — |  | OK |
| 2021-03-04 | NORMAL | 0.989 | — |  | OK |
| 2021-03-05 | NORMAL | 0.995 | — |  | OK |
| 2021-03-06 | NORMAL | 1.000 | — |  | OK |
| 2021-03-07 | NORMAL | 0.980 | precipitation_mm |  | OK |
| 2021-03-08 | NORMAL | 0.971 | precipitation_mm |  | OK |
| 2021-03-09 | NORMAL | 0.996 | precipitation_mm |  | OK |
| 2021-03-10 | NORMAL | 1.000 | precipitation_mm |  | OK |
| 2021-03-11 | NORMAL | 1.000 | — |  | OK |
| 2021-03-12 | NORMAL | 0.968 | — |  | OK |
| 2021-03-13 | NORMAL | 0.978 | — |  | OK |
| 2021-03-14 | NORMAL | 0.991 | — |  | OK |
| 2021-03-15 | NORMAL | 1.000 | — |  | OK |
| 2021-03-16 | NORMAL | 1.000 | — |  | OK |
| 2021-03-17 | NORMAL | 0.994 | precipitation_mm |  | OK |
| 2021-03-18 | NORMAL | 0.998 | precipitation_mm |  | OK |
| 2021-03-19 | NORMAL | 0.999 | precipitation_mm |  | OK |
| 2021-03-20 | NORMAL | 1.000 | — |  | OK |
| 2021-03-21 | NORMAL | 1.000 | precipitation_mm |  | OK |
| 2021-03-22 | NORMAL | 1.000 | precipitation_mm |  | OK |
| 2021-03-23 | WARNING | 1.000 | wind_speed_ms, precipitation_mm, vessel_arrivals |  | OK |
| 2021-03-24 | WATCH | 0.747 | wind_speed_ms, vessel_arrivals |  | OK |
| 2021-03-25 | WATCH | 0.618 | wind_speed_ms, vessel_arrivals | yes | OK |
| 2021-03-26 | WATCH | 0.549 | vessel_arrivals | yes | OK |
| 2021-03-27 | WATCH | 0.509 | vessel_arrivals | yes | OK |
| 2021-03-28 | WARNING | 0.486 | vessel_arrivals | yes | OK |
| 2021-03-29 | WARNING | 0.448 | vessel_arrivals | yes | OK |
| 2021-03-30 | WARNING | 0.489 | vessel_arrivals | yes | OK |
| 2021-03-31 | WARNING | 0.533 | vessel_arrivals | yes | OK |
| 2021-04-01 | WATCH | 0.585 | — |  | OK |
| 2021-04-02 | NORMAL | 0.959 | — |  | OK |

## Global backtest metrics (same run)
- Disruption events: 23, negative controls: 23
- TP 14 / FN 9 / TN 12 / FP 11
- Precision 0.560, Recall 0.609, F1 0.583, FPR 0.478

Lead times are descriptive of this historical replay only; SentinelRisk does not forecast events.
