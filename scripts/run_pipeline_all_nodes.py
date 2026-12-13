#!/usr/bin/env python3
"""Run the live pipeline for all watchlist nodes (used by scheduler_daemon.py)."""

import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from main import SentinelGrid  # noqa: E402  (loads .env)
from pipeline.config import load_config  # noqa: E402

logger = logging.getLogger(__name__)


def run_pipeline_for_all_nodes():
    days = load_config().get("pipeline", {}).get("live_window_days", 7)
    end = datetime.utcnow()
    briefs = SentinelGrid().run_pipeline(end - timedelta(days=days), end)
    by_posture = {}
    for b in briefs:
        by_posture[b["posture"]] = by_posture.get(b["posture"], 0) + 1
    logger.info(f"{len(briefs)} briefs over {days} days; postures: {by_posture}")
    return briefs


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    run_pipeline_for_all_nodes()
