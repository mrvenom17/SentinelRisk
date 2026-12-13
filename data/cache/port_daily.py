"""
Port-day snapshot store: data/cache/port_daily.parquet

One row per (node_id, date) with the inputs and outputs of the latest live run
(weather, telemetry, data status, OCI, posture). Newer runs replace older rows
for the same key. Used for audit/inspection; the pipeline never reads it back
as an input, so it cannot leak state between runs.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import pandas as pd

from pipeline.config import resolve
from pipeline.contracts import TELEMETRY_METRICS, WEATHER_METRICS

logger = logging.getLogger(__name__)

COLUMNS = (["node_id", "date"] + WEATHER_METRICS + TELEMETRY_METRICS
           + ["telemetry_source", "telemetry_confidence", "data_status", "oci", "posture", "confidence",
              "risk_flag", "disruption_confirmed", "persistence_days", "last_updated"])


class PortDailyCache:
    def __init__(self, cache_path: str = "data/cache/port_daily.parquet"):
        self.cache_path = resolve(cache_path)
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)

    def load_cache(self) -> pd.DataFrame:
        if self.cache_path.exists():
            try:
                df = pd.read_parquet(self.cache_path)
                if set(COLUMNS) <= set(df.columns):
                    return df[COLUMNS]
                logger.warning("port_daily cache has a pre-v1.0 schema; ignoring it")
            except Exception as e:
                logger.warning(f"Failed to load port_daily cache: {e}")
        return pd.DataFrame(columns=COLUMNS)

    def update_cache(self, frame: pd.DataFrame) -> pd.DataFrame:
        new = frame.assign(date=pd.to_datetime(frame["timestamp"]).dt.normalize(),
                           last_updated=pd.Timestamp.utcnow().tz_localize(None)).reindex(columns=COLUMNS)
        old = self.load_cache()
        combined = pd.concat([old, new], ignore_index=True) if len(old) else new
        combined["date"] = pd.to_datetime(combined["date"])
        combined = combined.drop_duplicates(["node_id", "date"], keep="last").sort_values(["node_id", "date"])
        combined.to_parquet(self.cache_path, index=False)
        return combined
