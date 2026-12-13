"""
Single PostgreSQL connection helper for the API, services and scripts.

Configuration (first match wins):
  DATABASE_URL                      e.g. postgresql://user:pass@host:5432/sentinelgrid
  DB_HOST / DB_PORT / DB_NAME / DB_USER / DB_PASSWORD   (defaults: localhost / 5432 / sentinelgrid / postgres / "")
"""

from __future__ import annotations

import os
from pathlib import Path

import psycopg2

SCHEMA_PATH = Path(__file__).resolve().parent / "db_schema.sql"


def dsn() -> str:
    url = os.getenv("DATABASE_URL")
    if url:
        return url
    return (f"host={os.getenv('DB_HOST', 'localhost')} port={os.getenv('DB_PORT', '5432')} "
            f"dbname={os.getenv('DB_NAME', 'sentinelgrid')} user={os.getenv('DB_USER', 'postgres')} "
            f"password={os.getenv('DB_PASSWORD', '')}")


def get_connection():
    return psycopg2.connect(dsn())


def apply_schema(conn) -> None:
    """Run db_schema.sql (idempotent)."""
    with conn.cursor() as cur:
        cur.execute(SCHEMA_PATH.read_text())
    conn.commit()
