"""Schema contracts, imports, wiring and data-integrity invariants (Phases 1-2)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from conftest import ROOT, FakeTelemetry, FakeWeather
from pipeline.contracts import SchemaError, validate

START, END = "2023-03-01", "2023-03-20"


# ---------------------------------------------------------------- imports (Py < 3.14)
@pytest.mark.parametrize("module", ["decision.posture", "main", "backtesting.runner", "pipeline.core",
                                    "dashboard.api", "calibration.oci_weights", "final_level_evaluation"])
def test_modules_import_on_this_python(module):
    """decision/posture.py used `Tuple` without importing it (NameError on Python <= 3.13)."""
    r = subprocess.run([sys.executable, "-c", f"import {module}"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_removed_modules_are_gone():
    for rel in ["ingest/satellite_adapter.py", "processing/osint_gating.py", "processing/posture.py",
                "intelligence/posture.py", "validation/decision_evaluator.py", "ingest/trade_ingest.py",
                "ingest/social_ingest.py", "ingest/finance_ingest.py"]:
        assert not (ROOT / rel).exists(), rel
    assert "ERA5WeatherAdapter" not in (ROOT / "ingest/adapter.py").read_text()
    assert "level5_integration" not in (ROOT / "main.py").read_text()


def test_no_synthetic_data_generators_in_production_code():
    offenders = []
    for p in ROOT.rglob("*.py"):
        rel = p.relative_to(ROOT).as_posix()
        if rel.startswith(("tests/", "dashboard/frontend/")) or "/." in rel or rel.startswith("."):
            continue
        text = p.read_text(errors="ignore")
        # calibration's seeded default_rng samples *weights*, never data
        if re.search(r"np\.random\.(rand|randn|randint|uniform|normal|random|choice)\b", text):
            offenders.append(rel)
    assert offenders == []


# ---------------------------------------------------------------- contracts
def test_validate_rejects_missing_columns_dtypes_and_duplicate_keys():
    good = pd.DataFrame({"node_id": ["A"], "timestamp": pd.to_datetime(["2023-01-01"]), "adverse_signal_count": [0]})
    validate(good, "anomalies")
    with pytest.raises(SchemaError, match="missing columns"):
        validate(good.drop(columns=["adverse_signal_count"]), "anomalies")
    with pytest.raises(SchemaError, match="datetime64"):
        validate(good.assign(timestamp=["2023-01-01"]), "anomalies")
    with pytest.raises(SchemaError, match="duplicate keys"):
        validate(pd.concat([good, good]), "anomalies")


def test_risk_flagger_rejects_long_format_scores():
    """The old long-format anomaly frame must fail loudly instead of yielding zero signals."""
    from intelligence.risk_flags import RiskFlagger
    long = pd.DataFrame({"node_id": ["A", "A"], "timestamp": pd.to_datetime(["2023-01-01"] * 2),
                         "metric": ["wind_speed_ms", "precipitation_mm"], "zscore": [3.0, 3.0],
                         "adverse_signal_count": [2, 2]})
    with pytest.raises(SchemaError):
        RiskFlagger().flag_risks(long)


def test_anomaly_wide_frame_populates_risk_and_regime():
    from features.anomaly_scores import AnomalyScorer
    from features.drift_metrics import DriftDetector
    from intelligence.regime_shift import RegimeShiftDetector
    from intelligence.risk_flags import RiskFlagger
    from temporal.baselines import BaselineComputer

    days = pd.date_range("2022-01-01", periods=400, freq="D")
    k = np.arange(400)
    df = pd.DataFrame({"node_id": "A", "timestamp": days, "wind_speed_ms": 5 + (k % 5) * 0.5,
                       "precipitation_mm": 1 + (k % 4) * 0.5, "vessel_arrivals": 30 + (k % 3)})
    df.loc[days >= "2023-01-30", ["wind_speed_ms", "precipitation_mm"]] = [25.0, 90.0]
    df.loc[days >= "2023-01-30", "vessel_arrivals"] = 5
    start = pd.Timestamp("2023-01-15")
    scorer = AnomalyScorer()
    hist = df[df.timestamp < start]
    base = BaselineComputer().compute_baselines(scorer.transform(hist), cutoff=start)
    a = scorer.compute_anomaly_scores(df, base)
    assert {"wind_speed_ms_zscore", "wind_speed_ms_adverse_z", "vessel_arrivals_anomaly"} <= set(a.columns)
    r = RiskFlagger().flag_risks(a)
    last = r.iloc[-1]
    assert last["risk_flag"] and last["anomalous_signal_count"] == 3
    assert set(last["anomalous_signals"]) == {"wind_speed_ms", "precipitation_mm", "vessel_arrivals"}
    assert all(d["adverse_z"] >= 2.5 for d in last["signal_details"])
    # arrivals dropped -> negative z, adverse because direction is "down"
    arr = next(d for d in last["signal_details"] if d["signal"] == "vessel_arrivals")
    assert arr["zscore"] < 0 < arr["adverse_z"]
    reg = RegimeShiftDetector().detect_regime_shifts(DriftDetector().detect_drift(df), a)
    assert reg.iloc[-1]["regime_shift"] and reg.iloc[-1]["regime_type"] == "infrastructure"
    assert not reg.loc[reg.timestamp < "2023-01-30", "regime_shift"].any()


def test_risk_flags_respect_lookback_window():
    from intelligence.risk_flags import RiskFlagger
    days = pd.date_range("2023-01-01", periods=10, freq="D")
    a = pd.DataFrame({"node_id": "A", "timestamp": days, "adverse_signal_count": 0,
                      "wind_speed_ms_zscore": 0.0, "wind_speed_ms_adverse_z": 0.0,
                      "precipitation_mm_zscore": 0.0, "precipitation_mm_adverse_z": 0.0})
    a.loc[2, ["wind_speed_ms_zscore", "wind_speed_ms_adverse_z"]] = [2.0, 2.0]
    a.loc[3, ["precipitation_mm_zscore", "precipitation_mm_adverse_z"]] = [2.0, 2.0]
    r = RiskFlagger().flag_risks(a)          # lookback_days = 3
    assert r["risk_flag"].tolist() == [False, False, False, True, True, False, False, False, False, False]


# ---------------------------------------------------------------- weather / baselines
def test_nasa_sentinels_masked_and_no_anomaly_copies(monkeypatch, tmp_path):
    from ingest.adapter import NASAWeatherAdapter
    from ingest.weather_ingest import WeatherIngest
    payload = {"T2M": {"20230101": 21.0, "20230102": -999.0}, "PRECTOTCORR": {"20230101": -999, "20230102": 3.0},
               "WS2M": {"20230101": 4.0, "20230102": -950.5}}
    a = NASAWeatherAdapter(cache_dir=str(tmp_path))
    monkeypatch.setattr(a, "_request", lambda *args, **kw: payload)
    df = WeatherIngest(adapter=a).fetch_weather_data("2023-01-01", "2023-01-02",
                                                     [{"node_id": "X", "lat": 1.0, "lon": 2.0}])
    assert df.loc[1, "temp_celsius"] != df.loc[1, "temp_celsius"]  # NaN
    assert np.isnan(df.loc[0, "precipitation_mm"]) and np.isnan(df.loc[1, "wind_speed_ms"])
    assert not any(c.endswith("_anomaly") for c in df.columns)


def test_baselines_refuse_lookahead_and_cover_port_metrics():
    from temporal.baselines import BaselineComputer
    days = pd.date_range("2022-01-01", periods=100, freq="D")
    h = pd.DataFrame({"node_id": "A", "timestamp": days, "wind_speed_ms": 5.0, "precipitation_mm": 1.0,
                      "temp_celsius": 20.0, "vessel_arrivals": 10.0, "vessel_departures": 9.0,
                      "vessels_in_port": 30.0, "vessels_at_anchor": 4.0})
    b = BaselineComputer().compute_baselines(h, cutoff=pd.Timestamp("2022-06-01"))
    assert set(b.metric) == {"wind_speed_ms", "precipitation_mm", "temp_celsius", "vessel_arrivals",
                             "vessel_departures", "vessels_in_port", "vessels_at_anchor"}
    with pytest.raises(SchemaError, match="leaks"):
        BaselineComputer().compute_baselines(h, cutoff=pd.Timestamp("2022-02-01"))


def test_pipeline_baselines_use_only_history_before_window(make_pipeline):
    p = make_pipeline()
    p.run(START, END, node_ids=["SHA-001"])
    daily, base = p.last_run["daily"], p.last_run["baselines"]
    n_hist = int((daily["timestamp"] < pd.Timestamp(START)).sum())
    assert base["sample_count"].max() <= n_hist


# ---------------------------------------------------------------- telemetry
def test_portwatch_missing_gives_explicit_missing_rows(tmp_path):
    from ingest.ais_port_adapter import AISPortAdapter

    class DownPortWatch:
        def fetch(self, *a, **k):
            return None

    t = AISPortAdapter(portwatch=DownPortWatch()).fetch("2023-01-01", "2023-01-05",
                                                        [{"node_id": "SHA-001", "lat": 31.2, "lon": 121.5, "portwatch_id": "port1188"}])
    assert len(t) == 5
    assert (t["telemetry_confidence"] == "MISSING").all() and (t["telemetry_status"] == "MISSING").all()
    assert t[["vessel_arrivals", "vessels_in_port", "vessels_at_anchor", "vessel_departures"]].isna().all().all()


def test_portwatch_rows_keep_source_and_confidence():
    from ingest.ais_port_adapter import AISPortAdapter

    class PW:
        def fetch(self, pid, s, e):
            return pd.DataFrame({"timestamp": pd.date_range("2023-01-01", periods=3), "value": [10, 0, 12]})

    t = AISPortAdapter(portwatch=PW()).fetch("2023-01-01", "2023-01-04",
                                             [{"node_id": "N", "lat": 0, "lon": 0, "portwatch_id": "port1"}])
    assert t["vessel_arrivals"].tolist()[:3] == [10, 0, 12] and np.isnan(t["vessel_arrivals"].iloc[3])
    assert t["telemetry_source"].tolist() == ["portwatch"] * 3 + [None]
    assert t["telemetry_confidence"].tolist() == ["HIGH"] * 3 + ["MISSING"]
    assert t["vessel_departures"].isna().all()  # PortWatch publishes no departures: never estimated


def test_aisstream_refuses_historical_dates(monkeypatch):
    from ingest.aisstream_adapter import AISStreamAdapter, is_live_date
    monkeypatch.setenv("AISSTREAM_API_KEY", "dummy")
    assert is_live_date(datetime.now(timezone.utc).date())
    assert not is_live_date(date(2021, 3, 23))
    assert AISStreamAdapter().fetch_snapshot(30.0, 32.0, target_date=date(2021, 3, 23)) is None


def test_ais_cache_purges_and_refuses_simulated(tmp_path):
    from adapters.ais_aggregator import PortAISCache
    (tmp_path / "old.json").write_text(json.dumps({"source": "simulated", "vessels_in_port": 25}))
    (tmp_path / "real.json").write_text(json.dumps({"source": "marinesia", "vessels_in_port": 7}))
    c = PortAISCache(str(tmp_path))
    assert not (tmp_path / "old.json").exists() and (tmp_path / "real.json").exists()
    with pytest.raises(ValueError):
        c.set("SHA-001", "2023-01-01", {"source": "simulated"})
    assert PortAISCache.summarize([]) is None
    s = PortAISCache.summarize([{"speed": 0.1}, {"speed": 5}])
    assert s == {"vessels_in_port": 2, "vessels_at_anchor": 1, "confidence": "HIGH", "source": "marinesia"}


# ---------------------------------------------------------------- operational load
def test_operational_load_is_key_aligned_not_positional():
    from features.operational_load import OperationalLoadCalculator
    frame = pd.DataFrame({"node_id": ["B", "A"], "timestamp": pd.to_datetime(["2023-01-01"] * 2),
                          "vessels_in_port": [50.0, 10.0], "vessel_arrivals": np.nan, "vessel_departures": np.nan,
                          "vessels_at_anchor": [9.0, 3.0], "telemetry_confidence": "HIGH"})
    base = pd.DataFrame({"node_id": ["A", "B", "A", "B"], "metric": ["vessels_in_port"] * 2 + ["vessels_at_anchor"] * 2,
                         "mean": [10, 10, 3, 3], "std": [1, 1, 2, 2], "median": [10, 10, 3, 3], "sample_count": [99] * 4})
    out = OperationalLoadCalculator().compute_all_metrics(frame, base).set_index("node_id")
    assert out.loc["B", "load_index"] == 5.0 and out.loc["A", "load_index"] == 1.0
    assert out.loc["B", "wait_pressure"] == 3.0 and out.loc["A", "wait_pressure"] == 0.0
    assert not out["has_flow_data"].any() and out["flow_index"].isna().all()


def test_operational_load_missing_telemetry_is_nan():
    from features.operational_load import OperationalLoadCalculator
    frame = pd.DataFrame({"node_id": ["A"], "timestamp": pd.to_datetime(["2023-01-01"]),
                          "vessels_in_port": np.nan, "vessel_arrivals": np.nan, "vessel_departures": np.nan,
                          "vessels_at_anchor": np.nan, "telemetry_confidence": "MISSING"})
    base = pd.DataFrame(columns=["node_id", "metric", "mean", "std", "median", "sample_count"])
    out = OperationalLoadCalculator().compute_all_metrics(frame, base)
    assert out[["load_index", "flow_index", "wait_pressure"]].isna().all().all()


# ---------------------------------------------------------------- end-to-end shared pipeline
def test_colocated_h3_nodes_keep_distinct_records(make_pipeline):
    """HKG-001/SHE-001 share an H3 res-4 cell; their telemetry and postures must not collide."""
    p = make_pipeline(telemetry=FakeTelemetry(base={"HKG-001": 40, "SHE-001": 8},
                                              drops={"SHE-001": [("2023-03-15", 0)]}))
    f = p.run(START, END, node_ids=["HKG-001", "SHE-001"])
    assert f.groupby("node_id")["h3_cell"].first().nunique() == 1
    day = f[f.timestamp == "2023-03-15"].set_index("node_id")
    assert day.loc["HKG-001", "vessel_arrivals"] >= 40 and day.loc["SHE-001", "vessel_arrivals"] == 0
    assert "vessel_arrivals" in day.loc["SHE-001", "anomalous_signals"]
    assert "vessel_arrivals" not in day.loc["HKG-001", "anomalous_signals"]
    assert len(f) == 2 * 20


def test_postures_receive_real_zscores_and_persistence(make_pipeline):
    storms = [(f"2023-03-{d:02d}", 26.0, 120.0) for d in range(8, 13)]
    p = make_pipeline(weather=FakeWeather(storms={"SHA-001": storms}),
                      telemetry=FakeTelemetry(drops={"SHA-001": [(d, 0) for d, _, _ in storms]}))
    f = p.run(START, END, node_ids=["SHA-001"]).set_index("timestamp")
    row = f.loc["2023-03-12"]
    assert row["anomaly_scores"] and all(s >= 2.5 for s in row["anomaly_scores"])
    assert row["anomaly_scores"] != [2.0] * len(row["anomaly_scores"])
    assert row["persistence_days"] == 5
    assert row["posture"] in ("WARNING", "CRITICAL")
    assert row["posture_reasoning"]["strong_anomaly_count"] >= 2
    assert f.loc["2023-03-05", "posture"] == "NORMAL"


def test_missing_data_never_fabricates_alerts(make_pipeline):
    p = make_pipeline(weather=FakeWeather(missing_nodes={"RTM-001"}),
                      telemetry=FakeTelemetry(missing_nodes={"RTM-001"}))
    f = p.run(START, END, node_ids=["RTM-001"])
    assert (f["data_status"] == "MISSING").all()
    assert (f["posture"] == "NORMAL").all()
    assert {r["rule"] for r in f["posture_reasoning"]} == {"insufficient_data"}


def test_single_node_replay_fetches_only_that_node(make_pipeline):
    w, t = FakeWeather(), FakeTelemetry()
    make_pipeline(weather=w, telemetry=t).run(START, END, node_ids=["PAN-001"])
    assert [c[0] for c in w.calls] == [["PAN-001"]] and [c[0] for c in t.calls] == [["PAN-001"]]


def test_briefs_for_non_normal_postures_with_comparison_and_hints(make_pipeline):
    from output.brief_generator import BriefGenerator
    from output.report_export import ReportExporter
    storms = [("2023-03-10", 26.0, 120.0), ("2023-03-11", 27.0, 130.0)]
    p = make_pipeline(weather=FakeWeather(storms={"SHA-001": storms}))
    f = p.run(START, END, node_ids=["SHA-001"])
    briefs = BriefGenerator().generate_briefs(f)
    assert briefs and all(b["posture"] != "NORMAL" or b["risk_flag"] or b["regime_shift"] for b in briefs)
    b = briefs[0]
    assert "seasonal mean" in b["baseline_comparison"] and b["decision_hint"]
    assert b["signals"][0]["zscore"] != 2.0
    snaps = BriefGenerator().snapshots(f)
    assert len(snaps) == 1 and snaps[0]["timestamp"].startswith("2023-03-20")


def test_report_export_csv_has_v1_fields(tmp_path, make_pipeline):
    from output.brief_generator import BriefGenerator
    from output.report_export import CSV_FIELDS, ReportExporter
    f = make_pipeline(weather=FakeWeather(storms={"SHA-001": [("2023-03-10", 26.0, 120.0), ("2023-03-11", 26.0, 120.0)]})).run(START, END, ["SHA-001"])
    briefs = BriefGenerator().generate_briefs(f)
    ReportExporter().export_csv(briefs, str(tmp_path / "b.csv"))
    df = pd.read_csv(tmp_path / "b.csv")
    assert list(df.columns) == CSV_FIELDS and df["node_id"].notna().all() and df["decision_hint"].notna().all()


def test_watchlist_enriched_for_all_32_nodes():
    from pipeline.config import load_watchlist
    nodes = load_watchlist()
    assert len(nodes) == 32
    for n in nodes:
        assert n["country"] and n["region"] and n["aliases"] and n["portwatch_id"], n["node_id"]
