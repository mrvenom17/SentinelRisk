"""
GDELT DOC 2.0 adapter (public, no authentication).

Live:     https://api.gdeltproject.org/api/v2/doc/doc (artlist, port-disruption phrases)
Backtest: local archive data/gdelt_archive/<year>.parquet (see ingest/gdelt_archive.py)

Articles are attributed to nodes with osint.entity_matcher.EntityMatcher and
dropped when they match no node. `source` is "gdelt:<publisher domain>" so the
OSINT gate counts independent publishers, not the word "gdelt".

Output contract "osint_raw": node_id, timestamp, title, source, confidence, match_type (+url).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Dict, List, Optional

import pandas as pd
import requests

from osint.entity_matcher import EntityMatcher
from pipeline.contracts import validate

logger = logging.getLogger(__name__)

DISRUPTION_TERMS = [
    "port closure", "port shutdown", "port disruption", "harbor closure", "maritime strike",
    "port congestion", "shipping delay", "port backlog", "terminal shutdown", "dockworker strike",
    "canal closure", "vessel congestion",
]


def parse_seendate(value) -> Optional[pd.Timestamp]:
    s = str(value or "").strip().replace("Z", "").replace("T", "")
    for fmt, n in (("%Y%m%d%H%M%S", 14), ("%Y%m%d", 8)):
        if len(s) >= n:
            try:
                return pd.Timestamp(datetime.strptime(s[:n], fmt))
            except ValueError:
                pass
    return None


def article_domain(a) -> str:
    """Publisher domain (one independent source per outlet)."""
    for attr in ("domain", "source"):
        v = getattr(a, attr, None)
        if isinstance(v, str) and v.strip():
            d = v.strip().lower()
            return d[4:] if d.startswith("www.") else d
    url = getattr(a, "url", None)
    if isinstance(url, str) and "://" in url:
        host = url.split("://", 1)[1].split("/", 1)[0].lower()
        return host[4:] if host.startswith("www.") else host
    return "unknown"


def attribute_articles(articles: pd.DataFrame, matcher: EntityMatcher, source_prefix: str,
                       alias_conf: float, country_conf: float, city_conf: Optional[float] = None) -> pd.DataFrame:
    """Expand articles to (node_id, article) rows using entity matching; dedupe same title per outlet."""
    rows = []
    for a in articles.itertuples(index=False):
        title = getattr(a, "title", "")
        ts = getattr(a, "timestamp", None)
        if ts is None or pd.isna(ts):
            continue
        domain = article_domain(a)
        for node_id, mtype in matcher.match(title):
            rows.append({
                "node_id": node_id,
                "timestamp": pd.Timestamp(ts),
                "title": title,
                "source": f"{source_prefix}:{domain}",
                "confidence": {"alias": alias_conf, "city": city_conf if city_conf is not None else alias_conf}.get(mtype, country_conf),
                "match_type": mtype,
                "url": getattr(a, "url", None),
            })
    df = pd.DataFrame(rows, columns=["node_id", "timestamp", "title", "source", "confidence", "match_type", "url"])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    # syndicated copies: the same headline from the same outlet on the same day counts once
    df = df.assign(_d=df["timestamp"].dt.normalize(), _t=df["title"].str.lower().str.strip()) \
           .drop_duplicates(["node_id", "source", "_d", "_t"]).drop(columns=["_d", "_t"]).reset_index(drop=True)
    return validate(df, "osint_raw")


class GDELTAdapter:
    BASE_URL = "https://api.gdeltproject.org/api/v2/doc/doc"

    def __init__(self, use_archive: bool = True, archive_dir: str = "data/gdelt_archive"):
        self.use_archive = use_archive
        self.archive_dir = archive_dir

    def _api_articles(self, start: datetime, end: datetime) -> pd.DataFrame:
        query = "(" + " OR ".join(f'"{t}"' for t in DISRUPTION_TERMS) + ")"
        params = {"query": query, "mode": "artlist", "format": "json", "maxrecords": 250,
                  "startdatetime": pd.Timestamp(start).strftime("%Y%m%d%H%M%S"),
                  "enddatetime": pd.Timestamp(end).strftime("%Y%m%d%H%M%S")}
        try:
            r = requests.get(self.BASE_URL, params=params, timeout=30)
            r.raise_for_status()
            arts = r.json().get("articles", []) if r.text.strip().startswith("{") else []
        except Exception as e:
            logger.warning(f"GDELT API request failed: {e}")
            arts = []
        return pd.DataFrame([{"timestamp": parse_seendate(a.get("seendate")), "title": a.get("title", ""),
                              "domain": a.get("domain"), "url": a.get("url")} for a in arts if isinstance(a, dict)],
                            columns=["timestamp", "title", "domain", "url"])

    def _archive_articles(self, start: datetime, end: datetime) -> pd.DataFrame:
        from ingest.gdelt_archive import GDELTArchiveReader
        return GDELTArchiveReader(archive_dir=self.archive_dir).query(start, end)

    def fetch_disruption_events(self, start_time: datetime, end_time: datetime, nodes: List[Dict],
                                matcher: Optional[EntityMatcher] = None,
                                alias_conf: float = 0.4, country_conf: float = 0.25,
                                city_conf: Optional[float] = None) -> pd.DataFrame:
        matcher = matcher or EntityMatcher(nodes)
        arts = self._archive_articles(start_time, end_time) if self.use_archive else self._api_articles(start_time, end_time)
        if len(arts):
            arts = arts[(pd.to_datetime(arts["timestamp"]) >= pd.Timestamp(start_time)) &
                        (pd.to_datetime(arts["timestamp"]) <= pd.Timestamp(end_time) + pd.Timedelta(days=1))]
        return attribute_articles(arts, matcher, "gdelt", alias_conf, country_conf, city_conf)
