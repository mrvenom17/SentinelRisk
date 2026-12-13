"""
Alert service: records posture snapshots via record_posture_change() (which
upserts the snapshot, writes the audit log and emits rank-based alerts), emits
manual disruption alerts, and posts webhook notifications.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime
from typing import Callable, Dict, List, Optional

from psycopg2.extras import Json, RealDictCursor

from dashboard.db import get_connection

logger = logging.getLogger(__name__)

SEVERITY_RANK = {"NORMAL": 0, "WATCH": 1, "WARNING": 2, "CRITICAL": 3}


def _num(x) -> Optional[float]:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


class AlertService:
    def __init__(self, connect: Callable = get_connection):
        self._connect = connect

    def record_posture_snapshot(self, node_id: str, timestamp: datetime, posture: str, oci: float,
                                confidence: str, contributing_signals: List[str], explanation: str,
                                baseline_comparison: str, signal_details: List[Dict],
                                posture_reasoning: Optional[Dict] = None, load_index: Optional[float] = None,
                                flow_index: Optional[float] = None, wait_pressure: Optional[float] = None,
                                data_latency_seconds: Optional[int] = None, risk_type: Optional[str] = None,
                                data_status: Optional[str] = None, decision_hint: Optional[str] = None) -> int:
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT record_posture_change(
                        p_node_id := %s, p_timestamp := %s, p_posture := %s, p_oci := %s, p_confidence := %s,
                        p_contributing_signals := %s, p_explanation := %s, p_baseline_comparison := %s,
                        p_signal_details := %s, p_load_index := %s, p_flow_index := %s, p_wait_pressure := %s,
                        p_posture_reasoning := %s, p_data_latency_seconds := %s, p_risk_type := %s,
                        p_data_status := %s, p_decision_hint := %s)
                """, (node_id, timestamp, posture, round(float(oci), 3), confidence, Json(contributing_signals or []),
                      explanation, baseline_comparison, Json(signal_details or []), _num(load_index),
                      _num(flow_index), _num(wait_pressure), Json(posture_reasoning or {}),
                      None if data_latency_seconds is None else int(data_latency_seconds),
                      risk_type, data_status, decision_hint))
                posture_id = cur.fetchone()[0]
            conn.commit()
            return posture_id
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def emit_disruption_alert(self, node_id: str, disruption_type: str, severity: str, message: str,
                              payload: Dict) -> Optional[int]:
        if severity not in SEVERITY_RANK:
            raise ValueError(f"invalid severity {severity}")
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    SELECT id FROM alert_rules
                    WHERE trigger_condition = 'new_disruption' AND enabled = TRUE
                      AND (min_severity IS NULL OR severity_rank(min_severity) <= severity_rank(%s))
                """, (severity,))
                rule = cur.fetchone()
                if not rule:
                    return None
                cur.execute("""
                    INSERT INTO alerts (alert_rule_id, node_id, alert_type, severity, title, message, payload)
                    VALUES (%s, %s, 'new_disruption', %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING RETURNING id
                """, (rule[0], node_id, severity, f"New Disruption: {disruption_type}", message, Json(payload)))
                row = cur.fetchone()
                if row:
                    cur.execute("INSERT INTO audit_log (event_type, node_id, action, details) VALUES (%s, %s, %s, %s)",
                                ("alert_emitted", node_id, "disruption_alert_created",
                                 Json({"alert_id": row[0], "disruption_type": disruption_type})))
            conn.commit()
            return row[0] if row else None
        finally:
            conn.close()

    def get_unacknowledged_alerts(self, severity: Optional[str] = None) -> List[Dict]:
        conn = self._connect()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                q, params = "SELECT * FROM unacknowledged_alerts WHERE 1=1", []
                if severity:
                    q += " AND severity = %s"
                    params.append(severity)
                cur.execute(q + " ORDER BY created_at DESC", params)
                return [dict(r) for r in cur.fetchall()]
        finally:
            conn.close()

    @staticmethod
    def send_webhook_notification(alert: Dict, webhook_url: str):
        import requests
        created = alert.get("created_at")
        payload = {k: alert.get(k) for k in ("id", "node_id", "node_name", "alert_type", "severity", "title", "message", "payload")}
        payload["created_at"] = created.isoformat() if isinstance(created, datetime) else str(created)
        try:
            requests.post(webhook_url, json=payload, timeout=5).raise_for_status()
        except Exception as e:
            logger.error(f"Failed to send webhook notification: {e}")
