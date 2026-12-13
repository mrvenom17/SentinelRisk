"""
NASA POWER daily weather adapter (public, no authentication).

API: https://power.larc.nasa.gov/api/temporal/daily/point
Parameters: T2M (deg C), PRECTOTCORR (mm/day), WS2M (m/s).

- Values <= -900 (NASA's -999 fill for unavailable days) are masked to NaN.
- Responses are cached per (lat, lon, year) under data_sources.weather.cache_dir.
  Only complete past years are cached, so recent days are always refreshed.
- A failed request yields no rows for that node; the pipeline marks those
  node-days weather_status="MISSING". Nothing is ever fabricated.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import requests

logger = logging.getLogger(__name__)

NASA_URL = "https://power.larc.nasa.gov/api/temporal/daily/point"
PARAM_MAP = {"T2M": "temp_celsius", "PRECTOTCORR": "precipitation_mm", "WS2M": "wind_speed_ms"}
MISSING_SENTINEL = -900.0


def mask_sentinels(values: Dict[str, float]) -> Dict[str, float]:
    """NASA POWER uses -999 for missing data; map anything <= -900 to NaN."""
    out = {}
    for k, v in values.items():
        try:
            fv = float(v)
        except (TypeError, ValueError):
            fv = np.nan
        out[k] = np.nan if (np.isnan(fv) or fv <= MISSING_SENTINEL) else fv
    return out


class NASAWeatherAdapter:
    def __init__(self, cache_dir: Optional[str] = None, base_url: str = NASA_URL, timeout: int = 60):
        self.base_url = base_url
        self.timeout = timeout
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    # -- network (monkeypatched in tests) ---------------------------------
    def _request(self, lat: float, lon: float, start: date, end: date) -> Optional[dict]:
        params = {
            "parameters": ",".join(PARAM_MAP),
            "community": "RE",
            "longitude": lon,
            "latitude": lat,
            "start": start.strftime("%Y%m%d"),
            "end": end.strftime("%Y%m%d"),
            "format": "JSON",
        }
        for attempt in range(4):
            try:
                r = requests.get(self.base_url, params=params, timeout=self.timeout)
                r.raise_for_status()
                return r.json().get("properties", {}).get("parameter")
            except Exception as e:  # network / JSON / rate-limit errors -> retry, then missing data
                logger.warning(f"NASA POWER request failed for ({lat}, {lon}) {start}..{end} "
                               f"(attempt {attempt + 1}/4): {e}")
                time.sleep(2 ** attempt)
        return None

    def _year(self, lat: float, lon: float, year: int) -> Optional[pd.DataFrame]:
        today = date.today()
        start, end = date(year, 1, 1), min(date(year, 12, 31), today)
        cache = self.cache_dir / f"{lat:.4f}_{lon:.4f}_{year}.json" if self.cache_dir else None
        params = None
        if cache and cache.exists():
            params = json.loads(cache.read_text())
        if params is None:
            params = self._request(lat, lon, start, end)
            if params is None:
                return None
            if cache and year < today.year:
                cache.write_text(json.dumps(params))
        dates = sorted(params.get("T2M", {}).keys())
        rows = []
        for d in dates:
            vals = mask_sentinels({col: params.get(p, {}).get(d) for p, col in PARAM_MAP.items()})
            rows.append({"timestamp": pd.Timestamp(datetime.strptime(d, "%Y%m%d")), **vals})
        return pd.DataFrame(rows)

    def fetch(self, start_time: datetime, end_time: datetime, nodes: List[Dict]) -> pd.DataFrame:
        """Daily weather for each node in [start_time, end_time] (dates inclusive)."""
        start_d, end_d = pd.Timestamp(start_time).normalize(), pd.Timestamp(end_time).normalize()
        frames = []
        for node in nodes:
            parts = [self._year(float(node["lat"]), float(node["lon"]), y)
                     for y in range(start_d.year, end_d.year + 1)]
            parts = [p for p in parts if p is not None and len(p)]
            if not parts:
                continue
            df = pd.concat(parts, ignore_index=True)
            df = df[(df["timestamp"] >= start_d) & (df["timestamp"] <= end_d)].copy()
            df["node_id"] = node["node_id"]
            frames.append(df)
        if not frames:
            return pd.DataFrame(columns=["node_id", "timestamp"] + list(PARAM_MAP.values()))
        out = pd.concat(frames, ignore_index=True)
        out["timestamp"] = pd.to_datetime(out["timestamp"])
        return out.drop_duplicates(["node_id", "timestamp"])
