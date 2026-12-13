# SentinelRisk v1.0 Ablation Study

Generated: 2026-12-13T20:17:57.987075Z  
Events: 25 (2 negative controls)  
Same ground truth, replay windows, thresholds and default OCI weights for every configuration.

| Configuration | TP | FN | TN | FP | Precision | Recall | F1 | FPR | Miss rate | Mean lead (d) | Escalated-day rate (events / controls) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `weather_only` | 11 | 12 | 0 | 2 | 0.846 | 0.478 | 0.611 | 1.000 | 0.522 | 9.8 | 6.9% / 24.4% |
| `osint_only` | 0 | 23 | 2 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 | — | 0.7% / 0.0% |
| `oci_no_flow_suppression` | 15 | 8 | 0 | 2 | 0.882 | 0.652 | 0.750 | 1.000 | 0.348 | 13.1 | 15.4% / 24.4% |
| `full_v1` | 15 | 8 | 0 | 2 | 0.882 | 0.652 | 0.750 | 1.000 | 0.348 | 13.1 | 15.4% / 24.4% |

## Configurations

- `weather_only`: NASA POWER weather only (no port telemetry, no OSINT)
- `osint_only`: GDELT/RSS/validated-incident OSINT only (no weather, no telemetry)
- `oci_no_flow_suppression`: Full pipeline with the healthy-flow OCI suppression disabled
- `full_v1`: Full v1.0 pipeline (weather + PortWatch telemetry + OSINT)

Note: open data (IMF PortWatch) provides arrivals/transits but not departures, so `flow_index` is unavailable for every node and the flow-suppression term cannot fire; `oci_no_flow_suppression` is therefore expected to match `full_v1` until a departures source is configured.
