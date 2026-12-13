"""
RSS/Atom ingest from config/rss_feeds.yaml.

- Entries without a parseable publish/update date are DROPPED (never stamped now()).
- Entries outside [start, end] are dropped.
- Titles are attributed to nodes with EntityMatcher (see osint/entity_matcher.py);
  that happens in the pipeline via `attribute_articles`, so this module returns
  raw articles: timestamp, title, source ("rss:<feed>"), url.
"""

from __future__ import annotations

import logging
import warnings
from datetime import datetime
from typing import Dict, Optional

import pandas as pd
import yaml

from pipeline.config import resolve

logger = logging.getLogger(__name__)
logging.getLogger("feedparser").setLevel(logging.ERROR)

ARTICLE_COLUMNS = ["timestamp", "title", "source", "url"]


def entry_timestamp(entry) -> Optional[pd.Timestamp]:
    """Publish (else update) time of a feedparser entry, or None if undated."""
    for attr in ("published_parsed", "updated_parsed"):
        t = entry.get(attr) if hasattr(entry, "get") else getattr(entry, attr, None)
        if t:
            try:
                return pd.Timestamp(datetime(*t[:6]))
            except (TypeError, ValueError):
                pass
    for attr in ("published", "updated"):
        s = entry.get(attr) if hasattr(entry, "get") else getattr(entry, attr, None)
        if s:
            try:
                from dateutil.parser import parse
                return pd.Timestamp(parse(str(s), ignoretz=True))
            except (ValueError, TypeError, OverflowError):
                pass
    return None


class RSSIngest:
    def __init__(self, feeds_config_path: str = "config/rss_feeds.yaml"):
        path = resolve(feeds_config_path)
        self.feeds: Dict[str, str] = (yaml.safe_load(open(path)) or {}).get("feeds", {}) if path.exists() else {}

    def fetch(self, start: Optional[datetime] = None, end: Optional[datetime] = None,
              feeds: Optional[Dict[str, str]] = None) -> pd.DataFrame:
        import feedparser

        rows, dropped_undated = [], 0
        for name, url in (feeds or self.feeds).items():
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    feed = feedparser.parse(url, agent="Mozilla/5.0 (SentinelRisk RSS reader)")
            except Exception as e:
                logger.warning(f"RSS feed {name} failed: {e}")
                continue
            for entry in getattr(feed, "entries", []):
                title = str(entry.get("title", "")).strip()
                if len(title) < 3:
                    continue
                ts = entry_timestamp(entry)
                if ts is None:
                    dropped_undated += 1
                    continue
                rows.append({"timestamp": ts, "title": title, "source": f"rss:{name}", "url": entry.get("link")})
        if dropped_undated:
            logger.info(f"RSS: dropped {dropped_undated} undated entries")
        df = pd.DataFrame(rows, columns=ARTICLE_COLUMNS)
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        if start is not None:
            df = df[df["timestamp"] >= pd.Timestamp(start)]
        if end is not None:
            df = df[df["timestamp"] <= pd.Timestamp(end) + pd.Timedelta(days=1)]
        return df.drop_duplicates(["title", "source"]).reset_index(drop=True)
