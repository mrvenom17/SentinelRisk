"""
Attribute OSINT article titles to specific watchlist nodes.

Rules (deterministic, auditable):
  1. alias   - the title contains the node name or one of its `aliases`.
               ASCII aliases match on word boundaries (case-insensitive);
               non-ASCII aliases (e.g. 上海港) match as substrings.
  2. country - the title names the node's country AND contains a maritime term
               (port, terminal, shipping, canal, ...), and the node is the only
               watchlist node in that country (so attribution is unambiguous).
               Disabled with osint.allow_country_match: false.
Articles that match nothing are dropped: OSINT is never broadcast to all nodes.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Dict, Iterable, List, Tuple


def _pattern(term: str):
    term = term.strip()
    if not term:
        return None
    if term.isascii():
        return re.compile(r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])", re.IGNORECASE)
    return re.compile(re.escape(term))


class EntityMatcher:
    def __init__(self, nodes: List[Dict], allow_country_match: bool = True,
                 maritime_terms: Iterable[str] = ("port", "terminal", "shipping", "canal")):
        self.allow_country_match = allow_country_match
        self.maritime = [_pattern(t) for t in maritime_terms]
        country_counts = Counter(str(n.get("country", "")).lower() for n in nodes)
        self.nodes = []
        for n in nodes:
            names = [n["name"]] + list(n.get("aliases") or [])
            pats = [p for p in (_pattern(a) for a in dict.fromkeys(names)) if p]
            country = str(n.get("country") or "")
            unique_country = country and country_counts[country.lower()] == 1
            self.nodes.append({
                "node_id": n["node_id"],
                "aliases": pats,
                "country": _pattern(country) if unique_country else None,
            })

    def match(self, title: str) -> List[Tuple[str, str]]:
        """Return [(node_id, match_type)] with match_type in {"alias", "country"}."""
        if not isinstance(title, str) or not title.strip():
            return []
        hits = []
        maritime = None
        for n in self.nodes:
            if any(p.search(title) for p in n["aliases"]):
                hits.append((n["node_id"], "alias"))
            elif self.allow_country_match and n["country"] is not None and n["country"].search(title):
                if maritime is None:
                    maritime = any(p.search(title) for p in self.maritime)
                if maritime:
                    hits.append((n["node_id"], "country"))
        return hits
