"""
Explicit Posture Logic - Level-4 Requirement

Purpose: Map OCI values to standardized postures.

Simple, auditable, rule-based posture assignment.
"""

from typing import Dict, Optional
import logging

logger = logging.getLogger(__name__)


def posture_from_oci(oci: float) -> str:
    """
    Map OCI value to posture.
    
    Args:
        oci: Operational Conditions Index [0, 100]
    
    Returns:
        Posture string: 'NORMAL', 'WATCH', 'WARNING', or 'DISRUPTION'
    """
    if oci < 30:
        return "NORMAL"
    elif oci < 55:
        return "WATCH"
    elif oci < 75:
        return "WARNING"
    else:
        return "DISRUPTION"


def compute_posture_with_confidence(oci: float, confidence_score: Optional[float] = None) -> Dict:
    """
    Compute posture with confidence from OCI.
    
    Args:
        oci: Operational Conditions Index [0, 100]
        confidence_score: Optional confidence score [0, 1]
    
    Returns:
        Dict with 'oci', 'posture', and 'confidence' keys
    """
    posture = posture_from_oci(oci)
    
    # Default confidence based on OCI range
    if confidence_score is None:
        if oci < 30 or oci >= 75:
            confidence_score = 0.8  # High confidence at extremes
        elif 30 <= oci < 55:
            confidence_score = 0.6  # Medium confidence in WATCH range
        else:
            confidence_score = 0.7  # Medium-high confidence in WARNING range
    
    return {
        "oci": oci,
        "posture": posture,
        "confidence": confidence_score
    }
