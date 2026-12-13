# SentinelRisk v1.0 Backtest Summary

Generated: 2026-12-13T20:18:05.224709Z  
Configuration: `full_v1`  
Replay window: confirmation_date -30d / +10d  
Event-type-aware gate: False

## Metrics (computed from real outcome counts)

| Metric | Value |
|---|---|
| Disruption events | 23 |
| Negative controls | 2 |
| TP / FN | 15 / 8 |
| TN / FP | 0 / 2 |
| Precision | 0.882 |
| Recall | 0.652 |
| F1 | 0.750 |
| False positive rate | 1.000 (n=2 controls) |
| Miss rate | 0.348 |
| Escalated-day rate: events / controls | 15.4% / 24.4% |
| Lead time (TP) mean / median / min / max | 13.1 / 14.0 / 0 / 25 days |

## Per-event results

| Node | Event type | Control | Confirmation | First escalation | Lead (d) | Escalated days | Data OK | OSINT days | Outcome |
|---|---|---|---|---|---|---|---|---|---|
| LAX-001 | CONGESTION |  | 2021-10-01 | 2021-09-24 | 7 | 7/41 | 100% | 0 | TRUE_POSITIVE |
| LGB-001 | CONGESTION |  | 2021-10-01 | 2021-10-04 |  | 3/41 | 100% | 0 | FALSE_NEGATIVE |
| SHA-001 | COVID_DISRUPTION |  | 2022-04-01 | 2022-03-17 | 15 | 8/41 | 100% | 0 | TRUE_POSITIVE |
| NGB-001 | COVID_SHUTDOWN |  | 2021-08-13 | 2021-07-22 | 22 | 9/41 | 100% | 0 | TRUE_POSITIVE |
| YAN-001 | COVID_CONGESTION |  | 2021-06-01 | 2021-05-20 | 12 | 14/41 | 100% | 3 | TRUE_POSITIVE |
| SUE-001 | GROUNDING |  | 2021-03-23 | 2021-03-23 | 0 | 10/41 | 100% | 7 | TRUE_POSITIVE |
| PAN-001 | DROUGHT_RESTRICTIONS |  | 2023-07-15 | — |  | 0/41 | 100% | 0 | FALSE_NEGATIVE |
| PAN-001 | VESSEL_BACKLOG |  | 2023-08-15 | 2023-07-22 | 24 | 9/41 | 100% | 0 | TRUE_POSITIVE |
| HOU-001 | HURRICANE_SHUTDOWN |  | 2017-08-26 | 2017-08-07 | 19 | 10/41 | 0% | 0 | TRUE_POSITIVE |
| MSY-001 | HURRICANE_SHUTDOWN |  | 2021-08-30 | 2021-08-27 | 3 | 10/41 | 100% | 0 | TRUE_POSITIVE |
| BOM-001 | MONSOON_FLOODING |  | 2021-07-24 | 2021-07-21 | 3 | 3/41 | 100% | 0 | TRUE_POSITIVE |
| BNE-001 | FLOOD_CLOSURE |  | 2022-02-26 | 2022-02-04 | 22 | 13/41 | 100% | 0 | TRUE_POSITIVE |
| FEL-001 | DOCKWORKER_STRIKE |  | 2022-08-21 | — |  | 0/41 | 100% | 0 | FALSE_NEGATIVE |
| LIV-001 | STRIKE_DISRUPTION |  | 2022-09-19 | 2022-09-22 |  | 3/41 | 100% | 0 | FALSE_NEGATIVE |
| HAM-001 | LABOR_SLOWDOWN |  | 2023-03-27 | 2023-03-13 | 14 | 12/41 | 100% | 0 | TRUE_POSITIVE |
| ODS-001 | WAR_SHUTDOWN |  | 2022-02-24 | 2022-02-28 |  | 5/41 | 100% | 0 | FALSE_NEGATIVE |
| MAR-001 | PORT_DESTRUCTION |  | 2022-03-01 | 2022-03-01 | 0 | 5/41 | 100% | 0 | TRUE_POSITIVE |
| BEY-001 | EXPLOSION_SHUTDOWN |  | 2020-08-04 | 2020-08-05 |  | 8/41 | 100% | 0 | FALSE_NEGATIVE |
| ADN-001 | CONFLICT_DISRUPTION |  | 2018-06-10 | — |  | 0/41 | 0% | 0 | FALSE_NEGATIVE |
| SUD-001 | POLITICAL_UNREST |  | 2023-04-20 | 2023-04-01 | 19 | 5/41 | 100% | 0 | TRUE_POSITIVE |
| STS-001 | EXPORT_CONGESTION |  | 2023-02-15 | 2023-02-03 | 12 | 8/41 | 100% | 0 | TRUE_POSITIVE |
| PRG-001 | AGRICULTURAL_BACKLOG |  | 2023-03-10 | — |  | 0/41 | 100% | 0 | FALSE_NEGATIVE |
| RBA-001 | COAL_BOTTLENECKS |  | 2022-10-15 | 2022-09-20 | 25 | 3/41 | 100% | 0 | TRUE_POSITIVE |
| RTM-001 | NO_DISRUPTION | yes | 2022-03-31 | 2022-04-01 |  | 8/41 | 100% | 0 | FALSE_POSITIVE |
| SIN-001 | NO_FAILURE | yes | 2023-03-31 | 2023-03-01 |  | 12/41 | 100% | 0 | FALSE_POSITIVE |

Notes: a disruption counts as TP if the node escalated to WATCH or higher on any day from T-30 up to the confirmation date; a negative control counts as FP if it escalated on any day of its window. With few controls, the false positive rate is a coarse estimate; `escalated_days` shows how often each node is non-NORMAL.
