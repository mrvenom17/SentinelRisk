"""Config + watchlist loading shared by every entry point."""

from __future__ import annotations

import copy
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "settings.yaml"
DEFAULT_WATCHLIST = ROOT / "config" / "watchlist.yaml"


@lru_cache(maxsize=8)
def _load_yaml(path: str) -> dict:
    with open(path, "r") as f:
        return yaml.safe_load(f) or {}


def load_config(path: Optional[str] = None) -> dict:
    """Return a deep copy of settings.yaml (callers may mutate it safely)."""
    return copy.deepcopy(_load_yaml(str(Path(path) if path else DEFAULT_CONFIG)))


def load_watchlist(path: Optional[str] = None) -> List[Dict]:
    nodes = _load_yaml(str(Path(path) if path else DEFAULT_WATCHLIST)).get("nodes", [])
    required = ["node_id", "name", "lat", "lon", "infra_type", "country", "aliases"]
    for n in nodes:
        missing = [k for k in required if k not in n]
        if missing:
            raise ValueError(f"watchlist node {n.get('node_id')} missing {missing}")
    ids = [n["node_id"] for n in nodes]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate node_id in watchlist")
    return copy.deepcopy(nodes)


def resolve(path: str) -> Path:
    """Resolve a repo-relative path from config."""
    p = Path(path)
    return p if p.is_absolute() else ROOT / p
