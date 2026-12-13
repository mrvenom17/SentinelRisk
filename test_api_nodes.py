#!/usr/bin/env python3
"""
Smoke check against a RUNNING API (the pytest suite covers the API offline):

    uvicorn dashboard.api:app --port 8000 &
    python test_api_nodes.py [http://localhost:8000/api/v1]

Exits non-zero unless /nodes returns every watchlist node (32) with valid fields.
"""

import sys

import requests

sys.path.insert(0, ".")
from pipeline.config import load_watchlist  # noqa: E402

POSTURES = {"NORMAL", "WATCH", "WARNING", "CRITICAL"}


def main(base: str) -> int:
    expected = {n["node_id"] for n in load_watchlist()}
    r = requests.get(f"{base}/nodes", timeout=10)
    r.raise_for_status()
    nodes = r.json()
    got = {n["node_id"] for n in nodes}
    bad = [n["node_id"] for n in nodes if n["posture"] not in POSTURES or not (0 <= n["oci"] <= 1)
           or n["lat"] is None or n["lon"] is None]
    print(f"API returned {len(nodes)} nodes (watchlist has {len(expected)})")
    if got != expected:
        print(f"missing: {sorted(expected - got)}  unexpected: {sorted(got - expected)}")
    if bad:
        print(f"invalid nodes: {bad}")
    return 0 if got == expected and not bad else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000/api/v1"))
