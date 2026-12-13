"""
IMF PortWatch adapter (public ArcGIS REST, no authentication).

Datasets (services9.arcgis.com/weJ1QsnbMYJlCHdG):
  Daily_Ports_Data        portid=portNNN      `portcalls` (daily port calls, all vessel types)
                                              `import` + `export` -> volume (estimated metric tonnes)
  Daily_Chokepoints_Data  portid=chokepointN  `n_total` (daily transits, all vessel types)
                                              `capacity` -> volume (transiting capacity, tonnes)

What PortWatch publishes: daily vessel *calls* (ports) and *transits* (chokepoints),
derived from satellite AIS, available from 2019-01-01 with roughly a one-week lag.
It does NOT publish departures, vessels-in-port or vessels-at-anchor; those stay
NaN for PortWatch rows (never estimated). `fetch` returns [timestamp, value, volume].

Caching: one parquet per (portwatch_id, year) under cache_dir. Past years are
cached permanently; the current year is refreshed after cache_ttl_hours.
"""

from __future__ import annotations

import logging
import time
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pandas as pd
import requests

logger = logging.getLogger(__name__)

BASE = "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services"
PORTS_LAYER = f"{BASE}/Daily_Ports_Data/FeatureServer/0/query"
CHOKEPOINTS_LAYER = f"{BASE}/Daily_Chokepoints_Data/FeatureServer/0/query"
FIRST_DATE = date(2019, 1, 1)
PAGE = 1000  # service maxRecordCount


CACHE_VERSION = "v2"  # v2 adds the volume column


def layer_for(portwatch_id: str):
    """(query URL, count field, volume fields) for a PortWatch id."""
    if portwatch_id.startswith("chokepoint"):
        return CHOKEPOINTS_LAYER, "n_total", ["capacity"]
    return PORTS_LAYER, "portcalls", ["import", "export"]


class PortWatchAdapter:
    def __init__(self, cache_dir: Optional[str] = None, cache_ttl_hours: float = 12, timeout: int = 60):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ttl_seconds = cache_ttl_hours * 3600
        self.timeout = timeout

    # -- network (monkeypatched in tests) ---------------------------------
    def _query(self, url: str, params: dict) -> Optional[dict]:
        for attempt in range(3):
            try:
                r = requests.get(url, params=params, timeout=self.timeout)
                r.raise_for_status()
                data = r.json()
                if "error" in data:
                    raise ValueError(data["error"])
                return data
            except Exception as e:
                logger.warning(f"PortWatch query failed (attempt {attempt + 1}): {e}")
                time.sleep(1.5 * (attempt + 1))
        return None

    def _fetch_year(self, portwatch_id: str, year: int) -> Optional[pd.DataFrame]:
        url, field, vol_fields = layer_for(portwatch_id)
        rows, offset = [], 0
        while True:
            data = self._query(url, {
                "where": f"portid='{portwatch_id}' AND date >= DATE '{year}-01-01' AND date <= DATE '{year}-12-31'",
                "outFields": ",".join(["date", field] + vol_fields),
                "orderByFields": "date",
                "resultOffset": offset,
                "resultRecordCount": PAGE,
                "f": "json",
            })
            if data is None:
                return None
            feats = data.get("features", [])
            rows += [f["attributes"] for f in feats]
            if len(feats) < PAGE and not data.get("exceededTransferLimit"):
                break
            offset += PAGE
        df = pd.DataFrame(rows, columns=["date", field] + vol_fields)
        df["timestamp"] = pd.to_datetime(df["date"], errors="coerce").dt.normalize()
        vols = df[vol_fields].apply(pd.to_numeric, errors="coerce")
        df["volume"] = vols.sum(axis=1, min_count=len(vol_fields))   # NaN unless every part is reported
        df = df.rename(columns={field: "value"})[["timestamp", "value", "volume"]]
        return df.dropna(subset=["timestamp"]).drop_duplicates("timestamp")

    def _year(self, portwatch_id: str, year: int) -> Optional[pd.DataFrame]:
        if year < FIRST_DATE.year:
            return pd.DataFrame(columns=["timestamp", "value", "volume"])
        cache = self.cache_dir / f"{portwatch_id}_{year}_{CACHE_VERSION}.parquet" if self.cache_dir else None
        if cache and cache.exists():
            fresh = year < date.today().year or (time.time() - cache.stat().st_mtime) < self.ttl_seconds
            if fresh:
                return pd.read_parquet(cache)
        df = self._fetch_year(portwatch_id, year)
        if df is not None and cache:
            df.to_parquet(cache, index=False)
        return df

    def fetch(self, portwatch_id: str, start: datetime, end: datetime) -> Optional[pd.DataFrame]:
        """Daily series [timestamp, value, volume] for the date range, or None if the API failed."""
        s, e = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
        parts = []
        for y in range(s.year, e.year + 1):
            part = self._year(portwatch_id, y)
            if part is None:
                return None
            parts.append(part)
        df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["timestamp", "value", "volume"])
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        for c in ("value", "volume"):
            df[c] = pd.to_numeric(df.get(c), errors="coerce")
        return df[(df["timestamp"] >= s) & (df["timestamp"] <= e)].reset_index(drop=True)
