"""H3 indexing helpers (h3 v4 API)."""

from __future__ import annotations

from typing import Optional

import h3
import pandas as pd

from pipeline.config import load_config


class H3Indexer:
    def __init__(self, config_path: Optional[str] = None, resolution: Optional[int] = None):
        self.resolution = int(resolution if resolution is not None
                              else load_config(config_path).get("h3_resolution", 4))
        if not 0 <= self.resolution <= 15:
            raise ValueError(f"H3 resolution must be between 0 and 15, got {self.resolution}")

    def cell(self, lat: float, lon: float) -> str:
        return h3.latlng_to_cell(float(lat), float(lon), self.resolution)

    def add_h3_index(self, df: pd.DataFrame, lat_col: str = "lat", lon_col: str = "lon") -> pd.DataFrame:
        if lat_col not in df.columns or lon_col not in df.columns:
            raise ValueError(f"DataFrame must contain '{lat_col}' and '{lon_col}' columns")
        out = df.copy()
        out["h3_cell"] = [self.cell(a, b) for a, b in zip(out[lat_col], out[lon_col])] if len(out) else []
        return out

    def get_h3_center(self, h3_cell: str) -> tuple:
        return h3.cell_to_latlng(h3_cell)
