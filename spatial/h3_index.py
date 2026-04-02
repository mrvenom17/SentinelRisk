"""
H3 Spatial Indexing Module (v4.x compatible) - Level-3 Upgrade

Purpose: Convert lat/lon coordinates to H3 cells for spatial aggregation.
LEVEL-3 CONSTRAINT: Only generates H3 cells for watchlist nodes - no global grid.

This enforces scope: system only monitors critical infrastructure nodes,
not arbitrary geographic regions.
"""

import pandas as pd
import numpy as np
from typing import Optional, Dict, List
import yaml
import h3
import logging

logger = logging.getLogger(__name__)


class H3Indexer:
    """
    Converts geographic coordinates to H3 hexagonal cells.
    LEVEL-3: Only processes data for watchlist nodes.
    """
    
    def __init__(self, config_path: str = "config/settings.yaml", 
                 regions_config_path: str = "config/regions.yaml",
                 watchlist_path: str = "config/watchlist.yaml"):
        """Initialize with H3 resolution from config and load watchlist."""
        try:
            with open(config_path, 'r') as f:
                self.config = yaml.safe_load(f)
        except FileNotFoundError:
            # Fallback for testing or missing config
            self.config = {'h3_resolution': 7}
        
        self.resolution = self.config.get('h3_resolution', 7)
        
        if not (0 <= self.resolution <= 15):
            raise ValueError(f"H3 resolution must be between 0 and 15, got {self.resolution}")
        
        # LEVEL-3: Load watchlist instead of region bounds
        try:
            from spatial.watchlist import WatchlistManager
            self.watchlist_manager = WatchlistManager(watchlist_path, config_path)
            self.watchlist_cells = set(self.watchlist_manager.get_watchlist_h3_cells())
            logger.info(f"Loaded watchlist: {len(self.watchlist_cells)} H3 cells")
        except Exception as e:
            logger.warning(f"Could not load watchlist: {e}. Falling back to region bounds.")
            self.watchlist_manager = None
            self.watchlist_cells = set()
            
            # Fallback to region bounds for backward compatibility
            try:
                with open(regions_config_path, 'r') as f:
                    regions_config = yaml.safe_load(f)
                    self.region_bounds = regions_config.get('regions', [])
            except FileNotFoundError:
                self.region_bounds = []
    
    def add_h3_index(self, df: pd.DataFrame, lat_col: str = 'lat', 
                     lon_col: str = 'lon', filter_to_watchlist: bool = True) -> pd.DataFrame:
        """
        Add H3 cell index to dataframe using optimized iteration.
        LEVEL-3: Only processes data for watchlist nodes - no global grid.
        
        Args:
            df: DataFrame with lat/lon columns
            lat_col: Name of latitude column
            lon_col: Name of longitude column
            filter_to_watchlist: If True, filter to only watchlist H3 cells
        
        Returns:
            DataFrame with added 'h3_cell' column, filtered to watchlist cells
        """
        if lat_col not in df.columns or lon_col not in df.columns:
            raise ValueError(f"DataFrame must contain '{lat_col}' and '{lon_col}' columns")
        
        df = df.copy()
        
        if len(df) == 0:
            df['h3_cell'] = []
            return df
        
        # STEP 1: Add H3 index first
        # Optimization: List comprehension is ~10-20x faster than df.apply(axis=1)
        # H3 v4 uses latlng_to_cell
        df['h3_cell'] = [
            h3.latlng_to_cell(lat, lon, self.resolution) 
            for lat, lon in zip(df[lat_col], df[lon_col])
        ]
        
        # STEP 2: LEVEL-3 CONSTRAINT - Filter to watchlist cells only
        # This is the critical scope constraint: no global grid
        if filter_to_watchlist:
            if self.watchlist_manager:
                df = self.watchlist_manager.filter_to_watchlist(df, h3_col='h3_cell')
            elif self.watchlist_cells:
                # Direct filter if watchlist cells are loaded
                df = df[df['h3_cell'].isin(self.watchlist_cells)].copy()
                if len(df) < len(df):
                    logger.info(f"Filtered to watchlist: {len(df)} rows")
            else:
                # Fallback to region bounds for backward compatibility
                df = self._filter_to_regions(df, lat_col, lon_col)
        
        return df
    
    def _filter_to_regions(self, df: pd.DataFrame, lat_col: str, lon_col: str) -> pd.DataFrame:
        """
        Filter DataFrame to only include records within focus regions.
        Uses vectorized boolean indexing for performance.
        
        Args:
            df: DataFrame with lat/lon columns
            lat_col: Name of latitude column
            lon_col: Name of longitude column
        
        Returns:
            Filtered DataFrame
        """
        if not self.region_bounds:
            return df
        
        # Build vectorized filter: record is in ANY focus region
        region_mask = np.zeros(len(df), dtype=bool)
        
        for region in self.region_bounds:
            bounds = region.get('bounds', {})
            if not bounds:
                continue
            
            # Vectorized bounds check
            lat_mask = (df[lat_col] >= bounds['south']) & (df[lat_col] <= bounds['north'])
            lon_mask = (df[lon_col] >= bounds['west']) & (df[lon_col] <= bounds['east'])
            region_mask |= (lat_mask & lon_mask)
        
        return df[region_mask].copy()
    
    def get_h3_bounds(self, h3_cell: str) -> dict:
        """
        Get geographic bounds of an H3 cell.
        
        Args:
            h3_cell: H3 cell identifier
        
        Returns:
            Dict with 'north', 'south', 'east', 'west' bounds
        """
        # H3 v4 uses cell_to_boundary
        boundary = h3.cell_to_boundary(h3_cell)
        
        # boundary is a tuple of (lat, lng) tuples
        lats = [point[0] for point in boundary]
        lons = [point[1] for point in boundary]
        
        return {
            'north': max(lats),
            'south': min(lats),
            'east': max(lons),
            'west': min(lons)
        }
    
    def get_h3_center(self, h3_cell: str) -> tuple:
        """
        Get center coordinates of an H3 cell.
        
        Args:
            h3_cell: H3 cell identifier
        
        Returns:
            Tuple of (lat, lon)
        """
        # H3 v4 uses cell_to_latlng
        return h3.cell_to_latlng(h3_cell)


if __name__ == "__main__":
    # Example usage / Sanity check
    indexer = H3Indexer()
    
    # Create sample data
    test_df = pd.DataFrame({
        'lat': [10.0, 20.0, 15.0],
        'lon': [100.0, 110.0, 105.0],
        'value': [1, 2, 3]
    })
    
    df_indexed = indexer.add_h3_index(test_df)
    print("Indexed DataFrame:")
    print(df_indexed)
    
    # Get bounds for a cell
    sample_cell = df_indexed['h3_cell'].iloc[0]
    bounds = indexer.get_h3_bounds(sample_cell)
    center = indexer.get_h3_center(sample_cell)
    
    print(f"\nCell: {sample_cell}")
    print(f"Center: {center}")
    print(f"Bounds: {bounds}")