"""
Briefs from the pipeline's postures frame.

A node-day becomes a brief when posture != "NORMAL" OR risk_flag OR regime_shift
(OR a confirmed disruption). `snapshots()` returns the latest node-day for every
node (briefs or not) so the dashboard always reflects the current state.
Every brief is validated against output/brief_schema.json (required fields,
enums, oci range) and rejected loudly if invalid.
"""

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from pipeline.config import resolve


def _clean(x):
    if isinstance(x, float) and math.isnan(x):
        return None
    if isinstance(x, (pd.Timestamp, datetime)):
        return pd.Timestamp(x).isoformat()
    if hasattr(x, "item"):
        return x.item()
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    return x


class BriefValidationError(ValueError):
    pass


class BriefGenerator:
    def __init__(self, config_path: Optional[str] = None, schema_path: str = "output/brief_schema.json"):
        self.schema = json.loads(resolve(schema_path).read_text())

    @staticmethod
    def is_significant(row: Dict) -> bool:
        return (row.get("posture", "NORMAL") != "NORMAL" or bool(row.get("risk_flag"))
                or bool(row.get("regime_shift")) or bool(row.get("disruption_confirmed")))

    def build(self, row: Dict, now: Optional[datetime] = None) -> Dict:
        now = now or datetime.utcnow()
        ts = pd.Timestamp(row["timestamp"])
        details = row.get("signal_details") or []
        brief = {
            "node_id": str(row["node_id"]),
            "node_name": row.get("node_name") or str(row["node_id"]),
            "location": f"{float(row['lat']):.4f}, {float(row['lon']):.4f}",
            "h3_cell": row.get("h3_cell"),
            "timestamp": ts.isoformat(),
            "posture": row["posture"],
            "posture_reasoning": _clean(row.get("posture_reasoning") or {}),
            "oci": float(row["oci"]),
            "oci_coverage": _clean(row.get("oci_coverage")),
            "confidence": row["confidence"],
            "risk_type": row.get("risk_type", "none"),
            "risk_flag": bool(row.get("risk_flag", False)),
            "regime_shift": bool(row.get("regime_shift", False)),
            "disruption_confirmed": bool(row.get("disruption_confirmed", False)),
            "signals": [{"signal": d["signal"], "zscore": float(d["zscore"]), "adverse_z": float(d["adverse_z"]),
                         "anomaly_level": d["anomaly_level"], "timestamp": d["timestamp"]} for d in details],
            "contributing_signals": [d["signal"] for d in details],
            "explanation": row.get("explanation", ""),
            "baseline_comparison": row.get("baseline_comparison", ""),
            "decision_hint": row.get("decision_hint", ""),
            "load_index": _clean(row.get("load_index")),
            "flow_index": _clean(row.get("flow_index")),
            "wait_pressure": _clean(row.get("wait_pressure")),
            "persistence_days": int(row.get("persistence_days") or 0),
            "data_status": row.get("data_status", "OK"),
            "data_latency_seconds": max(0, int((pd.Timestamp(now) - (ts + pd.Timedelta(days=1))).total_seconds())),
        }
        self.validate(brief)
        return brief

    def validate(self, brief: Dict):
        missing = [f for f in self.schema.get("required", []) if f not in brief]
        if missing:
            raise BriefValidationError(f"brief {brief.get('node_id')} missing {missing}")
        props = self.schema["properties"]
        for f in ("posture", "confidence", "risk_type", "data_status"):
            if "enum" in props.get(f, {}) and brief[f] not in props[f]["enum"]:
                raise BriefValidationError(f"brief {brief['node_id']}: {f}={brief[f]!r} not in {props[f]['enum']}")
        if not 0.0 <= brief["oci"] <= 1.0:
            raise BriefValidationError(f"brief {brief['node_id']}: oci {brief['oci']} out of [0,1]")

    def generate_briefs(self, frame: pd.DataFrame, now: Optional[datetime] = None) -> List[Dict]:
        return [self.build(r, now) for r in frame.to_dict("records") if self.is_significant(r)]

    def snapshots(self, frame: pd.DataFrame, now: Optional[datetime] = None) -> List[Dict]:
        latest = frame.sort_values("timestamp").groupby("node_id").tail(1)
        return [self.build(r, now) for r in latest.to_dict("records")]

    @staticmethod
    def export_json(briefs: List[Dict], output_path: str):
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        Path(output_path).write_text(json.dumps(briefs, indent=2, default=str))

    @staticmethod
    def export_markdown(briefs: List[Dict], output_path: str):
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        lines = ["# SentinelRisk v1.0 Briefs", "", f"Generated: {datetime.utcnow().isoformat()}Z",
                 f"Total briefs: {len(briefs)}", "", "---", ""]
        for i, b in enumerate(briefs, 1):
            lines += [f"## {i}. {b['node_name']} ({b['node_id']}) — {b['timestamp'][:10]}", "",
                      f"**Posture:** {b['posture']} | **OCI:** {b['oci']:.3f} | **Confidence:** {b['confidence']} "
                      f"| **Risk type:** {b['risk_type']} | **Data:** {b['data_status']}", ""]
            for s in b["signals"]:
                lines.append(f"- {s['signal']}: z={s['zscore']:+.2f} ({s['anomaly_level']})")
            lines += ["", f"**Explanation:** {b['explanation']}", "",
                      f"**Baseline comparison:** {b['baseline_comparison']}", "",
                      f"**Decision hint:** {b['decision_hint']}", "", "---", ""]
        Path(output_path).write_text("\n".join(lines))
