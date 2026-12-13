"""
Port-level AIS gap-fill cache (MarineSIa / AISStream).

v1.0 rules
- No synthetic data: there is no random/simulated fallback anywhere. If no
  provider returns data the caller records the node-day as MISSING.
- Only aggregated per-port-day summaries are cached, never raw positions.
- Legacy cache files produced by the old simulated fallback (source ==
  "simulated") are purged when the cache is opened.
- `source` and `confidence` are set once by `summarize()` / the provider and
  are never overwritten afterwards.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

logger = logging.getLogger(__name__)

FAKE_SOURCES = {"simulated", "synthetic", "example"}


class PortAISCache:
    CACHE_DIR = "data/ais_cache"

    def __init__(self, cache_dir: Optional[str] = None):
        self.CACHE_DIR = cache_dir or self.CACHE_DIR
        os.makedirs(self.CACHE_DIR, exist_ok=True)
        self.purge_fake_records()

    def _path(self, port_id: str, date: str) -> Path:
        return Path(self.CACHE_DIR) / f"{hashlib.md5(f'{port_id}_{date}'.encode()).hexdigest()}.json"

    def purge_fake_records(self) -> int:
        """Delete cached summaries that were produced by the removed simulated fallback."""
        removed = 0
        for f in Path(self.CACHE_DIR).glob("*.json"):
            try:
                data = json.loads(f.read_text())
            except Exception:
                continue
            if str(data.get("source", "")).lower() in FAKE_SOURCES:
                f.unlink()
                removed += 1
        if removed:
            logger.warning(f"Purged {removed} simulated AIS cache records from {self.CACHE_DIR}")
        return removed

    def get(self, port_id: str, date: str) -> Optional[Dict]:
        path = self._path(port_id, date)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text())
        except Exception as e:
            logger.warning(f"Failed to read AIS cache for {port_id} on {date}: {e}")
            return None
        return None if str(data.get("source", "")).lower() in FAKE_SOURCES else data

    def set(self, port_id: str, date: str, summary: Dict):
        if str(summary.get("source", "")).lower() in FAKE_SOURCES:
            raise ValueError("refusing to cache synthetic AIS data")
        self._path(port_id, date).write_text(json.dumps({**summary, "port_id": port_id, "date": date}, default=str))

    # -- providers --------------------------------------------------------
    def fetch_raw_ais(self, lat: float, lon: float, radius_km: float, target_date: datetime) -> List[Dict]:
        """MarineSIa positions for a port-day ([] if no key, no data or error)."""
        try:
            from ingest.marinesia_adapter import MarineSIaAdapter
            positions = MarineSIaAdapter().fetch_for_port_day(lat, lon, target_date, radius_km)
            return list(positions or [])
        except Exception as e:
            logger.warning(f"MarineSIa fetch failed: {e}")
            return []

    def fetch_aisstream_snapshot(self, lat: float, lon: float, radius_km: float = 15.0,
                                 target_date: Optional[datetime] = None) -> Optional[Dict]:
        """AISStream snapshot summary; None for historical dates, missing key or no data."""
        try:
            from ingest.aisstream_adapter import AISStreamAdapter
            adapter = AISStreamAdapter()
            snapshot = adapter.fetch_snapshot(lat, lon, radius_km, duration_sec=180, target_date=target_date)
            return adapter.aggregate_snapshot(snapshot) if snapshot else None
        except Exception as e:
            logger.warning(f"AISStream fetch failed: {e}")
            return None

    @staticmethod
    def summarize(raw_ais_records: List[Dict], source: str = "marinesia") -> Optional[Dict]:
        """
        Aggregate raw positions to port-day counts. Returns None for no records.

        - vessels_in_port   = number of distinct records (vessels) in the AOI
        - vessels_at_anchor = vessels with speed < 0.5 kn (only if speed is reported)
        Arrivals/departures are NOT inferred from course angles (that heuristic was
        removed in v1.0); they remain NaN.
        """
        if not raw_ais_records:
            return None
        df = pd.DataFrame(raw_ais_records)
        has_speed = "speed" in df.columns
        anchored = int((pd.to_numeric(df["speed"], errors="coerce") < 0.5).sum()) if has_speed else None
        return {
            "vessels_in_port": int(len(df)),
            "vessels_at_anchor": anchored,
            "confidence": "HIGH" if has_speed else "LOW",
            "source": source,
        }
