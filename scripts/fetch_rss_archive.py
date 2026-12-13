#!/usr/bin/env python3
"""
Snapshot the configured RSS feeds into data/rss_archive/<year>.parquet.

RSS only exposes recent items, so run this periodically (e.g. daily cron) to
build archive coverage for future backtests:

    python scripts/fetch_rss_archive.py
"""

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from ingest.rss_archive import RSSArchiveFetcher  # noqa: E402

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
    added = RSSArchiveFetcher().snapshot()
    print(f"Added {added} new RSS articles to data/rss_archive/")
