"""
SentinelRisk v1.0 live entry point.

    python main.py                 # last `pipeline.live_window_days` days, all 32 nodes
    python main.py --days 14 --nodes SHA-001 SUE-001 --no-dashboard

Runs the shared pipeline (pipeline/core.py, mode="live"), writes briefs to
output/, updates the port-day snapshot cache and (optionally) syncs briefs +
latest per-node snapshots to the PostgreSQL dashboard.
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timedelta
from typing import List, Optional

from config.load_env import load_environment

load_environment()

from data.cache.port_daily import PortDailyCache  # noqa: E402
from output.brief_generator import BriefGenerator  # noqa: E402
from output.report_export import ReportExporter  # noqa: E402
from pipeline.config import load_config, resolve  # noqa: E402
from pipeline.core import PipelineOptions, SentinelPipeline  # noqa: E402

logger = logging.getLogger("sentinelrisk")


class SentinelGrid:
    """Live wrapper around the shared pipeline (name kept for backward compatibility)."""

    def __init__(self, config_path: Optional[str] = None, options: Optional[PipelineOptions] = None):
        self.config = load_config(config_path)
        self.pipeline = SentinelPipeline(config_path, mode="live", options=options)
        self.brief_generator = BriefGenerator(config_path)
        self.report_exporter = ReportExporter(config_path)
        self.port_daily_cache = PortDailyCache()

    def run_pipeline(self, start_date: datetime, end_date: datetime, node_ids: Optional[List[str]] = None,
                     sync_dashboard: bool = True, export: bool = True):
        logger.info(f"SentinelRisk live run {start_date.date()} -> {end_date.date()}")
        frame = self.pipeline.run(start_date, end_date, node_ids=node_ids)
        briefs = self.brief_generator.generate_briefs(frame)
        snapshots = self.brief_generator.snapshots(frame)
        logger.info(f"{len(frame)} node-days, {len(briefs)} briefs, "
                    f"data_status={frame['data_status'].value_counts().to_dict()}")
        if export:
            self.port_daily_cache.update_cache(frame)
            ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            out = resolve(self.config.get("output", {}).get("dir", "output"))
            self.brief_generator.export_json(briefs, str(out / f"briefs_{ts}.json"))
            self.brief_generator.export_markdown(briefs, str(out / f"briefs_{ts}.md"))
            self.report_exporter.export_csv(briefs, str(out / f"briefs_{ts}.csv"))
        if sync_dashboard:
            try:
                from dashboard.dashboard_service import DashboardService
                DashboardService().sync_briefs_to_dashboard(briefs + snapshots)
            except Exception as e:  # dashboard is optional; the run itself succeeded
                logger.warning(f"Dashboard sync skipped: {e}")
        return briefs


def main(argv=None):
    cfg = load_config()
    parser = argparse.ArgumentParser(description="SentinelRisk v1.0 live pipeline")
    parser.add_argument("--days", type=int, default=cfg.get("pipeline", {}).get("live_window_days", 7))
    parser.add_argument("--nodes", nargs="*", help="node_ids (default: all)")
    parser.add_argument("--no-dashboard", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout)])
    end = datetime.utcnow()
    briefs = SentinelGrid().run_pipeline(end - timedelta(days=args.days), end, node_ids=args.nodes,
                                         sync_dashboard=not args.no_dashboard)
    print(f"Generated {len(briefs)} briefs")


if __name__ == "__main__":
    main()
