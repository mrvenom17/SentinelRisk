"""
RSS archive for deterministic backtesting.

RSS feeds only expose their most recent items (typically 10-60), so the archive
is built by snapshotting feeds over time (`RSSArchiveFetcher.snapshot()`, e.g.
from cron) and appending to data/rss_archive/<year>.parquet. Historical years
before the archive was started have NO RSS coverage; backtests report that
honestly rather than back-filling.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import pandas as pd

from ingest.rss_ingest import ARTICLE_COLUMNS, RSSIngest

logger = logging.getLogger(__name__)


class RSSArchiveFetcher:
    def __init__(self, output_dir: str = "data/rss_archive"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def snapshot(self) -> int:
        """Append the feeds' current items to the per-year archive; returns new rows."""
        df = RSSIngest().fetch()
        added = 0
        for year, part in df.groupby(df["timestamp"].dt.year):
            f = self.output_dir / f"{year}.parquet"
            old = pd.read_parquet(f) if f.exists() else pd.DataFrame(columns=ARTICLE_COLUMNS)
            merged = pd.concat([old.reindex(columns=ARTICLE_COLUMNS), part], ignore_index=True)
            merged = merged.drop_duplicates(["title", "source"])
            added += len(merged) - len(old)
            merged.to_parquet(f, index=False)
        logger.info(f"RSS archive: {added} new articles")
        return added


class RSSArchiveReader:
    def __init__(self, archive_dir: str = "data/rss_archive"):
        self.archive_dir = Path(archive_dir)

    def query(self, start_date: datetime, end_date: datetime) -> pd.DataFrame:
        parts = []
        for year in range(pd.Timestamp(start_date).year, pd.Timestamp(end_date).year + 1):
            f = self.archive_dir / f"{year}.parquet"
            if f.exists():
                df = pd.read_parquet(f).reindex(columns=ARTICLE_COLUMNS)
                df["timestamp"] = pd.to_datetime(df["timestamp"])
                parts.append(df[(df["timestamp"] >= pd.Timestamp(start_date)) &
                                (df["timestamp"] <= pd.Timestamp(end_date) + pd.Timedelta(days=1))])
        out = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=ARTICLE_COLUMNS)
        out["timestamp"] = pd.to_datetime(out["timestamp"])
        return out
