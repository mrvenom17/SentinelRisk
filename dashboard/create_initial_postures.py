"""
Create Initial Postures for Nodes

Purpose: Create default posture records for nodes that don't have any yet.
This ensures nodes appear in the dashboard immediately after sync.

Run this after syncing watchlist to create initial posture snapshots.
"""

import sys
import os
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def get_db_connection():
    """Get PostgreSQL connection with fallback to system user."""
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
        return conn
    except psycopg2.OperationalError as e:
        if "does not exist" in str(e) and user != system_user:
            logger.info(f"Using system user '{system_user}' (configured user '{user}' not found)")
            conn = psycopg2.connect(
                host=host,
                port=port,
                database=database,
                user=system_user,
                password=password
            )
            return conn
        else:
            raise

def create_initial_postures():
    """Create default posture records for nodes without any."""
    try:
        conn = get_db_connection()
        logger.info("Connected to database")
    except Exception as e:
        logger.error(f"Failed to connect to database: {e}")
        return False
    
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Find nodes without posture data
            cur.execute("""
                SELECT n.node_id, n.name, n.created_at
                FROM nodes n
                LEFT JOIN node_postures np ON n.node_id = np.node_id
                WHERE np.id IS NULL
            """)
            nodes_without_postures = cur.fetchall()
            
            if not nodes_without_postures:
                logger.info("All nodes already have posture data")
                return True
            
            logger.info(f"Creating initial postures for {len(nodes_without_postures)} nodes")
            
            created = 0
            for node in nodes_without_postures:
                try:
                    # Create default posture: NORMAL, OCI 0.500, LOW confidence
                    cur.execute("""
                        INSERT INTO node_postures (
                            node_id,
                            timestamp,
                            posture,
                            oci,
                            confidence,
                            contributing_signals,
                            explanation,
                            baseline_comparison,
                            signal_details
                        ) VALUES (
                            %s, %s, 'NORMAL', 0.500, 'LOW',
                            '[]'::jsonb,
                            'Initial posture - awaiting first pipeline run',
                            '',
                            '[]'::jsonb
                        )
                    """, (
                        node['node_id'],
                        node['created_at'] or datetime.now()
                    ))
                    created += 1
                except Exception as e:
                    logger.warning(f"Failed to create posture for {node['node_id']}: {e}")
                    continue
            
            conn.commit()
            logger.info(f"Successfully created {created}/{len(nodes_without_postures)} initial postures")
            return True
            
    except Exception as e:
        logger.error(f"Error creating postures: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()

if __name__ == "__main__":
    success = create_initial_postures()
    sys.exit(0 if success else 1)
