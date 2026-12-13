"""
Risk flags from signal convergence (consumes the WIDE anomaly frame).

For each signal m with column <m>_adverse_z:
  window_max_m(t) = max adverse_z over the trailing `lookback_days` days (inclusive)
  m is anomalous at t if window_max_m(t) >= weak; strong if >= strong.
anomalous_signal_count = number of anomalous signals
risk_flag = anomalous_signal_count >= risk_logic.min_signals
            (AND regime_shift, if risk_logic.require_regime_shift)

signal_details: [{signal, category, zscore (signed z at the window max), adverse_z, anomaly_level, timestamp}]
Output contract "risk_flags".
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from pipeline.config import load_config
from pipeline.contracts import SchemaError, validate


class RiskFlagger:
    def __init__(self, config_path: Optional[str] = None):
        cfg = load_config(config_path)
        r = cfg["risk_logic"]
        self.min_signals = int(r["min_signals"])
        self.lookback_days = int(r["lookback_days"])
        self.require_regime_shift = bool(r.get("require_regime_shift", False))
        self.weak = float(cfg["anomaly_thresholds"]["zscore"]["weak"])
        self.strong = float(cfg["anomaly_thresholds"]["zscore"]["strong"])
        self.signals = cfg.get("signals", {})

    def flag_risks(self, anomalies: pd.DataFrame, regime: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        validate(anomalies, "anomalies")
        metrics = [m for m in self.signals if f"{m}_adverse_z" in anomalies.columns]
        if self.signals and not metrics and len(anomalies):
            raise SchemaError("[risk_flags] anomaly frame has no <metric>_adverse_z columns (long/wide mismatch?)")
        df = anomalies.sort_values(["node_id", "timestamp"]).reset_index(drop=True)
        node = df["node_id"].to_numpy()
        ts = df["timestamp"].to_numpy()
        adv = {m: df[f"{m}_adverse_z"].to_numpy(dtype=float) for m in metrics}
        z = {m: df[f"{m}_zscore"].to_numpy(dtype=float) for m in metrics}
        details, names, counts, strongs = [], [], [], []
        for i in range(len(df)):
            # trailing window: same node, within lookback_days calendar days (inclusive)
            lo = i
            while lo > 0 and node[lo - 1] == node[i] and (ts[i] - ts[lo - 1]) < pd.Timedelta(days=self.lookback_days):
                lo -= 1
            d = []
            for m in metrics:
                w = adv[m][lo:i + 1]
                if not (w >= self.weak).any():  # NaN compares False
                    continue
                k = lo + int(pd.Series(w).idxmax())
                v = adv[m][k]
                d.append({"signal": m, "category": self.signals[m].get("category"),
                          "zscore": float(z[m][k]), "adverse_z": float(v),
                          "anomaly_level": "strong" if v >= self.strong else "weak",
                          "timestamp": pd.Timestamp(ts[k]).isoformat()})
            details.append(d)
            names.append([x["signal"] for x in d])
            counts.append(len(d))
            strongs.append(sum(x["anomaly_level"] == "strong" for x in d))
        out = df[["node_id", "timestamp"]].copy()
        out["anomalous_signal_count"] = counts
        out["strong_signal_count"] = strongs
        out["anomalous_signals"] = names
        out["signal_details"] = details
        flag = out["anomalous_signal_count"] >= self.min_signals
        if self.require_regime_shift and regime is not None:
            rs = out[["node_id", "timestamp"]].merge(regime[["node_id", "timestamp", "regime_shift"]],
                                                    on=["node_id", "timestamp"], how="left")["regime_shift"]
            flag &= rs.fillna(False).astype(bool).to_numpy()
        out["risk_flag"] = flag.astype(bool)
        return validate(out, "risk_flags")
