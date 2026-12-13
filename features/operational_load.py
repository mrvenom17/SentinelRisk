"""
Operational load metrics per node-day (vectorised, key-aligned; no positional assignment).

  load_index    = activity / seasonal_median(activity)               clipped to [0.1, 5.0]
                  activity = vessels_in_port when reported, else vessel_arrivals
                  (PortWatch publishes calls/transits, not in-port counts); load_basis
                  records which one was used.
  flow_index    = sum_{flow_window}(departures) / sum_{flow_window}(arrivals)   clipped [0.1, 2.0]
                  only when departures are reported (has_flow_data); otherwise NaN.
  wait_pressure = (vessels_at_anchor - seasonal_mean) / seasonal_std  clipped [-3, 3]

Every metric is NaN when its inputs or baselines are missing
(telemetry_confidence == "MISSING" -> all NaN, has_flow_data False). NaN means
"unknown", and downstream stages treat it as no evidence, never as healthy or failing.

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

    def compute_all_metrics(self, frame: pd.DataFrame, baselines: pd.DataFrame) -> pd.DataFrame:
        df = frame.sort_values(["node_id", "timestamp"]).reset_index(drop=True)
        out = df[["node_id", "timestamp"]].copy()
        missing = df.get("telemetry_confidence", pd.Series("HIGH", index=df.index)).eq("MISSING")

        in_port = pd.to_numeric(df["vessels_in_port"], errors="coerce")
        arrivals = pd.to_numeric(df["vessel_arrivals"], errors="coerce")
        use_in_port = in_port.notna()
        activity = in_port.where(use_in_port, arrivals)
        median = seasonal_stat(baselines, df, "vessels_in_port", "median").where(use_in_port,
                 seasonal_stat(baselines, df, "vessel_arrivals", "median"))
        load = (activity / median.where(median > 0)).clip(0.1, 5.0)
        out["load_index"] = load.where(~missing)
        out["load_basis"] = np.where(use_in_port, "vessels_in_port",
                                     np.where(arrivals.notna(), "vessel_arrivals", None))

        deps = pd.to_numeric(df["vessel_departures"], errors="coerce")
        g = df.assign(_a=arrivals, _d=deps).groupby("node_id", sort=False)
        roll_a = g["_a"].transform(lambda s: s.rolling(self.flow_window_days, min_periods=1).sum())
        roll_d = g["_d"].transform(lambda s: s.rolling(self.flow_window_days, min_periods=1).sum())
        has_flow = deps.notna() & arrivals.notna() & ~missing
        flow = (roll_d / roll_a.where(roll_a > 0)).clip(0.1, 2.0)
        out["flow_index"] = flow.where(has_flow)
        out["has_flow_data"] = (has_flow & flow.notna()).astype(bool)

        anchor = pd.to_numeric(df["vessels_at_anchor"], errors="coerce")
        a_mean = seasonal_stat(baselines, df, "vessels_at_anchor", "mean")
        a_std = seasonal_stat(baselines, df, "vessels_at_anchor", "std").where(lambda s: s > 0)
        out["wait_pressure"] = ((anchor - a_mean) / a_std).clip(-3.0, 3.0).where(~missing)
        return validate(out, "operational_load")
