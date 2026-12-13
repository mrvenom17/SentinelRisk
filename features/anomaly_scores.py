"""
Anomaly z-scores in WIDE form (one row per node-day).

For each configured signal m present in the frame (after the optional per-signal
`transform`, e.g. log1p for rainfall; baselines must be computed on the same
transformed values -- see AnomalyScorer.transform):
  b_mean = seasonal (month) baseline mean, else overall mean
  b_std  = seasonal (month) baseline std,  else overall std  (std <= 0 -> NaN)
  <m>_zscore        = (x - b_mean) / b_std
  <m>_adverse_z     = z (direction up) | -z (down) | |z| (both)
  <m>_baseline_mean = b_mean mapped back to raw units (inverse transform)
  <m>_anomaly       = strong | weak | normal | insufficient_baseline | missing
                      (strong/weak use |adverse_z| >= thresholds in the adverse direction)
adverse_signal_count = number of signals with adverse_z >= weak on that day.

Output contract "anomalies" keyed (node_id, timestamp). The wide columns are
exactly what RiskFlagger and RegimeShiftDetector consume.
"""

from __future__ import annotations

from typing import Dict, Optional

import numpy as np
import pandas as pd

from pipeline.config import load_config
from pipeline.contracts import validate
from temporal.baselines import seasonal_stat


TRANSFORMS = {"log1p": (np.log1p, np.expm1)}


def adverse(z: pd.Series, direction: str) -> pd.Series:
    if direction == "up":
        return z
    if direction == "down":
        return -z
    return z.abs()


class AnomalyScorer:
    def __init__(self, config_path: Optional[str] = None):
        cfg = load_config(config_path)
        self.thresholds = cfg["anomaly_thresholds"]["zscore"]
        self.signals: Dict[str, dict] = cfg.get("signals", {})

    def transform(self, frame: pd.DataFrame) -> pd.DataFrame:
        """Copy of frame with per-signal transforms applied (use for anomaly baselines)."""
        out = frame.copy()
        for m, spec in self.signals.items():
            t = spec.get("transform")
            if t and m in out.columns:
                out[m] = TRANSFORMS[t][0](pd.to_numeric(out[m], errors="coerce").clip(lower=0))
        return out

    def compute_anomaly_scores(self, frame: pd.DataFrame, baselines: pd.DataFrame) -> pd.DataFrame:
        """frame: raw values; baselines: computed on self.transform(history)."""
        validate(baselines, "baselines")
        frame = self.transform(frame)
        out = frame[["node_id", "timestamp"]].copy()
        weak, strong = float(self.thresholds["weak"]), float(self.thresholds["strong"])
        count = pd.Series(0, index=frame.index)
        for m, spec in self.signals.items():
            if m not in frame.columns:
                continue
            x = pd.to_numeric(frame[m], errors="coerce")
            mean = seasonal_stat(baselines, frame, m, "mean")
            std = seasonal_stat(baselines, frame, m, "std").where(lambda s: s > 0)
            z = (x - mean) / std
            adv = adverse(z, spec.get("direction", "both"))
            level = np.select([x.isna(), z.isna(), adv >= strong, adv >= weak],
                              ["missing", "insufficient_baseline", "strong", "weak"], "normal")
            out[f"{m}_zscore"] = z
            out[f"{m}_adverse_z"] = adv
            t = spec.get("transform")
            out[f"{m}_baseline_mean"] = TRANSFORMS[t][1](mean) if t else mean
            out[f"{m}_anomaly"] = level
            count += (adv >= weak).fillna(False).astype(int)
        out["adverse_signal_count"] = count.astype(int)
        return validate(out.reset_index(drop=True), "anomalies")
