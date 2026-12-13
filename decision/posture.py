"""
Rule-based decision posture (the ONLY posture implementation in v1.0).

compute_posture(oci, anomaly_flags, anomaly_scores, persistence_days, load_index,
                flow_index, wait_pressure, data_status, disruption_confirmed,
                validated_incident) -> (posture, reasoning)

Rules, in order (config `decision` + `operational_load`):
  0. data_status == "MISSING"            -> NORMAL, rule="insufficient_data" (never fabricate alerts)
  1. flow_index < flow_collapse (0.3)    -> CRITICAL  (only when flow telemetry exists)
  2. flow_index < flow_threshold_low     -> WARNING
  3. base from OCI: >=0.7 NORMAL, >=0.5 WATCH, >=0.3 WARNING, else CRITICAL
  4. busy-but-healthy: load_index > 1.5 and flow_index >= 0.8 and base in {NORMAL, WATCH} -> NORMAL
  5. anomaly: strong count >= 4 CRITICAL; count >= 3 WARNING; count >= 2 WATCH
     (counts/strength come from real adverse z-scores)
  6. persistence: >=14 CRITICAL, >=7 WARNING, >=3 WATCH (consecutive adverse days)
  7. wait: wait_pressure > 1.5 and load_index > 1.5 and flow intact/unknown -> WATCH
  8. OSINT floor: confirmed disruption -> osint_confirmed_posture (WATCH);
     confirmed validated closure -> validated_incident_posture (WARNING)
  final = most severe of rules 3-8.
NaN telemetry (load/flow/wait) means "unknown" and never triggers a rule.
"""

from __future__ import annotations

import json
import math
from typing import Dict, List, Optional, Tuple

import pandas as pd

from pipeline.config import load_config
from pipeline.contracts import validate

LEVELS = {"NORMAL": 0, "WATCH": 1, "WARNING": 2, "CRITICAL": 3}


def _num(x) -> Optional[float]:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def _list(x) -> list:
    if isinstance(x, str):
        x = json.loads(x)
    return list(x) if isinstance(x, (list, tuple)) else []


class RuleBasedPostureDecision:
    def __init__(self, config_path: Optional[str] = None):
        cfg = load_config(config_path)
        d = cfg.get("decision", {})
        op = cfg.get("operational_load", {})
        self.oci_normal = float(d.get("oci_normal", 0.7))
        self.oci_watch = float(d.get("oci_watch", 0.5))
        self.oci_warning = float(d.get("oci_warning", 0.3))
        self.anomaly_strong_threshold = float(d.get("anomaly_strong_threshold", 2.5))
        self.min_signals_watch = int(d.get("min_signals_watch", 2))
        self.min_signals_warning = int(d.get("min_signals_warning", 3))
        self.min_signals_critical = int(d.get("min_signals_critical", 4))
        self.persistence_watch = int(d.get("persistence_watch", 3))
        self.persistence_warning = int(d.get("persistence_warning", 7))
        self.persistence_critical = int(d.get("persistence_critical", 14))
        self.osint_posture = d.get("osint_confirmed_posture", "WATCH")
        self.validated_posture = d.get("validated_incident_posture", "WARNING")
        self.flow_collapse = float(op.get("flow_collapse", 0.3))
        self.flow_low = float(op.get("flow_threshold_low", 0.7))
        self.flow_healthy = float(op.get("flow_healthy", 0.8))
        self.load_high = float(op.get("load_threshold_high", 1.5))
        self.wait_watch = float(op.get("wait_threshold_watch", 1.5))

    def compute_posture(self, oci: float, anomaly_flags: List[bool], anomaly_scores: List[float],
                        persistence_days: int, load_index: Optional[float] = None,
                        flow_index: Optional[float] = None, wait_pressure: Optional[float] = None,
                        data_status: str = "OK", disruption_confirmed: bool = False,
                        validated_incident: bool = False) -> Tuple[str, Dict]:
        load, flow, wait, oci_v = _num(load_index), _num(flow_index), _num(wait_pressure), _num(oci)
        anomaly_count = int(sum(bool(f) for f in anomaly_flags))
        strong_count = sum(1 for s in anomaly_scores if _num(s) is not None and abs(float(s)) >= self.anomaly_strong_threshold)
        base_info = {"oci": oci_v, "anomaly_count": anomaly_count, "strong_anomaly_count": strong_count,
                     "persistence_days": int(persistence_days), "load_index": load, "flow_index": flow,
                     "wait_pressure": wait, "data_status": data_status,
                     "disruption_confirmed": bool(disruption_confirmed), "validated_incident": bool(validated_incident)}

        if data_status == "MISSING" and not disruption_confirmed:
            return "NORMAL", {"rule": "insufficient_data", "reasoning": "No weather or port telemetry for this node-day",
                              **base_info}
        if flow is not None and flow < self.flow_collapse:
            return "CRITICAL", {"rule": "flow_collapse", "reasoning": f"Flow continuity collapsed (flow_index {flow:.2f})", **base_info}
        if flow is not None and flow < self.flow_low:
            return "WARNING", {"rule": "flow_degradation", "reasoning": f"Flow continuity degraded (flow_index {flow:.2f})", **base_info}

        if oci_v is None or oci_v >= self.oci_normal:
            base = "NORMAL"
        elif oci_v >= self.oci_watch:
            base = "WATCH"
        elif oci_v >= self.oci_warning:
            base = "WARNING"
        else:
            base = "CRITICAL"

        if load is not None and flow is not None and load > self.load_high and flow >= self.flow_healthy \
                and base in ("NORMAL", "WATCH") and not disruption_confirmed and anomaly_count < self.min_signals_watch:
            return "NORMAL", {"rule": "busy_but_healthy",
                              "reasoning": f"High load ({load:.2f}x) with healthy flow ({flow:.2f})", **base_info}

        if strong_count >= self.min_signals_critical:
            anomaly = "CRITICAL"
        elif anomaly_count >= self.min_signals_warning:
            anomaly = "WARNING"
        elif anomaly_count >= self.min_signals_watch:
            anomaly = "WATCH"
        else:
            anomaly = "NORMAL"

        p = int(persistence_days)
        persistence = ("CRITICAL" if p >= self.persistence_critical else "WARNING" if p >= self.persistence_warning
                       else "WATCH" if p >= self.persistence_watch else "NORMAL")
        wait_p = "WATCH" if (wait is not None and load is not None and wait > self.wait_watch and load > self.load_high
                             and (flow is None or flow >= self.flow_low)) else "NORMAL"
        osint = (self.validated_posture if validated_incident else self.osint_posture) if disruption_confirmed else "NORMAL"

        parts = {"base_posture": base, "anomaly_posture": anomaly, "persistence_posture": persistence,
                 "wait_posture": wait_p, "osint_posture": osint}
        final = max(parts.values(), key=lambda x: LEVELS[x])
        driver = [k for k, v in parts.items() if v == final and final != "NORMAL"]
        return final, {"rule": "multi_factor", "drivers": driver, **parts, "final_posture": final, **base_info}

    def compute_postures_batch(self, records: pd.DataFrame) -> pd.DataFrame:
        """records: node_id, timestamp, oci, anomaly_flags, anomaly_scores, persistence_days,
        load_index, flow_index, wait_pressure, data_status, disruption_confirmed, has_validated_incident."""
        out = records.copy()
        postures, reasons = [], []
        for r in records.to_dict("records"):
            p, why = self.compute_posture(
                r.get("oci"), _list(r.get("anomaly_flags")), _list(r.get("anomaly_scores")),
                int(r.get("persistence_days") or 0), r.get("load_index"), r.get("flow_index"),
                r.get("wait_pressure"), r.get("data_status", "OK"),
                bool(r.get("disruption_confirmed", False)), bool(r.get("has_validated_incident", False)))
            postures.append(p)
            reasons.append(why)
        out["posture"] = postures
        out["posture_reasoning"] = reasons
        return out
