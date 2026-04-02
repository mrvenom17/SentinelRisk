"""
AIS / Port Activity Adapter - Operational Load Signals

Purpose: Ingest derived port-level AIS metrics (NOT raw AIS tracking).

Data Source: Public AIS aggregation APIs or derived metrics.
For Final Independent Level, uses simulated/example data structure.
In production, this would connect to:
- MarineTraffic API (requires API key)
- Port authority APIs
- AIS aggregation services

LEVEL-3: Uses only publicly available, aggregated port-level metrics.
NO ship identities. NO individual vessel tracking.
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from pathlib import Path
import logging
from .adapter import DataSourceAdapter

logger = logging.getLogger(__name__)


class AISPortAdapter(DataSourceAdapter):
    """
    Adapter for port-level AIS activity metrics.
    
    Provides aggregated metrics per port node:
    - vessel_arrivals: Number of vessels arriving in time window
    - vessel_departures: Number of vessels departing in time window
    - vessels_at_anchor: Number of vessels waiting at anchor
    - vessels_in_port: Current number of vessels in port
    - expected_arrivals: Expected arrivals (if available)
    
    NO ship identities. NO tracking individuals.
    """
    
    def __init__(self, base_url: Optional[str] = None):
        """
        Initialize AIS port adapter.
        
        Args:
            base_url: Optional API base URL (for future implementation)
        """
        self.base_url = base_url
        # Level-4: Initialize AIS cache
        from adapters.ais_aggregator import PortAISCache
        self.cache = PortAISCache()
        # Real AIS: Uses MarineSIa API via cache.fetch_raw_ais()
        # Falls back to simulated data if API unavailable
    
    def fetch(self, start_time: datetime, end_time: datetime,
              region_bounds: Optional[Dict] = None,
              watchlist_nodes: Optional[List[Dict]] = None) -> pd.DataFrame:
        """
        Fetch port-level AIS activity metrics.
        
        Returns DataFrame with:
        - timestamp: Time window (daily or 6h resolution)
        - lat: Node latitude
        - lon: Node longitude
        - vessel_arrivals: Number of arrivals
        - vessel_departures: Number of departures
        - vessels_at_anchor: Vessels waiting at anchor
        - vessels_in_port: Current vessels in port
        - expected_arrivals: Expected arrivals (if available)
        - source: 'ais_port_activity'
        """
        if not watchlist_nodes:
            logger.warning("No watchlist nodes provided for AIS adapter")
            return pd.DataFrame(columns=[
                'timestamp', 'lat', 'lon', 'vessel_arrivals', 'vessel_departures',
                'vessels_at_anchor', 'vessels_in_port', 'expected_arrivals', 'source'
            ])
        
        all_data = []
        
        # Generate daily time series
        current_date = start_time.date()
        end_date = end_time.date()
        
        while current_date <= end_date:
            timestamp = datetime.combine(current_date, datetime.min.time())
            date_str = current_date.isoformat()
            
            for node in watchlist_nodes:
                node_id = node.get('node_id', '')
                lat = node.get('lat')
                lon = node.get('lon')
                
                if lat is None or lon is None:
                    continue
                
                # Level-4: Check cache first (1 API call per port/day)
                cached = self.cache.get(node_id, date_str)
                if cached:
                    # Use cached aggregated metrics
                    all_data.append({
                        'timestamp': timestamp,
                        'lat': float(lat),
                        'lon': float(lon),
                        'node_id': node_id,
                        'vessel_arrivals': cached.get('vessel_arrivals', 0),
                        'vessel_departures': cached.get('vessel_departures', 0),
                        'vessels_at_anchor': cached.get('vessels_at_anchor', 0),
                        'vessels_in_port': cached.get('vessels_in_port', 0),
                        'expected_arrivals': cached.get('expected_arrivals', 0),
                        'confidence': cached.get('confidence', 'HIGH'),  # Preserve confidence
                        'source': cached.get('source', 'marinesia')  # Preserve source
                    })
                    continue
                
                # Fetch AIS data with controlled fallback:
                # 1. Try MarineSIa (primary, daily, delayed, authoritative)
                # 2. If missing/sparse, try AISStream (secondary, gap-fill)
                # 3. If both fail, use simulated data
                
                # Priority order: MarineSIa → AISStream → simulated
                # Use the timestamp we already created (it's already a datetime object for the current_date)
                target_date = timestamp
                
                raw_ais = self.cache.fetch_raw_ais(lat, lon, radius_deg=0.15, target_date=target_date)
                summary = None
                source = None
                
                if raw_ais and len(raw_ais) > 0:
                    # MarineSIa data available (PRIMARY)
                    # Aggregate raw AIS to port-day metrics
                    # DO NOT CHANGE THIS LOGIC - it's the aggregation contract
                    summary = self.cache.summarize(raw_ais)
                    source = "marinesia"
                    logger.info(f"MarineSIa (primary): {len(raw_ais)} positions for {node_id}")
                elif len(raw_ais) == 0:
                    # MarineSIa returned empty - try AISStream fallback
                    logger.debug(f"MarineSIa returned 0 positions for {node_id}, trying AISStream fallback")
                    aisstream_summary = self.cache.fetch_aisstream_snapshot(lat, lon, radius_km=15.0)
                    
                    if aisstream_summary and aisstream_summary.get('ship_count', 0) > 0:
                        # AISStream snapshot available (SECONDARY)
                        summary = aisstream_summary
                        source = "aisstream"
                        logger.info(f"AISStream (secondary): {summary.get('ship_count', 0)} vessels for {node_id}")
                    else:
                        # Both MarineSIa and AISStream failed - use simulated data
                        logger.warning(f"No AIS data available for {node_id} (MarineSIa empty, AISStream unavailable), using fallback")
                        source = "simulated"
                
                if summary:
                    # Map aggregated metrics to expected schema
                    summary['port_id'] = node_id
                    summary['date'] = date_str
                    summary['source'] = source
                    
                    # Preserve confidence from summary (HIGH for MarineSIa, LOW for AISStream)
                    confidence = summary.get('confidence', 'HIGH' if source == 'marinesia' else 'LOW')
                    summary['confidence'] = confidence
                    
                    # Estimate arrivals/departures from flow delta (if available)
                    ship_count = summary.get('ship_count', 0)
                    flow_delta = summary.get('inbound_outbound_delta', 0)
                    
                    if source == "marinesia" and flow_delta != 0:
                        # MarineSIa has flow data - use it
                        summary['vessel_arrivals'] = max(0, (ship_count + flow_delta) // 2)
                        summary['vessel_departures'] = max(0, (ship_count - flow_delta) // 2)
                    else:
                        # AISStream or simulated - estimate evenly
                        summary['vessel_arrivals'] = ship_count // 2
                        summary['vessel_departures'] = ship_count // 2
                    
                    # Calculate vessels at anchor (if anchored_ratio available)
                    anchored_ratio = summary.get('anchored_ratio')
                    if anchored_ratio is not None:
                        summary['vessels_at_anchor'] = int(ship_count * anchored_ratio)
                    else:
                        summary['vessels_at_anchor'] = 0  # Unknown from AISStream
                    
                    summary['vessels_in_port'] = ship_count
                    summary['expected_arrivals'] = summary['vessel_arrivals']  # Use same as arrivals for now
                    
                    # Level-4: Cache aggregated metrics (never raw AIS points)
                    self.cache.set(node_id, date_str, summary)
                else:
                    # Fallback: Generate example data if both APIs unavailable
                    base_arrivals = 15 + np.random.randint(-5, 10)
                    base_departures = 14 + np.random.randint(-5, 10)
                    base_in_port = 25 + np.random.randint(-10, 15)
                    base_at_anchor = max(0, base_in_port - 20 + np.random.randint(-5, 5))
                    
                    summary = {
                        'port_id': node_id,
                        'date': date_str,
                        'vessel_arrivals': int(base_arrivals),
                        'vessel_departures': int(base_departures),
                        'vessels_at_anchor': int(base_at_anchor),
                        'vessels_in_port': int(base_in_port),
                        'expected_arrivals': int(base_arrivals + np.random.randint(-2, 3)),
                        'source': 'simulated',
                        'confidence': 'LOW'
                    }
                    self.cache.set(node_id, date_str, summary)
                
                all_data.append({
                    'timestamp': timestamp,
                    'lat': float(lat),
                    'lon': float(lon),
                    'node_id': node_id,
                    'vessel_arrivals': summary['vessel_arrivals'],
                    'vessel_departures': summary['vessel_departures'],
                    'vessels_at_anchor': summary['vessels_at_anchor'],
                    'vessels_in_port': summary['vessels_in_port'],
                    'expected_arrivals': summary['expected_arrivals'],
                    'confidence': summary.get('confidence', 'HIGH'),  # Preserve confidence
                    'source': summary.get('source', 'marinesia')  # Preserve source
                })
            
            current_date += timedelta(days=1)
        
        if not all_data:
            return pd.DataFrame(columns=[
                'timestamp', 'lat', 'lon', 'vessel_arrivals', 'vessel_departures',
                'vessels_at_anchor', 'vessels_in_port', 'expected_arrivals', 'source'
            ])
        
        df = pd.DataFrame(all_data)
        df['source'] = 'ais_port_activity'
        
        return df
