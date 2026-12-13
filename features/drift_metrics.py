"""
Drift: trailing short-window vs long-window means per node and signal.

  short_mean = trailing mean over time_windows.short days (inclusive of t)
  long_mean  = trailing mean over time_windows.long days
  drift_ratio = |short_mean - long_mean| / (|long_mean| if |long_mean| > 1e-10 else 1)
  <m>_drift = drift_ratio >= anomaly_thresholds.drift.min_shift_ratio   (NaN -> False)

The frame must be a complete daily grid per node (pipeline/core.py builds one),
so row-count windows equal day windows.

Only past data is used (trailing windows), so there is no look-ahead.
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from pipeline.config import load_config
from pipeline.contracts import validate


class DriftDetector:
    def __init__(self, config_path: Optional[str] = None):
        cfg = load_config(config_path)
        self.min_shift_ratio = float(cfg["anomaly_thresholds"]["drift"]["min_shift_ratio"])
        self.short = int(cfg["time_windows"]["short"])
        self.long = int(cfg["time_windows"]["long"])
        self.signals = list(cfg.get("signals", {}).keys())

    def detect_drift(self, frame: pd.DataFrame) -> pd.DataFrame:
        df = frame.sort_values(["node_id", "timestamp"]).reset_index(drop=True)
        out = df[["node_id", "timestamp"]].copy()
        for m in [s for s in self.signals if s in df.columns]:
            df[m] = pd.to_numeric(df[m], errors="coerce")
        g = df.groupby("node_id", sort=False)
        for m in [s for s in self.signals if s in df.columns]:
            short = g[m].transform(lambda s: s.rolling(self.short, min_periods=max(2, self.short // 2)).mean())
            long = g[m].transform(lambda s: s.rolling(self.long, min_periods=max(5, self.long // 3)).mean())
            denom = long.abs().where(long.abs() > 1e-10, 1.0)
            ratio = (short - long).abs() / denom
            out[f"{m}_short_mean"] = short
            out[f"{m}_long_mean"] = long
            out[f"{m}_drift_ratio"] = ratio.fillna(0.0)
            out[f"{m}_drift"] = (ratio >= self.min_shift_ratio).fillna(False).astype(bool)
        return validate(out, "drift")
