"""
Rule-based decision posture (the ONLY posture implementation).

compute_posture(oci, anomaly_flags, anomaly_scores, persistence_days, load_index,
                flow_index, wait_pressure, data_status, disruption_confirmed,
                validated_incident, flow_basis, anomaly_categories) -> (posture, reasoning)

Rules, in order (config `decision` + `operational_load`):
  0. data_status == "MISSING" (and no confirmed OSINT) -> NORMAL, rule="insufficient_data"
  1. departures-ratio flow (flow_basis="departures_ratio"):
       flow < ratio_flow_collapse (0.3) -> CRITICAL; flow < ratio_flow_degraded (0.7) -> WARNING
  2. base from OCI: >=0.7 NORMAL, >=0.5 WATCH, >=0.3 WARNING, else CRITICAL
  3. busy-but-healthy: load > 1.5 and flow >= flow_healthy and base in {NORMAL, WATCH} -> NORMAL
  4. anomaly: strong count >= 4 CRITICAL; count >= 3 WARNING; count >= 2 WATCH
  5. persistence: >=14 CRITICAL, >=7 WARNING, >=3 WATCH (consecutive adverse days)
  6. wait: wait_pressure > 1.5 and load > 1.5 and flow intact/unknown -> WATCH
  7. OSINT floor: confirmed disruption -> WATCH; confirmed validated closure -> WARNING
  8. throughput drop (flow_basis="throughput_proxy"): flow < proxy_flow_degraded (0.65) -> WATCH,
     flow < proxy_flow_collapse (0.40) -> WARNING, even in calm weather
  final = most severe of rules 2-8, then
  9. "busy/stormy != failing": if flow telemetry exists, flow >= flow_healthy (0.85), no
     confirmed OSINT, no port-activity anomaly, and final is WATCH/WARNING -> NORMAL
     (rule="throughput_intact"): weather stress alone does not escalate a port whose
     throughput is continuing normally.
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
    def __init__(self, config_path: Optional[str] = None, throughput_suppression: bool = True):
        cfg = load_config(config_path)
        self.throughput_suppression = throughput_suppression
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
        self.ratio_collapse = float(op.get("ratio_flow_collapse", 0.3))
        self.ratio_degraded = float(op.get("ratio_flow_degraded", 0.7))
        self.proxy_collapse = float(op.get("proxy_flow_collapse", 0.40))
        self.proxy_degraded = float(op.get("proxy_flow_degraded", 0.65))
        self.flow_low = float(op.get("flow_threshold_low", 0.75))
        self.flow_healthy = float(op.get("flow_healthy", 0.85))
        self.load_high = float(op.get("load_threshold_high", 1.5))
        self.wait_watch = float(op.get("wait_threshold_watch", 1.5))

    def compute_posture(self, oci: float, anomaly_flags: List[bool], anomaly_scores: List[float],
                        persistence_days: int, load_index: Optional[float] = None,
                        flow_index: Optional[float] = None, wait_pressure: Optional[float] = None,
                        data_status: str = "OK", disruption_confirmed: bool = False,
                        validated_incident: bool = False, flow_basis: Optional[str] = "departures_ratio",
                        anomaly_categories: Optional[List[str]] = None) -> Tuple[str, Dict]:
        load, flow, wait, oci_v = _num(load_index), _num(flow_index), _num(wait_pressure), _num(oci)
        cats = sorted(set(c for c in (anomaly_categories or []) if c))
        anomaly_count = int(sum(bool(f) for f in anomaly_flags))
        strong_count = sum(1 for s in anomaly_scores if _num(s) is not None and abs(float(s)) >= self.anomaly_strong_threshold)
        proxy = flow_basis == "throughput_proxy"
        base_info = {"oci": oci_v, "anomaly_count": anomaly_count, "strong_anomaly_count": strong_count,
                     "anomaly_categories": cats, "persistence_days": int(persistence_days), "load_index": load,
                     "flow_index": flow, "flow_basis": flow_basis if flow is not None else None,
                     "wait_pressure": wait, "data_status": data_status,
                     "disruption_confirmed": bool(disruption_confirmed), "validated_incident": bool(validated_incident)}

        if data_status == "MISSING" and not disruption_confirmed:
            return "NORMAL", {"rule": "insufficient_data", "reasoning": "No weather or port telemetry for this node-day",
                              **base_info}
        if flow is not None and not proxy:
            if flow < self.ratio_collapse:
                return "CRITICAL", {"rule": "flow_collapse", "reasoning": f"Departures/arrivals collapsed ({flow:.2f})", **base_info}
            if flow < self.ratio_degraded:
                return "WARNING", {"rule": "flow_degradation", "reasoning": f"Departures/arrivals degraded ({flow:.2f})", **base_info}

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
        throughput = "NORMAL"
        if proxy and flow is not None:
            throughput = "WARNING" if flow < self.proxy_collapse else "WATCH" if flow < self.proxy_degraded else "NORMAL"

        parts = {"base_posture": base, "anomaly_posture": anomaly, "persistence_posture": persistence,
                 "wait_posture": wait_p, "osint_posture": osint, "throughput_posture": throughput}
        final = max(parts.values(), key=lambda x: LEVELS[x])
        drivers = [k for k, v in parts.items() if v == final and final != "NORMAL"]

        if (self.throughput_suppression and flow is not None and flow >= self.flow_healthy and not disruption_confirmed
                and "port_activity" not in cats and final in ("WATCH", "WARNING")):
            return "NORMAL", {"rule": "throughput_intact", "suppressed_posture": final, "drivers": drivers,
                              "reasoning": f"Throughput continuity intact (flow_index {flow:.2f}); "
                                           f"weather-only {final} suppressed", **parts, **base_info}
        return final, {"rule": "multi_factor", "drivers": drivers, **parts, "final_posture": final, **base_info}

    def compute_postures_batch(self, records: pd.DataFrame) -> pd.DataFrame:
        """records: node_id, timestamp, oci, anomaly_flags, anomaly_scores, persistence_days,
        load_index, flow_index, flow_basis, wait_pressure, data_status, disruption_confirmed,
        has_validated_incident, signal_details (for anomaly categories)."""
        out = records.copy()
        postures, reasons = [], []
        for r in records.to_dict("records"):
            p, why = self.compute_posture(
                r.get("oci"), _list(r.get("anomaly_flags")), _list(r.get("anomaly_scores")),
                int(r.get("persistence_days") or 0), r.get("load_index"), r.get("flow_index"),
                r.get("wait_pressure"), r.get("data_status", "OK"),
                bool(r.get("disruption_confirmed", False)), bool(r.get("has_validated_incident", False)),
                r.get("flow_basis") or "departures_ratio",
                [d.get("category") for d in (r.get("signal_details") or []) if isinstance(d, dict)])
            postures.append(p)
            reasons.append(why)
        out["posture"] = postures
        out["posture_reasoning"] = reasons
        return out
