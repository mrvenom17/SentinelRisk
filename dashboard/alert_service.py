"""
Alert Service - Level-4 Operational Intelligence

Purpose: Integrate alert generation with pipeline execution.
Alerts are emitted when:
- Posture changes (upgrade/downgrade)
- New disruption proxies detected

NO prediction alerts. NO autonomous actions.
"""

import logging
from typing import List, Dict, Optional
from datetime import datetime
import psycopg2
from psycopg2.extras import RealDictCursor
import os

logger = logging.getLogger(__name__)


class AlertService:
    """
    Manages alert generation and notification.
    
    Alerts are generated when:
    1. Posture changes (recorded via database function)
    2. New disruption events detected (manual trigger)
    
    Notifications can be sent via:
    - Dashboard UI (real-time via WebSocket/polling)
    - Webhook (configurable endpoint)
    """
    
    def __init__(self, db_config: Optional[Dict] = None):
        """Initialize with database configuration."""
        if db_config:
            self.db_config = db_config
        else:
            host = os.getenv("DB_HOST", "localhost")
            port = os.getenv("DB_PORT", "5432")
            database = os.getenv("DB_NAME", "sentinelgrid")
            password = os.getenv("DB_PASSWORD", "")
            user = os.getenv("DB_USER", "postgres")
            system_user = os.getenv("USER", os.getenv("USERNAME", "postgres"))
            
            # Try to determine working user
            self.db_config = {
                'host': host,
                'port': port,
                'database': database,
                'user': user,
                'password': password
            }
            
            # Test connection and fallback if needed
            try:
                test_conn = psycopg2.connect(**self.db_config)
                test_conn.close()
            except psycopg2.OperationalError as e:
                if "does not exist" in str(e) and user != system_user:
                    self.db_config['user'] = system_user
    
    def _get_connection(self):
        """Get database connection."""
        return psycopg2.connect(**self.db_config)
    
    def record_posture_snapshot(self, node_id: str, timestamp: datetime,
                               posture: str, oci: float, confidence: str,
                               contributing_signals: List[str], explanation: str,
                               baseline_comparison: str, signal_details: List[Dict],
                               posture_reasoning: Optional[Dict] = None,
                               load_index: Optional[float] = None,
                               flow_index: Optional[float] = None,
                               wait_pressure: Optional[float] = None,
                               data_latency_seconds: Optional[int] = None) -> int:
        """
        Record posture snapshot and trigger alert if posture changed.
        
        This calls the database function which:
        1. Inserts posture snapshot
        2. Checks for posture change
        3. Emits alert if change detected
        4. Records audit log
        
        Returns: posture snapshot ID
        """
        conn = self._get_connection()
        try:
            with conn.cursor() as cur:
                import json
                
                cur.execute("""
                    SELECT record_posture_change(
                        %s, %s, %s, %s, %s, %s, %s, %s, %s
                    )
                """, (
                    node_id,
                    timestamp,
                    posture,
                    oci,
                    confidence,
                    json.dumps(contributing_signals),
                    explanation,
                    baseline_comparison,
                    json.dumps(signal_details)
                ))
                
                posture_id = cur.fetchone()[0]
                conn.commit()
                
                logger.info(f"Recorded posture snapshot for {node_id}: {posture} (OCI: {oci:.3f})")
                return posture_id
        finally:
            conn.close()
    
    def emit_disruption_alert(self, node_id: str, disruption_type: str,
                             severity: str, message: str, payload: Dict) -> int:
        """
        Manually emit alert for new disruption detection.
        
        This is called when GDELT or other disruption sources detect
        new events near a watchlist node.
        """
        conn = self._get_connection()
        try:
            with conn.cursor() as cur:
                import json
                
                # Check if alert rule exists
                cur.execute("""
                    SELECT id FROM alert_rules
                    WHERE trigger_condition = 'new_disruption'
                    AND (min_severity IS NULL OR min_severity <= %s)
                    AND enabled = TRUE
                """, (severity,))
                
                rule = cur.fetchone()
                if not rule:
                    logger.warning(f"No alert rule for disruption alerts (severity: {severity})")
                    return None
                
                # Emit alert
                cur.execute("""
                    INSERT INTO alerts (
                        alert_rule_id, node_id, alert_type, severity, title, message, payload
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s
                    )
                    RETURNING id
                """, (
                    rule[0],
                    node_id,
                    'new_disruption',
                    severity,
                    f'New Disruption: {disruption_type}',
                    message,
                    json.dumps(payload)
                ))
                
                alert_id = cur.fetchone()[0]
                
                # Audit log
                cur.execute("""
                    INSERT INTO audit_log (event_type, node_id, action, details)
                    VALUES (%s, %s, %s, %s)
                """, (
                    'alert_emitted',
                    node_id,
                    'disruption_alert_created',
                    json.dumps({'alert_id': alert_id, 'disruption_type': disruption_type})
                ))
                
                conn.commit()
                
                logger.info(f"Emitted disruption alert for {node_id}: {disruption_type}")
                return alert_id
        finally:
            conn.close()
    
    def get_unacknowledged_alerts(self, severity: Optional[str] = None) -> List[Dict]:
        """Get unacknowledged alerts (for notification system)."""
        conn = self._get_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                query = """
                    SELECT * FROM unacknowledged_alerts
                    WHERE 1=1
                """
                params = []
                
                if severity:
                    query += " AND severity = %s"
                    params.append(severity)
                
                query += " ORDER BY created_at DESC"
                
                cur.execute(query, params)
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()
    
    def send_webhook_notification(self, alert: Dict, webhook_url: str):
        """
        Send alert notification to webhook endpoint.
        
        This is called by the notification system when new alerts are generated.
        Webhook payload includes full alert data.
        """
        import requests
        
        try:
            payload = {
                'alert_id': alert['id'],
                'node_id': alert['node_id'],
                'node_name': alert.get('node_name'),
                'alert_type': alert['alert_type'],
                'severity': alert['severity'],
                'title': alert['title'],
                'message': alert['message'],
                'created_at': alert['created_at'].isoformat() if isinstance(alert['created_at'], datetime) else str(alert['created_at']),
                'payload': alert.get('payload', {})
            }
            
            response = requests.post(webhook_url, json=payload, timeout=5)
            response.raise_for_status()
            
            logger.info(f"Sent webhook notification for alert {alert['id']} to {webhook_url}")
        except Exception as e:
            logger.error(f"Failed to send webhook notification: {e}")


if __name__ == "__main__":
    # Test alert service
    service = AlertService()
    
    # Test posture recording
    posture_id = service.record_posture_snapshot(
        node_id="SIN-001",
        timestamp=datetime.now(),
        posture="WARNING",
        oci=0.35,
        confidence="HIGH",
        contributing_signals=["wind_anomaly", "precipitation_mm"],
        explanation="Current conditions show elevated risk",
        baseline_comparison="Diverging from baseline",
        signal_details=[
            {"signal": "wind_anomaly", "zscore": -2.8, "anomaly_level": "strong"},
            {"signal": "precipitation_mm", "zscore": 2.5, "anomaly_level": "strong"}
        ]
    )
    
    print(f"Recorded posture snapshot: {posture_id}")
