"""
Weather ingest: NASA POWER facts per node-day.

Output contract "weather": node_id, timestamp, temp_celsius, precipitation_mm,
wind_speed_ms, weather_source. Raw physical values only -- anomalies are
computed later against baselines (no *_anomaly copies).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Dict, List, Optional

import pandas as pd

from ingest.adapter import NASAWeatherAdapter
from pipeline.config import load_config, resolve
from pipeline.contracts import WEATHER_METRICS, validate

logger = logging.getLogger(__name__)


class WeatherIngest:
    def __init__(self, config_path: Optional[str] = None, adapter: Optional[NASAWeatherAdapter] = None):
        cfg = load_config(config_path).get("data_sources", {}).get("weather", {})
        self.adapter = adapter or NASAWeatherAdapter(cache_dir=str(resolve(cfg.get("cache_dir", "data/cache/nasa_power"))))

    def fetch_weather_data(self, start_time: datetime, end_time: datetime, nodes: List[Dict]) -> pd.DataFrame:
        raw = self.adapter.fetch(start_time, end_time, nodes)
        df = raw.reindex(columns=["node_id", "timestamp"] + WEATHER_METRICS).copy()
        df["timestamp"] = pd.to_datetime(df["timestamp"]).dt.normalize()
        for c in WEATHER_METRICS:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        df["weather_source"] = "nasa_power"
        return validate(df.reset_index(drop=True), "weather")
