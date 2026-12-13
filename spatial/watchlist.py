"""
Watchlist manager: the 32 monitored ports/chokepoints.

node_id is the primary key. h3_cell is informational only, because several
nodes share an H3 res-4 cell (HKG-001/SHE-001, LAX-001/LGB-001).
"""

from __future__ import annotations

import logging
from typing import Dict, List, Optional

import h3
import pandas as pd

from pipeline.config import load_config, load_watchlist

logger = logging.getLogger(__name__)


class WatchlistManager:
    def __init__(self, watchlist_path: Optional[str] = None, config_path: Optional[str] = None):
        self.h3_resolution = int(load_config(config_path).get("h3_resolution", 4))
        nodes = load_watchlist(watchlist_path)
        for n in nodes:
            n["h3_cell"] = h3.latlng_to_cell(float(n["lat"]), float(n["lon"]), self.h3_resolution)
        self.nodes: List[Dict] = nodes
        self.watchlist = pd.DataFrame(nodes)
        logger.info(f"Loaded {len(nodes)} watchlist nodes")

    def get_watchlist_nodes(self) -> pd.DataFrame:
        return self.watchlist.copy()

    def node_records(self, node_ids: Optional[List[str]] = None) -> List[Dict]:
        if node_ids is None:
            return [dict(n) for n in self.nodes]
        wanted = set(node_ids)
        unknown = wanted - {n["node_id"] for n in self.nodes}
        if unknown:
            raise KeyError(f"unknown node_id(s): {sorted(unknown)}")
        return [dict(n) for n in self.nodes if n["node_id"] in wanted]

    def get_node(self, node_id: str) -> Dict:
        for n in self.nodes:
            if n["node_id"] == node_id:
                return dict(n)
        raise KeyError(node_id)

    def get_node_info(self, node_id: str) -> Dict:
        """Human-readable info for a node (keyed by node_id, never by h3 cell)."""
        n = self.get_node(node_id)
        return {
            "node_id": n["node_id"],
            "name": n["name"],
            "location": f"{n['lat']:.4f}, {n['lon']:.4f}",
            "infra_type": n["infra_type"],
            "country": n.get("country"),
            "priority": n.get("priority", "medium"),
            "h3_cell": n["h3_cell"],
        }

    def get_watchlist_h3_cells(self) -> List[str]:
        return sorted({n["h3_cell"] for n in self.nodes})
