"""
Validated port-closure notices (manually curated, public sources).

Reads validated_incidents.csv (node_id, event_name, start_date, end_date,
source_url, lat, lon, notes) and emits one OSINT row per incident day
(start_date..end_date inclusive) with source="port_closure_notice".
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Dict, List, Optional

import pandas as pd

from pipeline.config import resolve
from pipeline.contracts import validate

logger = logging.getLogger(__name__)

VALIDATED_SOURCE = "port_closure_notice"


class PortClosureAdapter:
    def __init__(self, incidents_path: str = "validated_incidents.csv", confidence: float = 0.9):
        self.incidents_path = resolve(incidents_path)
        self.confidence = confidence

    def load(self) -> pd.DataFrame:
        if not self.incidents_path.exists():
            logger.warning(f"Validated incidents file not found: {self.incidents_path}")
            return pd.DataFrame(columns=["node_id", "event_name", "start_date", "end_date", "source_url"])
        df = pd.read_csv(self.incidents_path)
        df["start_date"] = pd.to_datetime(df["start_date"])
        df["end_date"] = pd.to_datetime(df.get("end_date"), errors="coerce").fillna(df["start_date"])
        return df

    def fetch(self, start_time: datetime, end_time: datetime, nodes: Optional[List[Dict]] = None) -> pd.DataFrame:
        inc = self.load()
        if nodes is not None:
            inc = inc[inc["node_id"].isin({n["node_id"] for n in nodes})]
        s, e = pd.Timestamp(start_time).normalize(), pd.Timestamp(end_time).normalize()
        rows = []
        for r in inc.itertuples(index=False):
            for day in pd.date_range(max(r.start_date, s), min(r.end_date, e), freq="D"):
                rows.append({"node_id": r.node_id, "timestamp": day, "title": r.event_name,
                             "source": VALIDATED_SOURCE, "confidence": self.confidence,
                             "match_type": "validated", "url": getattr(r, "source_url", None)})
        df = pd.DataFrame(rows, columns=["node_id", "timestamp", "title", "source", "confidence", "match_type", "url"])
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        return validate(df, "osint_raw")
