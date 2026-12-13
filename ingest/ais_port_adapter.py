"""
Port activity telemetry per node-day.

Priority
  1. IMF PortWatch (open data): vessel_arrivals = daily port calls (ports) or
     daily transits (chokepoints); cargo_volume = import+export tonnes (ports) or
     transiting capacity (chokepoints). source="portwatch", confidence="HIGH",
     telemetry_status="PARTIAL" (PortWatch has no departures/in-port/anchor).
  2. Gap-fill, ONLY for the most recent `live_gapfill_days` days and ONLY when
     API keys are configured: MarineSIa (any of those days) then AISStream
     (today, UTC, only). They provide vessels_in_port / vessels_at_anchor.
  3. Otherwise the node-day is returned with NaN metrics,
     telemetry_confidence="MISSING", telemetry_status="MISSING".

No values are ever simulated, estimated from course angles, or copied across days.

Output contract "telemetry" (one row per node per calendar day in range).
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from adapters.ais_aggregator import PortAISCache
from ingest.portwatch_adapter import PortWatchAdapter
from pipeline.config import load_config, resolve
from pipeline.contracts import TELEMETRY_METRICS, validate

logger = logging.getLogger(__name__)


class AISPortAdapter:
    def __init__(self, config_path: Optional[str] = None,
                 portwatch: Optional[PortWatchAdapter] = None,
                 gapfill_cache: Optional[PortAISCache] = None):
        cfg = load_config(config_path).get("data_sources", {}).get("telemetry", {})
        self.portwatch = portwatch or PortWatchAdapter(
            cache_dir=str(resolve(cfg.get("cache_dir", "data/cache/portwatch"))),
            cache_ttl_hours=cfg.get("cache_ttl_hours", 12),
        )
        self.gapfill_days = int(cfg.get("live_gapfill_days", 3))
        self._gapfill_cache = gapfill_cache
        self.gapfill_enabled = bool(os.getenv("MARINESIA_API_KEY") or os.getenv("AISSTREAM_API_KEY"))

    @property
    def gapfill_cache(self) -> PortAISCache:
        if self._gapfill_cache is None:
            self._gapfill_cache = PortAISCache()
        return self._gapfill_cache

    def _gapfill(self, node: Dict, day: pd.Timestamp) -> Optional[Dict]:
        key = day.strftime("%Y-%m-%d")
        cached = self.gapfill_cache.get(node["node_id"], key)
        if cached:
            return cached
        summary = None
        if os.getenv("MARINESIA_API_KEY"):
            summary = PortAISCache.summarize(
                self.gapfill_cache.fetch_raw_ais(node["lat"], node["lon"], 15.0, day.to_pydatetime()),
                source="marinesia")
        if summary is None and os.getenv("AISSTREAM_API_KEY"):
            snap = self.gapfill_cache.fetch_aisstream_snapshot(node["lat"], node["lon"], 15.0, target_date=day.date())
            if snap and snap.get("ship_count", 0) > 0:
                summary = {"vessels_in_port": int(snap["ship_count"]), "vessels_at_anchor": None,
                           "confidence": "LOW", "source": "aisstream"}
        if summary:
            self.gapfill_cache.set(node["node_id"], key, summary)
        return summary

    def fetch(self, start_time: datetime, end_time: datetime, nodes: List[Dict]) -> pd.DataFrame:
        days = pd.date_range(pd.Timestamp(start_time).normalize(), pd.Timestamp(end_time).normalize(), freq="D")
        today = pd.Timestamp(datetime.now(timezone.utc).date())
        gapfill_from = today - pd.Timedelta(days=self.gapfill_days - 1)
        frames = []
        for node in nodes:
            df = pd.DataFrame({"node_id": node["node_id"], "timestamp": days})
            for m in TELEMETRY_METRICS:
                df[m] = np.nan
            df["telemetry_source"] = None
            df["telemetry_confidence"] = "MISSING"
            df["telemetry_status"] = "MISSING"

            pw_id = node.get("portwatch_id")
            series = self.portwatch.fetch(pw_id, days[0], days[-1]) if (pw_id and len(days)) else None
            if series is not None and len(series):
                ser = series.dropna(subset=["value"]).set_index("timestamp")
                s = ser["value"]
                hit = df["timestamp"].isin(s.index)
                df.loc[hit, "vessel_arrivals"] = df.loc[hit, "timestamp"].map(s).astype(float)
                if "volume" in ser.columns:
                    df.loc[hit, "cargo_volume"] = df.loc[hit, "timestamp"].map(ser["volume"]).astype(float)
                df.loc[hit, "telemetry_source"] = "portwatch"
                df.loc[hit, "telemetry_confidence"] = "HIGH"
                df.loc[hit, "telemetry_status"] = "PARTIAL"

            if self.gapfill_enabled:
                for i in df.index[(df["telemetry_status"] == "MISSING") & (df["timestamp"] >= gapfill_from)]:
                    summary = self._gapfill(node, df.at[i, "timestamp"])
                    if not summary:
                        continue
                    df.at[i, "vessels_in_port"] = summary.get("vessels_in_port")
                    anchor = summary.get("vessels_at_anchor")
                    df.at[i, "vessels_at_anchor"] = np.nan if anchor is None else anchor
                    df.at[i, "telemetry_source"] = summary["source"]
                    df.at[i, "telemetry_confidence"] = summary["confidence"]
                    df.at[i, "telemetry_status"] = "PARTIAL"
            frames.append(df)

        cols = ["node_id", "timestamp"] + TELEMETRY_METRICS + ["telemetry_source", "telemetry_confidence", "telemetry_status"]
        out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=cols)
        out["timestamp"] = pd.to_datetime(out["timestamp"])
        for m in TELEMETRY_METRICS:
            out[m] = pd.to_numeric(out[m], errors="coerce")
        return validate(out[cols], "telemetry")
