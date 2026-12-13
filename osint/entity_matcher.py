"""
Attribute OSINT article titles to specific watchlist nodes.

Rules (deterministic, auditable), first match wins per node:
  1. alias   - the title contains the node name or one of its `aliases` (explicit
               port / terminal / canal / waterway names). ASCII aliases match on word
               boundaries (case-insensitive); non-ASCII aliases (e.g. 上海港) as substrings.
  2. city    - the title contains the node's `city` AND at least one maritime /
               disruption context token (port, harbour, terminal, container, vessel,
               ship, cargo, dockworker, strike, canal, blockade, closure, typhoon,
               hurricane, monsoon, flood, congestion; osint.context_terms).
  3. country - (optional, osint.allow_country_match) the title names the node's country
               AND a context token, and the node is the only watchlist node there.
If any alias matches, city/country matches in the same headline are discarded.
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
    def __init__(self, nodes: List[Dict], allow_country_match: bool = False,
                 maritime_terms: Iterable[str] = ("port", "harbour", "harbor", "terminal", "container", "vessel",
                                                  "ship", "cargo", "dockworker", "strike", "canal", "blockade",
                                                  "closure", "typhoon", "hurricane", "monsoon", "flood", "congestion")):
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
                "city": _pattern(str(n["city"])) if n.get("city") else None,
            })

    def match(self, title: str) -> List[Tuple[str, str]]:
        """Return [(node_id, match_type)] with match_type in {"alias", "city", "country"}."""
        if not isinstance(title, str) or not title.strip():
            return []
        hits = []
        maritime = None
        for n in self.nodes:
            if any(p.search(title) for p in n["aliases"]):
                hits.append((n["node_id"], "alias"))
            else:
                for kind, pat in (("city", n["city"]), ("country", n["country"] if self.allow_country_match else None)):
                    if pat is not None and pat.search(title):
                        if maritime is None:
                            maritime = any(p.search(title) for p in self.maritime)
                        if maritime:
                            hits.append((n["node_id"], kind))
                            break
        # an explicit port/terminal alias is more specific than a city/country mention:
        # "Yantian port in Shenzhen" is attributed to YAN-001 only.
        if any(k == "alias" for _, k in hits):
            hits = [h for h in hits if h[1] == "alias"]
        return hits
