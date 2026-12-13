"""
Template explanations, baseline comparisons and decision hints.

Every sentence is derived from columns in the node-day frame (signal_details,
<metric>_baseline_mean, load/flow/wait, gated OSINT), so each claim is traceable.
No prediction language.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional

import pandas as pd

from pipeline.config import load_config

SIGNAL_TEXT = {
    "wind_speed_ms": ("wind speed", "m/s"),
    "precipitation_mm": ("precipitation", "mm/day"),
    "temp_celsius": ("temperature", "°C"),
    "vessel_arrivals": ("vessel arrivals/transits", "per day"),
    "vessel_departures": ("vessel departures", "per day"),
    "vessels_in_port": ("vessels in port", ""),
    "vessels_at_anchor": ("vessels at anchor", ""),
}

RISK_TEXT = {
    "infra_risk": "infrastructure disruption",
    "disruption_risk": "reported operational disruption",
    "environmental_risk": "environmental (weather) stress",
    "logistics_risk": "port-activity disruption",
    "unknown_risk": "unclassified stress",
    "none": "no significant stress",
}

HINTS = {
    "infra_risk": "Verify port/terminal status with the port authority; check marine weather warnings; "
                  "review routing alternatives for exposed cargo.",
    "disruption_risk": "Confirm the reported disruption with official notices; contact agents/carriers for berth "
                       "and gate status.",
    "environmental_risk": "Check marine weather warnings and port weather restrictions; monitor for "
                          "follow-on operational impact.",
    "logistics_risk": "Review vessel call schedules and carrier advisories; check for congestion or "
                      "reduced terminal throughput.",
}


def _f(x) -> Optional[float]:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


class ExplanationEngine:
    def __init__(self, config_path: Optional[str] = None):
        self.history_days = int(load_config(config_path).get("pipeline", {}).get("history_days", 730))

    def baseline_comparison(self, row: Dict) -> str:
        parts = []
        for d in row.get("signal_details") or []:
            m = d["signal"]
            name, unit = SIGNAL_TEXT.get(m, (m, ""))
            cur, base = _f(row.get(m)), _f(row.get(f"{m}_baseline_mean"))
            if cur is not None and base is not None:
                parts.append(f"{name} {cur:.1f}{(' ' + unit) if unit else ''} vs seasonal mean {base:.1f} "
                             f"(z={d['zscore']:+.1f})")
            else:
                parts.append(f"{name} z={d['zscore']:+.1f} (peak in last window)")
        if not parts:
            return f"All monitored signals within ±1.5σ of their {self.history_days}-day seasonal baseline."
        return "; ".join(parts)

    def operational_context(self, row: Dict) -> str:
        load, flow, wait = _f(row.get("load_index")), _f(row.get("flow_index")), _f(row.get("wait_pressure"))
        if load is None and flow is None and wait is None:
            return "Port telemetry unavailable for this day (no fabricated values)."
        bits = []
        if load is not None:
            basis = "arrivals" if row.get("load_basis") == "vessel_arrivals" else "vessels in port"
            bits.append(f"activity ({basis}) at {load:.2f}x seasonal median")
        if flow is not None:
            what = ("7-day throughput vs seasonal median" if row.get("flow_basis") == "throughput_proxy"
                    else "departures/arrivals")
            bits.append(f"flow index {flow:.2f} ({what})")
        if wait is not None:
            bits.append(f"anchorage wait pressure {wait:+.1f}σ")
        return "Operational state: " + ", ".join(bits) + "."

    def explain(self, row: Dict) -> str:
        name = row.get("node_name") or row.get("node_id")
        posture = row.get("posture", "NORMAL")
        risk = RISK_TEXT.get(row.get("risk_type", "none"), row.get("risk_type"))
        details = row.get("signal_details") or []
        text = [f"{name} is at {posture} posture (OCI {(_f(row.get('oci')) or 0):.2f})."]
        if details:
            sig = ", ".join(f"{SIGNAL_TEXT.get(d['signal'], (d['signal'],))[0]} ({d['adverse_z']:.1f}σ {d['anomaly_level']})"
                            for d in details)
            text.append(f"Adverse deviations in the last window: {sig}; indicates {risk}.")
        if row.get("disruption_confirmed"):
            kind = "validated closure notice" if row.get("has_validated_incident") else "multi-source OSINT reports"
            text.append(f"Disruption confirmed by {kind} (gate confidence {(_f(row.get('osint_confidence')) or 0):.2f}).")
        if row.get("regime_shift"):
            text.append("Short-term mean has shifted from the 90-day mean on an anomalous signal (regime shift).")
        if int(row.get("persistence_days") or 0) > 0:
            text.append(f"Adverse conditions persisted {int(row['persistence_days'])} consecutive day(s).")
        text.append(self.operational_context(row))
        if row.get("data_status") != "OK":
            text.append(f"Data status: {row.get('data_status')} (weather {row.get('weather_status')}, "
                        f"telemetry {row.get('telemetry_status')}).")
        text.append("This describes current conditions; it is not a forecast.")
        return " ".join(text)

    def decision_hint(self, row: Dict) -> str:
        if row.get("posture", "NORMAL") == "NORMAL" and row.get("risk_type", "none") == "none":
            return "No action required; continue routine monitoring."
        hint = HINTS.get(row.get("risk_type"), "Monitor closely and gather additional confirmation.")
        conf = row.get("confidence")
        if conf == "HIGH":
            hint += " HIGH confidence: multiple strong, converging signals."
        elif conf == "LOW":
            hint += " LOW confidence: treat as an early indicator pending confirmation."
        return hint

    def annotate(self, frame: pd.DataFrame) -> pd.DataFrame:
        out = frame.copy()
        rows = out.to_dict("records")
        out["baseline_comparison"] = [self.baseline_comparison(r) for r in rows]
        out["explanation"] = [self.explain(r) for r in rows]
        out["decision_hint"] = [self.decision_hint(r) for r in rows]
        return out
