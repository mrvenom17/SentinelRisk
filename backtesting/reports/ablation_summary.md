# SentinelRisk Ablation Study

Generated: 2026-12-13T20:32:41.524501Z  
Windows: 46 (23 disruptions, 23 negative controls)  
Same ground truth, replay windows, thresholds and default OCI weights for every configuration; event types are never passed to the OSINT gate.

| Configuration | TP | FN | TN | FP | Precision | Recall | Specificity | F1 | FPR | Gradual recall | Acute recall | Escalated-day share (events / controls) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `weather_only` | 8 | 15 | 13 | 10 | 0.444 | 0.348 | 0.565 | 0.390 | 0.435 | 2/11 | 6/12 | 6.9% / 8.2% |
| `osint_only` | 2 | 21 | 22 | 1 | 0.667 | 0.087 | 0.957 | 0.154 | 0.043 | 0/11 | 2/12 | 1.3% / 0.1% |
| `oci_no_flow_suppression` | 16 | 7 | 8 | 15 | 0.516 | 0.696 | 0.348 | 0.593 | 0.652 | 6/11 | 10/12 | 19.9% / 12.2% |
| `full_v1` | 14 | 9 | 12 | 11 | 0.560 | 0.609 | 0.522 | 0.583 | 0.478 | 5/11 | 9/12 | 17.7% / 6.2% |

## Configurations

- `weather_only`: NASA POWER weather only (no port telemetry, no OSINT)
- `osint_only`: GDELT/RSS/validated-incident OSINT only (no weather, no telemetry)
- `oci_no_flow_suppression`: Full pipeline with throughput suppression disabled (OCI healthy-flow suppression AND the posture 'throughput_intact' rule)
- `full_v1`: Full pipeline (weather + PortWatch telemetry/throughput proxy + OSINT)

Scoring: gradual events TP within [T-30d, T]; acute events TP within [T-3d, T+3d]; controls FP on any escalation in their 41-day window.
