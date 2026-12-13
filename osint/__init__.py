"""OSINT gating and entity attribution."""

from .entity_matcher import EntityMatcher
from .gate import OSINTGate

__all__ = ["EntityMatcher", "OSINTGate"]
