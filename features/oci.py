"""
Operational Conditions Index (OCI) in [0, 1]; higher = more favourable.

Per node-day:
  weather_stress     = mean of available { min(max_wind/20,1), min(precip/50,1), min(|temp-25|/10,1) }
  disruption_score   = max gated OSINT confidence for the node within +/-1 day (0 if none)
  operational_load_score = min(cap, (load_index - 1.5)/2) if load_index > 1.5 else 0
  flow_continuity_score  = (0.75 - flow_index)/0.75 if flow_index < 0.75 else 0   (needs flow data;
                           flow_index is a departures ratio or the PortWatch throughput proxy)
  waiting_pressure_score = min(cap, wait_pressure/3) if wait_pressure > 1.0 else 0
  persistence_score  = share of the trailing `persistence_window_days` days with >= 1 adverse signal
  (load/flow/wait scores x low_confidence_multiplier when telemetry_confidence == "LOW")

  weighted_stress = sum(w_i * score_i)     # all six weights, sum(w) == 1 (enforced)
  flow_suppression = 0.10 if (has_flow_data and flow_index >= flow_healthy (0.85)) else 0
  oci = 1 - clip(weighted_stress - flow_suppression, 0, 1)

Missing inputs contribute 0 stress; `oci_coverage` = total weight of components
that had data, so consumers can tell "calm" from "unknown".

Output contract "oci".
"""

from __future__ import annotations

import json
import logging
from typing import Dict, Optional

import numpy as np
import pandas as pd

from pipeline.config import load_config, resolve
from pipeline.contracts import validate

logger = logging.getLogger(__name__)

WEIGHT_KEYS = ["weather_weight", "disruption_weight", "operational_load_weight",
               "flow_continuity_weight", "waiting_pressure_weight", "persistence_weight"]


def check_weights(weights: Dict[str, float]) -> Dict[str, float]:
    missing = [k for k in WEIGHT_KEYS if k not in weights]
    if missing:
        raise ValueError(f"OCI weights missing {missing}")
    total = sum(float(weights[k]) for k in WEIGHT_KEYS)
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"OCI weights must sum to 1.0, got {total:.6f}")
    return {k: float(weights[k]) for k in WEIGHT_KEYS}


class OCICalculator:
    def __init__(self, config_path: Optional[str] = None, weights: Optional[Dict[str, float]] = None,
                 flow_suppression_enabled: bool = True):
        cfg = load_config(config_path)
        oc = cfg.get("oci", {})
        op = cfg.get("operational_load", {})
        if weights is None:
            weights = dict(oc.get("default_weights", {}))
            cal = oc.get("calibration", {})
            path = resolve(cal.get("weights_path", "data/calibration/oci_weights.json"))
            if cal.get("enabled") and path.exists():
                weights = json.loads(path.read_text())["calibrated_weights"]
                logger.info(f"Using calibrated OCI weights from {path}")
        self.weights = check_weights(weights)
        sc = oc.get("weather_scales", {})
        self.wind_extreme = float(sc.get("wind_extreme_ms", 20.0))
        self.precip_extreme = float(sc.get("precip_extreme_mm", 50.0))
        self.temp_ref = float(sc.get("temp_reference_c", 25.0))
        self.temp_delta = float(sc.get("temp_extreme_delta_c", 10.0))
        self.suppression = float(oc.get("flow_suppression", 0.1)) if flow_suppression_enabled else 0.0
        self.persistence_window = int(oc.get("persistence_window_days", 7))
        self.load_high = float(op.get("load_threshold_high", 1.5))
        self.load_cap = float(op.get("load_score_cap", 0.3))
        self.flow_low = float(op.get("flow_threshold_low", 0.75))
        self.flow_healthy = float(op.get("flow_healthy", 0.85))
        self.wait_elevated = float(op.get("wait_threshold_elevated", 1.0))
        self.wait_cap = float(op.get("wait_score_cap", 0.2))
        self.low_mult = float(op.get("low_confidence_multiplier", 0.5))

    def component_scores(self, frame: pd.DataFrame, gated: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        """All OCI sub-scores (no weights) for each node-day in `frame`."""
        df = frame.sort_values(["node_id", "timestamp"]).reset_index(drop=True)
        out = df[["node_id", "timestamp"]].copy()
        num = lambda c: pd.to_numeric(df[c], errors="coerce") if c in df.columns else pd.Series(np.nan, index=df.index)

        parts = pd.concat([
            (num("wind_speed_ms") / self.wind_extreme).clip(upper=1.0),
            (num("precipitation_mm") / self.precip_extreme).clip(upper=1.0),
            ((num("temp_celsius") - self.temp_ref).abs() / self.temp_delta).clip(upper=1.0),
        ], axis=1)
        out["weather_stress"] = parts.mean(axis=1, skipna=True)  # NaN if no weather at all
        out["has_weather"] = parts.notna().any(axis=1)

        out["disruption_score"] = 0.0
        if gated is not None and len(gated):
            g = gated[["node_id", "timestamp", "confidence"]].copy()
            g["timestamp"] = pd.to_datetime(g["timestamp"]).dt.normalize()
            spread = pd.concat([g.assign(timestamp=g["timestamp"] + pd.Timedelta(days=k)) for k in (-1, 0, 1)])
            best = spread.groupby(["node_id", "timestamp"])["confidence"].max()
            keys = pd.MultiIndex.from_frame(out[["node_id", "timestamp"]])
            out["disruption_score"] = best.reindex(keys).fillna(0.0).to_numpy()

        conf = df.get("telemetry_confidence", pd.Series("HIGH", index=df.index))
        mult = np.where(conf.eq("LOW"), self.low_mult, 1.0)
        load, flow, wait = num("load_index"), num("flow_index"), num("wait_pressure")
        has_flow = df.get("has_flow_data", pd.Series(False, index=df.index)).fillna(False).astype(bool) & flow.notna()
        out["operational_load_score"] = np.where(load > self.load_high,
                                                 np.minimum(self.load_cap, (load - self.load_high) / 2.0), 0.0) * mult
        out["flow_continuity_score"] = np.where(has_flow & (flow < self.flow_low),
                                                (self.flow_low - flow) / self.flow_low, 0.0) * mult
        out["waiting_pressure_score"] = np.where(wait > self.wait_elevated,
                                                 np.minimum(self.wait_cap, wait / 3.0), 0.0) * mult
        out["has_telemetry"] = load.notna() | wait.notna() | has_flow
        out["has_flow_data"] = has_flow
        out["flow_index"] = flow

        adverse_day = (pd.to_numeric(df.get("adverse_signal_count", 0), errors="coerce").fillna(0) >= 1).astype(float)
        out["persistence_score"] = adverse_day.groupby(df["node_id"]).transform(
            lambda s: s.rolling(self.persistence_window, min_periods=1).sum()) / self.persistence_window
        return out

    def combine(self, comp: pd.DataFrame, weights: Optional[Dict[str, float]] = None,
                suppression: Optional[float] = None) -> pd.DataFrame:
        """Weighted OCI from component scores (also used by calibration)."""
        w = check_weights(weights) if weights is not None else self.weights
        sup_value = self.suppression if suppression is None else suppression
        out = comp.copy()
        stress = (w["weather_weight"] * comp["weather_stress"].fillna(0.0)
                  + w["disruption_weight"] * comp["disruption_score"]
                  + w["operational_load_weight"] * comp["operational_load_score"]
                  + w["flow_continuity_weight"] * comp["flow_continuity_score"]
                  + w["waiting_pressure_weight"] * comp["waiting_pressure_score"]
                  + w["persistence_weight"] * comp["persistence_score"])
        sup = np.where(comp["has_flow_data"] & (comp["flow_index"] >= self.flow_healthy), sup_value, 0.0)
        out["flow_suppression"] = sup
        out["oci"] = 1.0 - np.clip(stress - sup, 0.0, 1.0)
        out["oci_coverage"] = (w["weather_weight"] * comp["has_weather"] + w["disruption_weight"]
                               + (w["operational_load_weight"] + w["waiting_pressure_weight"]) * comp["has_telemetry"]
                               + w["flow_continuity_weight"] * comp["has_flow_data"] + w["persistence_weight"])
        return out

    def compute_oci(self, frame: pd.DataFrame, gated: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        return validate(self.combine(self.component_scores(frame, gated)), "oci")
