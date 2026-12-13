# SentinelRisk v1.1-experiment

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
python run_backtest.py --ablation           # backtest + ablation -> backtesting/reports/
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

## Backtest and ablation results (v1.1, 46 balanced windows)

`python run_backtest.py --ablation`: 23 documented disruptions (11 gradual, 12 acute) and
23 negative-control windows (2 original + 21 added `CONTROL_NORMAL` / `CONTROL_WEATHER_STRESS`
windows, 2019–2024). Defaults throughout; event-type-aware gating is off.

Scoring: gradual events are TP if escalated (WATCH+) within [T−30 d, T]. Acute events are
TP if escalated within [T−3 d, T+3 d]. Controls are FP if they escalate on any day of their
41-day window.

| Configuration | TP | FN | TN | FP | Precision | Recall | Specificity | F1 | FPR | Gradual recall | Acute recall | Escalated-day share (events / controls) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `weather_only` | 8 | 15 | 13 | 10 | 0.444 | 0.348 | 0.565 | 0.390 | 0.435 | 2/11 | 6/12 | 6.9% / 8.2% |
| `osint_only` | 2 | 21 | 22 | 1 | 0.667 | 0.087 | 0.957 | 0.154 | 0.043 | 0/11 | 2/12 | 1.3% / 0.1% |
| `oci_no_flow_suppression` | 16 | 7 | 8 | 15 | 0.516 | 0.696 | 0.348 | 0.593 | 0.652 | 6/11 | 10/12 | 19.9% / 12.2% |
| `full_v1` | 14 | 9 | 12 | 11 | 0.560 | 0.609 | 0.522 | 0.583 | 0.478 | 5/11 | 9/12 | 17.7% / 6.2% |

`full_v1` by onset: gradual 5/11 (median offset −12 d); acute 9/12 (median offset 0 d, mean −0.6 d).

**Findings**
- **Throughput continuity separates events from controls at the day level.** In `full_v1`,
  disruption windows are escalated on 17.7% of days versus 6.2% for controls (2.9×). In v1.0
  both were roughly 15% / 24%, i.e. no separation. `weather_only` shows no separation
  (6.9% / 8.2%).
- **"Busy/stormy ≠ failing" works but costs recall.** Suppression removes 4 control false
  positives (FPR 0.652 → 0.478) at the cost of 2 true positives.
- **Window-level specificity is still only 0.52.** 11 of 23 controls escalate at least once in
  41 days. The system is better at *how much* it escalates than *whether* it escalates.
- **OSINT is high-specificity, low-recall.** It confirms only Ever Given (SUE-001) and Ningbo
  2021 (NGB-001). Its one false positive is a syndicated Chinese feature story about Ningbo
  (April 2023) reprinted by 7 outlets. Domain counting cannot tell syndication from
  independent corroboration; collapsing near-identical headlines is the obvious next step.
  It was not applied, to avoid tuning against control results.
- **Calibration** (stratified split: 5 disruptions + 5 controls held out) gave identical
  held-out results for calibrated and default weights: F1 0.667, FPR 0.600. Calibrated weights
  therefore stay disabled (`recommend_enable: false`).
- The 21 added controls were selected by the author to avoid known disruptions. They have
  **not** been verified against port-authority operating logs (see each event's
  `verification` field). Treat FP counts as upper bounds if a control window contains an
  unrecorded disruption.

v1.0 (25 windows, 2 controls, one scoring window) for reference: TP 15, FN 8, TN 0, FP 2,
precision 0.882, recall 0.652, FPR 1.000, escalated-day share 15.4% / 24.4%.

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
- Syndicated stories can satisfy the 3-domain GDELT rule.
- `temp_celsius` contributes to OCI weather stress but is not an anomaly signal.
