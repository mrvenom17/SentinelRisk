# SentinelRisk Backtest Summary

Generated: 2026-12-13T20:44:39.375581Z  
Configuration: `full_v1`  
Replay window: confirmation_date -30d / +10d  
Event-type-aware gate: False

## Metrics (computed from real outcome counts)

| Metric | Value |
|---|---|
| Disruption events / negative controls | 23 / 23 |
| TP / FN | 14 / 9 |
| TN / FP | 12 / 11 |
| Precision | 0.560 |
| Recall | 0.609 |
| Specificity | 0.522 |
| F1 | 0.583 |
| False positive rate | 0.478 |
| Escalated-day share: events / controls | 17.5% / 6.2% |

## Onset regimes

| Onset | Scoring window | Events | TP | FN | Recall | Mean offset (d) | Median offset (d) | Escalated-day share |
|---|---|---|---|---|---|---|---|---|
| gradual | T-30d … T+0d | 11 | 5 | 6 | 0.455 | -15.4 | -12.0 | 14.2% |
| acute | T-3d … T+3d | 12 | 9 | 3 | 0.750 | -0.6 | +0.0 | 20.5% |

## Persistence sensitivity

| Configuration | k | TP | FN | TN | FP | Precision | Recall | Specificity | F1 | FPR | Gradual recall | Acute recall | Median offset (gradual / acute, d) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `full_v1` | 1 | 14 | 9 | 12 | 11 | 0.560 | 0.609 | 0.522 | 0.583 | 0.478 | 5/11 | 9/12 | -12.0 / +0.0 |
| `full_v1` | 2 | 11 | 12 | 12 | 11 | 0.500 | 0.478 | 0.522 | 0.489 | 0.478 | 5/11 | 6/12 | -11.0 / +0.5 |
| `full_v1` | 3 | 11 | 12 | 14 | 9 | 0.550 | 0.478 | 0.609 | 0.512 | 0.391 | 5/11 | 6/12 | -10.0 / +1.5 |

## Per-event results

| Node | Event type | Onset | Confirmation | First escalation (window) | Offset (d) | Escalated days | Data OK | OSINT days | Outcome |
|---|---|---|---|---|---|---|---|---|---|
| LAX-001 | CONGESTION | gradual | 2021-10-01 | 2021-10-04 |  | 3/41 | 100% | 0 | FALSE_NEGATIVE |
| LGB-001 | CONGESTION | gradual | 2021-10-01 | 2021-10-04 |  | 3/41 | 100% | 0 | FALSE_NEGATIVE |
| SHA-001 | COVID_DISRUPTION | acute | 2022-04-01 | 2022-03-17 |  | 8/41 | 100% | 0 | FALSE_NEGATIVE |
| NGB-001 | COVID_SHUTDOWN | acute | 2021-08-13 | 2021-07-22 | +0 | 10/41 | 100% | 2 | TRUE_POSITIVE |
| YAN-001 | COVID_CONGESTION | gradual | 2021-06-01 | 2021-05-20 | -12 | 22/41 | 100% | 3 | TRUE_POSITIVE |
| SUE-001 | GROUNDING | acute | 2021-03-23 | 2021-03-23 | +0 | 10/41 | 100% | 7 | TRUE_POSITIVE |
| PAN-001 | DROUGHT_RESTRICTIONS | gradual | 2023-07-15 | — |  | 0/41 | 100% | 0 | FALSE_NEGATIVE |
| PAN-001 | VESSEL_BACKLOG | gradual | 2023-08-15 | 2023-07-22 | -24 | 9/41 | 100% | 0 | TRUE_POSITIVE |
| HOU-001 | HURRICANE_SHUTDOWN | acute | 2017-08-26 | 2017-08-07 | -1 | 10/41 | 0% | 1 | TRUE_POSITIVE |
| MSY-001 | HURRICANE_SHUTDOWN | acute | 2021-08-30 | 2021-08-27 | -3 | 13/41 | 100% | 0 | TRUE_POSITIVE |
| BOM-001 | MONSOON_FLOODING | acute | 2021-07-24 | — |  | 0/41 | 100% | 0 | FALSE_NEGATIVE |
| BNE-001 | FLOOD_CLOSURE | acute | 2022-02-26 | 2022-02-13 | +0 | 13/41 | 100% | 0 | TRUE_POSITIVE |
| FEL-001 | DOCKWORKER_STRIKE | gradual | 2022-08-21 | 2022-08-25 |  | 7/41 | 100% | 0 | FALSE_NEGATIVE |
| LIV-001 | STRIKE_DISRUPTION | gradual | 2022-09-19 | 2022-09-22 |  | 3/41 | 100% | 0 | FALSE_NEGATIVE |
| HAM-001 | LABOR_SLOWDOWN | gradual | 2023-03-27 | 2023-03-23 | -4 | 7/41 | 100% | 0 | TRUE_POSITIVE |
| ODS-001 | WAR_SHUTDOWN | acute | 2022-02-24 | 2022-02-27 | +3 | 8/41 | 100% | 0 | TRUE_POSITIVE |
| MAR-001 | PORT_DESTRUCTION | acute | 2022-03-01 | 2022-02-28 | -1 | 10/41 | 100% | 0 | TRUE_POSITIVE |
| BEY-001 | EXPLOSION_SHUTDOWN | acute | 2020-08-04 | 2020-07-06 | +0 | 16/41 | 100% | 0 | TRUE_POSITIVE |
| ADN-001 | CONFLICT_DISRUPTION | acute | 2018-06-10 | — |  | 0/41 | 0% | 0 | FALSE_NEGATIVE |
| SUD-001 | POLITICAL_UNREST | acute | 2023-04-20 | 2023-04-01 | -3 | 3/41 | 100% | 0 | TRUE_POSITIVE |
| STS-001 | EXPORT_CONGESTION | gradual | 2023-02-15 | 2023-02-03 | -12 | 7/41 | 100% | 0 | TRUE_POSITIVE |
| PRG-001 | AGRICULTURAL_BACKLOG | gradual | 2023-03-10 | — |  | 0/41 | 100% | 0 | FALSE_NEGATIVE |
| RBA-001 | COAL_BOTTLENECKS | gradual | 2022-10-15 | 2022-09-20 | -25 | 3/41 | 100% | 0 | TRUE_POSITIVE |
| RTM-001 | NO_DISRUPTION | control | 2022-03-31 | 2022-04-07 |  | 3/41 | 100% | 0 | FALSE_POSITIVE |
| SIN-001 | NO_FAILURE | control | 2023-03-31 | — |  | 0/41 | 100% | 0 | TRUE_NEGATIVE |
| RTM-001 | CONTROL_WEATHER_STRESS | control | 2023-11-08 | 2023-10-21 |  | 12/41 | 100% | 0 | FALSE_POSITIVE |
| SIN-001 | CONTROL_NORMAL | control | 2023-10-15 | — |  | 0/41 | 100% | 0 | TRUE_NEGATIVE |
| SHA-001 | CONTROL_NORMAL | control | 2023-05-15 | 2023-05-22 |  | 2/41 | 100% | 0 | FALSE_POSITIVE |
| LAX-001 | CONTROL_NORMAL | control | 2024-03-15 | 2024-03-03 |  | 5/41 | 100% | 0 | FALSE_POSITIVE |
| LGB-001 | CONTROL_NORMAL | control | 2024-04-15 | 2024-03-24 |  | 3/41 | 100% | 0 | FALSE_POSITIVE |
| HKG-001 | CONTROL_NORMAL | control | 2023-04-15 | — |  | 0/41 | 100% | 0 | TRUE_NEGATIVE |
| HAM-001 | CONTROL_WEATHER_STRESS | control | 2023-12-22 | 2023-12-22 |  | 7/41 | 100% | 0 | FALSE_POSITIVE |
| PAN-001 | CONTROL_NORMAL | control | 2022-03-15 | — |  | 0/41 | 100% | 0 | TRUE_NEGATIVE |
| SUE-001 | CONTROL_NORMAL | control | 2022-10-15 | — |  | 0/41 | 100% | 0 | TRUE_NEGATIVE |
| BOM-001 | CONTROL_NORMAL | control | 2023-02-15 | — |  | 0/41 | 100% | 0 | TRUE_NEGATIVE |
| HOU-001 | CONTROL_NORMAL | control | 2023-04-15 | — |  | 0/41 | 100% | 0 | TRUE_NEGATIVE |
| NGB-001 | CONTROL_NORMAL | control | 2023-04-15 | 2023-03-21 |  | 7/41 | 100% | 0 | FALSE_POSITIVE |
| YAN-001 | CONTROL_NORMAL | control | 2023-11-15 | — |  | 0/41 | 100% | 0 | TRUE_NEGATIVE |
| FEL-001 | CONTROL_NORMAL | control | 2023-05-15 | 2023-04-27 |  | 3/41 | 100% | 0 | FALSE_POSITIVE |
| LIV-001 | CONTROL_NORMAL | control | 2023-06-15 | 2023-05-22 |  | 5/41 | 100% | 0 | FALSE_POSITIVE |
| STS-001 | CONTROL_NORMAL | control | 2023-09-15 | — |  | 0/41 | 100% | 0 | TRUE_NEGATIVE |
| BEY-001 | CONTROL_NORMAL | control | 2019-06-15 | — |  | 0/41 | 100% | 0 | TRUE_NEGATIVE |
| BNE-001 | CONTROL_NORMAL | control | 2023-09-15 | 2023-08-18 |  | 6/41 | 100% | 0 | FALSE_POSITIVE |
| MSY-001 | CONTROL_NORMAL | control | 2023-04-15 | — |  | 0/41 | 100% | 0 | TRUE_NEGATIVE |
| PRG-001 | CONTROL_NORMAL | control | 2023-08-15 | — |  | 0/41 | 100% | 0 | TRUE_NEGATIVE |
| RBA-001 | CONTROL_NORMAL | control | 2019-08-15 | 2019-07-20 |  | 5/41 | 100% | 0 | FALSE_POSITIVE |

Scoring: gradual disruptions are TP if escalated (WATCH+) within [T-30d, T]; acute disruptions if within [T-3d, T+3d]; offset = first escalation in that window - T (negative = early). Controls (NO_DISRUPTION, NO_FAILURE, CONTROL_NORMAL, CONTROL_WEATHER_STRESS) are FP if they escalate on any day of their 41-day window. `First escalation (window)` is the first non-NORMAL day of the whole replay window.
