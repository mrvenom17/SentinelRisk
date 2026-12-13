# SentinelRisk Ablation Study

Generated: 2026-12-13T20:44:25.254091Z  
Windows: 46 (23 disruptions, 23 negative controls)  
Same ground truth, replay windows, thresholds and default OCI weights for every configuration; event types are never passed to the OSINT gate.

## Ablation (k = 1)

| Configuration | TP | FN | TN | FP | Precision | Recall | Specificity | F1 | FPR | Gradual recall | Acute recall | Escalated-day share (events / controls) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `weather_only` | 8 | 15 | 13 | 10 | 0.444 | 0.348 | 0.565 | 0.390 | 0.435 | 2/11 | 6/12 | 6.9% / 8.2% |
| `osint_only` | 2 | 21 | 23 | 0 | 1.000 | 0.087 | 1.000 | 0.160 | 0.000 | 0/11 | 2/12 | 1.2% / 0.0% |
| `oci_no_flow_suppression` | 16 | 7 | 8 | 15 | 0.516 | 0.696 | 0.348 | 0.593 | 0.652 | 6/11 | 10/12 | 19.7% / 12.1% |
| `full_v1` | 14 | 9 | 12 | 11 | 0.560 | 0.609 | 0.522 | 0.583 | 0.478 | 5/11 | 9/12 | 17.5% / 6.2% |

## Persistence sensitivity (k consecutive escalated days)

An alert triggers on the k-th consecutive non-NORMAL day (no look-ahead) and stays active for the rest of the streak; the same timelines are re-scored for each k.

| Configuration | k | TP | FN | TN | FP | Precision | Recall | Specificity | F1 | FPR | Gradual recall | Acute recall | Median offset (gradual / acute, d) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `full_v1` | 1 | 14 | 9 | 12 | 11 | 0.560 | 0.609 | 0.522 | 0.583 | 0.478 | 5/11 | 9/12 | -12.0 / +0.0 |
| `full_v1` | 2 | 11 | 12 | 12 | 11 | 0.500 | 0.478 | 0.522 | 0.489 | 0.478 | 5/11 | 6/12 | -11.0 / +0.5 |
| `full_v1` | 3 | 11 | 12 | 14 | 9 | 0.550 | 0.478 | 0.609 | 0.512 | 0.391 | 5/11 | 6/12 | -10.0 / +1.5 |
| `oci_no_flow_suppression` | 1 | 16 | 7 | 8 | 15 | 0.516 | 0.696 | 0.348 | 0.593 | 0.652 | 6/11 | 10/12 | -13.0 / -1.0 |
| `oci_no_flow_suppression` | 2 | 12 | 11 | 8 | 15 | 0.444 | 0.522 | 0.348 | 0.480 | 0.652 | 5/11 | 7/12 | -13.0 / +0.0 |
| `oci_no_flow_suppression` | 3 | 12 | 11 | 10 | 13 | 0.480 | 0.522 | 0.435 | 0.500 | 0.565 | 5/11 | 7/12 | -12.0 / +1.0 |

## Configurations

- `weather_only`: NASA POWER weather only (no port telemetry, no OSINT)
- `osint_only`: GDELT/RSS/validated-incident OSINT only (no weather, no telemetry)
- `oci_no_flow_suppression`: Full pipeline with throughput suppression disabled (OCI healthy-flow suppression AND the posture 'throughput_intact' rule)
- `full_v1`: Full pipeline (weather + PortWatch telemetry/throughput proxy + OSINT)

Scoring: gradual events TP within [T-30d, T]; acute events TP within [T-3d, T+3d]; controls FP on any escalation in their 41-day window.
