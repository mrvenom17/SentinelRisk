"""
Cross-domain syndicated-headline deduplication (fixed rule, not tuned on controls).

normalize_title: lowercase, strip trailing publisher suffixes (" - Reuters",
" | BBC", " — Bloomberg", " _ 南方网", ...: a trailing segment of <= 4 words after
a separator), strip punctuation, collapse whitespace.
title_tokens: word set minus English stopwords; tokens containing CJK characters
(no spaces between words) are expanded to character bigrams so reprints with small
edits still overlap.
cluster_stories: single-linkage clustering by token Jaccard >= threshold. Each
cluster is one story; the gate counts each story as at most one independent source
(credited to its earliest outlet).
"""

from __future__ import annotations

import re
from typing import Dict, List, Set

CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯]")
STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "in", "on", "at", "to", "for", "from", "by", "with", "as", "is",
    "are", "was", "were", "be", "been", "it", "its", "this", "that", "after", "over", "into", "amid", "new",
}


SUFFIX = re.compile(r"\s+(?:-|\||—|–|_|::)\s+([^\-|—–_:]*)$")


def normalize_title(title: str) -> str:
    t = str(title or "").strip().lower()
    while True:
        m = SUFFIX.search(t)
        # strip a short trailing segment (publisher / section name) when the headline before it
        # is substantial: >= 4 words, or >= 6 CJK characters (CJK titles have no spaces)
        head = t[:m.start()] if m else ""
        substantial = len(head.split()) >= 4 or len(CJK.findall(head)) >= 6
        if m and 1 <= len(m.group(1).split()) <= 4 and substantial:
            t = t[:m.start()].rstrip()
            continue
        break
    t = re.sub(r"[^\w\s]", " ", t, flags=re.UNICODE).replace("_", " ")
    return re.sub(r"\s+", " ", t).strip()


def title_tokens(title: str) -> Set[str]:
    tokens: Set[str] = set()
    for w in normalize_title(title).split():
        if CJK.search(w):
            tokens |= {w[i:i + 2] for i in range(len(w) - 1)} if len(w) > 1 else {w}
        elif w not in STOPWORDS:
            tokens.add(w)
    return tokens


def jaccard(a: Set[str], b: Set[str]) -> float:
    return len(a & b) / len(a | b) if (a or b) else 0.0


def cluster_stories(items: List[Dict], threshold: float) -> List[Dict]:
    """
    items: [{title, source, timestamp}], any order. Returns clusters sorted by earliest time:
    [{title, earliest, source (earliest outlet), size, sources}].
    """
    items = sorted(items, key=lambda x: (x["timestamp"], str(x["source"])))
    toks = [title_tokens(i["title"]) for i in items]
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(items)):
        for j in range(i):
            if jaccard(toks[i], toks[j]) >= threshold:
                parent[find(i)] = find(j)
    groups: Dict[int, List[int]] = {}
    for i in range(len(items)):
        groups.setdefault(find(i), []).append(i)
    clusters = []
    for members in groups.values():
        first = items[members[0]]
        clusters.append({"title": first["title"], "earliest": first["timestamp"], "source": str(first["source"]),
                         "size": len(members), "sources": sorted({str(items[m]["source"]) for m in members})})
    return sorted(clusters, key=lambda c: (c["earliest"], c["source"]))


def independent_sources(clusters: List[Dict]) -> List[str]:
    """Each story counts once, credited to its earliest outlet; one outlet counts once."""
    return sorted({c["source"] for c in clusters})
