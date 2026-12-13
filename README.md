# SentinelRisk v1.0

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
departures, so `flow_index` is unavailable. As a result the flow-collapse and
flow-degradation posture rules and the OCI healthy-flow suppression only activate
when a departures source is configured. When a feed is down or lagging, the node-day
is marked `data_status = PARTIAL | MISSING`; a fully `MISSING` day is always `NORMAL`
with rule `insufficient_data`, and no alert is fabricated.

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
7. **OSINT**: titles attributed to nodes by alias / unique-country matching (never broadcast),
   then the **OSINT gate** (multi-source + persistence + cross-signal, mode-specific rules,
   confidence ≥ 0.6). Validated closure notices still need persistence or a cross-signal.
8. **OCI** = 1 − clip(Σ wᵢ·scoreᵢ − suppression), with six weights that sum to 1.
9. **Risk flags** (≥ 2 adverse signals within 3 days), **posture** (`decision/posture.py`,
   real z-scores and run-length persistence), **confidence**, **explanation**,
   **baseline comparison** and **decision hint**.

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

## Backtest and ablation results

Run on 2026-12-13 with `python run_backtest.py --ablation`: 25 replay windows (23 documented
disruptions, 2 negative controls), default OCI weights, event-type-aware gating off.
Full reports are in `backtesting/reports/`.

| Configuration | TP | FN | TN | FP | Precision | Recall | F1 | FPR | Mean lead (d) | Escalated-day rate (events / controls) |
|---|---|---|---|---|---|---|---|---|---|---|
| `weather_only` | 11 | 12 | 0 | 2 | 0.846 | 0.478 | 0.611 | 1.000 | 9.8 | 6.9% / 24.4% |
| `osint_only` | 0 | 23 | 2 | 0 | 0.000 | 0.000 | 0.000 | 0.000 | — | 0.7% / 0.0% |
| `oci_no_flow_suppression` | 15 | 8 | 0 | 2 | 0.882 | 0.652 | 0.750 | 1.000 | 13.1 | 15.4% / 24.4% |
| `full_v1` | 15 | 8 | 0 | 2 | 0.882 | 0.652 | 0.750 | 1.000 | 13.1 | 15.4% / 24.4% |

**How to read this honestly**
- **Both negative controls escalate (FPR = 1.0).** Control windows are non-NORMAL on 24.4% of
  days, compared with 15.4% for disruption windows. At the window level the v1.0 rules show
  **no event-specific skill yet**. Recall largely reflects how often nodes escalate at all,
  and precision is only high because there are just 2 controls against 23 events.
- `osint_only` confirms almost nothing. Strict alias attribution over a keyword-sampled GDELT
  archive yields very few multi-source confirmations. The one clear OSINT success is the Ever
  Given grounding (SUE-001), confirmed on 7 days.
- `oci_no_flow_suppression` equals `full_v1` because open data has no departures, so the
  suppression term never fires (see Data sources).
- **Calibration** (`python -m calibration.oci_weights`, 300 candidates, every 5th event held out)
  found no improvement over the default weights. Train F1 is 0.750 and validation F1 is 0.750
  (TP 3 / FN 2 / FP 0), identical to the defaults. Calibration stays disabled
  (`oci.calibration.enabled: false`).
- `final_level_evaluation.py` (the 5 validated typhoon closures, with closure notices excluded
  from the inputs) gives recall 5/5 with leads of 3–29 days. It has no negative controls, so
  given the base rate above this is **not** evidence of predictive skill.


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

- Two negative-control windows make false-positive estimates coarse; adding more
  control windows is the most valuable next step for evaluation.
- PortWatch has no departures and starts in 2019; pre-2019 windows have no telemetry.
- The GDELT archive is keyword-sampled and multilingual; alias matching is
  conservative, so OSINT confirmations are rare. The RSS archive only covers 2025–2026.
- `temp_celsius` contributes to OCI weather stress but is not an anomaly signal.
