"""
SentinelGrid Main Execution Module - OPTIMIZED
Fixed: Memory explosion (OOM) and Cartesian Join issues.
"""

import sys
import logging
from pathlib import Path
from datetime import datetime, timedelta
import yaml
import pandas as pd

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    # Try multiple locations for .env file
    env_paths = [
        Path.cwd() / '.env',  # Current directory
        Path(__file__).parent / '.env',  # Project root
        Path.home() / '.env',  # Home directory
    ]
    for env_path in env_paths:
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False)
            break
except ImportError:
    # python-dotenv not installed, skip .env loading
    pass

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('sentinelgrid.log'),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# Import SentinelGrid components
from ingest.weather_ingest import WeatherIngest
from ingest.trade_ingest import TradeIngest
from ingest.social_ingest import SocialIngest
from ingest.finance_ingest import FinanceIngest
from ingest.ais_port_adapter import AISPortAdapter
from spatial.h3_index import H3Indexer
from spatial.spatial_aggregate import SpatialAggregator
from temporal.windowing import TemporalWindowing
from temporal.baselines import BaselineComputer
from features.anomaly_scores import AnomalyScorer
from features.drift_metrics import DriftDetector
from features.operational_load import OperationalLoadCalculator
from features.oci import OCICalculator
from data.cache.port_daily import PortDailyCache
from osint.gate import OSINTGate
from decision.posture import RuleBasedPostureDecision
from intelligence.risk_flags import RiskFlagger
from intelligence.regime_shift import RegimeShiftDetector
from intelligence.signal_fusion import SignalFusion
from reasoning.explanation_engine import ExplanationEngine
from reasoning.confidence_engine import ConfidenceEngine
from output.brief_generator import BriefGenerator
from output.report_export import ReportExporter

class SentinelGrid:
    def __init__(self, config_path: str = "config/settings.yaml"):
        self.config_path = config_path
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        logger.info("Initializing SentinelGrid components...")
        self.weather_ingest = WeatherIngest(config_path)
        self.trade_ingest = TradeIngest(config_path)
        self.social_ingest = SocialIngest(config_path)
        self.finance_ingest = FinanceIngest(config_path)
        self.ais_adapter = AISPortAdapter()  # Operational load signals
        # LEVEL-4: Initialize with watchlist
        self.h3_indexer = H3Indexer(config_path, "config/regions.yaml", "config/watchlist.yaml")
        self.spatial_aggregator = SpatialAggregator()
        self.temporal_windowing = TemporalWindowing(config_path)
        self.baseline_computer = BaselineComputer(config_path)
        self.anomaly_scorer = AnomalyScorer(config_path)
        self.drift_detector = DriftDetector(config_path)
        self.operational_load_calculator = OperationalLoadCalculator(config_path)  # New
        self.oci_calculator = OCICalculator(config_path)  # OCI computation
        self.port_daily_cache = PortDailyCache()  # Level-4: Port-day aggregation cache
        self.osint_gate = OSINTGate(config_path)  # Level-4: OSINT gating
        self.decision_layer = RuleBasedPostureDecision(config_path)  # Level-4: Rule-based decisions
        self.risk_flagger = RiskFlagger(config_path)
        self.regime_shift_detector = RegimeShiftDetector(config_path)
        self.signal_fusion = SignalFusion(config_path)
        self.explanation_engine = ExplanationEngine(config_path)
        self.confidence_engine = ConfidenceEngine(config_path)
        self.brief_generator = BriefGenerator(config_path)
        self.report_exporter = ReportExporter(config_path)
        logger.info("SentinelGrid initialized successfully")

    def run_pipeline(self, start_date: datetime, end_date: datetime, region_bounds: dict = None):
        logger.info(f"Starting SentinelGrid pipeline: {start_date} to {end_date}")
        
        # Get watchlist nodes
        watchlist_nodes = None
        if hasattr(self.h3_indexer, 'watchlist_manager') and self.h3_indexer.watchlist_manager:
            watchlist_df = self.h3_indexer.watchlist_manager.get_watchlist_nodes()
            watchlist_nodes = watchlist_df.to_dict('records')
        
        # LEVEL-4: Aggregate all data sources to port-day cache
        logger.info("Level-4: Aggregating data to port-day cache...")
        
        # 1-3: Data Preparation
        raw_data = self._ingest_data(start_date, end_date, region_bounds)
        indexed_data = self.h3_indexer.add_h3_index(raw_data)
        aggregated_data = self._spatial_aggregate(indexed_data)
        
        # Ingest AIS/Port activity data
        ais_data = self.ais_adapter.fetch(start_date, end_date, region_bounds, watchlist_nodes)
        if not ais_data.empty:
            ais_data = self.h3_indexer.add_h3_index(ais_data)
        
        # Create h3_cell to node_id mapping from watchlist
        h3_to_node = {}
        if watchlist_nodes:
            watchlist_df = pd.DataFrame(watchlist_nodes)
            if 'h3_cell' in watchlist_df.columns and 'node_id' in watchlist_df.columns:
                h3_to_node = dict(zip(watchlist_df['h3_cell'], watchlist_df['node_id']))
        
        # Aggregate to port-day cache
        # Map h3_cell to node_id for weather data (from spatial aggregation)
        weather_data_for_cache = aggregated_data.copy()
        if 'h3_cell' in weather_data_for_cache.columns and 'node_id' not in weather_data_for_cache.columns:
            if h3_to_node:
                weather_data_for_cache['node_id'] = weather_data_for_cache['h3_cell'].map(h3_to_node)
                # Drop rows where h3_cell doesn't map to a node_id
                weather_data_for_cache = weather_data_for_cache[weather_data_for_cache['node_id'].notna()]
        
        # Aggregate AIS data
        if not ais_data.empty:
            # Ensure node_id exists in ais_data
            if 'h3_cell' in ais_data.columns and 'node_id' not in ais_data.columns:
                if h3_to_node:
                    ais_data['node_id'] = ais_data['h3_cell'].map(h3_to_node)
                    ais_data = ais_data[ais_data['node_id'].notna()]
            
            if 'node_id' in ais_data.columns:
                ais_aggregated = self.port_daily_cache.aggregate_ais_data(ais_data, 'node_id', 'timestamp')
            else:
                ais_aggregated = pd.DataFrame()
        else:
            ais_aggregated = pd.DataFrame()
        
        # Aggregate weather data
        if not weather_data_for_cache.empty and 'node_id' in weather_data_for_cache.columns:
            weather_aggregated = self.port_daily_cache.aggregate_weather_data(weather_data_for_cache, 'node_id', 'timestamp')
        else:
            weather_aggregated = pd.DataFrame()
        
        # Get OSINT data (GDELT + RSS + port closures)
        # CRITICAL: All OSINT flows through osint_gating.py before OCI
        all_osint_data = []
        
        # 1. GDELT (first media signal, confidence 0.4)
        # Use API for live operations (archive is for backtesting only)
        from ingest.gdelt_adapter import GDELTAdapter
        gdelt_adapter = GDELTAdapter(use_archive=False)  # Live operations use API
        gdelt_data = gdelt_adapter.fetch_disruption_events(start_date, end_date, watchlist_nodes)
        if not gdelt_data.empty:
            all_osint_data.append(gdelt_data)
        
        # 2. RSS feeds (port authority sources, confidence 0.6)
        from ingest.rss_ingest import RSSIngest
        rss_ingest = RSSIngest()
        rss_data = rss_ingest.fetch()
        if not rss_data.empty:
            # Map RSS articles to watchlist nodes (by title keywords or assign to all)
            # osint_gating will filter by multi-source confirmation
            rss_with_nodes = []
            for _, article in rss_data.iterrows():
                for node in watchlist_nodes:
                    rss_with_nodes.append({
                        'timestamp': article['timestamp'],
                        'lat': node['lat'],
                        'lon': node['lon'],
                        'node_id': node.get('node_id'),
                        'title': article['title'],
                        'source': article['source'],
                        'confidence': article['confidence']
                    })
            if rss_with_nodes:
                rss_df = pd.DataFrame(rss_with_nodes)
                all_osint_data.append(rss_df)
        
        # 3. Port closure notices (validated incidents)
        from ingest.port_closure_adapter import PortClosureAdapter
        port_closure_adapter = PortClosureAdapter("validated_incidents.csv")
        closure_data = port_closure_adapter.fetch(start_date, end_date, region_bounds, watchlist_nodes)
        if not closure_data.empty:
            all_osint_data.append(closure_data)
        
        # Combine all OSINT sources
        if all_osint_data:
            combined_osint = pd.concat(all_osint_data, ignore_index=True)
            combined_osint = self.h3_indexer.add_h3_index(combined_osint)
            # Map h3_cell to node_id
            if 'h3_cell' in combined_osint.columns and 'node_id' not in combined_osint.columns:
                if h3_to_node:
                    combined_osint['node_id'] = combined_osint['h3_cell'].map(h3_to_node)
                    combined_osint = combined_osint[combined_osint['node_id'].notna()]
            
            if 'node_id' in combined_osint.columns:
                osint_aggregated = self.port_daily_cache.aggregate_osint_data(combined_osint, 'node_id', 'timestamp')
            else:
                osint_aggregated = pd.DataFrame()
        else:
            osint_aggregated = pd.DataFrame()
            combined_osint = pd.DataFrame()
        
        # Merge aggregations
        port_daily_records = self.port_daily_cache.merge_aggregations(
            ais_aggregated, weather_aggregated, osint_aggregated
        )
        
        # Update cache
        if not port_daily_records.empty:
            self.port_daily_cache.update_cache(port_daily_records)
        
        # 4-5: Temporal & Baseline
        if aggregated_data.empty or 'h3_cell' not in aggregated_data.columns:
            logger.warning("No aggregated data available, skipping temporal analysis and feature engineering")
            windowed_data = pd.DataFrame()
            baselines = pd.DataFrame()
            anomaly_scores = pd.DataFrame()
            drift_data = pd.DataFrame()
        else:
            windowed_data = self.temporal_windowing.create_windows(aggregated_data)
            baselines = self._compute_baselines(aggregated_data)
            
            # 6-7: Feature Engineering
            anomaly_scores = self.anomaly_scorer.compute_anomaly_scores(aggregated_data, baselines)
            drift_data = self.drift_detector.detect_drift(windowed_data)
        
        # Compute operational load metrics
        if not ais_data.empty and not baselines.empty and 'h3_cell' in baselines.columns:
            operational_load_data = self.operational_load_calculator.compute_all_metrics(
                ais_data, baselines
            )
        else:
            operational_load_data = pd.DataFrame()
            if not ais_data.empty:
                logger.warning("Skipping operational load metrics: baselines not available")
        
        # LEVEL-4: OSINT Gating (before OCI computation)
        # CRITICAL: GDELT + RSS flow through osint_gating.py → OCI
        logger.info("Level-4: Applying OSINT gating...")
        if not combined_osint.empty:
            # Use the comprehensive OSINT gate from osint/gate.py
            # combined_osint has 'node_id' column, so we need to map it to 'port_id' for the gate
            osint_for_gate = combined_osint.copy()
            if 'node_id' in osint_for_gate.columns and 'port_id' not in osint_for_gate.columns:
                osint_for_gate['port_id'] = osint_for_gate['node_id']
            
            # Prepare weather and AIS data for cross-signal confirmation
            # aggregated_data has 'h3_cell' or 'node_id', not 'port_id'
            # Map node_id to port_id if needed for matching
            weather_for_gate = None
            if not aggregated_data.empty:
                weather_for_gate = aggregated_data.copy()
                # If weather has node_id but not port_id, add port_id
                if 'node_id' in weather_for_gate.columns and 'port_id' not in weather_for_gate.columns:
                    weather_for_gate['port_id'] = weather_for_gate['node_id']
            
            ais_for_gate = None
            if not ais_data.empty:
                ais_for_gate = ais_data.copy()
                # If AIS has node_id but not port_id, add port_id
                if 'node_id' in ais_for_gate.columns and 'port_id' not in ais_for_gate.columns:
                    ais_for_gate['port_id'] = ais_for_gate['node_id']
            
            gated_osint = self.osint_gate.gate_osint_signals(
                osint_for_gate, weather_for_gate, ais_for_gate, 'port_id', 'timestamp'
            )
            # Use gated OSINT as disruption data
            disruption_data = gated_osint if not gated_osint.empty else None
        else:
            disruption_data = None
        
        # 6b: Compute OCI with operational load data
        if not aggregated_data.empty and 'h3_cell' in aggregated_data.columns:
            oci_df = self.oci_calculator.compute_oci(
                aggregated_data,
                disruption_data=disruption_data,
                operational_load_data=operational_load_data if not operational_load_data.empty else None
            )
        else:
            oci_df = pd.DataFrame()
            logger.warning("Skipping OCI computation: aggregated_data not available")
        
        # 8-10: Intelligence Layer (The "Gating" Phase)
        if anomaly_scores.empty or drift_data.empty:
            logger.warning("No anomaly scores or drift data available, creating empty fused DataFrame")
            fused = pd.DataFrame()
        else:
            risk_flags = self.risk_flagger.flag_risks(anomaly_scores, drift_data)
            regime_shifts = self.regime_shift_detector.detect_regime_shifts(drift_data, anomaly_scores)
            
            # Step 10: Signal Fusion
            fused = self.signal_fusion.fuse_signals(risk_flags, regime_shifts)
            # Apply regime classification only to the fused set
            fused = self.regime_shift_detector.classify_regime_type(fused, risk_flags)
        
        # Merge OCI and operational load metrics into fused data
        if not fused.empty:
            if not oci_df.empty and 'h3_cell' in oci_df.columns and 'oci' in oci_df.columns:
                fused = pd.merge(
                    fused,
                    oci_df[['h3_cell', 'timestamp', 'oci']],
                    on=['h3_cell', 'timestamp'],
                    how='left'
                )
                fused['oci'] = fused['oci'].fillna(0.5)  # Default to neutral
            else:
                fused['oci'] = 0.5  # Default to neutral if OCI not available
        
        # Merge operational load metrics
        if not fused.empty:
            if not operational_load_data.empty and 'h3_cell' in operational_load_data.columns:
                fused = pd.merge(
                    fused,
                    operational_load_data[['h3_cell', 'timestamp', 'load_index', 'flow_index', 'wait_pressure']],
                    on=['h3_cell', 'timestamp'],
                    how='left'
                )
                # Fill missing values with defaults
                fused['load_index'] = fused['load_index'].fillna(1.0)
                fused['flow_index'] = fused['flow_index'].fillna(1.0)
                fused['wait_pressure'] = fused['wait_pressure'].fillna(0.0)
            else:
                fused['load_index'] = 1.0
                fused['flow_index'] = 1.0
                fused['wait_pressure'] = 0.0
        
        # LEVEL-4: Rule-based decision layer (decoupled from anomaly detection)
        logger.info("Level-4: Computing postures using rule-based decision layer...")
        
        if fused.empty or 'h3_cell' not in fused.columns:
            logger.warning("No fused data available for posture computation")
            fused['posture'] = 'NORMAL'
            fused['posture_reasoning'] = {}
        else:
            # Prepare data for decision layer
            decision_records = fused.copy()
            decision_records['anomaly_flags'] = decision_records.apply(
                lambda row: [True] * int(row.get('anomalous_signal_count', 0)), axis=1
            )
            decision_records['anomaly_scores'] = decision_records.apply(
                lambda row: [2.0] * int(row.get('anomalous_signal_count', 0)), axis=1  # Placeholder
            )
            # Convert persistence_score to persistence_days (handle both Series and scalar)
            if 'persistence_score' in decision_records.columns:
                decision_records['persistence_days'] = (decision_records['persistence_score'] * 14).astype(int)
            else:
                decision_records['persistence_days'] = 0
            
            # Compute postures using rule-based decision layer
            posture_df = self.decision_layer.compute_postures_batch(decision_records)
            
            # Merge posture and reasoning back into fused
            if not posture_df.empty and 'h3_cell' in posture_df.columns:
                fused = pd.merge(
                    fused,
                    posture_df[['h3_cell', 'timestamp', 'posture', 'posture_reasoning']],
                    on=['h3_cell', 'timestamp'],
                    how='left'
                )
                fused['posture'] = fused['posture'].fillna('NORMAL')
            else:
                fused['posture'] = 'NORMAL'
                fused['posture_reasoning'] = {}
        
        # STEP 11: INTELLIGENCE GATING (Crucial for Memory)
        # Only pass records that are actual risks or regime shifts to the expensive reasoning layer
        if fused.empty:
            logger.warning("Pipeline completed: No data available to process.")
            return []
        
        # Filter for significant events
        significant_events = fused.copy()
        if 'risk_type' in significant_events.columns:
            significant_events = significant_events[
                (significant_events['risk_type'] != 'none') | 
                (significant_events.get('regime_shift', False) == True)
            ].copy()
        elif 'regime_shift' in significant_events.columns:
            significant_events = significant_events[
                significant_events['regime_shift'] == True
            ].copy()

        if significant_events.empty:
            logger.warning("Pipeline completed: No significant risks detected to explain.")
            return []

        logger.info(f"Step 11: Explaining {len(significant_events)} significant events (Gated from {len(fused)})")
        
        # 11-12: Reasoning Layer
        explained = self.explanation_engine.generate_explanations(significant_events, anomaly_scores, baselines)
        explained = self.explanation_engine.generate_decision_hints(explained)
        
        confidence = self.confidence_engine.compute_confidence(explained, anomaly_scores, regime_shifts)
        
        # 13-14: Output Layer
        briefs = self.brief_generator.generate_briefs(confidence, explained, watchlist_manager=self.h3_indexer.watchlist_manager)
        self._export_reports(briefs)
        
        # LEVEL-4: Sync briefs to operational dashboard
        try:
            from dashboard.dashboard_service import DashboardService
            dashboard_service = DashboardService()
            dashboard_service.sync_briefs_to_dashboard(briefs)
            logger.info(f"Synced {len(briefs)} briefs to operational dashboard")
        except Exception as e:
            logger.warning(f"Failed to sync briefs to dashboard: {e}")
        
        # LEVEL-5: Generate scenario envelopes for strategic assessment
        try:
            from level5_integration import Level5Integration
            level5 = Level5Integration()
            level5.process_pipeline_briefs(briefs)
            logger.info("Level-5 scenario generation completed")
        except Exception as e:
            logger.warning(f"Level-5 scenario generation failed: {e}")
        
        logger.info(f"Pipeline finished. Reports saved for {len(briefs)} high-confidence alerts.")
        return briefs

    def _spatial_aggregate(self, indexed_data):
        if indexed_data.empty:
            return indexed_data
        exclude = {'h3_cell', 'timestamp', 'lat', 'lon', 'source'}
        metrics = [c for c in indexed_data.columns if c not in exclude and pd.api.types.is_numeric_dtype(indexed_data[c])]
        if not metrics:
            logger.warning("No metric columns found for spatial aggregation, returning indexed data as-is")
            return indexed_data
        return self.spatial_aggregator.aggregate(indexed_data, metric_cols=metrics)

    def _compute_baselines(self, aggregated_data):
        path = "data/aggregates/baselines.parquet"
        if Path(path).exists():
            return self.baseline_computer.load_baselines(path)
        baselines = self.baseline_computer.compute_baselines(aggregated_data)
        self.baseline_computer.save_baselines(baselines, path)
        return baselines

    def _ingest_data(self, start_date, end_date, region_bounds):
        all_dfs = []
        sources = self.config.get('data_sources', {})
        
        # LEVEL-4: Get watchlist nodes for data ingestion
        watchlist_nodes = None
        if hasattr(self.h3_indexer, 'watchlist_manager') and self.h3_indexer.watchlist_manager:
            watchlist_df = self.h3_indexer.watchlist_manager.get_watchlist_nodes()
            watchlist_nodes = watchlist_df.to_dict('records')
        
        ingestors = {
            'weather': self.weather_ingest.fetch_weather_data,
            'trade': self.trade_ingest.fetch_trade_data,
            'social': self.social_ingest.fetch_social_data,
            'finance': self.finance_ingest.fetch_finance_data
        }
        for name, func in ingestors.items():
            if sources.get(name, {}).get('enabled', True):
                # LEVEL-4: Pass watchlist_nodes to ingestors
                df = func(start_date, end_date, region_bounds, watchlist_nodes)
                df['source'] = name
                all_dfs.append(df)
        return pd.concat(all_dfs, ignore_index=True)

    def _export_reports(self, briefs):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.brief_generator.export_json(briefs, f"output/briefs_{ts}.json")
        self.brief_generator.export_markdown(briefs, f"output/briefs_{ts}.md")
        self.report_exporter.export_csv(briefs, f"output/briefs_{ts}.csv")

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--days', type=int, default=30)
    args = parser.parse_args()
    
    end_date = datetime.now()
    start_date = end_date - timedelta(days=args.days)
    
    sentinel = SentinelGrid()
    sentinel.run_pipeline(start_date, end_date)

if __name__ == "__main__":
    main()