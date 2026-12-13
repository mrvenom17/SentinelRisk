# SentinelRisk / SentinelGrid — Ground-Truth Codebase Deep Dive (pre-v1.0 audit)

> **Historical document.** This audit describes the prototype *before* the v1.0 refactor and was used as the v1.0 bug checklist. File paths, line numbers and behaviours below refer to the old code; see `README.md` and `tests/` for v1.0 behaviour.

Repo: `mrvenom17/sentinelrisk` (cloned HEAD). Python package name internally is **SentinelGrid**.
Method: every claim below comes from reading the implementation, not READMEs or docstrings. Claims marked **[verified]** were additionally reproduced by running the code in a throw-away venv (Python 3.9.6, pandas/h3/scipy installed). All other claims are by code inspection. Line numbers refer to the files as cloned.

> **Headline findings (details in §5)**
> 1. `decision/posture.py:58` uses `Tuple` without importing it → `import decision.posture` raises `NameError` on Python ≤ 3.13 **[verified on 3.9.6]**, which breaks `main.py`, the scheduler, `backtesting/runner.py` and `run_backtest.py` at import time. It only works on Python 3.14+ (lazy annotations).
> 2. The intelligence layer is schema-broken: `AnomalyScorer` emits **long** format (`metric`, `zscore`, `anomaly`), but `RiskFlagger` / `RegimeShiftDetector` look for **wide** `<metric>_zscore` columns. Result: `anomalous_signal_count` is always 0 and `risk_flag` is always False **[verified]**. Live mode therefore emits essentially no briefs.
> 3. The OSINT gate output has **no `h3_cell` column**, but `OCICalculator._compute_disruption_score` indexes `disruption_data['h3_cell']` → `KeyError` whenever any signal passes the gate **[verified]**. In live mode this crashes the run; in backtest the exception is swallowed and the node falls back to an all-`NORMAL` timeline.
> 4. Backtest metrics are structurally inflated/meaningless: false positives are hard-coded to 0 (precision = 1.0 by construction), control cases (`NO_DISRUPTION`, `NO_FAILURE`) are scored as events (SIN-001 control is counted as a **true positive**), and all 7 "true positives" are single-day (or few-day) `WARNING`s produced by the flow-degradation rule on estimated/simulated AIS data while OCI stays 0.88–1.0.
> 5. AIS ingest falls back to **`np.random` simulated data** (cached to disk as if real) when MarineSIa/AISStream are unavailable — contradicting the "real data only" claims.
> 6. GDELT articles and RSS items are **not geolocated or keyword-filtered**; every article is replicated onto every watchlist node (live) or onto the node under test (backtest).
> 7. `level5_integration`, `strategic.*`, `governance.*` and the `redteam_tests` table do not exist in the repo.

---

## 1. System Identity & End-to-End Execution Trace

### 1.1 What the system is (actual behaviour)

A per-port "operational conditions" monitor over a 32-node YAML watchlist (`config/watchlist.yaml`, all `infra_type: harbour` seed ports). For each node it tries to compute: weather stress (NASA POWER), AIS port-activity metrics (MarineSIa → AISStream → random fallback), OSINT disruption signals (GDELT, RSS, a 5-row CSV of closures), an OCI ∈ [0,1], and a rule-based posture `NORMAL/WATCH/WARNING/CRITICAL`. Briefs are written to `output/` and pushed to a PostgreSQL-backed FastAPI + React dashboard.

Three execution contexts exist:

| Context | Entry point | What actually runs |
|---|---|---|
| **Live (CLI)** | `python main.py --days N` (default 30) | `SentinelGrid().run_pipeline(now-N d, now)` — full pipeline described in §1.2 |
| **Live (daemon)** | `scripts/start_scheduler.sh` → `scripts/scheduler_daemon.py` | Every 6 h calls `scripts/run_pipeline_all_nodes.run_pipeline_for_all_nodes()` → `SentinelGrid().run_pipeline(now-7 d, now)` (note: window is 7 d, not 30 d). `main.py` itself has no scheduler. |
| **Backtest** | `run_backtest.py` → `backtesting/runner.py::BacktestRunner` | Instantiates `SentinelGrid`, swaps `osint_gate` for `OSINTGate(mode="backtest")`, and **re-implements** the pipeline in `_run_pipeline_capture_postures` (runner.py ~l.250-560) per ground-truth event, window `confirmation_date-30d … +10d`, single node, GDELT/RSS from local parquet archives. |
| **Standalone eval** | `final_level_evaluation.py::FinalLevelEvaluator` | Entirely separate code path: weather + closure CSV only, uses `intelligence.posture.PostureEngine` (not `decision.posture`), hard-coded wind ≥ 25 m/s AND precip ≥ 100 mm/day pre-gate, ±7 d window around each of the 5 closures in `validated_incidents.csv`. No OSINT gate, no AIS, no GDELT/RSS. FP hard-coded 0. |
| Dashboard | `run_dashboard.py` (spawns `uvicorn api:app` in `dashboard/` and `npm start`) | FastAPI `dashboard/api.py` on :8000, React CRA on :3000. Independent of the pipeline except via PostgreSQL rows written by `DashboardService`. |

### 1.2 Live pipeline trace (`main.py::run_pipeline`, l.99-433) with DataFrame schemas

| # | Step (file) | Output schema (columns) | Join key / fallback |
|---|---|---|---|
| 0 | `WatchlistManager.get_watchlist_nodes()` (`spatial/watchlist.py`) | `node_id,name,lat,lon,infra_type,source,priority,metadata,h3_cell` (res = `h3_resolution` = **4**, ~25 km cells) | `h3_to_node = dict(zip(h3_cell,node_id))` in main l.121-126 → **collision**: `HKG-001`/`SHE-001` share `84411cbffffffff`; `LAX-001`/`LGB-001` share `8429a57ffffffff` **[verified]**; later node silently wins. |
| 1 | `_ingest_data` (l.453-475) — only `weather` enabled in `settings.yaml` (`trade/social/finance: enabled:false`) | `timestamp,lat,lon,temp_celsius,precipitation_mm,wind_speed_ms,temp_anomaly,rain_anomaly,wind_anomaly,source`. `*_anomaly` are **raw copies** of the physical values (`weather_ingest.py:76-80`), not anomalies. `source` is overwritten with `'weather'` (main l.473). | One NASA POWER call per node (`ingest/adapter.py:95-132`). Failures are logged and skipped. If **all** sources return empty frames `pd.concat` still works but downstream is empty; if zero sources enabled → `pd.concat([])` raises. |
| 2 | `H3Indexer.add_h3_index` (`spatial/h3_index.py:62`) | + `h3_cell` (`h3.latlng_to_cell`, v4 API), filtered to watchlist cells | Lat/lon in = node lat/lon, so rows always land in the node's own cell. |
| 3 | `_spatial_aggregate` (main l.435) → `SpatialAggregator.aggregate` | `h3_cell,timestamp` + 6 numeric metric columns (mean per cell-day). `node_id` is **lost** here (non-numeric). | Excluded cols: `{h3_cell,timestamp,lat,lon,source}`. |
| 4 | `AISPortAdapter.fetch` (`ingest/ais_port_adapter.py`) | `timestamp(daily 00:00),lat,lon,node_id,vessel_arrivals,vessel_departures,vessels_at_anchor,vessels_in_port,expected_arrivals,confidence('HIGH'/'LOW'),source` (source then **overwritten** to `'ais_port_activity'` at l.230) → `+h3_cell` | Per-node-per-day JSON cache in `data/ais_cache/<md5(node_id_date)>.json`. |
| 5 | Port-day cache (`data/cache/port_daily.py`) | `port_id,date,ais_arrivals,ais_departures,ais_vessels_in_port,ais_vessels_at_anchor,weather_wind_max,weather_precip_total,weather_temp_avg,osint_disruption_signals,osint_closure_notices,persistence_days,last_updated,data_sources` | Outer-merge on `(port_id,date)`. **Write-only**: nothing reads it back in the pipeline. `persistence_days` is never computed (`compute_persistence` is never called). `osint_disruption_signals` is always 0 because no adapter emits `event_type`. |
| 6 | OSINT collection (l.158-215) | GDELT: `timestamp,lat,lon,node_id,title,source='gdelt',confidence=0.4`. RSS: `timestamp,lat,lon,node_id,title,source='rss:<feed>',confidence=0.6` (l.178-188 loops `watchlist_nodes`; **TypeError if None**). Closures: `timestamp,lat,lon,closure_status='closed',source_url,node_id,event_name,source='port_closure_notice'`. Concatenated → `+h3_cell`. | `node_id` already present, so the h3→node map at l.205-208 is skipped. |
| 7 | `TemporalWindowing.create_windows` | `dict{short:7d, medium:30d, long:90d}` → each `h3_cell,timestamp,<m>_mean,_std,_min,_max,_count` | Python `iterrows` O(n²) loop. |
| 8 | `_compute_baselines` (main l.445-451) | `h3_cell,metric,mean,std,median,q25,q75,min,max,sample_count,mean_month_k,std_month_k` | **Cached forever** at `data/aggregates/baselines.parquet`; never refreshed, never keyed by node/period. Requires ≥ `baseline.min_samples`=30 rows per cell/metric else the metric is skipped (a 7-day scheduler window can't create it; if it doesn't exist and is empty, the next merge raises `KeyError 'h3_cell'`). |
| 9 | `AnomalyScorer.compute_anomaly_scores` | **LONG**: `h3_cell,timestamp,month,metric,current_value,<all baseline cols>,b_mean,b_std,zscore,anomaly` | join on `(h3_cell,metric)`. `anomaly ∈ {normal,weak,strong,insufficient_baseline}`. |
| 10 | `DriftDetector.detect_drift` | `h3_cell,timestamp,<m>_drift,<m>_drift_ratio,<m>_short_mean,<m>_long_mean` | inner-merge short×long on `(h3_cell,timestamp)`. |
| 11 | `OperationalLoadCalculator.compute_all_metrics(ais_data, baselines)` (only if `baselines` non-empty) | AIS cols + `load_index,flow_index,wait_pressure` | Group by `(h3_cell,timestamp)`. |
| 12 | `OSINTGate.gate_osint_signals` (`osint/gate.py`) | `port_id,timestamp,date,disruption_confirmed,confidence,source_count,persistence_days,has_weather_confirmation,has_ais_confirmation,gated_at` — **no `h3_cell`** | `port_id` = `node_id`. |
| 13 | `OCICalculator.compute_oci(aggregated_data, disruption_data, operational_load_data)` | `h3_cell,timestamp,oci,weather_stress,disruption_score,operational_load_score,flow_continuity_score,waiting_pressure_score,persistence_score,oci_zscore` | keyed on `h3_cell`. |
| 14 | `RiskFlagger.flag_risks(anomaly_scores, drift)` | `h3_cell,timestamp,risk_flag,anomalous_signal_count,anomalous_signals,signal_details` | **Silently empty signal lists** (wide-vs-long mismatch). Also one row per (cell,ts,**metric**) because it iterates the long frame. |
| 15 | `RegimeShiftDetector.detect_regime_shifts` | `h3_cell,timestamp,regime_shift,shifted_signals,shifted_signal_count` | same mismatch → always False. |
| 16 | `SignalFusion.fuse_signals` | + `risk_type ∈ {none,environmental_risk,logistics_risk,social_risk,financial_risk,economic_risk,unrest_risk,infra_risk}` by regex on `str(anomalous_signals)`; dedup via `groupby(h3,ts).first()` | `risk_type_mapping` in YAML is **ignored**. |
| 17 | merge `oci` (fillna **0.5**), `load_index/flow_index/wait_pressure` (fillna 1.0/1.0/0.0) | | `0.5` ⇒ `base_posture='WATCH'` when OCI is missing. |
| 18 | `RuleBasedPostureDecision.compute_postures_batch` | + `posture,posture_reasoning`. Inputs synthesised in main l.352-362: `anomaly_flags=[True]*count`, `anomaly_scores=[2.0]*count` ("Placeholder"), `persistence_days=int(persistence_score*14)` — but `persistence_score` is **not** merged into `fused` (only `oci` is), so persistence_days = 0. |
| 19 | Gate for reasoning (l.386-396): keep `risk_type!='none' OR regime_shift==True` | | With risk_flag always False ⇒ empty ⇒ `"No significant risks detected"`, return `[]`. |
| 20 | `ExplanationEngine`, `ConfidenceEngine`, `BriefGenerator`, exports, `DashboardService.sync_briefs_to_dashboard`, `level5_integration` (ImportError caught) | Brief dict = `node_id,node_name,location,posture,oci,signals,contributing_signals,explanation,baseline_comparison('No baseline available' always),confidence,timestamp`. | Both `generate_explanations` and `compute_confidence` re-`merge` the **long** `anomaly_scores` frame onto the event frame → row explosion (×#metrics). Briefs only for `risk_flag==True`. |

### 1.3 Backtest trace differences (`backtesting/runner.py`)

* Ground truth: `backtesting/ground_truth_events.json` — 25 events, 24 distinct nodes (PAN-001 twice), all nodes exist in the watchlist **[verified]**. Fields `node_id,event_type,start_date,confirmation_date,end_date,description`.
* Per event: weather for the **whole watchlist** is fetched (`sg._ingest_data(start,end,None)` → `watchlist_nodes=None` inside `_ingest_data` is re-derived from the full watchlist), then filtered to the node's `h3_cell` (runner l.~290) — i.e. ~32× the NASA calls needed.
* AIS: same `AISPortAdapter`, same random fallback.
* GDELT: `GDELTAdapter(use_archive=True)` reading `data/gdelt_archive/<year>.parquet` (2017–2026 committed). RSS: `RSSArchiveReader` over `data/rss_archive/` — committed files only cover **2025 and 2026**, so every backtest event 2017-2023 has **zero RSS** data.
* Gate: `OSINTGate(mode="backtest")`; `event_type` is passed (l.~455) — the only place event-type overrides are exercised.
* Postures are computed with the same `RuleBasedPostureDecision`.
* Outcome: `TRUE_POSITIVE` iff first non-NORMAL posture date ≤ `confirmation_date`; lead time = `confirmation_date - first_escalation`. Replay window starts at T-30 so lead time is capped at 30.
* Reports: `backtest_results.json`, `backtest_summary.md`, `backtest_per_event.csv`.

### 1.4 Standalone evaluation (`final_level_evaluation.py`)

For each row in `validated_incidents.csv` (5 rows: Typhoon In-Fa/SHA 2021-07-24, Chanthu/SHA 2021-09-12, Kompasu/SHE & HKG 2021-10-12, Hinnamnor/SHA 2023-09-01) fetch ±7 d NASA POWER weather; **hard gate** `max_wind ≥ 25 m/s AND max_precip ≥ 100 mm/d` within 3 days before the incident (`_check_signal_overlap`); only then compute OCI + `PostureEngine` posture. A "detection" is a NORMAL→elevated transition **or "already elevated at window start"** (l.~335-343). FP are hard-coded 0 (l.~252). All 5 are positives by construction → recall is the only meaningful number, and the pre-gate uses the same signal that defines the incident.

---

## 2. Exact Mathematical Formulas & Decision Rules

### 2.1 Operational load (`features/operational_load.py`)

Config bindings: `operational_load.flow_window_days` (=7) is the **only** config value actually used. `load_threshold_high` (1.5) and `flow_threshold_low` (0.7) are read (l.45-46) but never used; `wait_threshold_elevated` is never read. 1.5 / 0.7 / 1.0 are hard-coded elsewhere (`oci.py`, `decision/posture.py`).

```
confidence_multiplier = 0.5 if confidence == 'LOW' else 1.0             # l.88

# load_index  (compute_load_index, l.48-125)
baseline_median =
    baselines[(h3_cell==cell) & (metric=='vessels_in_port')].iloc[0]
        .get(f'median_vessels_month_{month}', .get('median', current_vessels))
    if no baseline row: current_vessels                                  # first-time fallback
    if baselines is None: group.vessels_in_port.median() if len(group)>1 else current
load_index = current_vessels / baseline_median   if baseline_median>0 else 1.0
load_index = clip(load_index * confidence_multiplier, 0.1, 5.0)          # l.119

# flow_index  (l.127-210)  — only for confidence != 'LOW', else stays 1.0
rolling_arrivals    = rolling(window=flow_window_days, min_periods=1).sum()   of vessel_arrivals
rolling_departures  = same for vessel_departures
flow_index = rolling_departures / rolling_arrivals  if rolling_arrivals>0 else 1.0
flow_index = clip(flow_index, 0.1, 2.0)                                  # l.198

# wait_pressure (l.212-290) — only confidence != 'LOW', else 0.0
baseline_mean/std from baselines (metric=='vessels_at_anchor', key mean_wait_month_{m} → 'mean'; std 'std' default 1.0)
wait_pressure = (vessels_at_anchor - baseline_mean) / baseline_std   if baseline_std>0 else 0.0
wait_pressure = clip(wait_pressure, -3.0, 3.0)                           # l.286
```

Consequences:
* `BaselineComputer` only ever writes `mean,std,median,q25,q75,…,mean_month_k,std_month_k` per `(h3_cell, metric)` for **weather** metrics; it never emits rows for `vessels_in_port` / `vessels_at_anchor`, nor `median_vessels_month_k` / `mean_wait_month_k`. Moreover `baselines.get('metric','')==...` (l.97, l.265) is evaluated on a DataFrame. So the "seasonal median" branch never fires; `baseline_median = current_vessels` ⇒ **`load_index ≡ 1.0` (or 0.5 for LOW)**, `wait_pressure ≡ 0` (std fallback 1.0, mean = current).
* **Positional misalignment bug** (l.123): `load_indices` is built in `groupby([h3,ts])` (sorted) order but assigned positionally to `result` in original row order. **[verified]**: input rows `[b(50 vessels), a(10)]` with median 10 gave `b→1.0, a→5.0` instead of `b→5.0, a→1.0`. Also if duplicate `(h3,ts)` exist the length check fails and everything becomes 1.0.
* LOW-confidence (AISStream/simulated) multiplies `load_index` by 0.5 (so a normally-loaded port reads as 0.5 "below normal").

### 2.2 OCI (`features/oci.py`)

Weights (config `oci.default_weights`; overridden by `data/calibration/oci_weights.json` if present — it is not in the repo):

| weight | default | used? |
|---|---|---|
| `weather_weight` | 0.25 | yes |
| `disruption_weight` | 0.25 | yes |
| `operational_load_weight` | 0.15 | yes |
| `flow_continuity_weight` | 0.15 | **never used** in the formula (only stored, l.57/66) |
| `waiting_pressure_weight` | 0.10 | yes |
| `persistence_weight` | 0.10 | yes |

Per `(h3_cell, timestamp)` group (l.95-160):

```
weather_stress  = mean( min(max(wind)/20, 1) ,                 # wind_speed_ms else wind_anomaly (raw copy)
                        min(max(precip)/50, 1),                # precipitation_mm else rain_anomaly
                        min(|mean(temp) - 25| / 10, 1) )       # temp_celsius else temp_anomaly   (only present components)
disruption_score = min(count(disruption_data rows with same h3_cell and |ts-timestamp| ≤ 1 day) / 5, 1)   # l.237
load_score  = min(0.3, (load_index-1.5)/2) if load_index>1.5 else 0   (× confidence_multiplier)
flow_score  = (0.7-flow_index)/0.7         if flow_index<0.7 else 0   (× confidence_multiplier)
wait_score  = min(0.2, wait_pressure/3)    if wait_pressure>1.0 else 0 (× confidence_multiplier)
persistence_score = min( Σ_cols #{|x-mean| > 2·std over the 7-day trailing window} / 7, 1 )   # cols: wind_speed_ms, precipitation_mm, temp_celsius, wind_anomaly, rain_anomaly, temp_anomaly (the *_anomaly duplicates DOUBLE-COUNT)

weighted_stress = 0.25*weather_stress + 0.25*disruption_score + 0.15*load_score
                + 0.10*wait_score + 0.10*persistence_score                      # l.130-136
flow_suppression = 0.1 if flow_score < 0.5 else 0.0                              # l.141-144
weighted_stress  = max(0, weighted_stress - flow_suppression)
oci = 1 - clip(weighted_stress, 0, 1)
oci_zscore = (oci-mean)/std  (if normalization_method=='zscore'; computed across the whole output frame; 0 if std==0)
```

Observations **[verified]**: with a single weather row (wind 10 m/s) and no other data, `oci = 0.975` — the "healthy-flow suppression" is applied whenever `flow_score < 0.5`, and `flow_score` defaults to 0 when there is no operational data, so **every node gets a free +0.1 OCI**. Max possible stress is 0.25+0.25+0.045+0.02+0.10 = 0.665 (flow score has no weight in the sum), so OCI can **never fall below ≈0.335** (≈0.435 whenever the free suppression applies) and in practice backtests show OCI ∈ [0.88,1.0]; the `CRITICAL` OCI branch (<0.3) is unreachable from OCI alone and `WARNING` (<0.5) is barely reachable. `disruption_score` caps contribution at 0.25; persistence inflated by duplicated columns.

### 2.3 Baselines, anomaly z-scores, drift

```
# temporal/baselines.py
baseline per (h3_cell, metric): requires ≥ baseline.min_samples (=30) non-NaN values else the metric is dropped
  stats: mean, std (ddof=1), median, q25, q75, min, max, sample_count
  seasonal (baseline.seasonal_adjustment=true): for each month with ≥5 samples: mean_month_m, std_month_m
# features/anomaly_scores.py (vectorised, l.28-73)
b_mean = mean_month_{m} if column exists and non-NaN else mean      # month of the timestamp
b_std  = std      (NOT std_month_m — seasonal std is ignored)       # l.52
b_std  = NaN where std == 0                                         # l.63
zscore = (current_value - b_mean) / b_std
anomaly = 'strong' if |z| ≥ 2.5 ; 'weak' if |z| ≥ 1.5 ; 'normal' otherwise ; 'insufficient_baseline' where z is NaN   # anomaly_thresholds.zscore.{weak,strong}
```
Caveats: `melt` takes **every** non-id column, so any non-numeric column left in the frame (e.g. `node_id`, `source`) would be melted into `current_value` and break the subtraction; the call sites in `main.py` and `runner.py` only pass the numeric aggregate. `metric_cols` args passed by `final_level_evaluation.py:210` are ignored. Baselines are computed from the **same window being scored** (first run) and then cached forever → z-scores are partly self-referential and never reflect the stated "3-year seasonal baseline".

```
# features/drift_metrics.py (l.94-110)
drift_ratio = |short_mean - long_mean| / max(|long_mean|, ε)   where denominator = |long_mean| if >1e-10 else 1.0
<m>_drift   = drift_ratio ≥ anomaly_thresholds.drift.min_shift_ratio (0.2)    # NaN → False, ratio 0
detect_regime_shift (never called by the pipeline): drifted_metrics_count = Σ <m>_drift ; regime_shift = count ≥ 1
# short/long windows = 7 d / 90 d from time_windows; 'scipy.stats' imported but unused
# intelligence/regime_shift.py
regime_shift = ∃ signal in signal_categories.* : <signal>_drift AND |<signal>_zscore| ≥ 1.5
```
`regime_shift` requires the wide-form `<signal>_zscore` / `<signal>_drift` for signals named `temp_anomaly, rain_anomaly, wind_anomaly, shipping_volume, port_activity, trade_flow, activity_level, volatility_index, liquidity_metric`. Drift columns come out suffixed from the merge (`temp_anomaly_mean_short` → `temp_anomaly_drift`) but z-scores come in long form ⇒ never True.

`RiskFlagger`: for each (cell, row) it takes the `lookback_days`=14 window and counts metrics with `max|z| ≥ weak(1.5)`; `risk_flag = count ≥ risk_logic.min_signals (2)` [and `regime_shift` if `require_regime_shift`, default false]. Operates on `<metric>_zscore` columns, which don't exist.

### 2.4 OSINT gating

**Active:** `osint/gate.py::OSINTGate` (imported by `main.py:56`). **Dormant:** `processing/osint_gating.py::OSINTGate` (test-only; see §4).

Config (`osint_gate`): live `min_sources=2, min_persistence_days=2, require_cross_signal=true`; backtest `min_sources_backtest=1, min_persistence_days_backtest=1, require_cross_signal_backtest=false`; shared `confidence_threshold=0.6`.

```
for each (port_id, date) group:                                                   # gate.py l.94
  [backtest only] has_validated_incident = any(vs in group_sources.values for vs in ['port_closure','validated_incident','closure'])
        # BUG l.101: `in <ndarray>` is exact element equality, and the adapter's source is 'port_closure_notice' ⇒ never True **[verified]**
  if has_validated_incident and backtest: skip the source test
  elif source_count(unique 'source' values) < min_sources: drop
  persistence_days = #unique dates for the port in [date - min_persistence_days, date]     # l.122-126  (max = min_persistence_days+1)
  if persistence_days < min_persistence_days: drop
  event_type overrides (ONLY if the caller passes event_type — main.py never does; runner.py does):
     WEATHER   → cross-signal not required
     STRIKE    → cross-signal required; must have ≥1 source
     CONGESTION→ cross-signal not required
     other/None→ configured require_cross_signal
  cross-signal (if required): weather confirm = max wind > 20 m/s OR sum precip > 50 mm on that date (needs a `port_id`/`node_id` column in the weather frame — main passes the h3-keyed frame ⇒ weather confirmation can never match in live mode);
                              AIS confirm = Σdepartures/Σarrivals < 0.7 (arrivals>0)
     need weather OR ais
  confidence = 0.4*min(source_count/3,1) + 0.3*min(persistence_days/5,1) + 0.3*cross     # cross = 0.2*weather + 0.2*ais   (l.270-298)
     NOTE: when require_cross_signal is False the call passes has_weather=has_ais=True (l.240-241) ⇒ cross bonus 0.4 (=0.12 after weighting) is granted for free
  emit iff confidence ≥ 0.6
```

Numerical reachability **[verified: `_compute_confidence(2,2,True,True)=0.507`, `(1,1,True,True)=0.313`]**:
* Live (window ≤ 3 distinct dates ⇒ persistence_score ≤ 0.6 ⇒ ≤0.18): needs **≥ 3 distinct `source` strings** and at least one cross confirmation (0.4+0.18+0.06=0.64). Two sources can never pass.
* Backtest (cross bonus free = 0.12; persistence ≤ 2 dates ⇒ ≤ 0.12): needs **≥ 3 sources and ≥ 2 distinct dates** (0.4+0.12+0.12=0.64). The documented "≥1 source OR validated incident" backtest leniency is **not achievable** — a single source maxes at 0.133+0.12+0.12=0.373. **[verified: 1 validated closure → 0 gated; 2 sources/2 days → 0 gated]**.
* "Sources" in practice are the string `gdelt` plus up to 8 `rss:<feed>` strings, so 3 sources = GDELT + 2 unfiltered RSS feeds.

Output schema has no `h3_cell` ⇒ crashes OCI (see §5).

### 2.5 Posture assignment — three implementations

| | `decision/posture.py` `RuleBasedPostureDecision` (**active**, if importable) | `intelligence/posture.py` `PostureEngine` (**used only by `final_level_evaluation.py` and tests**) | `processing/posture.py` `posture_from_oci` (**tests only**) |
|---|---|---|---|
| Config block | `decision:` | `posture:` (legacy duplicate) | none (hard-coded) |
| OCI scale | [0,1], higher = better | [0,1], higher = better | **[0,100], higher = worse** (opposite semantics) |
| Output set | NORMAL/WATCH/WARNING/CRITICAL | same | NORMAL/WATCH/WARNING/**DISRUPTION** (not in `brief_schema.json`) |
| OCI cut-points | ≥0.7 N, ≥0.5 W, ≥0.3 Warn, else Crit | same | <30 N, <55 W, <75 Warn, else DISRUPTION |
| Operational gates | flow<0.3 ⇒ CRITICAL; 0.3≤flow<0.7 ⇒ WARNING; load>1.5 & flow≥0.8 & base∈{N,W} ⇒ NORMAL ("busy but healthy"); wait>1.5 & load>1.5 & flow≥0.7 ⇒ WATCH | same flow gates, but only evaluated if `risk_flag` is True (else immediately NORMAL, l.127-131); busy-but-healthy NORMAL; wait>1.0 & load>1.5 & flow≥0.7 ⇒ WATCH | none |
| Signal-count rule | `strong_anomaly_count ≥ 4` ⇒ CRIT; `anomaly_count ≥ 3` ⇒ WARN; `≥ 2` ⇒ WATCH (counts synthesised from `anomalous_signal_count`; scores are the literal 2.0) | `signal_count ≥ 4/3/2` ⇒ CRIT/WARN/WATCH | none |
| Persistence rule | days ≥14/7/3 ⇒ CRIT/WARN/WATCH (`persistence_days = int(persistence_score*14)` upstream; always 0 in practice) | `persistence_score*14` days, same cut-points | none |
| Combination | `max(base, anomaly, persistence, wait)` by level | `max(base, signal, persistence)` | n/a |
| Confidence | none | none | fixed 0.8 / 0.6 / 0.7 by OCI band |

`decision/posture.py` evaluation order (compute_posture, l.55-173): flow<0.3 → CRITICAL; flow∈[0.3,0.7) → WARNING (returned **before** OCI is considered, regardless of load or confidence); then base from OCI; busy-but-healthy override; anomaly/persistence/wait; take max. Note that `flow_index < 0.7` ⇒ WARNING triggers on **any** ratio below 0.7 including LOW-confidence data where `flow_index` defaults to 1.0 (so protected) — but for HIGH-confidence rows flow is just `departures/arrivals` over 7 days from `ship_count//2 ± delta//2`, i.e. heavily dependent on the heuristic in `ais_port_adapter.py:166-173`.

### 2.6 Confidence & explanation

```
# reasoning/confidence_engine.py
score = anomalous_signal_count
      + (# signal_details with anomaly_level=='strong')        if confidence.strong_anomaly_bonus (true)
      + 2                                                       if regime_shift
level = HIGH if score ≥ 4 ; MEDIUM if ≥ 3 ; LOW otherwise (the `low_threshold` branch also returns LOW)
level = 'NONE' (score 0) when risk_flag is False
```
Confidence is **only** a function of signal counts; it does not use OCI, posture, OSINT-gate confidence, or AIS confidence. The brief schema's `confidence` enum excludes `NONE`, but only flagged rows become briefs.

`reasoning/explanation_engine.py` is purely templated: builds `"Node {h3_cell} currently shows {signals} (z.zσ, strong|moderate|mild anomaly), diverging from its 3-year seasonal baseline [hard-coded string, l.212]. The convergence of these anomalies indicates {risk_desc} conditions are present."` + `_build_operational_context` thresholds (load >1.5 elevated, <0.8 below normal; flow ≥0.8 healthy, ≥0.7 slightly degraded, ≥0.3 degraded, else collapsed; wait >1.5 significantly elevated, >1.0 elevated, <-1.0 below normal) + a per-posture sentence + a fixed non-predictive closing sentence. It prints `h3_cell` as the "Node" id (not `node_id`). `generate_decision_hints` maps `risk_type` to fixed action strings (only `infra_risk`, `unrest_risk`, `economic_risk`, `environmental_risk` are covered; `logistics_risk`, `social_risk`, `financial_risk` produced by fusion fall to the default hint) and appends text by confidence/signal_count. Hints are **not** carried into the brief dict.

---

## 3. Data Ingestion & Storage Layer Audit

### 3.1 Per-module table (`ingest/`, `adapters/`)

| Module | External endpoint(s) | Auth | Caching | Output columns | Wired into `main.py`? |
|---|---|---|---|---|---|
| `ingest/adapter.py::NASAWeatherAdapter` | `https://power.larc.nasa.gov/api/temporal/daily/point` (params `T2M,PRECTOTCORR,WS2M`, community RE) | none | none; 1 request/node | `timestamp,lat,lon,temp_celsius,precipitation_mm,wind_speed_ms,source='nasa_power'` | **Active** via `WeatherIngest`. NASA POWER uses `-999` fill for missing values — not handled, so `-999` would flow into means/z-scores. |
| `ingest/adapter.py::ERA5WeatherAdapter` | none | n/a | – | empty DF | **Stub** (returns empty) |
| `ingest/weather_ingest.py::WeatherIngest` | wraps above | – | `save_raw_data()` unused | adds `temp_anomaly/rain_anomaly/wind_anomaly` as raw copies | **Active** |
| `ingest/trade_ingest.py::TradeIngest` | none | n/a | – | always empty `timestamp,lat,lon,disruption_proxy,source` | Instantiated, **disabled** in settings; **Stub** |
| `ingest/social_ingest.py::SocialIngest` | none | n/a | – | empty | Instantiated, disabled; **Stub** |
| `ingest/finance_ingest.py::FinanceIngest` | none | n/a | – | empty | Instantiated, disabled; **Stub** |
| `ingest/ais_port_adapter.py::AISPortAdapter` | via `PortAISCache`: MarineSIa → AISStream → **`np.random` fallback** | MarineSIa + AISStream keys (env) | per `(node, day)` JSON (md5-named) in `data/ais_cache/`; **also caches the simulated fallback** | see §1.2 step 4 | **Active** |
| `adapters/ais_aggregator.py::PortAISCache` | orchestrates the two APIs; `summarize()` computes `ship_count, anchored_ratio (speed<0.5kn), inbound_outbound_delta (course<180 vs ≥180), confidence ('HIGH' iff both `speed` and `course` columns exist)` | – | JSON files; `clear_cache()` | – | Active (helper) |
| `ingest/marinesia_adapter.py` | `https://api.marinesia.com/api/v1/vessel/location` (bbox + `start/end`, `limit=1000`, no pagination) with fallbacks to other params; 429 back-off | `MARINESIA_API_KEY` (Bearer) — **without it returns None → empty list → AISStream → random** | via cache above | list of position dicts (field names assumed: `speed`, `course`) | Active (through cache) |
| `ingest/aisstream_adapter.py` | WebSocket aisstream.io, bbox subscribe, listens `duration_sec=180` | `AISSTREAM_API_KEY` | via cache | `ship_count, message_volume, duration_sec, confidence='LOW'` | Active (fallback). **180 s blocking per node-day** → 32 nodes × 7 days ≈ 11 h worst case; also a *current* snapshot is stored under a historical `date_str`. |
| `ingest/gdelt_adapter.py::GDELTAdapter` | `https://api.gdeltproject.org/api/v2/doc/doc` (`artlist`, 8 OR-ed quoted phrases, `maxrecords=250`) or local `data/gdelt_archive/<year>.parquet` | none | none (API) / parquet (archive) | `timestamp,lat,lon,node_id,title,source='gdelt',confidence=0.4`. `max_distance_km` arg is **unused**: every article is cross-joined to **every** watchlist node (l.225-237). | **Active** (`use_archive=False` live) |
| `ingest/gdelt_archive.py` | same API with Chrome UA header; keyword chunking, retries | none | writes `<year>.parquet` | `timestamp,title,url,source(domain name),domain,seendate` | Offline tool (backtest) |
| `ingest/rss_ingest.py::RSSIngest` | feeds in `config/rss_feeds.yaml` (8 URLs; several are index pages like `mpa.gov.sg/rss-feeds`, so many return no entries) | none | none | `timestamp,title,source='rss:<name>',confidence=0.6`; **no keyword filter, no date filter** (timestamp falls back to `now()`) | **Active** |
| `ingest/rss_archive.py` | re-uses RSSIngest (RSS only has recent items) | – | `data/rss_archive/<year>.parquet` (committed: 2025, 2026 only) | same | Offline; backtest reads it |
| `ingest/port_closure_adapter.py` | local `validated_incidents.csv` (5 rows) | – | – | see §1.2 step 6 | **Active** (live **and** backtest). The same CSV doubles as eval ground truth (`final_level_evaluation.py`) and live "closure notices" → label leakage / hard-coded history presented as OSINT. |
| `ingest/satellite_adapter.py::SatelliteActivityAdapter` | none | – | – | **`np.random.uniform` fake proxies** (`surface_activity_proxy`, `berth_occupancy_proxy`, `change_magnitude`) | **Dead** — only referenced by `test_system.py`. |

Missing env var (`.env` not in repo): `MARINESIA_API_KEY`, `AISSTREAM_API_KEY`, DB_* (see §3.3).

### 3.2 `data/cache/port_daily.py`

* File: `data/cache/port_daily.parquet` (a committed binary). `PortDailyCache(cache_path)` ignores the `port_daily_cache.cache_path/enabled/update_frequency_hours` config keys — path is the constructor default.
* Aggregations (`aggregate_ais_data`, `aggregate_weather_data`, `aggregate_osint_data`) are `groupby(port_id, date)` Python loops. AIS: **sum** arrivals/departures, **max** in-port/at-anchor; weather: max wind, **sum** precip, mean temp (default 25.0 if no column); OSINT: counts via `event_type` / `closure_status` regexes (`event_type` never exists ⇒ 0).
* `merge_aggregations` outer-merges on `(port_id,date)`, combines `data_sources` lists, fills defaults (0 / 25.0).
* `update_cache` = concat + sort + `drop_duplicates(['port_id','date'], keep='last')` → full-file rewrite each cycle.
* `load_cache` converts `date` to Python `date` objects, `save_cache` back to datetime; `get_port_history` compares to `date.today()`.
* Nothing in the pipeline queries the cache; it is a side-effect artifact. `satellite_surface_activity` and `persistence_days` are always default.

### 3.3 `dashboard/db_schema.sql` (PostgreSQL)

Tables: `nodes`, `node_postures` (UNIQUE `(node_id,timestamp)`), `alert_rules`, `alerts` (generated column `alert_hour = DATE_TRUNC('hour', created_at)`; UNIQUE `(node_id, alert_type, alert_hour)`), `node_escalations` (partial unique index: one unresolved per node), `audit_log` (`INET ip_address`, `JSONB details`).
Views: `current_postures` (LATERAL latest `node_postures` per node, with COALESCE defaults NORMAL/0.5/LOW), `unacknowledged_alerts`, `node_status` (current_postures ⨝ active escalation + unacknowledged count).
Functions (PL/pgSQL, **no triggers exist**): `record_posture_change(...)` (inserts snapshot, audit row, and if previous posture differs inserts an alert when an enabled `alert_rules` row matches), `acknowledge_alert(id,user,comment)`.
Seed: three `alert_rules` (`posture_upgrade` min WATCH, `posture_downgrade`, `new_disruption` min WARNING).
Not present: tables for scenarios, models, change-control, `redteam_tests` (see §4). "Immutable" audit log has no rule/trigger preventing UPDATE/DELETE.

Persistence path for briefs: `main.py` → `DashboardService.sync_briefs_to_dashboard` → `AlertService.record_posture_snapshot` → `SELECT record_posture_change(9 args)`. The extra arguments (`posture_reasoning, load_index, flow_index, wait_pressure, data_latency_seconds`) are accepted by the Python method but **not stored** (no columns), so the frontend's load/flow/wait panels never receive data.

---

## 4. Parallel, Duplicate, Stub & Phantom Modules

### 4.1 Side-by-side overlaps

| Concern | Implementations | Which is active |
|---|---|---|
| OSINT gate | `osint/gate.py` (DataFrame gate, config-driven, live/backtest modes, event-type overrides, 0.6 confidence threshold) vs `processing/osint_gating.py` (list-of-dict gate: ≥2 events **and** ≥2 unique sources, OR persistence ≥ 48 h between 2+ events; no config; single-source persistence passes) | `osint/gate.py` in `main.py` and `runner.py`. `processing/osint_gating.py` is imported only by `test_system.py` and the `processing/__init__`. Its docstring ("MANDATORY") contradicts its own "OR persistence" rule: a single feed with two articles 48 h apart passes. |
| Posture | `decision/posture.py` / `intelligence/posture.py` / `processing/posture.py` (table in §2.5) | `decision/posture.py` in `main.py` + `runner.py`; `intelligence/posture.py` only in `final_level_evaluation.py` + tests (and referenced by `calibration/oci_weights.py` docs); `processing/posture.py` tests only. Standalone evaluation and live/backtest therefore use **different posture logic**, so eval numbers do not describe the deployed system. |
| Config for posture | `decision:` (used by RuleBased) vs `posture:` (used by PostureEngine) in `settings.yaml` — duplicated numbers | both |
| Pipeline | `main.py::run_pipeline` vs `runner.py::_run_pipeline_capture_postures` (copy-paste, drifted: e.g. RSS ingestion, GDELT archive, node filtering, event_type) vs `final_level_evaluation.py` | all three live |
| Brief/Export | `brief_generator` (Level-3 brief: node_id/posture/oci) vs `report_export.py` (Level-2 shape: `region`, `risk_type`, `lead_time_estimate_days`, `regime_shift`, `regime_type`, `decision_hint`) — `export_csv` is called by `main.py::_export_reports` on Level-3 briefs ⇒ most CSV columns are blank; `export_summary`/`export_regional_summary` would `KeyError` on `brief['region']` (never called). |
| Baseline accessors | `AnomalyScorer._get_baseline` (unused) duplicates `BaselineComputer.get_baseline_for_timestamp` (unused) | neither |
| `DriftDetector.detect_regime_shift` vs `RegimeShiftDetector` | the former is never called | `RegimeShiftDetector` |
| SignalFusion | `_map_signals_to_categories`, `_determine_risk_type` (config-driven) are dead; `fuse_signals` uses hard-coded regexes | regex version |

### 4.2 Stubs / TODOs / placeholders

* `calibration/oci_weights.py`: `_evaluate_weights` returns the constant `0.5` ("Placeholder", TODO at l.188-195); grid search just keeps the first combination (strict `>`). Weights are re-normalised to sum 1, breaking the YAML `weight_ranges`. `oci.calibration.enabled: false`, and nothing calls `calibrate()`; `load_calibrated_weights` is the only part that is live (reads `data/calibration/oci_weights.json`, which does not exist).
* `ingest/trade_ingest.py`, `social_ingest.py`, `finance_ingest.py`, `ERA5WeatherAdapter`: empty-DataFrame stubs.
* `ingest/satellite_adapter.py`: random-number generator masquerading as an EO proxy.
* `main.py:355-356`: `anomaly_scores = [2.0]*n` hard-coded placeholder fed into the decision layer.
* `dashboard/sync_watchlist_to_db.py:129-133`: `h3_cell = f"h3_{node_id}"` placeholder (never a real H3 index); `country` is always NULL (watchlist has no `country`).
* `config/rss_feeds.yaml`: some entries are HTML index pages, not RSS.
* `ExplanationEngine`: `"3-year seasonal"` baseline label is a literal (l.212); `brief['baseline_comparison']` is never populated.

### 4.3 Phantom / missing modules

| Reference | Where | Behaviour |
|---|---|---|
| `level5_integration.Level5Integration` | `main.py:425` | not in repo; wrapped in `try/except` → logs a warning every run |
| `strategic.scenario_service.ScenarioService`, `strategic.influence_graph_manager.InfluenceGraphManager` | `dashboard/api.py:750, 769, 785` | absent. `/scenarios` and `/influence-graph` swallow into `[]` / HTTP 500 |
| `governance.model_registry.ModelRegistry`, `governance.change_control.ChangeControlBoard` | `dashboard/api.py:804, 819` | absent → endpoints return `[]` |
| table `redteam_tests` | `dashboard/api.py:837` | absent from `db_schema.sql` → returns `[]` |
| `data/calibration/oci_weights.json`, `data/aggregates/baselines.parquet`, `data/ais_cache/` | runtime artifacts | `.gitignore`d / not committed |
| API docs refer to "Level-5" in `FastAPI(description=…)` | `api.py:49` | there is no Level-5 code |

### 4.4 Config keys loaded but unused

`operational_load.load_threshold_high / flow_threshold_low / wait_threshold_elevated`, `baseline.lookback_years`, `decision.anomaly_weak_threshold`, `lead_time.*` (read into `BriefGenerator.lead_time_config`, never used), `risk_type_mapping`, `port_daily_cache.*`, `data_sources.*.update_frequency_hours`, `output.format/include_raw_data`, `oci.weight_ranges` (calibrator only), `oci.flow_continuity_weight` (read, not applied). `verify_core.py` claims to enforce "no hardcoding" but only greps for the literals 1.5/2.5.

---

## 5. Bugs, Silent Failures & Architectural Risks

Severity: **S1** = breaks a primary flow; **S2** = produces wrong results silently; **S3** = quality/robustness.

### 5.1 Pipeline

| ID | Sev | Location | Bug |
|---|---|---|---|
| P1 | S1 | `decision/posture.py:58` | `-> Tuple[str, Dict]` with `Tuple` not imported (`from typing import Dict, List, Optional` at l.14). `NameError` at import on Py ≤ 3.13 **[verified 3.9.6]**. `decision/__init__.py` imports it eagerly, so `main`, `runner`, `run_backtest`, `scheduler_daemon` all fail unless run on 3.14+. |
| P2 | S1/S2 | `features/anomaly_scores.py:43-73` ↔ `intelligence/risk_flags.py:54,80` ↔ `intelligence/regime_shift.py:88` | long vs wide schema mismatch (see headline). `RiskFlagger` also iterates the long frame, producing duplicate `(cell,ts)` rows (120 rows for 40 timestamps × 3 metrics **[verified]**) that are collapsed only later via `.first()`. Everything downstream of the intelligence layer (risk_type, regime, confidence, briefs, dashboard) is effectively dead; only OCI/posture-by-rule logic could fire, and those are discarded when `fused` is filtered to `risk_type != 'none'` (main l.386-396). |
| P3 | S1 | `osint/gate.py:249-260` ↔ `features/oci.py:228-232` | gate output lacks `h3_cell` → `KeyError('h3_cell')` **[verified]**. `main.py:289` call isn't wrapped; in `runner._replay_daily` the exception is swallowed (runner l.~270) and the whole timeline becomes `NORMAL`/`oci=0.5`. |
| P4 | S2 | `osint/gate.py:101` | validated-incident bypass tests `vs in group_sources.values` (ndarray equality) vs source `'port_closure_notice'` ⇒ never True **[verified]**; even if it were, confidence threshold would still block (§2.4). |
| P5 | S2 | `osint/gate.py:240-241` | when `require_cross_signal=False`, confidence receives `has_weather=has_ais=True`, granting free +0.12. |
| P6 | S2 | `ingest/gdelt_adapter.py:225-237`, `ingest/rss_ingest.py` (no filter), `main.py:178-188` | Non-geolocated, non-filtered text replicated to every node; "multi-source confirmation" is satisfied by any three unrelated feeds; 8 phrases like "shipping delay" return global stories. `max_distance_km` unused. |
| P7 | S2 | `features/operational_load.py:123` | positional assignment of group-ordered `load_indices` to original-order rows **[verified]**; length mismatch ⇒ all 1.0. Same pattern for wait_pressure (l.~300) relies on `compute_flow_index` having sorted the frame first. |
| P8 | S2 | `features/operational_load.py:97,265` + `temporal/baselines.py` | `vessels_in_port`/`vessels_at_anchor` baselines are never created ⇒ `load_index≡1`, `wait_pressure≡0` — operational-load premise ("busy vs failing") is not actually measured; only `flow_index` (departures/arrivals from `ship_count//2 ± delta//2`) carries information. |
| P9 | S2 | `features/oci.py:141-146` | "flow suppression" logic inverted/always-on: applies −0.1 stress when `flow_score<0.5` — i.e. nearly always — raising OCI by 0.1 for every node, including those with no AIS data **[verified OCI=0.975 at 10 m/s wind]**. `flow_continuity_weight` never used. |
| P10 | S2 | `features/oci.py:262-273` | persistence double-counts duplicated `*_anomaly`/raw columns (weather ingest copies raw into anomaly names). |
| P11 | S2 | `features/anomaly_scores.py:52` | seasonal std ignored; baselines cached once and never refreshed (`main.py:445-451`) and computed from the same window being scored; baseline needs ≥30 samples but scheduler windows are 7 days. If the parquet is absent and < 30 samples exist, `compute_baselines` returns an empty column-less frame → `merge(on=['h3_cell','metric'])` raises `KeyError`. |
| P12 | S2 | `ingest/adapter.py:125-127` | NASA POWER `-999` sentinels are not masked. |
| P13 | S2 | `ingest/ais_port_adapter.py:188-205` | random "simulated" AIS values (uniform `np.random.randint`) are persisted to the AIS cache and used as real inputs; `source`/`confidence='LOW'` are later **overwritten** with `'ais_port_activity'` (l.230). LOW confidence is only effective for the multiplier branches. |
| P14 | S3 | `ingest/ais_port_adapter.py:137` | `elif len(raw_ais)==0` — `raw_ais` could be `None` if `fetch_raw_ais` contract changes (currently returns `[]`, OK). |
| P15 | S2 | `ingest/ais_port_adapter.py:166-173` | arrivals/departures are derived from a *single-day position snapshot* (`(n±delta)//2`) — not real arrivals/departures. AISStream path assigns the *current* 3-minute snapshot to historical dates. |
| P16 | S2 | `main.py:121-126` | `h3_to_node` dict collapses nodes sharing a res-4 cell (HKG/SHE, LAX/LGB). Weather rows of both nodes are aggregated together per cell (mean) and attributed to a single node. |
| P17 | S2 | `main.py:352-362` | decision-layer inputs fabricated: score list `[2.0]*n`, `persistence_days` from a column that was never merged ⇒ 0. |
| P18 | S2 | `main.py:320,372` | missing OCI default 0.5 ⇒ `WATCH` base posture for any (cell,ts) not in `oci_df`; missing posture ⇒ `NORMAL`. |
| P19 | S3 | `main.py:179` | `for node in watchlist_nodes` when watchlist unavailable (`None`) ⇒ `TypeError`. |
| P20 | S3 | `main.py:405-408` | `regime_shifts` is only defined in the else-branch; safe only because an empty `fused` returns earlier. `confidence_engine.compute_confidence` and `generate_explanations` re-merge the long `anomaly_scores` (row blow-up ×#metrics) – memory risk the module comments claim to have fixed. |
| P21 | S3 | `main.py:347-348` | `fused['posture_reasoning'] = {}` on an empty DataFrame (works, but then `return []`). |
| P22 | S3 | `data/cache/port_daily.py` | cache is write-only; `aggregate_osint_data` depends on an `event_type` column no adapter emits. |
| P23 | S3 | `spatial/h3_index.py:102` | `if len(df) < len(df)` is always False (dead logging). |
| P24 | S3 | `output/report_export.py:85, 69, 124` | uses removed Level-2 fields (`region`, `risk_type`, `lead_time_estimate_days`); `export_summary` would raise `KeyError('region')`. `output/brief_schema.json` lists `NORMAL…CRITICAL` while `processing/posture.py` can emit `DISRUPTION`. |
| P25 | S3 | `reasoning/explanation_engine.py:221` | explanation names the node by `h3_cell`, not `node_id`/name. |
| P26 | S3 | `config/settings.yaml` `lead_time` comment says descriptive only; `BriefGenerator` stores but never uses it. |
| P27 | S3 | Performance: `temporal/windowing.py` (nested Python loops over rows × windows), `RiskFlagger` (row × window filter), OCI group loop with per-row DataFrame filters (`_compute_persistence`, `_compute_disruption_score`) — O(n²). |
| P28 | S3 | `ingest/rss_ingest.py` — `timestamp` defaults to `datetime.now()` for undated entries, so stale items look fresh; no limit on items vs. `start_date/end_date`. |

### 5.2 Backtest scoring and control cases

| ID | Sev | Location | Bug |
|---|---|---|---|
| B1 | S1 | `backtesting/metrics.py:45` | `false_positives = 0` hard-coded; `precision = TP/(TP+0) = 1.0` whenever TP>0. Reported `precision=1.000, FPR=0.000` (backtest_summary.md) are artifacts. |
| B2 | S1 | `backtesting/ground_truth_events.json` (`RTM-001 NO_DISRUPTION`, `SIN-001 NO_FAILURE`) + `runner.py::_classify_outcome` | negative controls are scored as events: any escalation before `confirmation_date` ⇒ `TRUE_POSITIVE`. In the committed results SIN-001 (a control, "high load handled without major failure") is **counted as a TP** with 15-day "lead time"; RTM-001 counts as a FN. Both distort precision/recall. |
| B3 | S1 | `runner.py` (T-30 window) + results | Of 7 TPs, 3 (LGB-001, HAM-001, BEY-001) flagged on the **first replay day** (lead = 30 d = window length) and every TP consists of only 1–7 `WARNING` days while OCI is 0.88–1.0 every day **[verified from `backtest_results.json`]**. Given OCI ≥ 0.88, `anomalous_signal_count`=0 and persistence=0, the only reachable route to WARNING is the `flow_index ∈ [0.3,0.7)` flow-degradation rule (§2.5), computed on estimated/simulated AIS data — not OSINT, not weather. The HAM-001 "case study" (`reports/case_study_HAM_LABOR_SLOWDOWN.*`, `backtesting/generate_case_study.py:40-60`) hard-selects this artefact. |
| B4 | S2 | `runner.py:~219` | lead time uses `first_watch or first_warning or first_critical` (precedence, not earliest). `LeadTimeCalculator` exists but isn't used by the runner. |
| B5 | S2 | `runner.py` replay window `+10 d` | The post-confirmation days are replayed but only pre-confirmation escalations count; FPs outside the event window are never examined ("handled at aggregate level" comment but not implemented). |
| B6 | S2 | `runner.py::_run_pipeline_capture_postures` | uses `sg._compute_baselines` → shared `data/aggregates/baselines.parquet`; the first event's baseline is reused for all later events/nodes, and (when absent) is fitted on the same 41-day window. No look-ahead protection (T+10 data are in the baseline). |
| B7 | S2 | RSS archive coverage | RSS archive only has 2025–2026, yet 24/25 events are 2017–2023 ⇒ OSINT gate in backtest can never reach 3 sources; plus the closure CSV has only 5 rows (2021/2023 typhoons; the only overlapping GT node, SHA-001, is replayed for Feb–Mar 2022, so no closure falls in any replay window). Backtest results therefore say nothing about OSINT. |
| B8 | S2 | `runner.py::_replay_daily` | any exception in the per-event pipeline (including P3's KeyError) → default NORMAL timeline ⇒ silent FN. `_replay_event` also returns `FALSE_NEGATIVE` on missing node. |
| B9 | S2 | `runner.py` event_type passed to gate only | `CONGESTION/WEATHER/STRIKE` override paths exist in backtest but not live; the same code gets different behaviour in evaluation vs production. Other types (`HURRICANE_SHUTDOWN`, `COVID_*`, `WAR_SHUTDOWN` …) hit the "default" branch. |
| B10 | S2 | `final_level_evaluation.py:~110-125,250-256` | FP=0; pre-gate (wind≥25 & precip≥100) hard-coded (not in config); "already elevated at window start" counts as a detection; uses a different posture engine than live; `metric_cols` kwarg to `compute_anomaly_scores` ignored; intended 5-row sample is smaller than any statistical claim. |
| B11 | S3 | `final_level_evaluation.py:_check_signal_overlap` | signal gate looks at the 3 days *before* `start_date` of a *documented closure* — selecting on the label. |
| B12 | S3 | `test_api_nodes.py`, `App.jsx:65,138,172` | hard-codes "20 nodes"; watchlist has 32. |
| B13 | S3 | `verify_core.py` | regex checks for literals `1.5`/`2.5` — not a real sanity check. |

### 5.3 Database / dashboard backend

| ID | Sev | Location | Bug |
|---|---|---|---|
| D1 | S1 | `dashboard/db_schema.sql` `record_posture_change` (`min_severity <= v_severity`) and `alert_service.py:134` | severity comparison is **lexicographic string compare**: `'CRITICAL' < 'WARNING' < 'WATCH'`. For the seeded upgrade rule (`min_severity='WATCH'`), `'WATCH' <= 'WARNING'` and `'WATCH' <= 'CRITICAL'` are **false** → alerts are emitted only for upgrades to `WATCH`; upgrades to `WARNING`/`CRITICAL` (the important ones) emit **no alert**. Same bug for the `new_disruption` rule (min `'WARNING'`): `WATCH` and `WARNING` pass, `CRITICAL` is suppressed. |
| D2 | S2 | `sync_watchlist_to_db.py` / `create_initial_postures.py` | placeholder `NORMAL/0.5` rows are inserted with `timestamp = nodes.created_at` (system time at sync). Pipeline briefs are stamped with *data* timestamps (daily 00:00, ≤ today). `current_postures` orders by `timestamp DESC`, so the placeholder row **masks real postures until a brief dated after the sync time arrives** (and any backfilled/older-dated briefs never surface); `record_posture_change` also treats the placeholder as the "previous posture". |
| D3 | S2 | `dashboard_service.py:164,176,183` | `cur.fetchone()[0]` on a `RealDictCursor` ⇒ `KeyError: 0`. `get_dashboard_summary` is broken. |
| D4 | S2 | `api.py:598` | `audit_log.details` receives a raw Python `dict` (`{'escalation_id':…}`) → psycopg2 `ProgrammingError: can't adapt type 'dict'`; the escalation POST fails after inserting (transaction never committed). |
| D5 | S2 | `api.py:191-330` (`/nodes?posture=…`) | filter is applied in SQL *and* post-merge; nodes whose DB posture differs from the filter but are missing from `db_status_map` default to `'NORMAL'` ⇒ `?posture=NORMAL` returns WARNING/CRITICAL nodes as NORMAL. |
| D6 | S2 | `api.py:63-130` / services | each of `api.py`, `alert_service.py`, `dashboard_service.py`, `sync_*` re-implements DB connect with "fallback to $USER". `AlertService.__init__` silently swaps the role on failure. |
| D7 | S2 | `db_schema.sql` | `CREATE INDEX` without `IF NOT EXISTS` and `ON CONFLICT DO NOTHING` on `alert_rules` with no unique constraint ⇒ re-running the script errors or duplicates rules. `UNIQUE(node_id,timestamp)` on `node_postures` plus the alert hourly unique index make `record_posture_change` raise on re-runs/duplicate hours (aborts the whole sync of that brief). `new_disruption` rule is never emitted by the function. Audit log "immutable" by comment only. |
| D8 | S2 | `sync_watchlist_to_db.py:135-166`, `create_initial_postures.py:80-108` | per-row `try/except … continue` inside a single transaction: after the first SQL error PostgreSQL aborts the transaction, every later statement fails, and the final `commit()` effectively rolls back — while the code still logs `Successfully synced X`. |
| D9 | S2 | `api.py:903-947` `PUT /settings` | unauthenticated endpoint overwrites `config/settings.yaml` with arbitrary JSON (strips comments, reorders, no schema validation); `GET /settings` leaks full config. CORS `allow_origins=["*"]`; `user_id` / `escalated_by` are client-supplied strings (audit trail spoofable); no auth anywhere. Server binds `0.0.0.0` (`run_dashboard.py`, `api.py:947`). |
| D10 | S3 | `api.py` Level-5 endpoints | return `[]` on any exception (masking missing modules), `/influence-graph` 500s. |
| D11 | S3 | `alert_service.py:73-76` | accepts but drops load/flow/wait/latency/posture_reasoning. |

### 5.4 React frontend (`dashboard/frontend/src`)

| ID | Sev | Location | Bug |
|---|---|---|---|
| F1 | S2 | `App.jsx:97` | `fetch('/api/v1/nodes/…/escalation')` uses a **relative** URL while `api.js` uses `API_BASE`; CRA dev server (:3000) has no `proxy` in `package.json` ⇒ request hits :3000. Also no `res.ok` check — it `alert('Escalation updated')` even on 4xx/5xx. |
| F2 | S2 | `App.jsx:30,198-214` | `timeRange` buttons "Current / 24h / 7d Trend" only change the ChangeFeed `hours`; the map is unaffected ("trend" is not implemented). |
| F3 | S3 | `App.jsx:161` | "Last update" shows `new Date()` at render, not the data timestamp; the posture legend and data disclaimer are static. |
| F4 | S3 | `App.jsx:65,138,172` | hard-coded expected count 20 vs 32 nodes ⇒ misleading ⚠ banners. |
| F5 | S2 | `NodeDetail.jsx:~150-180`, `NodeMap.jsx` popups | load/flow/wait panels depend on `node.load_index` etc., which the API never returns (view has no such columns) — dead UI. |
| F6 | S3 | `App.jsx:35-37, ChangeFeed.jsx:46, AlertsPanel.jsx:30` | 5-minute polling per component, no abort/cancel, state updates after unmount possible; `useEffect` dependency on `hours` re-creates timers. |
| F7 | S3 | `Settings.jsx:52` | `parseFloat` applied to all numeric edits; validation only for a few threshold orderings; saved payload is the whole settings object ⇒ combined with D9, a UI edit rewrites the YAML. |
| F8 | S3 | `AlertsPanel.jsx:145` | `prompt()`-based comment capture and `userId` hard-coded to `'operator'` (`App.jsx:32`). |
| F9 | S3 | Many `console.log('[DEBUG]…')` left in production code (`App.jsx:43-68`). |

### 5.5 Architectural risks

* **Two code paths for the same logic** (live, backtest, standalone) have already drifted; test numbers don't transfer.
* **"Real data only" claim is false** — random AIS and satellite generators exist; simulated AIS is cached and indistinguishable downstream.
* **Gate/threshold coupling**: hard-coded constants (20 m/s, 50 mm, 0.7, 1.5, 2.5, 25 m/s, 100 mm) are scattered despite `settings.yaml` header "No hardcoding allowed".
* **Failure containment is "swallow and default"** (NORMAL, 0.5, `[]`) at nearly every boundary, so a broken run looks like a calm world. There are no data-completeness or freshness checks surfaced to the dashboard.
* **No tests that assert behaviour**: `test_system.py` (1469 lines) is a script of print-based checks with `test_result()` bookkeeping, not pytest; it imports the dormant `processing.*` modules, which is why they are "alive".
* **Secrets/ops**: `.env` expected but not documented beyond README; `logs/scheduler_daemon.pid` and committed parquet blobs in git.
* **Scalability**: per-node synchronous HTTP (NASA), 180 s blocking WebSockets, O(n²) loops, full-file parquet rewrites.

---

## 6. Module Reference Table

Status: **Active** = called by the main live/backtest path (subject to the bugs above); **Secondary** = entry point/tool/eval not on the live path; **Legacy** = superseded or dormant; **Stub** = placeholder/random/empty.

| File | Role | Status | Key Inputs | Key Outputs |
|---|---|---|---|---|
| `main.py` | Orchestrates the live pipeline; CLI | Active (breaks on Py ≤ 3.13, P1) | `config/*.yaml`, `--days` | briefs list, `output/briefs_*.{json,md,csv}`, DB rows |
| `run_backtest.py` | CLI for backtest | Secondary | `ground_truth_events.json` | `backtesting/reports/*` |
| `run_dashboard.py` | Spawns uvicorn + `npm start`; checks deps/DB | Secondary | env `DB_*` | processes |
| `final_level_evaluation.py` | Standalone closure evaluation (different posture engine) | Secondary | `validated_incidents.csv`, NASA | metrics dict / report md |
| `verify_core.py` | Regex "hardcode"/logging/brief-quality checks | Secondary | source files | console |
| `verify_all_nodes.py` | Checks watchlist, API (TestClient), H3 mapping | Secondary | watchlist, API | console |
| `test_api_nodes.py` | Hits `/nodes`, expects 20 | Secondary (stale) | running API | console |
| `test_system.py` | Print-style integration script (not scanned in depth) | Secondary | all modules | console |
| `scripts/scheduler_daemon.py` | 6 h loop → `run_pipeline_for_all_nodes` | Active | `--interval` | logs |
| `scripts/run_pipeline_all_nodes.py` | 7-day pipeline run + posture logging | Active | `SentinelGrid` | `pipeline_run.log` |
| `scripts/start_scheduler.sh`, `stop_scheduler.sh` | PID-file wrappers | Secondary | – | `logs/scheduler_daemon.{pid,log}` |
| `scripts/fetch_gdelt_archive.py`, `fetch_rss_archive.py` | Archive pre-fetch CLIs | Secondary | GDELT API / RSS | `data/{gdelt,rss}_archive/*.parquet` |
| `config/settings.yaml` | All thresholds (several unused) | Active | – | – |
| `config/watchlist.yaml` | 32 harbour nodes | Active | – | – |
| `config/regions.yaml` | Legacy bounding boxes (fallback in `H3Indexer`) | Legacy | – | – |
| `config/rss_feeds.yaml` | 8 feed URLs | Active (low quality) | – | – |
| `config/load_env.py` | `.env` loader (never invoked automatically) | Legacy/Secondary | `.env` | env |
| `ingest/adapter.py` | ABC + NASA POWER + ERA5 stub | Active (NASA) / Stub (ERA5) | NASA API | weather rows |
| `ingest/weather_ingest.py` | Normalises NASA output | Active | adapter | weather df |
| `ingest/trade_ingest.py`, `social_ingest.py`, `finance_ingest.py` | Empty placeholders | Stub | – | empty df |
| `ingest/ais_port_adapter.py` | Port AIS metrics with random fallback | Active | watchlist, caches | AIS df |
| `adapters/ais_aggregator.py` | AIS per-day JSON cache + summariser | Active | MarineSIa/AISStream | summary dicts |
| `ingest/marinesia_adapter.py` | MarineSIa REST client | Active (key required) | `MARINESIA_API_KEY` | position list |
| `ingest/aisstream_adapter.py` | AISStream WebSocket snapshot | Active fallback | `AISSTREAM_API_KEY` | snapshot dict |
| `ingest/gdelt_adapter.py` | GDELT DOC / archive reader; broadcasts to all nodes | Active | GDELT / parquet | OSINT df |
| `ingest/gdelt_archive.py` | GDELT archive fetcher + reader | Secondary | GDELT API | `data/gdelt_archive/*.parquet` |
| `ingest/rss_ingest.py` | RSS fetch, unfiltered | Active | RSS URLs | OSINT df |
| `ingest/rss_archive.py` | RSS archive fetch/read | Secondary | RSS | `data/rss_archive/*.parquet` |
| `ingest/port_closure_adapter.py` | Reads `validated_incidents.csv` | Active | CSV | closure df |
| `ingest/satellite_adapter.py` | Random "satellite" proxies | Stub (test-only) | – | random df |
| `data/cache/port_daily.py` | Port-day aggregate cache (write-only) | Active (no consumers) | AIS/weather/OSINT dfs | `port_daily.parquet` |
| `spatial/h3_index.py` | lat/lon → H3 + watchlist filter | Active | df | `h3_cell` |
| `spatial/spatial_aggregate.py` | Mean/median per (cell, ts) | Active | numeric cols | aggregated df |
| `spatial/watchlist.py` | Watchlist loader/manager | Active | `watchlist.yaml` | nodes df, node info |
| `temporal/windowing.py` | Rolling 7/30/90-day stats | Active | aggregated df | dict of dfs |
| `temporal/baselines.py` | Per-cell/month baselines | Active (cached once) | aggregated df | baselines df/parquet |
| `features/operational_load.py` | load/flow/wait metrics | Active (see P7–P8) | AIS df, baselines | metrics df |
| `features/oci.py` | OCI | Active | weather, gated OSINT, op-load | OCI df |
| `features/anomaly_scores.py` | z-scores (long format) | Active | aggregated df, baselines | long scores |
| `features/drift_metrics.py` | short-vs-long drift | Active | windows | drift df |
| `osint/gate.py` | Multi-source/persistence/cross-signal gate | Active | OSINT, weather, AIS | gated df (no h3) |
| `processing/osint_gating.py` | List-based legacy gate | Legacy (tests only) | event dicts | bool/list |
| `processing/posture.py` | OCI(0-100, inverted) → posture | Legacy (tests only) | float | str/dict |
| `decision/posture.py` | Active rule-based posture | Active (import bug P1) | fused df | posture + reasoning |
| `intelligence/posture.py` | `PostureEngine` (legacy decision) | Secondary (eval + tests) | OCI + risk flags | posture df |
| `intelligence/risk_flags.py` | Signal convergence flags | Active but non-functional (P2) | long scores | risk df |
| `intelligence/regime_shift.py` | Regime shift + type regex | Active but non-functional (P2) | drift + scores | regime df |
| `intelligence/signal_fusion.py` | risk_type regex | Active (inputs empty) | risk, regime | fused df |
| `reasoning/confidence_engine.py` | signal-count score → level | Active | fused, scores | `confidence(_score)` |
| `reasoning/explanation_engine.py` | Template text + hints | Active | fused, scores | explanation text |
| `output/brief_generator.py` | Level-3 briefs + schema check + export | Active | confidence/explained dfs | brief dicts, json/md |
| `output/brief_schema.json` | Brief schema (required fields + enums) | Active | – | – |
| `output/report_export.py` | CSV/summary exporters (Level-2 field names) | Active (CSV mostly blank) / Legacy | briefs | csv |
| `calibration/oci_weights.py` | Grid/random search shell | Stub (score ≡ 0.5); loader Active | weights, GT | weights json |
| `backtesting/runner.py` | Event replay + outcome | Secondary | GT json, pipeline | results json/md/csv |
| `backtesting/metrics.py` | P/R/F1 with FP=0 | Secondary (misleading) | event results | metric dict |
| `backtesting/lead_time.py` | Lead-time helper | Legacy (unused by runner) | dates | int |
| `backtesting/ground_truth_events.json` | 25 events incl. 2 controls | Secondary | – | – |
| `backtesting/generate_case_study.py`, `generate_html_case_study.py`, `convert_md_to_pdf.py` | Case-study renderers for HAM-001 | Secondary | backtest results | `reports/*` |
| `backtesting/reports/*` | Committed results (2026-01-23) | Secondary (artifact) | – | – |
| `validation/decision_evaluator.py` | Confusion-matrix helper | Legacy (tests only) | pred/actual | metrics |
| `validated_incidents.csv` | 5 typhoon closures | Active (live OSINT + eval GT) | – | – |
| `dashboard/db_schema.sql` | PG tables/views/functions | Active | – | – |
| `dashboard/api.py` | FastAPI: nodes/alerts/escalation/audit/feed/settings + phantom Level-5 | Active | DB, watchlist, settings | JSON |
| `dashboard/alert_service.py` | Calls `record_posture_change`, webhooks | Active | briefs | posture ids, alerts |
| `dashboard/dashboard_service.py` | Brief → DB sync, summary (broken) | Active | briefs | DB rows |
| `dashboard/sync_watchlist_to_db.py` | YAML → `nodes` + initial postures | Active (manual) | watchlist | DB rows |
| `dashboard/create_initial_postures.py` | Seed NORMAL postures | Secondary (duplicate of above) | DB | DB rows |
| `dashboard/check_api.py`, `reset_db.sh` | Diagnostics / DB reset | Secondary | – | – |
| `dashboard/frontend/src/{index.jsx,App.jsx,api.js}` | React shell, API client | Active | API | UI |
| `dashboard/frontend/src/components/NodeMap.jsx` | Leaflet map | Active | nodes | UI |
| `.../NodeDetail.jsx` | Node detail + history | Active (op-load UI dead) | `/nodes/{id}`, history | UI |
| `.../ChangeFeed.jsx`, `AlertsPanel.jsx` | Change feed, alert ack | Active | `/feed/changes`, `/alerts` | UI |
| `.../Settings.jsx(+.css)` | Edit `settings.yaml` through API | Active (unsafe, D9) | `/settings` | PUT payload |
| `README.md`, `README_SCHEDULER.md`, `backtesting/README.md` | Prose docs (not trusted) | Docs | – | – |
| `requirements.txt` | Deps (`reportlab` not listed though used by case study) | – | – | – |
| `level5_integration`, `strategic/*`, `governance/*`, table `redteam_tests` | Referenced only | **Missing** | – | – |
