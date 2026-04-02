"""
Dashboard Service - Level-4 Operational Intelligence

Purpose: Bridge between pipeline execution and operational dashboard.
Syncs briefs to database for dashboard consumption.

This service:
1. Receives briefs from pipeline execution
2. Records posture snapshots to database
3. Triggers alert generation
4. Maintains audit trail

NO prediction logic. NO autonomous actions.
"""

import logging
from typing import List, Dict
from datetime import datetime
from dashboard.alert_service import AlertService
from spatial.watchlist import WatchlistManager

logger = logging.getLogger(__name__)


class DashboardService:
    """
    Service to sync pipeline output to operational dashboard.
    
    This is called after pipeline execution to:
    1. Record posture snapshots
    2. Trigger alerts
    3. Update dashboard state
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize dashboard service."""
        self.alert_service = AlertService()
        self.watchlist_manager = WatchlistManager()
    
    def sync_briefs_to_dashboard(self, briefs: List[Dict]):
        """
        Sync briefs from pipeline to dashboard database.
        
        For each brief:
        1. Record posture snapshot
        2. Alert generation happens automatically via database function
        3. Audit log is maintained
        
        Args:
            briefs: List of brief dictionaries from BriefGenerator
        """
        if not briefs:
            logger.info("No briefs to sync")
            return
        
        synced_count = 0
        
        for brief in briefs:
            try:
                node_id = brief.get('node_id')
                if not node_id:
                    logger.warning(f"Brief missing node_id: {brief}")
                    continue
                
                # Parse timestamp
                timestamp_str = brief.get('timestamp')
                if isinstance(timestamp_str, str):
                    timestamp = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                else:
                    timestamp = datetime.now()
                
                # Record posture snapshot with Level-4 metadata
                posture_id = self.alert_service.record_posture_snapshot(
                    node_id=node_id,
                    timestamp=timestamp,
                    posture=brief.get('posture', 'NORMAL'),
                    oci=brief.get('oci', 0.5),
                    confidence=brief.get('confidence', 'LOW'),
                    contributing_signals=brief.get('contributing_signals', []),
                    explanation=brief.get('explanation', ''),
                    baseline_comparison=brief.get('baseline_comparison', ''),
                    signal_details=brief.get('signals', []),
                    # Level-4: Additional metadata
                    posture_reasoning=brief.get('posture_reasoning', {}),
                    load_index=brief.get('load_index', 1.0),
                    flow_index=brief.get('flow_index', 1.0),
                    wait_pressure=brief.get('wait_pressure', 0.0),
                    data_latency_seconds=brief.get('data_latency_seconds', 0)
                )
                
                synced_count += 1
                logger.debug(f"Synced brief for {node_id}: posture={brief.get('posture')}, OCI={brief.get('oci')}")
            
            except Exception as e:
                logger.error(f"Failed to sync brief {brief.get('node_id', 'unknown')}: {e}")
                continue
        
        logger.info(f"Synced {synced_count}/{len(briefs)} briefs to dashboard")
    
    def get_dashboard_summary(self) -> Dict:
        """
        Get dashboard summary statistics.
        
        Returns:
            Summary of current operational state
        """
        import psycopg2
        import psycopg2.extras
        import os
        
        # Use same connection logic as api.py (with fallback)
        host = os.getenv("DB_HOST", "localhost")
        port = os.getenv("DB_PORT", "5432")
        database = os.getenv("DB_NAME", "sentinelgrid")
        password = os.getenv("DB_PASSWORD", "")
        user = os.getenv("DB_USER", "postgres")
        system_user = os.getenv("USER", os.getenv("USERNAME", "postgres"))
        
        try:
            conn = psycopg2.connect(
                host=host,
                port=port,
                database=database,
                user=user,
                password=password
            )
        except psycopg2.OperationalError as e:
            if "does not exist" in str(e) and user != system_user:
                try:
                    conn = psycopg2.connect(
                        host=host,
                        port=port,
                        database=database,
                        user=system_user,
                        password=password
                    )
                except:
                    # Return empty summary if database is not available
                    return {
                        'total_nodes': 0,
                        'posture_counts': {},
                        'unacknowledged_alerts': 0,
                        'recent_changes_24h': 0,
                        'last_update': datetime.now().isoformat(),
                        'error': 'Database not available'
                    }
            else:
                # Return empty summary if database is not available
                error_msg = str(e)
                if len(error_msg) > 150:
                    error_msg = error_msg[:150] + "..."
                return {
                    'total_nodes': 0,
                    'posture_counts': {},
                    'unacknowledged_alerts': 0,
                    'recent_changes_24h': 0,
                    'last_update': datetime.now().isoformat(),
                    'error': f'Database connection failed: {error_msg}'
                }
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                # Total nodes
                cur.execute("SELECT COUNT(*) FROM nodes")
                total_nodes = cur.fetchone()[0]
                
                # Nodes by posture
                cur.execute("""
                    SELECT posture, COUNT(*) as count
                    FROM current_postures
                    GROUP BY posture
                """)
                posture_counts = {row['posture']: row['count'] for row in cur.fetchall()}
                
                # Unacknowledged alerts
                cur.execute("SELECT COUNT(*) FROM alerts WHERE acknowledged = FALSE")
                unacknowledged_alerts = cur.fetchone()[0]
                
                # Recent changes (last 24h)
                cur.execute("""
                    SELECT COUNT(*) FROM alerts
                    WHERE created_at >= NOW() - INTERVAL '24 hours'
                """)
                recent_changes = cur.fetchone()[0]
                
                return {
                    'total_nodes': total_nodes,
                    'posture_counts': posture_counts,
                    'unacknowledged_alerts': unacknowledged_alerts,
                    'recent_changes_24h': recent_changes,
                    'last_update': datetime.now().isoformat()
                }
        finally:
            conn.close()


if __name__ == "__main__":
    # Test dashboard service
    service = DashboardService()
    
    # Sample briefs
    briefs = [
        {
            'node_id': 'SIN-001',
            'node_name': 'Singapore Port',
            'posture': 'WARNING',
            'oci': 0.35,
            'confidence': 'HIGH',
            'contributing_signals': ['wind_anomaly', 'precipitation_mm'],
            'explanation': 'Current conditions show elevated risk',
            'baseline_comparison': 'Diverging from baseline',
            'signals': [
                {'signal': 'wind_anomaly', 'zscore': -2.8, 'anomaly_level': 'strong'},
                {'signal': 'precipitation_mm', 'zscore': 2.5, 'anomaly_level': 'strong'}
            ],
            'timestamp': datetime.now().isoformat()
        }
    ]
    
    service.sync_briefs_to_dashboard(briefs)
    
    summary = service.get_dashboard_summary()
    print("Dashboard summary:", summary)
