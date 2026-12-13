"""OCI math and decision posture rules (Phase 2)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest
import yaml

from conftest import ROOT
from decision.posture import RuleBasedPostureDecision
from features.oci import WEIGHT_KEYS, OCICalculator, check_weights


def comp(**kw):
    base = dict(node_id="A", timestamp=pd.Timestamp("2023-01-01"), weather_stress=0.0, disruption_score=0.0,
                operational_load_score=0.0, flow_continuity_score=0.0, waiting_pressure_score=0.0,
                persistence_score=0.0, has_flow_data=False, flow_index=np.nan, has_weather=True, has_telemetry=False)
    base.update(kw)
    return pd.DataFrame([base])


def test_default_weights_include_flow_and_sum_to_one():
    cfg = yaml.safe_load((ROOT / "config/settings.yaml").read_text())
    w = cfg["oci"]["default_weights"]
    assert set(w) == set(WEIGHT_KEYS) and w["flow_continuity_weight"] == 0.15
    assert math.isclose(sum(w.values()), 1.0)
    with pytest.raises(ValueError, match="sum to 1.0"):
        check_weights({**w, "weather_weight": 0.5})


def test_flow_continuity_contributes_to_stress():
    c = OCICalculator()
    out = c.combine(comp(flow_continuity_score=1.0, has_flow_data=True, flow_index=0.0))
    assert math.isclose(out["oci"].item(), 1 - 0.15)


def test_no_free_suppression_without_flow_telemetry():
    c = OCICalculator()
    out = c.combine(comp(weather_stress=0.5))  # no flow data
    assert out["flow_suppression"].item() == 0.0
    assert math.isclose(out["oci"].item(), 1 - 0.25 * 0.5)


def test_suppression_only_with_healthy_flow_data():
    c = OCICalculator()
    healthy = c.combine(comp(weather_stress=0.8, has_flow_data=True, flow_index=0.9))
    degraded = c.combine(comp(weather_stress=0.8, has_flow_data=True, flow_index=0.75))
    assert healthy["flow_suppression"].item() == 0.1 and degraded["flow_suppression"].item() == 0.0
    assert math.isclose(healthy["oci"].item(), 1 - (0.2 - 0.1))
    off = OCICalculator(flow_suppression_enabled=False).combine(comp(weather_stress=0.8, has_flow_data=True, flow_index=0.9))
    assert off["flow_suppression"].item() == 0.0


def test_disruption_joins_on_node_id_without_keyerror():
    """Gated OSINT rows carry node_id + h3_cell; OCI must join them (was KeyError 'h3_cell')."""
    frame = pd.DataFrame({"node_id": ["A", "B"], "timestamp": pd.to_datetime(["2023-01-02"] * 2),
                          "wind_speed_ms": [5.0, 5.0], "precipitation_mm": [0.0, 0.0], "temp_celsius": [25.0, 25.0],
                          "telemetry_confidence": "MISSING", "adverse_signal_count": 0})
    gated = pd.DataFrame({"node_id": ["A"], "h3_cell": ["x"], "timestamp": pd.to_datetime(["2023-01-01"]),
                          "confidence": [0.8]})
    out = OCICalculator().compute_oci(frame, gated).set_index("node_id")
    assert out.loc["A", "disruption_score"] == 0.8 and out.loc["B", "disruption_score"] == 0.0
    assert out.loc["A", "oci"] < out.loc["B", "oci"]


def test_oci_coverage_reflects_missing_components():
    full = OCICalculator().combine(comp(has_weather=True, has_telemetry=True, has_flow_data=True, flow_index=1.0))
    none = OCICalculator().combine(comp(has_weather=False))
    assert full["oci_coverage"].item() == pytest.approx(1.0)
    assert none["oci_coverage"].item() == pytest.approx(0.25 + 0.10)


# ---------------------------------------------------------------- posture rules
P = RuleBasedPostureDecision()


def test_posture_config_consolidated_under_decision():
    cfg = yaml.safe_load((ROOT / "config/settings.yaml").read_text())
    assert "posture" not in cfg and "decision" in cfg


def test_flow_rules_only_with_flow_data():
    assert P.compute_posture(0.9, [], [], 0, flow_index=0.2)[0] == "CRITICAL"
    assert P.compute_posture(0.9, [], [], 0, flow_index=0.5)[0] == "WARNING"
    assert P.compute_posture(0.9, [], [], 0, flow_index=float("nan"))[0] == "NORMAL"
    assert P.compute_posture(0.9, [], [], 0, flow_index=None)[0] == "NORMAL"


@pytest.mark.parametrize("oci,expected", [(0.75, "NORMAL"), (0.6, "WATCH"), (0.4, "WARNING"), (0.2, "CRITICAL")])
def test_oci_bands(oci, expected):
    assert P.compute_posture(oci, [], [], 0)[0] == expected


def test_anomaly_and_persistence_escalation():
    assert P.compute_posture(0.9, [True] * 2, [1.6, 1.7], 0)[0] == "WATCH"
    assert P.compute_posture(0.9, [True] * 3, [1.6, 1.7, 1.8], 0)[0] == "WARNING"
    assert P.compute_posture(0.9, [True] * 4, [2.6, 2.7, 3.0, 4.0], 0)[0] == "CRITICAL"
    assert P.compute_posture(0.9, [], [], 3)[0] == "WATCH"
    assert P.compute_posture(0.9, [], [], 7)[0] == "WARNING"
    assert P.compute_posture(0.9, [], [], 14)[0] == "CRITICAL"


def test_osint_floor_and_validated_incident():
    assert P.compute_posture(0.9, [], [], 0, disruption_confirmed=True)[0] == "WATCH"
    assert P.compute_posture(0.9, [], [], 0, disruption_confirmed=True, validated_incident=True)[0] == "WARNING"


def test_missing_data_is_normal_with_reason():
    p, why = P.compute_posture(0.5, [True] * 3, [3, 3, 3], 10, data_status="MISSING")
    assert p == "NORMAL" and why["rule"] == "insufficient_data"


def test_busy_but_healthy():
    p, why = P.compute_posture(0.6, [], [], 0, load_index=2.0, flow_index=0.9)
    assert p == "NORMAL" and why["rule"] == "busy_but_healthy"


def test_batch_parses_lists_and_nan():
    df = pd.DataFrame([{"oci": 0.9, "anomaly_flags": "[true, true]", "anomaly_scores": "[1.6, 1.6]",
                        "persistence_days": 0, "load_index": np.nan, "flow_index": np.nan, "wait_pressure": np.nan,
                        "data_status": "OK", "disruption_confirmed": False, "has_validated_incident": False}])
    out = P.compute_postures_batch(df)
    assert out["posture"].item() == "WATCH" and out["posture_reasoning"].item()["anomaly_count"] == 2
