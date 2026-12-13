# Control-window audit (read-only)

Source run: `backtesting/reports/backtest_results.json` (configuration `full_v1`, generated 2026-12-13T20:44:39.375581Z).  
Controls: 23; escalated at k = 1: 11; still alerting at k = 2: 11; at k = 3: 9.

This report does not change any window. Each escalated control should be checked by a human against port-authority notices / operating logs before the window is kept, relabelled or dropped.

## Summary

| Node | Port | Replay window | Type | Escalated days | Peak | Max streak | k=2 | k=3 | Main drivers | Signals | Calendar flags |
|---|---|---|---|---|---|---|---|---|---|---|---|
| RTM-001 | Port of Rotterdam | 2022-03-01 … 2022-04-10 | NO_DISRUPTION | 3 | WARNING | 3 | yes | yes | anomaly×3 | wind_speed_ms×3, precipitation_mm×3, vessel_arrivals×3 | — |
| RTM-001 | Port of Rotterdam | 2023-10-09 … 2023-11-18 | CONTROL_WEATHER_STRESS | 12 | WARNING | 6 | yes | yes | anomaly×12, persistence×3 | precipitation_mm×12, vessel_arrivals×11, wind_speed_ms×10 | NW Europe winter storm season (Oct-Mar) |
| SHA-001 | Shanghai Port | 2023-04-15 … 2023-05-25 | CONTROL_NORMAL | 2 | WARNING | 2 | yes | no | anomaly×2 | wind_speed_ms×2, precipitation_mm×2, vessel_arrivals×2 | — |
| LAX-001 | Port of Los Angeles | 2024-02-14 … 2024-03-25 | CONTROL_NORMAL | 5 | WATCH | 3 | yes | yes | anomaly×5, persistence×1 | wind_speed_ms×5, vessel_arrivals×5 | — |
| LGB-001 | Port of Long Beach | 2024-03-16 … 2024-04-25 | CONTROL_NORMAL | 3 | WATCH | 3 | yes | yes | anomaly×3, persistence×1 | wind_speed_ms×3, vessel_arrivals×3 | — |
| HAM-001 | Port of Hamburg | 2023-11-22 … 2024-01-01 | CONTROL_WEATHER_STRESS | 7 | WARNING | 6 | yes | yes | anomaly×6, persistence×3 | wind_speed_ms×7, vessel_arrivals×7, precipitation_mm×5 | NW Europe winter storm season (Oct-Mar); Year-end holidays (Dec 20-Jan 5) |
| NGB-001 | Port of Ningbo | 2023-03-16 … 2023-04-25 | CONTROL_NORMAL | 7 | WARNING | 3 | yes | yes | anomaly×7, persistence×1 | vessel_arrivals×7, precipitation_mm×5, wind_speed_ms×3 | — |
| FEL-001 | Port of Felixstowe | 2023-04-15 … 2023-05-25 | CONTROL_NORMAL | 3 | WATCH | 3 | yes | yes | anomaly×3, persistence×1 | precipitation_mm×3, vessel_arrivals×3 | — |
| LIV-001 | Port of Liverpool | 2023-05-16 … 2023-06-25 | CONTROL_NORMAL | 5 | WATCH | 2 | yes | no | throughput×3, anomaly×2 | vessel_arrivals×5, precipitation_mm×2 | — |
| BNE-001 | Port of Brisbane | 2023-08-16 … 2023-09-25 | CONTROL_NORMAL | 6 | WATCH | 4 | yes | yes | anomaly×6, persistence×2 | wind_speed_ms×6, vessel_arrivals×6 | — |
| RBA-001 | Port of Richards Bay | 2019-07-16 … 2019-08-25 | CONTROL_NORMAL | 5 | WATCH | 5 | yes | yes | throughput×5, anomaly×3, persistence×1 | vessel_arrivals×4, wind_speed_ms×3 | — |

## Escalation causes (dominant pattern per escalated control)

| Cause | Controls |
|---|---|
| port_activity_anomaly | 9 |
| throughput_drop | 2 |

Causes: `throughput_drop` = throughput proxy below 0.65 (port calls/volume under their seasonal median); `port_activity_anomaly` = arrivals z-score anomalies; `weather_anomaly` = weather-only signals (not suppressed because throughput telemetry was missing or below 0.85); `osint` = gate-confirmed OSINT; `persistence` = consecutive risk-flag days.

## Details

### RTM-001 — Port of Rotterdam (NO_DISRUPTION)

- Replay window scored: 2022-03-01 … 2022-04-10 (anchor 2022-03-31); ground-truth dates: 2022-01-01 … 2022-03-31
- Rationale: Control case: throughput virtually unchanged despite global issues
- Verification: — (original v1.0 control)
- Escalated dates: 2022-04-07, 2022-04-08, 2022-04-09
- Peak posture: WARNING; max consecutive escalated streak: 3 day(s); data coverage OK: 100%

| Date | Posture | Rule / drivers | flow_index (basis) | load_index | z wind | z precip | z arrivals | Signals | Calendar | OSINT headlines |
|---|---|---|---|---|---|---|---|---|---|---|
| 2022-04-07 | WARNING | multi_factor: anomaly_posture | 0.97 (throughput_proxy) | 0.80 | +4.0 | +3.2 | -2.1 | wind_speed_ms, precipitation_mm, vessel_arrivals | — | — |
| 2022-04-08 | WARNING | multi_factor: anomaly_posture | 1.00 (throughput_proxy) | 1.14 | +0.4 | -0.4 | +1.2 | wind_speed_ms, precipitation_mm, vessel_arrivals | — | — |
| 2022-04-09 | WARNING | multi_factor: anomaly_posture | 1.01 (throughput_proxy) | 1.08 | +1.1 | +0.4 | +0.6 | wind_speed_ms, precipitation_mm, vessel_arrivals | — | — |

### RTM-001 — Port of Rotterdam (CONTROL_WEATHER_STRESS)

- Replay window scored: 2023-10-09 … 2023-11-18 (anchor 2023-11-08); ground-truth dates: 2023-10-09 … 2023-11-18
- Rationale: Storm Ciaran (2-3 Nov 2023) gale period; port remained open (no recorded closure)
- Verification: author-selected control window; no closure in validated_incidents.csv or the ground-truth disruptions; NOT independently verified against port-authority operating logs
- Escalated dates: 2023-10-21, 2023-10-22, 2023-10-23, 2023-10-31, 2023-11-01, 2023-11-02, 2023-11-03, 2023-11-04, 2023-11-05, 2023-11-08, 2023-11-09, 2023-11-18
- Peak posture: WARNING; max consecutive escalated streak: 6 day(s); data coverage OK: 100%

| Date | Posture | Rule / drivers | flow_index (basis) | load_index | z wind | z precip | z arrivals | Signals | Calendar | OSINT headlines |
|---|---|---|---|---|---|---|---|---|---|---|
| 2023-10-21 | WARNING | multi_factor: anomaly_posture | 0.95 (throughput_proxy) | 0.73 | +1.9 | +1.8 | -2.0 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar) | — |
| 2023-10-22 | WARNING | multi_factor: anomaly_posture | 0.90 (throughput_proxy) | 0.76 | -0.2 | +0.5 | -1.8 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar) | — |
| 2023-10-23 | WARNING | multi_factor: anomaly_posture | 0.91 (throughput_proxy) | 1.08 | -0.6 | +1.4 | +0.6 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar) | — |
| 2023-10-31 | WARNING | multi_factor: anomaly_posture | 0.90 (throughput_proxy) | 0.77 | -0.6 | +2.5 | -1.7 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar) | — |
| 2023-11-01 | WATCH | multi_factor: anomaly_posture, persistence_posture | 0.97 (throughput_proxy) | 1.18 | +1.2 | +0.9 | +1.6 | precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar) | — |
| 2023-11-02 | WARNING | multi_factor: anomaly_posture | 0.90 (throughput_proxy) | 0.50 | +3.6 | +1.9 | -4.1 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar) | — |
| 2023-11-03 | WARNING | multi_factor: anomaly_posture | 0.91 (throughput_proxy) | 0.83 | +2.0 | +1.8 | -1.4 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar) | — |
| 2023-11-04 | WARNING | multi_factor: anomaly_posture, persistence_posture | 0.86 (throughput_proxy) | 0.73 | +1.3 | +1.3 | -2.2 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar) | — |
| 2023-11-05 | WARNING | multi_factor: anomaly_posture, persistence_posture | 0.88 (throughput_proxy) | 0.80 | +0.9 | +0.7 | -1.7 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar) | — |
| 2023-11-08 | WARNING | multi_factor: anomaly_posture | 0.75 (throughput_proxy) | 0.83 | +1.6 | +2.0 | -1.4 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar) | — |
| 2023-11-09 | WATCH | multi_factor: anomaly_posture | 0.83 (throughput_proxy) | 0.85 | +0.6 | +1.8 | -1.2 | wind_speed_ms, precipitation_mm | NW Europe winter storm season (Oct-Mar) | — |
| 2023-11-18 | WATCH | multi_factor: anomaly_posture | 0.90 (throughput_proxy) | 0.80 | +0.8 | +1.7 | -1.7 | precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar) | — |

### SHA-001 — Shanghai Port (CONTROL_NORMAL)

- Replay window scored: 2023-04-15 … 2023-05-25 (anchor 2023-05-15); ground-truth dates: 2023-04-15 … 2023-05-25
- Rationale: Post-COVID routine operations, outside typhoon season
- Verification: author-selected control window; no closure in validated_incidents.csv or the ground-truth disruptions; NOT independently verified against port-authority operating logs
- Escalated dates: 2023-05-22, 2023-05-23
- Peak posture: WARNING; max consecutive escalated streak: 2 day(s); data coverage OK: 100%

| Date | Posture | Rule / drivers | flow_index (basis) | load_index | z wind | z precip | z arrivals | Signals | Calendar | OSINT headlines |
|---|---|---|---|---|---|---|---|---|---|---|
| 2023-05-22 | WARNING | multi_factor: anomaly_posture | 1.17 (throughput_proxy) | 1.37 | +2.3 | +1.9 | +1.4 | wind_speed_ms, precipitation_mm, vessel_arrivals | — | — |
| 2023-05-23 | WARNING | multi_factor: anomaly_posture | 1.18 (throughput_proxy) | 1.09 | -0.3 | -0.9 | +0.3 | wind_speed_ms, precipitation_mm, vessel_arrivals | — | — |

### LAX-001 — Port of Los Angeles (CONTROL_NORMAL)

- Replay window scored: 2024-02-14 … 2024-03-25 (anchor 2024-03-15); ground-truth dates: 2024-02-14 … 2024-03-25
- Rationale: Routine operations after the 2021-22 congestion and 2023 ILWU slowdowns
- Verification: author-selected control window; no closure in validated_incidents.csv or the ground-truth disruptions; NOT independently verified against port-authority operating logs
- Escalated dates: 2024-03-03, 2024-03-04, 2024-03-05, 2024-03-24, 2024-03-25
- Peak posture: WATCH; max consecutive escalated streak: 3 day(s); data coverage OK: 100%

| Date | Posture | Rule / drivers | flow_index (basis) | load_index | z wind | z precip | z arrivals | Signals | Calendar | OSINT headlines |
|---|---|---|---|---|---|---|---|---|---|---|
| 2024-03-03 | WATCH | multi_factor: anomaly_posture | 1.01 (throughput_proxy) | 0.50 | +1.8 | +0.2 | -2.1 | wind_speed_ms, vessel_arrivals | — | — |
| 2024-03-04 | WATCH | multi_factor: anomaly_posture | 1.11 (throughput_proxy) | 1.10 | +0.8 | -0.5 | +0.2 | wind_speed_ms, vessel_arrivals | — | — |
| 2024-03-05 | WATCH | multi_factor: anomaly_posture, persistence_posture | 1.10 (throughput_proxy) | 0.80 | -0.5 | -0.6 | -0.9 | wind_speed_ms, vessel_arrivals | — | — |
| 2024-03-24 | WATCH | multi_factor: anomaly_posture | 0.94 (throughput_proxy) | 0.40 | +3.1 | +0.7 | -2.4 | wind_speed_ms, vessel_arrivals | — | — |
| 2024-03-25 | WATCH | multi_factor: anomaly_posture | 1.06 (throughput_proxy) | 1.50 | +0.8 | -0.6 | +1.7 | wind_speed_ms, vessel_arrivals | — | — |

### LGB-001 — Port of Long Beach (CONTROL_NORMAL)

- Replay window scored: 2024-03-16 … 2024-04-25 (anchor 2024-04-15); ground-truth dates: 2024-03-16 … 2024-04-25
- Rationale: Routine operations after the 2021-22 congestion and 2023 ILWU slowdowns
- Verification: author-selected control window; no closure in validated_incidents.csv or the ground-truth disruptions; NOT independently verified against port-authority operating logs
- Escalated dates: 2024-03-24, 2024-03-25, 2024-03-26
- Peak posture: WATCH; max consecutive escalated streak: 3 day(s); data coverage OK: 100%

| Date | Posture | Rule / drivers | flow_index (basis) | load_index | z wind | z precip | z arrivals | Signals | Calendar | OSINT headlines |
|---|---|---|---|---|---|---|---|---|---|---|
| 2024-03-24 | WATCH | multi_factor: anomaly_posture | 0.98 (throughput_proxy) | 0.40 | +1.6 | +0.2 | -2.1 | wind_speed_ms, vessel_arrivals | — | — |
| 2024-03-25 | WATCH | multi_factor: anomaly_posture | 1.10 (throughput_proxy) | 1.50 | -0.1 | -0.7 | +1.6 | wind_speed_ms, vessel_arrivals | — | — |
| 2024-03-26 | WATCH | multi_factor: anomaly_posture, persistence_posture | 1.07 (throughput_proxy) | 1.20 | -0.6 | -0.7 | +0.6 | wind_speed_ms, vessel_arrivals | — | — |

### HAM-001 — Port of Hamburg (CONTROL_WEATHER_STRESS)

- Replay window scored: 2023-11-22 … 2024-01-01 (anchor 2023-12-22); ground-truth dates: 2023-11-22 … 2024-01-01
- Rationale: Storm Zoltan / North Sea storm surge (21-22 Dec 2023); no recorded port closure
- Verification: author-selected control window; no closure in validated_incidents.csv or the ground-truth disruptions; NOT independently verified against port-authority operating logs
- Escalated dates: 2023-12-22, 2023-12-23, 2023-12-24, 2023-12-25, 2023-12-26, 2023-12-27, 2023-12-31
- Peak posture: WARNING; max consecutive escalated streak: 6 day(s); data coverage OK: 100%

| Date | Posture | Rule / drivers | flow_index (basis) | load_index | z wind | z precip | z arrivals | Signals | Calendar | OSINT headlines |
|---|---|---|---|---|---|---|---|---|---|---|
| 2023-12-22 | WARNING | multi_factor: anomaly_posture | 1.01 (throughput_proxy) | 0.44 | +2.8 | +1.0 | -2.4 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar); Year-end holidays (Dec 20-Jan 5) | — |
| 2023-12-23 | WARNING | multi_factor: anomaly_posture | 1.07 (throughput_proxy) | 1.06 | +0.7 | +1.6 | +0.3 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar); Year-end holidays (Dec 20-Jan 5) | — |
| 2023-12-24 | WARNING | multi_factor: anomaly_posture | 1.07 (throughput_proxy) | 0.78 | +2.1 | +2.1 | -1.0 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar); Year-end holidays (Dec 20-Jan 5) | — |
| 2023-12-25 | WARNING | multi_factor: anomaly_posture, persistence_posture | 0.92 (throughput_proxy) | 0.33 | +1.9 | +0.2 | -2.9 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar); Year-end holidays (Dec 20-Jan 5) | — |
| 2023-12-26 | WARNING | multi_factor: anomaly_posture, persistence_posture | 0.77 (throughput_proxy) | 0.67 | +2.0 | +1.4 | -1.5 | wind_speed_ms, precipitation_mm, vessel_arrivals | NW Europe winter storm season (Oct-Mar); Year-end holidays (Dec 20-Jan 5) | — |
| 2023-12-27 | WARNING | multi_factor: persistence_posture | 0.81 (throughput_proxy) | 0.89 | +0.4 | -0.2 | -0.5 | wind_speed_ms, vessel_arrivals | NW Europe winter storm season (Oct-Mar); Year-end holidays (Dec 20-Jan 5) | — |
| 2023-12-31 | WATCH | multi_factor: anomaly_posture | 0.84 (throughput_proxy) | 0.56 | +0.7 | -0.2 | -2.0 | wind_speed_ms, vessel_arrivals | NW Europe winter storm season (Oct-Mar); Year-end holidays (Dec 20-Jan 5) | — |

### NGB-001 — Port of Ningbo (CONTROL_NORMAL)

- Replay window scored: 2023-03-16 … 2023-04-25 (anchor 2023-04-15); ground-truth dates: 2023-03-16 … 2023-04-25
- Rationale: Post-COVID routine operations, outside typhoon season
- Verification: author-selected control window; no closure in validated_incidents.csv or the ground-truth disruptions; NOT independently verified against port-authority operating logs
- Escalated dates: 2023-03-21, 2023-03-22, 2023-03-23, 2023-04-04, 2023-04-05, 2023-04-06, 2023-04-19
- Peak posture: WARNING; max consecutive escalated streak: 3 day(s); data coverage OK: 100%

| Date | Posture | Rule / drivers | flow_index (basis) | load_index | z wind | z precip | z arrivals | Signals | Calendar | OSINT headlines |
|---|---|---|---|---|---|---|---|---|---|---|
| 2023-03-21 | WATCH | multi_factor: anomaly_posture | 0.88 (throughput_proxy) | 0.31 | -1.4 | +1.8 | -2.9 | precipitation_mm, vessel_arrivals | — | [gdelt:news.cnfol.com]   空箱堆港 ？ 记者实地探访宁波舟山港真实情况 _ 国内财经 _ 财经 _ 中金在线 |
| 2023-03-22 | WATCH | multi_factor: anomaly_posture | 0.83 (throughput_proxy) | 0.73 | -1.0 | +1.0 | -1.1 | precipitation_mm, vessel_arrivals | — | — |
| 2023-03-23 | WATCH | multi_factor: anomaly_posture, persistence_posture | 0.89 (throughput_proxy) | 1.29 | +1.0 | -0.2 | +1.5 | precipitation_mm, vessel_arrivals | — | — |
| 2023-04-04 | WATCH | multi_factor: anomaly_posture | 0.96 (throughput_proxy) | 0.49 | +4.1 | +1.4 | -1.7 | wind_speed_ms, vessel_arrivals | — | — |
| 2023-04-05 | WATCH | multi_factor: anomaly_posture | 0.98 (throughput_proxy) | 1.33 | +0.1 | +0.3 | +1.6 | wind_speed_ms, vessel_arrivals | — | — |
| 2023-04-06 | WARNING | multi_factor: anomaly_posture | 0.97 (throughput_proxy) | 1.04 | -0.4 | +1.7 | +0.5 | wind_speed_ms, precipitation_mm, vessel_arrivals | — | — |
| 2023-04-19 | WATCH | multi_factor: anomaly_posture | 0.96 (throughput_proxy) | 0.99 | +1.0 | +2.3 | +0.3 | precipitation_mm, vessel_arrivals | — | — |

### FEL-001 — Port of Felixstowe (CONTROL_NORMAL)

- Replay window scored: 2023-04-15 … 2023-05-25 (anchor 2023-05-15); ground-truth dates: 2023-04-15 … 2023-05-25
- Rationale: Routine operations after the 2022 strikes
- Verification: author-selected control window; no closure in validated_incidents.csv or the ground-truth disruptions; NOT independently verified against port-authority operating logs
- Escalated dates: 2023-04-27, 2023-04-28, 2023-04-29
- Peak posture: WATCH; max consecutive escalated streak: 3 day(s); data coverage OK: 100%

| Date | Posture | Rule / drivers | flow_index (basis) | load_index | z wind | z precip | z arrivals | Signals | Calendar | OSINT headlines |
|---|---|---|---|---|---|---|---|---|---|---|
| 2023-04-27 | WATCH | multi_factor: anomaly_posture | 1.46 (throughput_proxy) | 0.29 | +0.6 | +2.5 | -1.8 | precipitation_mm, vessel_arrivals | — | — |
| 2023-04-28 | WATCH | multi_factor: anomaly_posture | 1.45 (throughput_proxy) | 0.57 | -0.1 | +0.7 | -1.1 | precipitation_mm, vessel_arrivals | — | — |
| 2023-04-29 | WATCH | multi_factor: anomaly_posture, persistence_posture | 1.29 (throughput_proxy) | 0.86 | -1.2 | -0.5 | -0.4 | precipitation_mm, vessel_arrivals | — | — |

### LIV-001 — Port of Liverpool (CONTROL_NORMAL)

- Replay window scored: 2023-05-16 … 2023-06-25 (anchor 2023-06-15); ground-truth dates: 2023-05-16 … 2023-06-25
- Rationale: Routine operations after the 2022 strikes
- Verification: author-selected control window; no closure in validated_incidents.csv or the ground-truth disruptions; NOT independently verified against port-authority operating logs
- Escalated dates: 2023-05-22, 2023-06-08, 2023-06-09, 2023-06-21, 2023-06-22
- Peak posture: WATCH; max consecutive escalated streak: 2 day(s); data coverage OK: 100%

| Date | Posture | Rule / drivers | flow_index (basis) | load_index | z wind | z precip | z arrivals | Signals | Calendar | OSINT headlines |
|---|---|---|---|---|---|---|---|---|---|---|
| 2023-05-22 | WATCH | multi_factor: throughput_posture | 0.63 (throughput_proxy) | 1.33 | +0.2 | -1.2 | +0.8 | vessel_arrivals | — | — |
| 2023-06-08 | WATCH | multi_factor: throughput_posture | 0.59 (throughput_proxy) | 0.57 | +0.9 | -1.0 | -1.2 | vessel_arrivals | — | — |
| 2023-06-09 | WATCH | multi_factor: throughput_posture | 0.61 (throughput_proxy) | 0.71 | +1.3 | -1.0 | -0.8 | vessel_arrivals | — | — |
| 2023-06-21 | WATCH | multi_factor: anomaly_posture | 0.91 (throughput_proxy) | 0.43 | -0.1 | +0.3 | -1.6 | precipitation_mm, vessel_arrivals | — | — |
| 2023-06-22 | WATCH | multi_factor: anomaly_posture | 0.97 (throughput_proxy) | 1.00 | -1.3 | -0.7 | +0.1 | precipitation_mm, vessel_arrivals | — | — |

### BNE-001 — Port of Brisbane (CONTROL_NORMAL)

- Replay window scored: 2023-08-16 … 2023-09-25 (anchor 2023-09-15); ground-truth dates: 2023-08-16 … 2023-09-25
- Rationale: Dry-season routine operations
- Verification: author-selected control window; no closure in validated_incidents.csv or the ground-truth disruptions; NOT independently verified against port-authority operating logs
- Escalated dates: 2023-08-18, 2023-08-19, 2023-08-20, 2023-08-21, 2023-08-24, 2023-08-26
- Peak posture: WATCH; max consecutive escalated streak: 4 day(s); data coverage OK: 100%

| Date | Posture | Rule / drivers | flow_index (basis) | load_index | z wind | z precip | z arrivals | Signals | Calendar | OSINT headlines |
|---|---|---|---|---|---|---|---|---|---|---|
| 2023-08-18 | WATCH | multi_factor: anomaly_posture | 0.89 (throughput_proxy) | 0.77 | +2.2 | -0.5 | -0.7 | wind_speed_ms, vessel_arrivals | — | — |
| 2023-08-19 | WATCH | multi_factor: anomaly_posture | 0.82 (throughput_proxy) | 0.46 | +1.8 | -0.6 | -1.6 | wind_speed_ms, vessel_arrivals | — | — |
| 2023-08-20 | WATCH | multi_factor: anomaly_posture, persistence_posture | 0.83 (throughput_proxy) | 1.23 | -0.2 | -0.6 | +0.6 | wind_speed_ms, vessel_arrivals | — | — |
| 2023-08-21 | WATCH | multi_factor: anomaly_posture, persistence_posture | 0.77 (throughput_proxy) | 0.92 | -0.9 | -0.6 | -0.3 | wind_speed_ms, vessel_arrivals | — | — |
| 2023-08-24 | WATCH | multi_factor: anomaly_posture | 0.95 (throughput_proxy) | 0.92 | +1.5 | -0.6 | -0.3 | wind_speed_ms, vessel_arrivals | — | — |
| 2023-08-26 | WATCH | multi_factor: anomaly_posture | 1.01 (throughput_proxy) | 0.46 | +0.8 | -0.5 | -1.6 | wind_speed_ms, vessel_arrivals | — | — |

### RBA-001 — Port of Richards Bay (CONTROL_NORMAL)

- Replay window scored: 2019-07-16 … 2019-08-25 (anchor 2019-08-15); ground-truth dates: 2019-07-16 … 2019-08-25
- Rationale: Routine coal export operations before the 2022 rail/Transnet disruptions
- Verification: author-selected control window; no closure in validated_incidents.csv or the ground-truth disruptions; NOT independently verified against port-authority operating logs
- Escalated dates: 2019-07-20, 2019-07-21, 2019-07-22, 2019-07-23, 2019-07-24
- Peak posture: WATCH; max consecutive escalated streak: 5 day(s); data coverage OK: 100%

| Date | Posture | Rule / drivers | flow_index (basis) | load_index | z wind | z precip | z arrivals | Signals | Calendar | OSINT headlines |
|---|---|---|---|---|---|---|---|---|---|---|
| 2019-07-20 | WATCH | multi_factor: anomaly_posture, throughput_posture | 0.58 (throughput_proxy) | 0.20 | +4.1 | +1.2 | -1.9 | wind_speed_ms, vessel_arrivals | — | — |
| 2019-07-21 | WATCH | multi_factor: anomaly_posture, throughput_posture | 0.57 (throughput_proxy) | 0.10 | +1.2 | +0.0 | -2.4 | wind_speed_ms, vessel_arrivals | — | — |
| 2019-07-22 | WATCH | multi_factor: anomaly_posture, persistence_posture, throughput_posture | 0.51 (throughput_proxy) | 0.40 | +1.2 | -0.5 | -1.4 | wind_speed_ms, vessel_arrivals | — | — |
| 2019-07-23 | WATCH | multi_factor: throughput_posture | 0.46 (throughput_proxy) | 0.40 | -0.1 | -0.5 | -1.4 | vessel_arrivals | — | — |
| 2019-07-24 | WATCH | multi_factor: throughput_posture | 0.56 (throughput_proxy) | 1.80 | +0.2 | -0.5 | +2.1 | — | — | — |

