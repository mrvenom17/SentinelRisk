"""
Per-node, per-metric baselines from history strictly BEFORE the evaluation window.

Rows: node_id, metric, mean, std, median, sample_count, and when
seasonal_adjustment is on and a month has >= seasonal_min_samples values:
mean_month_<m>, std_month_<m>, median_month_<m>.

Metrics: weather (temp_celsius, precipitation_mm, wind_speed_ms) AND port
activity (vessel_arrivals, vessel_departures, vessels_in_port, vessels_at_anchor).
A (node, metric) with fewer than min_samples non-NaN values gets no row, so
downstream z-scores are NaN ("insufficient_baseline") rather than invented.
"""

from __future__ import annotations

from typing import List, Optional

import numpy as np
import pandas as pd

from pipeline.config import load_config
from pipeline.contracts import TELEMETRY_METRICS, WEATHER_METRICS, SchemaError, validate

BASELINE_METRICS = WEATHER_METRICS + TELEMETRY_METRICS


class BaselineComputer:
    def __init__(self, config_path: Optional[str] = None):
        b = load_config(config_path).get("baseline", {})
        self.seasonal_adjustment = bool(b.get("seasonal_adjustment", True))
        self.min_samples = int(b.get("min_samples", 30))
        self.seasonal_min_samples = int(b.get("seasonal_min_samples", 5))

    def compute_baselines(self, history: pd.DataFrame, cutoff: pd.Timestamp,
                          metrics: Optional[List[str]] = None) -> pd.DataFrame:
        """Baselines from `history`; raises if any row is at/after `cutoff` (look-ahead guard)."""
        cutoff = pd.Timestamp(cutoff)
        if len(history) and pd.to_datetime(history["timestamp"]).max() >= cutoff:
            raise SchemaError(f"baseline history leaks into evaluation window (max ts >= {cutoff.date()})")
        metrics = [m for m in (metrics or BASELINE_METRICS) if m in history.columns]
        rows = []
        if len(history):
            h = history[["node_id", "timestamp"] + metrics].copy()
            h["month"] = pd.to_datetime(h["timestamp"]).dt.month
            for (node_id), g in h.groupby("node_id"):
                for m in metrics:
                    v = g[m].dropna()
                    if len(v) < self.min_samples:
                        continue
                    row = {"node_id": node_id, "metric": m, "mean": v.mean(), "std": v.std(ddof=1),
                           "median": v.median(), "sample_count": int(len(v))}
                    if self.seasonal_adjustment:
                        for month, mv in g.dropna(subset=[m]).groupby("month")[m]:
                            if len(mv) >= self.seasonal_min_samples:
                                row[f"mean_month_{month}"] = mv.mean()
                                row[f"std_month_{month}"] = mv.std(ddof=1)
                                row[f"median_month_{month}"] = mv.median()
                    rows.append(row)
        cols = ["node_id", "metric", "mean", "std", "median", "sample_count"]
        out = pd.DataFrame(rows) if rows else pd.DataFrame(columns=cols)
        return validate(out, "baselines")


def seasonal_stat(baselines: pd.DataFrame, frame: pd.DataFrame, metric: str, stat: str) -> pd.Series:
    """
    Baseline `stat` (mean|std|median) for `metric`, aligned to frame rows by
    node_id and month: month-specific value when available, else the overall value.
    """
    b = baselines[baselines["metric"] == metric]
    out = pd.Series(np.nan, index=frame.index, dtype=float)
    if b.empty:
        return out
    b = b.set_index("node_id")
    months = pd.to_datetime(frame["timestamp"]).dt.month
    overall = frame["node_id"].map(b[stat]) if stat in b.columns else out
    out = pd.to_numeric(overall, errors="coerce").astype(float)
    for m in range(1, 13):
        col = f"{stat}_month_{m}"
        if col in b.columns:
            mask = months == m
            seasonal = pd.to_numeric(frame.loc[mask, "node_id"].map(b[col]), errors="coerce")
            out.loc[mask] = seasonal.fillna(out.loc[mask])
    return out
