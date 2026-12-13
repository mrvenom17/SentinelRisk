"""
DataFrame contracts for every stage boundary.

Every stage calls `validate(df, "<stage>")` on its output. A missing column,
a non-datetime timestamp or duplicate (node_id, timestamp) keys raise
SchemaError immediately instead of silently producing empty results.
"""

from __future__ import annotations

from typing import Dict, List

import pandas as pd


class SchemaError(ValueError):
    """Raised when a DataFrame violates its stage contract."""


KEY = ["node_id", "timestamp"]

TELEMETRY_METRICS = ["vessel_arrivals", "vessel_departures", "vessels_in_port", "vessels_at_anchor", "cargo_volume"]
WEATHER_METRICS = ["temp_celsius", "precipitation_mm", "wind_speed_ms"]

# stage -> (required columns, unique key or None)
SCHEMAS: Dict[str, tuple] = {
    "weather": (KEY + WEATHER_METRICS + ["weather_source"], KEY),
    "telemetry": (KEY + TELEMETRY_METRICS + ["telemetry_source", "telemetry_confidence", "telemetry_status"], KEY),
    "daily": (KEY + ["h3_cell", "lat", "lon"] + WEATHER_METRICS + TELEMETRY_METRICS
              + ["telemetry_confidence", "telemetry_status", "weather_status", "data_status"], KEY),
    "baselines": (["node_id", "metric", "mean", "std", "median", "sample_count"], ["node_id", "metric"]),
    "anomalies": (KEY + ["adverse_signal_count"], KEY),
    "drift": (KEY, KEY),
    "operational_load": (KEY + ["load_index", "load_basis", "flow_index", "flow_basis", "has_flow_data", "wait_pressure"], KEY),
    "osint_raw": (KEY + ["title", "source", "confidence", "match_type"], None),
    "osint_gated": (KEY + ["h3_cell", "date", "disruption_confirmed", "confidence", "source_count",
                           "persistence_days", "has_weather_confirmation", "has_telemetry_confirmation",
                           "has_validated_incident"], KEY),
    "risk_flags": (KEY + ["risk_flag", "anomalous_signal_count", "strong_signal_count",
                          "anomalous_signals", "signal_details"], KEY),
    "regime": (KEY + ["regime_shift", "shifted_signals", "shifted_signal_count"], KEY),
    "oci": (KEY + ["oci", "weather_stress", "disruption_score", "operational_load_score",
                   "flow_continuity_score", "waiting_pressure_score", "persistence_score",
                   "flow_suppression", "oci_coverage"], KEY),
    "postures": (KEY + ["posture", "posture_reasoning", "oci", "risk_flag", "regime_shift",
                        "anomalous_signal_count", "persistence_days", "data_status"], KEY),
}


def columns(stage: str) -> List[str]:
    return list(SCHEMAS[stage][0])


def empty(stage: str) -> pd.DataFrame:
    """Empty DataFrame that satisfies the stage contract."""
    df = pd.DataFrame({c: pd.Series(dtype="object") for c in columns(stage)})
    if "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df


def validate(df: pd.DataFrame, stage: str) -> pd.DataFrame:
    """Raise SchemaError if df does not satisfy the stage contract; return df."""
    if stage not in SCHEMAS:
        raise SchemaError(f"unknown stage '{stage}'")
    if not isinstance(df, pd.DataFrame):
        raise SchemaError(f"[{stage}] expected DataFrame, got {type(df).__name__}")
    required, key = SCHEMAS[stage]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise SchemaError(f"[{stage}] missing columns: {missing}")
    if "timestamp" in df.columns and len(df) and not pd.api.types.is_datetime64_any_dtype(df["timestamp"]):
        raise SchemaError(f"[{stage}] 'timestamp' must be datetime64, got {df['timestamp'].dtype}")
    if key and len(df):
        dup = df.duplicated(subset=key)
        if dup.any():
            sample = df.loc[dup, key].head(3).to_dict("records")
            raise SchemaError(f"[{stage}] duplicate keys {key}: {sample}")
    return df
