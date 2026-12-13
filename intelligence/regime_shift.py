"""
Regime shift = drift AND an adverse anomaly on the same signal, same node-day.

  regime_shift(t) = any m: <m>_drift(t) AND <m>_adverse_z(t) >= weak
regime_type: environmental (weather only), logistics (port_activity only),
infrastructure (both), none.
Output contract "regime".
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from pipeline.config import load_config
from pipeline.contracts import validate


class RegimeShiftDetector:
    def __init__(self, config_path: Optional[str] = None):
        cfg = load_config(config_path)
        self.weak = float(cfg["anomaly_thresholds"]["zscore"]["weak"])
        self.signals = cfg.get("signals", {})

    def detect_regime_shifts(self, drift: pd.DataFrame, anomalies: pd.DataFrame) -> pd.DataFrame:
        validate(drift, "drift")
        validate(anomalies, "anomalies")
        df = anomalies.merge(drift, on=["node_id", "timestamp"], how="left", validate="one_to_one")
        shifted, cats = [[] for _ in range(len(df))], [set() for _ in range(len(df))]
        for m, spec in self.signals.items():
            if f"{m}_drift" not in df.columns or f"{m}_adverse_z" not in df.columns:
                continue
            hit = df[f"{m}_drift"].fillna(False).astype(bool) & (df[f"{m}_adverse_z"] >= self.weak)
            for i in hit[hit].index:
                shifted[i].append({"signal": m, "drift_ratio": float(df.at[i, f"{m}_drift_ratio"]),
                                   "zscore": float(df.at[i, f"{m}_zscore"])})
                cats[i].add(spec.get("category"))
        out = df[["node_id", "timestamp"]].copy()
        out["shifted_signals"] = shifted
        out["shifted_signal_count"] = [len(s) for s in shifted]
        out["regime_shift"] = out["shifted_signal_count"] > 0
        out["regime_type"] = ["infrastructure" if {"weather", "port_activity"} <= c else
                              "environmental" if "weather" in c else
                              "logistics" if "port_activity" in c else "none" for c in cats]
        return validate(out, "regime")
