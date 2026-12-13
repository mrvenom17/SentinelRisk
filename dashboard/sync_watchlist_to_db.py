#!/usr/bin/env python3
"""
Sync config/watchlist.yaml into the `nodes` table (real H3 cells via H3Indexer)
and give every node without history a placeholder NORMAL posture stamped at
1970-01-01 00:00:00, so it can never shadow a real pipeline snapshot.

    python dashboard/sync_watchlist_to_db.py [--apply-schema]
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from psycopg2.extras import Json  # noqa: E402

from config.load_env import load_environment  # noqa: E402
from dashboard.db import apply_schema, get_connection  # noqa: E402
from pipeline.config import load_watchlist  # noqa: E402
from spatial.h3_index import H3Indexer  # noqa: E402

logger = logging.getLogger(__name__)
PLACEHOLDER_TS = "1970-01-01 00:00:00"


def sync_watchlist_to_db(conn=None, apply: bool = False) -> int:
    nodes = load_watchlist()
    indexer = H3Indexer()
    own = conn is None
    conn = conn or get_connection()
    try:
        if apply:
            apply_schema(conn)
        with conn.cursor() as cur:
            for n in nodes:  # single transaction: any failure rolls back everything (no partial "success")
                cur.execute("""
                    INSERT INTO nodes (node_id, name, lat, lon, infra_type, h3_cell, country, region,
                                       portwatch_id, aliases, priority, source, metadata)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (node_id) DO UPDATE SET
                        name = EXCLUDED.name, lat = EXCLUDED.lat, lon = EXCLUDED.lon,
                        infra_type = EXCLUDED.infra_type, h3_cell = EXCLUDED.h3_cell,
                        country = EXCLUDED.country, region = EXCLUDED.region,
                        portwatch_id = EXCLUDED.portwatch_id, aliases = EXCLUDED.aliases,
                        priority = EXCLUDED.priority, source = EXCLUDED.source,
                        metadata = EXCLUDED.metadata, updated_at = CURRENT_TIMESTAMP
                """, (n["node_id"], n["name"], float(n["lat"]), float(n["lon"]), n["infra_type"],
                      indexer.cell(n["lat"], n["lon"]), n.get("country"), n.get("region"), n.get("portwatch_id"),
                      Json(n.get("aliases", [])), n.get("priority", "medium"), n.get("source", "manual"),
                      Json(n.get("metadata") or {})))
            cur.execute("""
                INSERT INTO node_postures (node_id, timestamp, posture, oci, confidence, contributing_signals,
                                           explanation, baseline_comparison, signal_details, data_status)
                SELECT n.node_id, %s, 'NORMAL', 0.500, 'LOW', '[]'::jsonb,
                       'Initial placeholder - awaiting first pipeline run', '', '[]'::jsonb, 'MISSING'
                FROM nodes n
                WHERE NOT EXISTS (SELECT 1 FROM node_postures p WHERE p.node_id = n.node_id)
            """, (PLACEHOLDER_TS,))
        conn.commit()
        logger.info(f"Synced {len(nodes)} nodes")
        return len(nodes)
    except Exception:
        conn.rollback()
        raise
    finally:
        if own:
            conn.close()


if __name__ == "__main__":
    load_environment()
    logging.basicConfig(level=logging.INFO)
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply-schema", action="store_true", help="run dashboard/db_schema.sql first")
    args = ap.parse_args()
    print(f"Synced {sync_watchlist_to_db(apply=args.apply_schema)} nodes")
