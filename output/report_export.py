"""CSV and summary exports for v1.0 briefs (fields match output/brief_schema.json)."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

CSV_FIELDS = ["node_id", "node_name", "timestamp", "posture", "oci", "confidence", "risk_type",
              "risk_flag", "regime_shift", "disruption_confirmed", "persistence_days", "load_index",
              "flow_index", "wait_pressure", "data_status", "contributing_signals", "baseline_comparison",
              "decision_hint", "explanation"]


class ReportExporter:
    def __init__(self, config_path: Optional[str] = None):
        pass

    def export_csv(self, briefs: List[Dict], output_path: str):
        rows = [{**{f: b.get(f) for f in CSV_FIELDS}, "contributing_signals": ";".join(b.get("contributing_signals", []))}
                for b in briefs]
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(rows, columns=CSV_FIELDS).to_csv(output_path, index=False)

    def export_summary(self, briefs: List[Dict], output_path: str):
        summary = {
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "total_briefs": len(briefs),
            "posture_distribution": dict(Counter(b["posture"] for b in briefs)),
            "risk_type_distribution": dict(Counter(b["risk_type"] for b in briefs)),
            "confidence_distribution": dict(Counter(b["confidence"] for b in briefs)),
            "signal_frequency": dict(Counter(s for b in briefs for s in b.get("contributing_signals", []))),
            "nodes": sorted({b["node_id"] for b in briefs}),
        }
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        Path(output_path).write_text(json.dumps(summary, indent=2))
