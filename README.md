# SentinelRisk v1.2

An auditable, deterministic, open-data **port and chokepoint operational-risk engine**.
For 32 watchlist nodes (major ports plus the Suez and Panama canals) it combines daily
weather, port-activity telemetry and news OSINT into an Operational Conditions Index
(OCI), a rule-based decision posture (`NORMAL` / `WATCH` / `WARNING` / `CRITICAL`) and
a templated, traceable brief. It also ships a PostgreSQL + FastAPI + React dashboard for
human-in-the-loop alert acknowledgement and escalation.

SentinelRisk describes **current conditions**. It does not forecast, it never fabricates
data, and every number in a brief traces back to a column in the pipeline frame.

---

## Data sources (all public; no keys needed for the core pipeline)

| Source | What it provides | Used for |
|---|---|---|
| [NASA POWER](https://power.larc.nasa.gov/) daily point API | wind speed (WS2M), precipitation (PRECTOTCORR), temperature (T2M) | weather stress, anomaly signals |
| [IMF PortWatch](https://portwatch.imf.org/) ArcGIS REST (`Daily_Ports_Data`, `Daily_Chokepoints_Data`) | daily vessel **port calls** (ports) / **transits** (chokepoints), from 2019-01-01, ~1-week lag | `vessel_arrivals`, load index, port-activity anomalies |
| [GDELT DOC 2.0](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) (live) / `data/gdelt_archive/` (backtest) | news article titles | OSINT disruption reports |
| RSS/Atom feeds (`config/rss_feeds.yaml`) | maritime news + Rotterdam/Panama Canal authority feeds | OSINT disruption reports |
| `validated_incidents.csv` | 5 manually curated, sourced port-closure notices | validated OSINT |
| MarineSIa / AISStream (optional, API keys) | vessels in port / at anchor | gap-fill for the most recent 3 days only |

What is **not** available from open data and therefore never estimated: vessel
departures. Since v1.1, `flow_index` uses an open-data **throughput continuity proxy**
whenever PortWatch reports a node: its 7-day mean port calls/transits relative to the
node's own seasonal median (computed only from history before the window), blended
equally with 7-day cargo volume (import + export tonnes, or canal transit capacity)
relative to its median, clipped to [0.1, 2.0]. An explicit departures/arrivals ratio is
used only when MarineSIa/AISStream gap-fill reports departures. When a feed is down or
lagging, the node-day is marked `data_status = PARTIAL | MISSING`; a fully `MISSING` day is
always `NORMAL` with rule `insufficient_data`, and no alert is fabricated.

---

## Data Sources & Licensing

SentinelRisk code is in this repository; the data it ingests remains under its providers' terms.
If you publish results, cite the providers below.

| Source | Attribution | Terms (summary; read the provider's terms before reuse) |
|---|---|---|
| **IMF PortWatch** (daily port calls, cargo volume, chokepoint transits) | *Sources: Kpler; UN Global Platform; IMF PortWatch (portwatch.imf.org).* | Open for research and public, non-commercial analysis with attribution. **Commercial redistribution requires permission from the IMF (copyright@imf.org).** SentinelRisk caches PortWatch extracts locally (`data/cache/portwatch/`, git-ignored) and does not redistribute them. |
| **NASA POWER** (daily T2M, PRECTOTCORR, WS2M) | *Data obtained from the NASA Langley Research Center (LaRC) POWER Project funded through the NASA Earth Science/Applied Science Program.* | Public, free to use with acknowledgement. |
| **GDELT Project** (DOC 2.0 article headlines; `data/gdelt_archive/`) | *The GDELT Project (gdeltproject.org).* | Free and open for academic, commercial and governmental use with citation. Headlines link to third-party articles that remain under their publishers' copyright. |
| RSS feeds (`config/rss_feeds.yaml`) | Each feed's publisher. | Headlines only; copyright stays with the publishers. |
| `validated_incidents.csv` | Source URL per row. | Facts curated from public reports. |

---

## How it works (`pipeline/core.py`)

Live (`main.py`), backtest (`backtesting/runner.py`), calibration and evaluation all call
the same `SentinelPipeline.run(start, end, node_ids)`. Every stage boundary is checked by
`pipeline/contracts.py`: a missing column, a non-datetime timestamp or a duplicate
`(node_id, timestamp)` key raises `SchemaError`.

1. **Ingest** weather + telemetry for `[start - 730 d, end]` for the requested nodes only.
2. **Daily grid** keyed by `(node_id, day)`. `h3_cell` is an attribute only, so co-located
   nodes (HKG/SHE, LAX/LGB share H3 res-4 cells) never collide.
3. **Baselines** per `(node_id, metric)` with month-of-year seasonality, from history
   **strictly before** `start` (enforced).
4. **Anomalies** (wide): `z = (x − seasonal mean) / seasonal std`, with an adverse direction
   per signal (wind/rain up; arrivals down; rain `log1p`-transformed). Weak ≥ 1.5σ, strong ≥ 2.5σ.
5. **Drift / regime shift**: 7-day vs 90-day trailing means; regime shift = drift AND adverse anomaly.
6. **Operational load**: `load_index` = activity ÷ seasonal median (key-aligned, NaN when missing).
7. **OSINT**: headlines attributed to nodes by explicit port/terminal/canal alias, or by city
   name plus a maritime/disruption context token (never broadcast). Then the **OSINT gate**
   counts distinct outlets within 48 h (`gdelt:<domain>`, `rss:<feed>`). GDELT-only evidence
   needs ≥ 3 outlets, plus persistence or a cross-signal, and confidence ≥ 0.6. Ground-truth
   event types are never passed to the gate.
8. **OCI** = 1 − clip(Σ wᵢ·scoreᵢ − suppression), with six weights that sum to 1.
9. **Risk flags** (≥ 2 adverse signals within 3 days), **posture** (`decision/posture.py`,
   real z-scores and run-length persistence), **confidence**, **explanation**,
   **baseline comparison** and **decision hint**. Posture rule **"busy/stormy ≠ failing"**:
   with throughput intact (`flow_index ≥ 0.85`), no confirmed OSINT and no port-activity
   anomaly, a weather-only WATCH/WARNING is suppressed to NORMAL. A sustained throughput drop
   (`flow_index < 0.65` → WATCH, `< 0.40` → WARNING) escalates even in calm weather.

All thresholds live in `config/settings.yaml`.

---

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -v                                   # offline, deterministic (DB tests use TEST_DATABASE_URL or pgserver)

python main.py --days 7 --no-dashboard      # live run -> output/briefs_*.json|md|csv
python run_backtest.py --ablation           # backtest + ablation + k=1/2/3 persistence -> backtesting/reports/
python scripts/audit_controls.py            # read-only audit of escalated control windows -> control_audit.md
python -m calibration.oci_weights           # OCI weight search with a held-out split
```

Dashboard with Docker:

```bash
cp .env.example .env            # set ADMIN_API_KEY to enable settings edits
docker compose up --build       # dashboard http://localhost:3000, API docs http://localhost:8000/docs
docker compose --profile scheduler up -d scheduler   # 6-hourly live updates
```

Without Docker: create a Postgres DB, set `DATABASE_URL`, run
`python dashboard/sync_watchlist_to_db.py --apply-schema`, then `python run_dashboard.py`.

---

## Backtest and ablation results (v1.2, 46 balanced windows)

`python run_backtest.py --ablation`: 23 documented disruptions (11 gradual, 12 acute) and 23
negative-control windows (2 original + 21 added `CONTROL_*` windows, 2019–2024, unverified).
Defaults throughout; event types are never passed to the OSINT gate.

Scoring: gradual events are TP if an alert is active within [T−30 d, T]; acute events are TP
if within [T−3 d, T+3 d]; controls are FP on any alert in their 41-day window.

### Ablation (k = 1)

| Configuration | TP | FN | TN | FP | Precision | Recall | Specificity | F1 | FPR | Gradual recall | Acute recall | Escalated-day share (events / controls) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `weather_only` | 8 | 15 | 13 | 10 | 0.444 | 0.348 | 0.565 | 0.390 | 0.435 | 2/11 | 6/12 | 6.9% / 8.2% |
| `osint_only` | 2 | 21 | 23 | 0 | 1.000 | 0.087 | 1.000 | 0.160 | 0.000 | 0/11 | 2/12 | 1.3% / 0.0% |
| `oci_no_flow_suppression` | 16 | 7 | 8 | 15 | 0.516 | 0.696 | 0.348 | 0.593 | 0.652 | 6/11 | 10/12 | 19.9% / 12.2% |
| `full_v1` | 14 | 9 | 12 | 11 | 0.560 | 0.609 | 0.522 | 0.583 | 0.478 | 5/11 | 9/12 | 17.7% / 6.2% |

### Persistence sensitivity (alert after k consecutive non-NORMAL days)

The alert triggers on the k-th day of a streak, so there is no look-ahead. The same replayed
timelines are re-scored for each k.

| Configuration | k | TP | FN | TN | FP | Precision | Recall | Specificity | F1 | FPR | Gradual recall | Acute recall | Median offset (gradual / acute, d) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `full_v1` | 1 | 14 | 9 | 12 | 11 | 0.560 | 0.609 | 0.522 | 0.583 | 0.478 | 5/11 | 9/12 | -12.0 / +0.0 |
| `full_v1` | 2 | 11 | 12 | 12 | 11 | 0.500 | 0.478 | 0.522 | 0.489 | 0.478 | 5/11 | 6/12 | -11.0 / +0.5 |
| `full_v1` | 3 | 11 | 12 | 14 | 9 | 0.550 | 0.478 | 0.609 | 0.512 | 0.391 | 5/11 | 6/12 | -10.0 / +1.5 |
| `oci_no_flow_suppression` | 1 | 16 | 7 | 8 | 15 | 0.516 | 0.696 | 0.348 | 0.593 | 0.652 | 6/11 | 10/12 | -13.0 / -1.0 |
| `oci_no_flow_suppression` | 2 | 12 | 11 | 8 | 15 | 0.444 | 0.522 | 0.348 | 0.480 | 0.652 | 5/11 | 7/12 | -13.0 / +0.0 |
| `oci_no_flow_suppression` | 3 | 12 | 11 | 10 | 13 | 0.480 | 0.522 | 0.435 | 0.500 | 0.565 | 5/11 | 7/12 | -12.0 / +1.0 |

**Findings**
- **Persistence filtering does not buy specificity cheaply.** At k = 2, `full_v1` loses 3 TPs
  (mostly acute events that are now detected after T+3) and gains no TNs. At k = 3 it gains
  2 TNs (specificity 0.522 → 0.609) but F1 falls from 0.583 to 0.512. k = 1 remains the default.
- **Why k = 2 does not help controls:** most control escalations come from one day with a dip
  in port calls (arrivals z ≈ −2) plus a weather anomaly. The 3-day risk-flag lookback then
  holds WATCH/WARNING for about 3 days. The streaks are an artefact of the lookback, not
  independent evidence. See `backtesting/reports/control_audit.md`.
- **Syndication dedup removed the only OSINT false positive.** Headlines with token Jaccard
  ≥ 0.75 within 48 h count as one story. This collapsed the 7-outlet Ningbo reprint
  (control FP 1 → 0) and kept both OSINT true positives (Ever Given SUE-001, Ningbo 2021
  NGB-001).
- **Throughput continuity** still provides the event/control separation (escalated-day share
  17.7% vs 6.2%). Weather alone does not (6.9% vs 8.2%).
- Calibration was not re-run for v1.2. In v1.1, calibrated weights were identical to the
  defaults on the held-out split, so calibration stays disabled.
- The 21 added controls are author-selected and **unverified**. 11 controls escalate and are
  listed with feature values and calendar flags in `control_audit.md` for human verification
  against port logs; none were removed or relabelled.

v1.1 → v1.2: `full_v1` at k = 1 is unchanged (the dedup only affected the OSINT-only Ningbo
control); `osint_only` FP 1 → 0. v1.0 (25 windows, 2 controls): TP 15, FN 8, TN 0, FP 2,
precision 0.882, FPR 1.000.

---

## Repository map

| Path | Role |
|---|---|
| `pipeline/core.py`, `pipeline/contracts.py`, `pipeline/config.py` | shared pipeline, stage contracts, config loading |
| `ingest/` | NASA POWER (`adapter.py`, `weather_ingest.py`), PortWatch (`portwatch_adapter.py`), telemetry orchestration (`ais_port_adapter.py`), MarineSIa/AISStream, GDELT (+archive), RSS (+archive), closure notices |
| `adapters/ais_aggregator.py` | gap-fill cache (no synthetic fallback; purges legacy simulated records) |
| `osint/` | entity matcher, OSINT gate |
| `temporal/baselines.py`, `features/` | baselines, anomalies, drift, operational load, OCI |
| `intelligence/`, `decision/posture.py`, `reasoning/` | risk flags, regime shift, risk type, posture, confidence, explanations |
| `output/` | brief schema, brief generator, CSV/summary export |
| `backtesting/`, `run_backtest.py`, `calibration/`, `final_level_evaluation.py` | replay, metrics, ablation, calibration, evaluation |
| `dashboard/` | PostgreSQL schema, API, services, watchlist sync, React frontend |
| `tests/` | pytest suite |
| `CODEBASE_DEEP_DIVE.md` | pre-v1.0 audit used as the refactor checklist (historical) |

## Limitations

- Control windows are author-selected and unverified; 23 controls still give wide
  uncertainty on the false-positive rate.
- PortWatch has no departures (flow uses a throughput proxy) and starts in 2019; pre-2019
  windows have no telemetry.
- The GDELT archive is keyword-sampled and multilingual; alias matching is
  conservative, so OSINT confirmations are rare. The RSS archive only covers 2025–2026.
- Syndication dedup is lexical (token Jaccard): translated or heavily rewritten reprints are not merged.
- Control escalations are dominated by one-day port-call dips held for 3 days by the risk-flag lookback.
- `temp_celsius` contributes to OCI weather stress but is not an anomaly signal.
