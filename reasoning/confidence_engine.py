"""
Confidence level for a node-day assessment (decision-friendly, not a probability).

score = anomalous_signal_count
      + strong_signal_count            (if confidence.strong_anomaly_bonus)
      + regime_shift_bonus (2)         (if regime_shift)
      + osint_bonus (1)                (if disruption_confirmed)
level = HIGH (>= 4) | MEDIUM (>= 3) | LOW otherwise;
        NONE for NORMAL node-days with no risk flag, regime shift or disruption;
        capped at LOW when data_status != "OK" (partial or missing telemetry/weather).
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from pipeline.config import load_config


class ConfidenceEngine:
    def __init__(self, config_path: Optional[str] = None):
        c = load_config(config_path).get("confidence", {})
        self.medium_threshold = int(c.get("medium_threshold", 3))
        self.high_threshold = int(c.get("high_threshold", 4))
        self.strong_bonus = bool(c.get("strong_anomaly_bonus", True))
        self.regime_bonus = int(c.get("regime_shift_bonus", 2))
        self.osint_bonus = int(c.get("osint_bonus", 1))

    def score(self, row) -> int:
        s = int(row.get("anomalous_signal_count", 0) or 0)
        if self.strong_bonus:
            s += int(row.get("strong_signal_count", 0) or 0)
        if row.get("regime_shift"):
            s += self.regime_bonus
        if row.get("disruption_confirmed"):
            s += self.osint_bonus
        return s

    def level(self, row, score: int) -> str:
        notable = row.get("posture", "NORMAL") != "NORMAL" or row.get("risk_flag") or row.get("regime_shift") \
            or row.get("disruption_confirmed")
        if not notable:
            return "NONE"
        lvl = "HIGH" if score >= self.high_threshold else "MEDIUM" if score >= self.medium_threshold else "LOW"
        if row.get("data_status", "OK") != "OK" and lvl != "LOW":
            # one of weather / telemetry is missing or partial: do not overstate certainty
            lvl = "MEDIUM" if lvl == "HIGH" else "LOW"
        return lvl

    def compute_confidence(self, frame: pd.DataFrame) -> pd.DataFrame:
        out = frame.copy()
        rows = out.to_dict("records")
        scores = [self.score(r) for r in rows]
        out["confidence_score"] = scores
        out["confidence"] = [self.level(r, s) for r, s in zip(rows, scores)]
        return out
