"""Bridge from pipeline briefs to the dashboard database."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Callable, Dict, List

from psycopg2.extras import RealDictCursor

from dashboard.alert_service import AlertService
from dashboard.db import get_connection

logger = logging.getLogger(__name__)


class DashboardService:
    def __init__(self, connect: Callable = get_connection):
        self._connect = connect
        self.alert_service = AlertService(connect)

    def sync_briefs_to_dashboard(self, briefs: List[Dict]) -> int:
        """Upsert one posture snapshot per brief (oldest first, so alerts fire on the newest)."""
        synced, failed = 0, 0
        for b in sorted(briefs, key=lambda x: x["timestamp"]):
            try:
                self.alert_service.record_posture_snapshot(
                    node_id=b["node_id"], timestamp=datetime.fromisoformat(b["timestamp"].replace("Z", "")),
                    posture=b["posture"], oci=b["oci"], confidence=b["confidence"],
                    contributing_signals=b.get("contributing_signals", []), explanation=b.get("explanation", ""),
                    baseline_comparison=b.get("baseline_comparison", ""), signal_details=b.get("signals", []),
                    posture_reasoning=b.get("posture_reasoning"), load_index=b.get("load_index"),
                    flow_index=b.get("flow_index"), wait_pressure=b.get("wait_pressure"),
                    data_latency_seconds=b.get("data_latency_seconds"), risk_type=b.get("risk_type"),
                    data_status=b.get("data_status"), decision_hint=b.get("decision_hint"))
                synced += 1
            except Exception as e:
                failed += 1
                logger.error(f"Failed to sync brief {b.get('node_id')} {b.get('timestamp')}: {e}")
        logger.info(f"Synced {synced}/{len(briefs)} briefs to dashboard ({failed} failed)")
        return synced

    def get_dashboard_summary(self) -> Dict:
        conn = self._connect()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT COUNT(*) AS count FROM nodes")
                total_nodes = cur.fetchone()["count"]
                cur.execute("SELECT posture, COUNT(*) AS count FROM current_postures GROUP BY posture")
                posture_counts = {r["posture"]: r["count"] for r in cur.fetchall()}
                cur.execute("SELECT COUNT(*) AS count FROM alerts WHERE acknowledged = FALSE")
                unack = cur.fetchone()["count"]
                cur.execute("SELECT COUNT(*) AS count FROM alerts WHERE created_at >= NOW() - INTERVAL '24 hours'")
                recent = cur.fetchone()["count"]
            return {"total_nodes": total_nodes, "posture_counts": posture_counts, "unacknowledged_alerts": unack,
                    "recent_changes_24h": recent, "last_update": datetime.utcnow().isoformat() + "Z"}
        finally:
            conn.close()
