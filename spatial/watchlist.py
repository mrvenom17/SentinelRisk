"""
Watchlist Module - Level-3 Upgrade

Purpose: Maintain a watchlist of critical infrastructure nodes (300-600 nodes).
Nodes are sourced from OpenStreetMap tags (harbour, industrial, logistics).
H3 cells are ONLY generated around these nodes - no global grid.

This enforces scope constraint: system only monitors critical infrastructure,
not arbitrary geographic regions.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional, Tuple
from pathlib import Path
import yaml
import h3
import logging

logger = logging.getLogger(__name__)


class WatchlistManager:
    """
    Manages watchlist of critical infrastructure nodes.
    
    Watchlist nodes are defined by:
    - Location (lat, lon)
    - Node ID (unique identifier)
    - Node name (human-readable)
    - Infrastructure type (harbour, industrial, logistics)
    - Source (OSM, manual, etc.)
    """
    
    def __init__(self, watchlist_path: str = "config/watchlist.yaml",
                 config_path: str = "config/settings.yaml"):
        """Initialize watchlist from YAML file."""
        # Initialize h3_resolution first (before any operations that might need it)
        self.h3_resolution = 7  # Default value
        
        # Load H3 resolution from config
        try:
            with open(config_path, 'r') as f:
                config = yaml.safe_load(f)
                self.h3_resolution = config.get('h3_resolution', 7)
        except Exception as e:
            logger.warning(f"Could not load config for h3_resolution: {e}, using default 7")
            self.h3_resolution = 7
        
        self.watchlist_path = watchlist_path
        self.watchlist = self._load_watchlist()
    
    def _load_watchlist(self) -> pd.DataFrame:
        """Load watchlist from YAML file or create default."""
        if Path(self.watchlist_path).exists():
            with open(self.watchlist_path, 'r') as f:
                data = yaml.safe_load(f)
                nodes = data.get('nodes', [])
        else:
            # Create default watchlist with major ports (will be expanded via OSM)
            nodes = self._create_default_watchlist()
            self._save_watchlist(nodes)
        
        df = pd.DataFrame(nodes)
        
        # Validate required columns
        required = ['node_id', 'name', 'lat', 'lon', 'infra_type']
        for col in required:
            if col not in df.columns:
                raise ValueError(f"Watchlist missing required column: {col}")
        
        # Add H3 cells for each node
        df['h3_cell'] = df.apply(
            lambda row: h3.latlng_to_cell(row['lat'], row['lon'], self.h3_resolution),
            axis=1
        )
        
        logger.info(f"Loaded {len(df)} watchlist nodes")
        return df
    
    def _create_default_watchlist(self) -> List[Dict]:
        """Create default watchlist with major ports (seed data)."""
        # Major ports in focus regions (Southeast Asia, South China Sea)
        major_ports = [
            {'node_id': 'SIN-001', 'name': 'Singapore Port', 'lat': 1.2897, 'lon': 103.8501, 
             'infra_type': 'harbour', 'source': 'manual', 'priority': 'high'},
            {'node_id': 'HKG-001', 'name': 'Hong Kong Port', 'lat': 22.3193, 'lon': 114.1694,
             'infra_type': 'harbour', 'source': 'manual', 'priority': 'high'},
            {'node_id': 'BKK-001', 'name': 'Bangkok Port', 'lat': 13.7563, 'lon': 100.5018,
             'infra_type': 'harbour', 'source': 'manual', 'priority': 'high'},
            {'node_id': 'JKT-001', 'name': 'Jakarta Port', 'lat': -6.2088, 'lon': 106.8456,
             'infra_type': 'harbour', 'source': 'manual', 'priority': 'high'},
            {'node_id': 'MNL-001', 'name': 'Manila Port', 'lat': 14.5995, 'lon': 120.9842,
             'infra_type': 'harbour', 'source': 'manual', 'priority': 'high'},
            {'node_id': 'KL-001', 'name': 'Port Klang', 'lat': 3.0, 'lon': 101.4,
             'infra_type': 'harbour', 'source': 'manual', 'priority': 'high'},
            {'node_id': 'TPE-001', 'name': 'Taipei Port', 'lat': 25.0330, 'lon': 121.5654,
             'infra_type': 'harbour', 'source': 'manual', 'priority': 'medium'},
            {'node_id': 'SHA-001', 'name': 'Shanghai Port', 'lat': 31.2304, 'lon': 121.4737,
             'infra_type': 'harbour', 'source': 'manual', 'priority': 'high'},
            {'node_id': 'GZ-001', 'name': 'Guangzhou Port', 'lat': 23.1291, 'lon': 113.2644,
             'infra_type': 'harbour', 'source': 'manual', 'priority': 'high'},
            {'node_id': 'SHE-001', 'name': 'Shenzhen Port', 'lat': 22.5431, 'lon': 114.0579,
             'infra_type': 'harbour', 'source': 'manual', 'priority': 'high'},
        ]
        
        return major_ports
    
    def _save_watchlist(self, nodes: List[Dict]):
        """Save watchlist to YAML file."""
        Path(self.watchlist_path).parent.mkdir(parents=True, exist_ok=True)
        with open(self.watchlist_path, 'w') as f:
            yaml.dump({'nodes': nodes}, f, default_flow_style=False, sort_keys=False)
    
    def get_watchlist_nodes(self) -> pd.DataFrame:
        """Get all watchlist nodes."""
        return self.watchlist.copy()
    
    def get_watchlist_h3_cells(self) -> List[str]:
        """Get unique H3 cells for all watchlist nodes."""
        return self.watchlist['h3_cell'].unique().tolist()
    
    def get_nodes_in_h3_cell(self, h3_cell: str) -> pd.DataFrame:
        """Get all nodes that map to a specific H3 cell."""
        return self.watchlist[self.watchlist['h3_cell'] == h3_cell].copy()
    
    def is_watchlist_cell(self, h3_cell: str) -> bool:
        """Check if an H3 cell is in the watchlist."""
        return h3_cell in self.get_watchlist_h3_cells()
    
    def filter_to_watchlist(self, df: pd.DataFrame, h3_col: str = 'h3_cell') -> pd.DataFrame:
        """
        Filter DataFrame to only include rows with watchlist H3 cells.
        
        This is the critical scope constraint: only process data for watchlist nodes.
        """
        watchlist_cells = set(self.get_watchlist_h3_cells())
        filtered = df[df[h3_col].isin(watchlist_cells)].copy()
        
        if len(df) > 0:
            reduction = (1 - len(filtered) / len(df)) * 100
            logger.info(f"Filtered to watchlist: {len(filtered)}/{len(df)} rows ({reduction:.1f}% reduction)")
        
        return filtered
    
    def add_node(self, node_id: str, name: str, lat: float, lon: float,
                 infra_type: str, source: str = 'manual', priority: str = 'medium',
                 metadata: Optional[Dict] = None):
        """Add a node to the watchlist."""
        node = {
            'node_id': node_id,
            'name': name,
            'lat': lat,
            'lon': lon,
            'infra_type': infra_type,
            'source': source,
            'priority': priority,
            'metadata': metadata or {}
        }
        
        # Remove existing node with same ID
        self.watchlist = self.watchlist[self.watchlist['node_id'] != node_id]
        
        # Add new node
        new_row = pd.DataFrame([node])
        new_row['h3_cell'] = new_row.apply(
            lambda row: h3.latlng_to_cell(row['lat'], row['lon'], self.h3_resolution),
            axis=1
        )
        
        self.watchlist = pd.concat([self.watchlist, new_row], ignore_index=True)
        
        # Save to file
        nodes_list = self.watchlist.drop(columns=['h3_cell']).to_dict('records')
        self._save_watchlist(nodes_list)
        
        logger.info(f"Added watchlist node: {node_id} ({name})")
    
    def get_node_info(self, h3_cell: str) -> Dict:
        """Get human-readable info for a watchlist node."""
        nodes = self.get_nodes_in_h3_cell(h3_cell)
        if len(nodes) == 0:
            return {'name': f'H3 Cell {h3_cell}', 'location': 'Unknown'}
        
        # If multiple nodes in same cell, use first
        node = nodes.iloc[0]
        return {
            'node_id': node['node_id'],
            'name': node['name'],
            'location': f"{node['lat']:.4f}, {node['lon']:.4f}",
            'infra_type': node['infra_type'],
            'priority': node.get('priority', 'medium')
        }


if __name__ == "__main__":
    # Test watchlist
    manager = WatchlistManager()
    nodes = manager.get_watchlist_nodes()
    print(f"Watchlist nodes: {len(nodes)}")
    print(nodes[['node_id', 'name', 'lat', 'lon', 'infra_type']].head())
    
    cells = manager.get_watchlist_h3_cells()
    print(f"\nUnique H3 cells: {len(cells)}")
    
    # Test filtering
    test_df = pd.DataFrame({
        'h3_cell': [cells[0] if cells else 'test', 'not_in_watchlist'],
        'value': [1, 2]
    })
    filtered = manager.filter_to_watchlist(test_df)
    print(f"\nFiltered test: {len(filtered)}/{len(test_df)} rows")
