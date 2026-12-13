"""
Shared fixtures. Tests are offline and deterministic:
- weather/telemetry adapters are replaced by in-memory fakes (hand-written test
  fixtures, not part of the production pipeline);
- OSINT uses the repo's local archives (backtest mode) or is disabled;
- PostgreSQL tests use TEST_DATABASE_URL, else an embedded `pgserver`, else skip.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline.contracts import TELEMETRY_METRICS, WEATHER_METRICS  # noqa: E402


class FakeWeather:
    """Deterministic weather: calm seasonal pattern + optional storm days per node."""

    def __init__(self, storms=None, missing_nodes=()):
        self.storms = storms or {}          # node_id -> list of (date_str, wind, precip)
        self.missing_nodes = set(missing_nodes)
        self.calls = []

    def fetch_weather_data(self, start, end, nodes):
        self.calls.append(([n["node_id"] for n in nodes], pd.Timestamp(start), pd.Timestamp(end)))
        days = pd.date_range(pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize(), freq="D")
        rows = []
        for i, n in enumerate(nodes):
            if n["node_id"] in self.missing_nodes:
                continue
            k = np.arange(len(days))
            df = pd.DataFrame({"node_id": n["node_id"], "timestamp": days,
                               "temp_celsius": 25 + 3 * np.sin(k / 58.0),
                               "precipitation_mm": 2.0 + (k % 5) * 0.5,
                               "wind_speed_ms": 4.0 + (k % 7) * 0.3 + i * 0.1})
            for d, wind, precip in self.storms.get(n["node_id"], []):
                m = df["timestamp"] == pd.Timestamp(d)
                df.loc[m, ["wind_speed_ms", "precipitation_mm"]] = [wind, precip]
            rows.append(df)
        out = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["node_id", "timestamp"] + WEATHER_METRICS)
        out["timestamp"] = pd.to_datetime(out["timestamp"])
        out["weather_source"] = "test"
        return out


class FakeTelemetry:
    """Deterministic arrivals; `drops` = {node_id: [(date_str, arrivals)]}; `missing_nodes` -> MISSING."""

    def __init__(self, base=None, drops=None, missing_nodes=(), departures=False):
        self.base = base or {}
        self.drops = drops or {}
        self.missing_nodes = set(missing_nodes)
        self.departures = departures
        self.calls = []

    def fetch(self, start, end, nodes):
        self.calls.append(([n["node_id"] for n in nodes], pd.Timestamp(start), pd.Timestamp(end)))
        days = pd.date_range(pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize(), freq="D")
        frames = []
        for n in nodes:
            df = pd.DataFrame({"node_id": n["node_id"], "timestamp": days})
            for m in TELEMETRY_METRICS:
                df[m] = np.nan
            if n["node_id"] in self.missing_nodes:
                df["telemetry_source"], df["telemetry_confidence"], df["telemetry_status"] = None, "MISSING", "MISSING"
            else:
                base = self.base.get(n["node_id"], 20)
                df["vessel_arrivals"] = base + (np.arange(len(days)) % 3)
                if self.departures:
                    df["vessel_departures"] = df["vessel_arrivals"]
                for d, v in self.drops.get(n["node_id"], []):
                    df.loc[df["timestamp"] == pd.Timestamp(d), "vessel_arrivals"] = v
                df["telemetry_source"], df["telemetry_confidence"], df["telemetry_status"] = "test", "HIGH", "PARTIAL"
            frames.append(df)
        out = pd.concat(frames, ignore_index=True)
        out["timestamp"] = pd.to_datetime(out["timestamp"])
        return out


@pytest.fixture
def make_pipeline():
    from pipeline.core import PipelineOptions, SentinelPipeline

    def _make(weather=None, telemetry=None, options=None, mode="backtest"):
        return SentinelPipeline(mode=mode, options=options or PipelineOptions(use_osint=False),
                                weather_ingest=weather or FakeWeather(), telemetry_adapter=telemetry or FakeTelemetry())
    return _make


# ---------------------------------------------------------------- PostgreSQL
@pytest.fixture(scope="session")
def pg_url():
    url = os.getenv("TEST_DATABASE_URL")
    if url:
        yield url
        return
    try:
        import pgserver
    except ImportError:
        pytest.skip("no TEST_DATABASE_URL and pgserver not installed")
    srv = pgserver.get_server(tempfile.mkdtemp(prefix="sentinelrisk_pg_"), cleanup_mode="stop")
    srv.psql("CREATE DATABASE sentinelrisk_test;")
    yield srv.get_uri("sentinelrisk_test")


@pytest.fixture
def db(pg_url, monkeypatch):
    """Fresh schema + synced watchlist; DATABASE_URL points the app at the test DB."""
    import psycopg2
    monkeypatch.setenv("DATABASE_URL", pg_url)
    conn = psycopg2.connect(pg_url)
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    conn.commit()
    from dashboard.db import apply_schema
    from dashboard.sync_watchlist_to_db import sync_watchlist_to_db
    apply_schema(conn)
    sync_watchlist_to_db(conn)
    yield conn
    conn.close()
