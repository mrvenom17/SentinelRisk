"""
Operational load and throughput continuity per node-day (vectorised, key-aligned).

  load_index = activity / seasonal_median(activity), clipped to [0.1, 5.0].
               activity is vessels_in_port when reported, else vessel_arrivals
               (PortWatch port calls / transits); load_basis records which one.

  flow_index, two bases (flow_basis):
    "departures_ratio"  (departures reported, e.g. MarineSIa gap-fill):
        sum_7d(departures) / sum_7d(arrivals)                          clipped [0.1, 2.0]
    "throughput_proxy"  (open data: departures NaN, PortWatch present):
        mean of the available ratios
          mean_7d(vessel_arrivals) / seasonal_median(vessel_arrivals)
          mean_7d(cargo_volume)    / seasonal_median(cargo_volume)     (when volume is reported)
        clipped [0.1, 2.0]. 1.0 means throughput is in line with the node's own history;
        a closure drags it toward 0 within days.
  has_flow_data = flow_index is not NaN (False whenever telemetry is MISSING).

  wait_pressure = (vessels_at_anchor - seasonal_mean) / seasonal_std, clipped [-3, 3].

Baselines are the pipeline's history baselines: >= baseline.min_samples prior days,
strictly before the evaluation window (no look-ahead). Rolling windows are trailing.
Every metric is NaN when its inputs or baselines are missing.

Output contract "operational_load".
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from pipeline.config import load_config
from pipeline.contracts import validate
from temporal.baselines import seasonal_stat


class OperationalLoadCalculator:
    def __init__(self, config_path: Optional[str] = None):
        op = load_config(config_path).get("operational_load", {})
        self.flow_window_days = int(op.get("flow_window_days", 7))
        self.flow_min_days = int(op.get("flow_min_valid_days", 4))

    def _rolling(self, df: pd.DataFrame, col: pd.Series, how: str) -> pd.Series:
        g = col.groupby(df["node_id"], sort=False)
        if how == "sum":
            return g.transform(lambda s: s.rolling(self.flow_window_days, min_periods=1).sum())
        return g.transform(lambda s: s.rolling(self.flow_window_days, min_periods=self.flow_min_days).mean())

    def compute_all_metrics(self, frame: pd.DataFrame, baselines: pd.DataFrame) -> pd.DataFrame:
        df = frame.sort_values(["node_id", "timestamp"]).reset_index(drop=True)
        out = df[["node_id", "timestamp"]].copy()
        missing = df.get("telemetry_confidence", pd.Series("HIGH", index=df.index)).eq("MISSING")
        num = lambda c: pd.to_numeric(df[c], errors="coerce") if c in df.columns else pd.Series(np.nan, index=df.index)

        in_port, arrivals, deps, volume = num("vessels_in_port"), num("vessel_arrivals"), num("vessel_departures"), num("cargo_volume")
        use_in_port = in_port.notna()
        activity = in_port.where(use_in_port, arrivals)
        median = seasonal_stat(baselines, df, "vessels_in_port", "median").where(use_in_port,
                 seasonal_stat(baselines, df, "vessel_arrivals", "median"))
        out["load_index"] = (activity / median.where(median > 0)).clip(0.1, 5.0).where(~missing)
        out["load_basis"] = np.where(use_in_port, "vessels_in_port", np.where(arrivals.notna(), "vessel_arrivals", None))

        # departures ratio (only when departures are actually reported)
        ratio = (self._rolling(df, deps, "sum") / self._rolling(df, arrivals, "sum").where(lambda s: s > 0)).clip(0.1, 2.0)
        has_ratio = deps.notna() & arrivals.notna() & ratio.notna()

        # open-data throughput proxy vs the node's own seasonal median
        arr_med = seasonal_stat(baselines, df, "vessel_arrivals", "median")
        vol_med = seasonal_stat(baselines, df, "cargo_volume", "median")
        r_arr = self._rolling(df, arrivals, "mean") / arr_med.where(arr_med > 0)
        r_vol = self._rolling(df, volume, "mean") / vol_med.where(vol_med > 0)
        proxy = pd.concat([r_arr, r_vol], axis=1).mean(axis=1, skipna=True).clip(0.1, 2.0)

        flow = ratio.where(has_ratio, proxy).where(~missing)
        out["flow_index"] = flow
        out["flow_basis"] = np.where(flow.isna(), None, np.where(has_ratio, "departures_ratio", "throughput_proxy"))
        out["has_flow_data"] = flow.notna().astype(bool)

        anchor = num("vessels_at_anchor")
        a_mean = seasonal_stat(baselines, df, "vessels_at_anchor", "mean")
        a_std = seasonal_stat(baselines, df, "vessels_at_anchor", "std").where(lambda s: s > 0)
        out["wait_pressure"] = ((anchor - a_mean) / a_std).clip(-3.0, 3.0).where(~missing)
        return validate(out, "operational_load")
