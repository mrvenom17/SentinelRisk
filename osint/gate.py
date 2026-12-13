"""
OSINT gate: only confirmed disruption signals reach the OCI.

For each (node_id, date) group of attributed OSINT rows:

  has_validated_incident = any source in VALIDATED_SOURCES
  source_count           = independent sources for the node within the trailing
                           `source_window_hours` (48h: this day and the previous one). Headlines in
                           the window are clustered into stories (osint/dedup.py: token Jaccard >=
                           dedup_title_jaccard); each story counts at most once, credited to its
                           earliest outlet (gdelt:<domain>, rss:<feed>), and an outlet counts once.
                           raw_source_count / story_clusters keep the pre-dedup detail for audit.
  persistence_days       = distinct dates with any row for the node in
                           [date - (persistence_window_days - 1), date]

  Pass conditions (mode-specific, from config `osint_gate`):
    1. has_validated_incident OR source_count >= min_sources
       GDELT-only evidence (every source is gdelt:<domain>) needs >= gdelt_min_domains (3)
       distinct outlets within the 48h window.
    2. has_validated_incident OR persistence_days >= min_persistence_days
    3. if cross-signal required (and not validated): weather OR telemetry confirmation
       that node-day (event_type overrides: WEATHER/CONGESTION -> not required, STRIKE -> required)
    4. confidence >= confidence_threshold (validated notices still need persistence
       or a cross-signal to reach it: single day + no cross = 0.583 < 0.6)

  confidence = w_source * source_score + w_persistence * persistence_score + w_cross * cross_score
      source_score      = 1.0 if validated else min(source_count / full_source_count, 1)
      persistence_score = min(persistence_days / persistence_window_days, 1)
      cross_score       = 1.0 if weather or telemetry actually confirmed else 0.0
                          (no free bonus when cross-signal is not required)
  emitted iff confidence >= confidence_threshold.

Weather confirmation: wind_speed_ms > weather_confirm_wind_ms or precipitation_mm > weather_confirm_precip_mm.
Telemetry confirmation: flow_index < flow_threshold_low (when flow data exists) or
                        load_index < telemetry_confirm_load_index (port activity collapse).

Output contract "osint_gated": one row per confirmed (node_id, day), carrying node_id AND h3_cell.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from osint.dedup import cluster_stories, independent_sources
from pipeline.config import load_config
from pipeline.contracts import empty, validate

logger = logging.getLogger(__name__)

VALIDATED_SOURCES = ["port_closure", "port_closure_notice", "validated_incident", "closure"]


class OSINTGate:
    def __init__(self, config_path: Optional[str] = None, mode: str = "live"):
        cfg = load_config(config_path)
        g = cfg.get("osint_gate", {})
        self.mode = mode.lower()
        if self.mode not in ("live", "backtest"):
            raise ValueError(f"mode must be 'live' or 'backtest', got {mode}")
        sfx = "_backtest" if self.mode == "backtest" else ""
        self.min_sources = int(g.get(f"min_sources{sfx}", 2 if not sfx else 1))
        self.min_persistence_days = int(g.get(f"min_persistence_days{sfx}", 2 if not sfx else 1))
        self.require_cross_signal = bool(g.get(f"require_cross_signal{sfx}", not sfx))
        self.persistence_window = int(g.get("persistence_window_days", 3))
        self.full_source_count = float(g.get("full_source_count", 2))
        self.threshold = float(g.get("confidence_threshold", 0.6))
        self.source_window_days = max(1, int(round(float(g.get("source_window_hours", 48)) / 24)))
        self.gdelt_min_domains = int(g.get("gdelt_min_domains", 3))
        self.dedup_jaccard = float(g.get("dedup_title_jaccard", 0.75))
        w = g.get("confidence_weights", {})
        self.w_source, self.w_persist, self.w_cross = (float(w.get("source", 0.5)),
                                                       float(w.get("persistence", 0.25)),
                                                       float(w.get("cross_signal", 0.25)))
        self.wind_confirm = float(g.get("weather_confirm_wind_ms", 20.0))
        self.precip_confirm = float(g.get("weather_confirm_precip_mm", 50.0))
        self.load_confirm = float(g.get("telemetry_confirm_load_index", 0.5))
        self.flow_low = float(cfg.get("operational_load", {}).get("flow_threshold_low", 0.75))

    def compute_confidence(self, source_count: int, persistence_days: int, cross_confirmed: bool,
                           validated: bool = False) -> float:
        source_score = 1.0 if validated else min(source_count / self.full_source_count, 1.0)
        persistence_score = min(persistence_days / self.persistence_window, 1.0)
        cross_score = 1.0 if cross_confirmed else 0.0
        return float(min(self.w_source * source_score + self.w_persist * persistence_score
                         + self.w_cross * cross_score, 1.0))

    def _cross_required(self, event_type: Optional[str]) -> bool:
        et = (event_type or "").upper()
        if et in ("WEATHER", "CONGESTION"):
            return False
        if et == "STRIKE":
            return True
        return self.require_cross_signal

    def gate_osint_signals(self, osint_df: pd.DataFrame, context_df: Optional[pd.DataFrame] = None,
                           node_h3: Optional[Dict[str, str]] = None,
                           event_type: Optional[str] = None) -> pd.DataFrame:
        """
        osint_df:   contract "osint_raw"
        context_df: node-day frame with node_id, timestamp and any of
                    wind_speed_ms, precipitation_mm, flow_index, has_flow_data, load_index
        node_h3:    node_id -> h3_cell
        """
        validate(osint_df, "osint_raw")
        if osint_df.empty:
            return empty("osint_gated")
        node_h3 = node_h3 or {}
        df = osint_df.copy()
        df["date"] = pd.to_datetime(df["timestamp"]).dt.normalize()

        ctx = {}
        if context_df is not None and len(context_df):
            c = context_df.copy()
            c["date"] = pd.to_datetime(c["timestamp"]).dt.normalize()
            ctx = {(r["node_id"], r["date"]): r for r in c.to_dict("records")}

        dates_by_node = df.groupby("node_id")["date"].apply(lambda s: set(s)).to_dict()
        cross_required = self._cross_required(event_type)
        out = []
        rows_by_node = {n: g for n, g in df.groupby("node_id")}
        for (node_id, day), grp in df.groupby(["node_id", "date"]):
            nd = rows_by_node[node_id]
            win = nd[(nd["date"] <= day) & (nd["date"] > day - pd.Timedelta(days=self.source_window_days))]
            clusters = cluster_stories([{"title": r.title, "source": r.source, "timestamp": r.timestamp}
                                        for r in win.itertuples(index=False)], self.dedup_jaccard)
            raw_sources = sorted(win["source"].astype(str).unique())
            sources = independent_sources(clusters)
            validated = bool(grp["source"].astype(str).str.lower().isin(VALIDATED_SOURCES).any())
            source_count = len(sources)
            gdelt_only = all(src.startswith("gdelt:") for src in raw_sources)
            if not validated and gdelt_only and source_count < self.gdelt_min_domains:
                continue
            window = {day - pd.Timedelta(days=k) for k in range(self.persistence_window)}
            persistence_days = len(window & dates_by_node[node_id])

            if not validated and source_count < self.min_sources:
                continue
            if not validated and persistence_days < self.min_persistence_days:
                continue

            r = ctx.get((node_id, day), {})
            wind, precip = r.get("wind_speed_ms", np.nan), r.get("precipitation_mm", np.nan)
            has_weather = bool((pd.notna(wind) and wind > self.wind_confirm) or
                               (pd.notna(precip) and precip > self.precip_confirm))
            flow, load = r.get("flow_index", np.nan), r.get("load_index", np.nan)
            has_flow = bool(r.get("has_flow_data", False)) and pd.notna(flow)
            has_telemetry = bool((has_flow and flow < self.flow_low) or (pd.notna(load) and load < self.load_confirm))
            cross = has_weather or has_telemetry
            if cross_required and not cross and not validated:
                continue

            conf = self.compute_confidence(source_count, persistence_days, cross, validated)
            if conf < self.threshold:
                continue
            out.append({
                "node_id": node_id,
                "h3_cell": node_h3.get(node_id),
                "timestamp": day,
                "date": day.date(),
                "disruption_confirmed": True,
                "confidence": conf,
                "source_count": source_count,
                "raw_source_count": len(raw_sources),
                "story_clusters": [{"title": c["title"], "earliest": pd.Timestamp(c["earliest"]).isoformat(),
                                    "size": c["size"], "sources": c["sources"]} for c in clusters],
                "persistence_days": persistence_days,
                "has_weather_confirmation": has_weather,
                "has_telemetry_confirmation": has_telemetry,
                "has_validated_incident": validated,
                "sources": sources,
                "gated_at": datetime.utcnow(),
            })
        if not out:
            return empty("osint_gated")
        res = pd.DataFrame(out)
        res["timestamp"] = pd.to_datetime(res["timestamp"])
        return validate(res, "osint_gated")
