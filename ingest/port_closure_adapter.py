"""
Port Closure Notice Adapter - Final Independent Level

Purpose: Ingest official port closure notices as Signal B for typhoon detection.

Data Source: Manual curation from official port authority websites,
maritime executive news, and validated incident records.

This adapter reads from validated_incidents.csv as a structured source.
In production, this could be enhanced with web scraping or API integration,
but for Final Independent Level, manual curation is acceptable.

LEVEL-3: Uses only publicly available, documented closure information.
No premium or restricted data sources.
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from pathlib import Path
import logging
from .adapter import DataSourceAdapter

logger = logging.getLogger(__name__)


class PortClosureAdapter(DataSourceAdapter):
    """
    Adapter for port closure notices.
    
    Reads from validated_incidents.csv to provide closure signals.
    In production, this could be enhanced with automated web scraping
    or API integration with port authority systems.
    """
    
    def __init__(self, incidents_path: str = "validated_incidents.csv"):
        """Initialize with validated incidents file."""
        self.incidents_path = incidents_path
    
    def fetch(self, start_time: datetime, end_time: datetime,
              region_bounds: Optional[Dict] = None,
              watchlist_nodes: Optional[List[Dict]] = None) -> pd.DataFrame:
        """
        Fetch port closure notices from validated incidents.
        
        Returns DataFrame with:
        - timestamp: Closure start date
        - lat: Node latitude
        - lon: Node longitude
        - closure_status: 'closed' or 'open'
        - source_url: Official source URL
        - node_id: Watchlist node identifier
        """
        if not Path(self.incidents_path).exists():
            logger.warning(f"Validated incidents file not found: {self.incidents_path}")
            return pd.DataFrame(columns=['timestamp', 'lat', 'lon', 'closure_status', 'source_url', 'node_id'])
        
        incidents = pd.read_csv(self.incidents_path)
        
        # Validate required columns
        required = ['node_id', 'start_date', 'lat', 'lon']
        for col in required:
            if col not in incidents.columns:
                logger.error(f"Missing required column: {col}")
                return pd.DataFrame(columns=['timestamp', 'lat', 'lon', 'closure_status', 'source_url', 'node_id'])
        
        # Convert dates
        incidents['start_date'] = pd.to_datetime(incidents['start_date'])
        incidents['end_date'] = pd.to_datetime(incidents['end_date'], errors='coerce')
        
        # Filter by time range
        incidents = incidents[
            (incidents['start_date'] >= start_time) &
            (incidents['start_date'] <= end_time)
        ]
        
        # Filter by watchlist nodes if provided
        if watchlist_nodes:
            node_ids = {node.get('node_id') for node in watchlist_nodes}
            incidents = incidents[incidents['node_id'].isin(node_ids)]
        
        if incidents.empty:
            return pd.DataFrame(columns=['timestamp', 'lat', 'lon', 'closure_status', 'source_url', 'node_id'])
        
        # Create closure notices
        closure_notices = []
        for _, incident in incidents.iterrows():
            closure_notices.append({
                'timestamp': incident['start_date'],
                'lat': float(incident['lat']),
                'lon': float(incident['lon']),
                'closure_status': 'closed',
                'source_url': incident.get('source_url', ''),
                'node_id': incident['node_id'],
                'event_name': incident.get('event_name', '')
            })
        
        df = pd.DataFrame(closure_notices)
        df['source'] = 'port_closure_notice'
        
        return df
