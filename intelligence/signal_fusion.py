"""
Risk type from the categories of anomalous signals (+ "osint" when a disruption
is confirmed), using the ordered `risk_type_mapping` in settings.yaml.
risk_type = "none" when the node-day is neither risk-flagged nor OSINT-confirmed.
"""

from __future__ import annotations

from typing import List, Optional

import pandas as pd

from pipeline.config import load_config


class SignalFusion:
    def __init__(self, config_path: Optional[str] = None):
        cfg = load_config(config_path)
        self.mapping = cfg.get("risk_type_mapping", [])

    def risk_type(self, categories: List[str]) -> str:
        cats = set(c for c in categories if c)
        for rule in self.mapping:
            if set(rule.get("requires", [])) <= cats:
                return rule["risk_type"]
        return "unknown_risk" if cats else "none"

    def fuse_signals(self, frame: pd.DataFrame) -> pd.Series:
        """frame needs risk_flag, signal_details, disruption_confirmed."""
        types = []
        for flag, details, confirmed in zip(frame["risk_flag"], frame["signal_details"], frame["disruption_confirmed"]):
            cats = [d.get("category") for d in (details or [])] if flag else []
            if confirmed:
                cats.append("osint")
            types.append(self.risk_type(cats) if (flag or confirmed) else "none")
        return pd.Series(types, index=frame.index, name="risk_type")
