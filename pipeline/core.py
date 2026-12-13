"""
SentinelRisk v1.0 shared pipeline.

`SentinelPipeline.run(start, end, node_ids)` is the single implementation of
ingest -> features -> OSINT gate -> OCI -> risk/regime -> posture -> reasoning.
main.py (live), backtesting/runner.py (backtest, ablation, calibration) and
final_level_evaluation.py all call it; only the data *sources* differ by mode:

  mode="live":     GDELT DOC API + live RSS feeds, strict OSINT gate
  mode="backtest": local GDELT/RSS archives, backtest OSINT gate rules

Keys: every stage is keyed by (node_id, timestamp=day). h3_cell is carried as an
attribute only, so co-located nodes (shared H3 cell) never collide.

Look-ahead: baselines use only rows strictly before `start`; drift/rolling
features use trailing windows only.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from decision.posture import RuleBasedPostureDecision
from features.anomaly_scores import AnomalyScorer
from features.drift_metrics import DriftDetector
from features.oci import OCICalculator
from features.operational_load import OperationalLoadCalculator
from ingest.ais_port_adapter import AISPortAdapter
from ingest.gdelt_adapter import GDELTAdapter, attribute_articles
from ingest.port_closure_adapter import PortClosureAdapter
from ingest.rss_archive import RSSArchiveReader
from ingest.rss_ingest import RSSIngest
from ingest.weather_ingest import WeatherIngest
from intelligence.regime_shift import RegimeShiftDetector
from intelligence.risk_flags import RiskFlagger
from intelligence.signal_fusion import SignalFusion
from osint.entity_matcher import EntityMatcher
from osint.gate import OSINTGate
from pipeline.config import load_config, resolve
from pipeline.contracts import TELEMETRY_METRICS, WEATHER_METRICS, empty, validate
from reasoning.confidence_engine import ConfidenceEngine
from reasoning.explanation_engine import ExplanationEngine
from spatial.watchlist import WatchlistManager
from temporal.baselines import BaselineComputer

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PipelineOptions:
    use_weather: bool = True
    use_telemetry: bool = True
    use_osint: bool = True
    use_validated_incidents: bool = True
    flow_suppression: bool = True   # OCI healthy-flow suppression AND posture "throughput_intact" rule
    oci_weights: Optional[Dict[str, float]] = field(default=None, hash=False, compare=False)


ABLATIONS: Dict[str, PipelineOptions] = {
    "weather_only": PipelineOptions(use_telemetry=False, use_osint=False),
    "osint_only": PipelineOptions(use_weather=False, use_telemetry=False),
    "oci_no_flow_suppression": PipelineOptions(flow_suppression=False),
    "full_v1": PipelineOptions(),
}


def _status(present: pd.Series, enabled: bool) -> pd.Series:
    if not enabled:
        return pd.Series("DISABLED", index=present.index)
    return np.where(present, "OK", "MISSING")


def run_lengths(flags: pd.Series, groups: pd.Series) -> pd.Series:
    """Consecutive True count ending at each row, per group (rows must be sorted by group, time)."""
    f = flags.fillna(False).astype(bool)
    breaks = (~f) | (groups != groups.shift())
    block = breaks.cumsum()
    return f.groupby(block).cumsum().astype(int)


class SentinelPipeline:
    def __init__(self, config_path: Optional[str] = None, watchlist_path: Optional[str] = None,
                 mode: str = "live", options: Optional[PipelineOptions] = None,
                 weather_ingest: Optional[WeatherIngest] = None,
                 telemetry_adapter: Optional[AISPortAdapter] = None):
        self.config_path = config_path
        self.cfg = load_config(config_path)
        self.mode = mode
        self.options = options or PipelineOptions()
        self.watchlist = WatchlistManager(watchlist_path, config_path)
        p = self.cfg.get("pipeline", {})
        self.history_days = int(p.get("history_days", 730))
        self.context_days = 30  # extra trailing days for persistence / lookback features
        self.weather_ingest = weather_ingest or WeatherIngest(config_path)
        self.telemetry = telemetry_adapter or AISPortAdapter(config_path)
        self.baselines = BaselineComputer(config_path)
        self.scorer = AnomalyScorer(config_path)
        self.drift = DriftDetector(config_path)
        self.opload = OperationalLoadCalculator(config_path)
        self.gate = OSINTGate(config_path, mode=mode)
        self.oci = OCICalculator(config_path, weights=self.options.oci_weights,
                                 flow_suppression_enabled=self.options.flow_suppression)
        self.risk = RiskFlagger(config_path)
        self.regime = RegimeShiftDetector(config_path)
        self.fusion = SignalFusion(config_path)
        self.decision = RuleBasedPostureDecision(config_path, throughput_suppression=self.options.flow_suppression)
        self.confidence = ConfidenceEngine(config_path)
        self.explainer = ExplanationEngine(config_path)
        oc = self.cfg.get("osint", {})
        self.matcher = EntityMatcher(self.watchlist.nodes, oc.get("allow_country_match", False),
                                     oc.get("maritime_terms", []))
        self.last_run: Dict[str, pd.DataFrame] = {}

    def with_options(self, options: PipelineOptions) -> "SentinelPipeline":
        """Same data adapters (and caches), different ablation options."""
        return SentinelPipeline(self.config_path, None, self.mode, options,
                                weather_ingest=self.weather_ingest, telemetry_adapter=self.telemetry)

    # ------------------------------------------------------------------ stages
    def build_daily(self, nodes: List[Dict], start: pd.Timestamp, end: pd.Timestamp,
                    weather: pd.DataFrame, telemetry: pd.DataFrame) -> pd.DataFrame:
        days = pd.date_range(start, end, freq="D")
        grid = pd.DataFrame([(n["node_id"], d) for n in nodes for d in days], columns=["node_id", "timestamp"])
        meta = pd.DataFrame([{"node_id": n["node_id"], "node_name": n["name"], "h3_cell": n["h3_cell"],
                              "lat": n["lat"], "lon": n["lon"], "infra_type": n["infra_type"],
                              "country": n.get("country")} for n in nodes])
        df = grid.merge(meta, on="node_id", how="left")
        df = df.merge(weather, on=["node_id", "timestamp"], how="left", validate="one_to_one")
        df = df.merge(telemetry, on=["node_id", "timestamp"], how="left", validate="one_to_one")
        for c in WEATHER_METRICS + TELEMETRY_METRICS:
            df[c] = pd.to_numeric(df.get(c), errors="coerce")
        df["weather_status"] = _status(df[WEATHER_METRICS].notna().any(axis=1), self.options.use_weather)
        if self.options.use_telemetry:
            df["telemetry_status"] = df["telemetry_status"].fillna("MISSING")
            df["telemetry_confidence"] = df["telemetry_confidence"].fillna("MISSING")
        else:
            df["telemetry_status"] = "DISABLED"
            df["telemetry_confidence"] = "MISSING"
        enabled = [s for s, on in (("weather_status", self.options.use_weather),
                                   ("telemetry_status", self.options.use_telemetry)) if on]
        if enabled:
            present = pd.concat([df[s].isin(["OK", "PARTIAL"]) for s in enabled], axis=1)
            df["data_status"] = np.where(present.all(axis=1), "OK", np.where(present.any(axis=1), "PARTIAL", "MISSING"))
        else:
            df["data_status"] = "OSINT_ONLY"
        return validate(df.sort_values(["node_id", "timestamp"]).reset_index(drop=True), "daily")

    def collect_osint(self, nodes: List[Dict], start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
        frames = []
        src = self.cfg.get("data_sources", {}).get("osint", {})
        oc = self.cfg.get("osint", {})
        alias_c, country_c, rss_c = oc.get("alias_confidence", 0.4), oc.get("country_confidence", 0.25), oc.get("rss_confidence", 0.6)
        city_c = oc.get("city_confidence", 0.3)
        node_ids = {n["node_id"] for n in nodes}
        if src.get("gdelt", True):
            g = GDELTAdapter(use_archive=(self.mode == "backtest"), archive_dir=str(resolve("data/gdelt_archive")))
            frames.append(g.fetch_disruption_events(start, end, nodes, self.matcher, alias_c, country_c, city_c))
        if src.get("rss", True):
            arts = (RSSArchiveReader(str(resolve("data/rss_archive"))).query(start, end) if self.mode == "backtest"
                    else RSSIngest().fetch(start, end))
            if len(arts):
                arts = arts.assign(domain=arts["source"].astype(str).str.replace("^rss:", "", regex=True))
                frames.append(attribute_articles(arts, self.matcher, "rss", rss_c, country_c, city_c))
        if self.options.use_validated_incidents and src.get("validated_incidents", True):
            frames.append(PortClosureAdapter(src.get("validated_incidents_path", "validated_incidents.csv"),
                                             oc.get("validated_confidence", 0.9)).fetch(start, end, nodes))
        frames = [f for f in frames if len(f)]
        if not frames:
            return empty("osint_raw")
        df = pd.concat(frames, ignore_index=True)
        df = df[df["node_id"].isin(node_ids)]
        df["timestamp"] = pd.to_datetime(df["timestamp"]).dt.normalize()
        return validate(df.reset_index(drop=True), "osint_raw")

    # ------------------------------------------------------------------ run
    def run(self, start: datetime, end: datetime, node_ids: Optional[List[str]] = None,
            event_type: Optional[str] = None) -> pd.DataFrame:
        start, end = pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize()
        if end < start:
            raise ValueError("end must be >= start")
        nodes = self.watchlist.node_records(node_ids)
        hist_start = start - pd.Timedelta(days=self.history_days)
        ctx_start = start - pd.Timedelta(days=self.context_days)

        weather = (self.weather_ingest.fetch_weather_data(hist_start, end, nodes) if self.options.use_weather
                   else empty("weather"))
        telemetry = (self.telemetry.fetch(hist_start, end, nodes) if self.options.use_telemetry
                     else empty("telemetry"))
        daily = self.build_daily(nodes, hist_start, end, weather.drop(columns=["weather_source"]), telemetry)

        history = daily[daily["timestamp"] < start]
        baselines = self.baselines.compute_baselines(history, cutoff=start)
        anomaly_baselines = self.baselines.compute_baselines(self.scorer.transform(history), cutoff=start)
        anomalies = self.scorer.compute_anomaly_scores(daily, anomaly_baselines)
        drift = self.drift.detect_drift(daily)
        opload = self.opload.compute_all_metrics(daily, baselines)

        keep = lambda d: d[(d["timestamp"] >= ctx_start) & (d["timestamp"] <= end)].reset_index(drop=True)
        ctx = keep(daily).merge(keep(anomalies), on=["node_id", "timestamp"], how="left", validate="one_to_one") \
                         .merge(keep(opload), on=["node_id", "timestamp"], how="left", validate="one_to_one")

        gate_start = start - pd.Timedelta(days=int(self.gate.persistence_window) + 1)
        osint = self.collect_osint(nodes, gate_start, end) if self.options.use_osint else empty("osint_raw")
        gated = self.gate.gate_osint_signals(osint, ctx, {n["node_id"]: n["h3_cell"] for n in nodes}, event_type)

        risk = self.risk.flag_risks(keep(anomalies))
        regime = self.regime.detect_regime_shifts(keep(drift), keep(anomalies))
        oci = self.oci.compute_oci(ctx, gated)

        frame = ctx.merge(oci.drop(columns=["flow_index", "has_flow_data"]), on=["node_id", "timestamp"],
                          how="left", validate="one_to_one") \
                   .merge(risk, on=["node_id", "timestamp"], how="left", validate="one_to_one") \
                   .merge(regime, on=["node_id", "timestamp"], how="left", validate="one_to_one")
        g = gated[["node_id", "timestamp", "confidence", "has_validated_incident", "source_count"]].rename(
            columns={"confidence": "osint_confidence", "source_count": "osint_source_count"})
        frame = frame.merge(g, on=["node_id", "timestamp"], how="left", validate="one_to_one")
        frame["disruption_confirmed"] = frame["osint_confidence"].notna()
        frame["has_validated_incident"] = frame["has_validated_incident"].astype("boolean").fillna(False).astype(bool)
        frame = frame.sort_values(["node_id", "timestamp"]).reset_index(drop=True)

        adverse = frame["risk_flag"].fillna(False).astype(bool) | frame["disruption_confirmed"]
        frame["persistence_days"] = run_lengths(adverse, frame["node_id"])
        frame["risk_type"] = self.fusion.fuse_signals(frame)
        frame["anomaly_flags"] = [[True] * len(d) for d in frame["signal_details"]]
        frame["anomaly_scores"] = [[x["adverse_z"] for x in d] for d in frame["signal_details"]]

        frame = self.decision.compute_postures_batch(frame)
        frame = self.confidence.compute_confidence(frame)
        frame = self.explainer.annotate(frame)

        out = frame[(frame["timestamp"] >= start) & (frame["timestamp"] <= end)].reset_index(drop=True)
        self.last_run = {"daily": daily, "baselines": baselines, "anomaly_baselines": anomaly_baselines, "anomalies": anomalies, "drift": drift,
                         "operational_load": opload, "osint_raw": osint, "osint_gated": gated,
                         "risk_flags": risk, "regime": regime, "oci": oci, "frame": out}
        return validate(out, "postures")
