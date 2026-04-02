"""
Sync Watchlist to Database

Purpose: Populate database nodes table from watchlist.yaml.
This ensures nodes are available in the database for the dashboard.

Run this script after setting up the database to populate initial nodes.
"""

import sys
import os
import yaml
import json
import psycopg2
from psycopg2.extras import Json, RealDictCursor
from pathlib import Path
from datetime import datetime
import logging

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    # Try multiple locations for .env file
    env_paths = [
        Path.cwd() / '.env',  # Current directory
        Path(__file__).parent.parent / '.env',  # Project root
        Path.home() / '.env',  # Home directory
    ]
    for env_path in env_paths:
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False)
            break
except ImportError:
    # python-dotenv not installed, skip .env loading
    pass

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
    
    # Try primary user first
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
        # If "role does not exist" and we haven't tried system user yet
        if "does not exist" in str(e) and user != system_user:
            logger.info(f"Using system user '{system_user}' (configured user '{user}' not found)")
            try:
                conn = psycopg2.connect(
                    host=host,
                    port=port,
                    database=database,
                    user=system_user,
                    password=password
                )
                return conn
            except psycopg2.OperationalError:
                raise e
        else:
            raise

def sync_watchlist_to_db():
    """Sync watchlist nodes to database."""
    # Load watchlist (script is in dashboard/, so go up one level)
    script_dir = Path(__file__).parent
    project_root = script_dir.parent
    watchlist_path = project_root / "config" / "watchlist.yaml"
    
    if not watchlist_path.exists():
        logger.error(f"Watchlist file not found: {watchlist_path}")
        logger.error("Expected location: config/watchlist.yaml")
        return False
    
    with open(watchlist_path, 'r') as f:
        watchlist_data = yaml.safe_load(f)
    
    nodes = watchlist_data.get('nodes', [])
    if not nodes:
        logger.warning("No nodes found in watchlist")
        return False
    
    # Connect to database
    try:
        conn = get_db_connection()
        logger.info("Connected to database")
    except Exception as e:
        logger.error(f"Failed to connect to database: {e}")
        logger.error("Make sure PostgreSQL is running and database exists")
        return False
    
    try:
        with conn.cursor() as cur:
            # Check if nodes table exists
            cur.execute("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_name = 'nodes'
                )
            """)
            if not cur.fetchone()[0]:
                logger.error("Nodes table does not exist. Run: psql sentinelgrid < dashboard/db_schema.sql")
                return False
            
            # Insert/update nodes
            synced = 0
            for node in nodes:
                try:
                    # Convert metadata dict to JSONB (use Json adapter or json.dumps)
                    metadata = node.get('metadata', {})
                    if not isinstance(metadata, dict):
                        metadata = {}
                    
                    # Get h3_cell or compute placeholder
                    h3_cell = node.get('h3_cell', '')
                    if not h3_cell:
                        # Placeholder - in production, compute from lat/lon
                        h3_cell = f"h3_{node['node_id']}"
                    
                    cur.execute("""
                        INSERT INTO nodes (node_id, name, lat, lon, infra_type, h3_cell, country, priority, source, metadata)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (node_id) DO UPDATE SET
                            name = EXCLUDED.name,
                            lat = EXCLUDED.lat,
                            lon = EXCLUDED.lon,
                            infra_type = EXCLUDED.infra_type,
                            h3_cell = EXCLUDED.h3_cell,
                            country = EXCLUDED.country,
                            priority = EXCLUDED.priority,
                            source = EXCLUDED.source,
                            metadata = EXCLUDED.metadata,
                            updated_at = CURRENT_TIMESTAMP
                    """, (
                        node['node_id'],
                        node['name'],
                        float(node['lat']),
                        float(node['lon']),
                        node['infra_type'],
                        h3_cell,
                        node.get('country'),
                        node.get('priority', 'medium'),
                        node.get('source', 'manual'),
                        Json(metadata)  # Use psycopg2 Json adapter for JSONB
                    ))
                    synced += 1
                except Exception as e:
                    logger.warning(f"Failed to sync node {node.get('node_id')}: {e}")
                    import traceback
                    logger.debug(traceback.format_exc())
                    continue
            
            conn.commit()
            logger.info(f"Successfully synced {synced}/{len(nodes)} nodes to database")
            
            # Create initial postures for newly synced nodes
            logger.info("Creating initial postures for nodes...")
            try:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    # Find nodes without posture data
                    cur.execute("""
                        SELECT n.node_id, n.created_at
                        FROM nodes n
                        LEFT JOIN node_postures np ON n.node_id = np.node_id
                        WHERE np.id IS NULL
                    """)
                    nodes_without_postures = cur.fetchall()
                    
                    if nodes_without_postures:
                        for node in nodes_without_postures:
                            try:
                                cur.execute("""
                                    INSERT INTO node_postures (
                                        node_id, timestamp, posture, oci, confidence,
                                        contributing_signals, explanation, baseline_comparison, signal_details
                                    ) VALUES (
                                        %s, %s, 'NORMAL', 0.500, 'LOW',
                                        '[]'::jsonb,
                                        'Initial posture - awaiting first pipeline run',
                                        '',
                                        '[]'::jsonb
                                    )
                                """, (node['node_id'], node['created_at'] or datetime.now()))
                            except Exception as e:
                                logger.debug(f"Failed to create initial posture for {node['node_id']}: {e}")
                                continue
                        
                        conn.commit()
                        logger.info(f"Created initial postures for {len(nodes_without_postures)} nodes")
            except Exception as e:
                logger.warning(f"Failed to create initial postures: {e}")
                conn.rollback()
            
            return True
            
    except Exception as e:
        logger.error(f"Error syncing watchlist: {e}")
        conn.rollback()
        return False
    finally:
        conn.close()

if __name__ == "__main__":
    success = sync_watchlist_to_db()
    sys.exit(0 if success else 1)
