"""Backtest scoring, negative controls, metrics, ablation and calibration (Phase 4)."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from backtesting.lead_time import LeadTimeCalculator
from backtesting.metrics import MetricsCalculator
from backtesting.runner import BacktestRunner, gate_event_class
from conftest import ROOT, FakeTelemetry, FakeWeather

CONF = date(2023, 3, 31)


def tl(postures, start=date(2023, 3, 1)):
    return [{"date": start + pd.Timedelta(days=i), "posture": p, "oci": 0.9, "risk_flag": False,
             "disruption_confirmed": False, "anomalous_signals": [], "data_status": "OK"} for i, p in enumerate(postures)]


@pytest.fixture
def runner(make_pipeline):
    return BacktestRunner(pipeline=make_pipeline(), events=[])


def test_negative_controls_score_tn_and_fp(runner):
    ctrl = {"node_id": "RTM-001", "event_type": "NO_DISRUPTION", "confirmation_date": CONF}
    assert runner.score_timeline(ctrl, tl(["NORMAL"] * 41))["outcome"] == "TRUE_NEGATIVE"
    assert runner.score_timeline(ctrl, tl(["NORMAL"] * 40 + ["WATCH"]))["outcome"] == "FALSE_POSITIVE"
    assert runner.score_timeline({**ctrl, "event_type": "NO_FAILURE"}, tl(["WARNING"] + ["NORMAL"] * 40))["outcome"] == "FALSE_POSITIVE"


def test_events_tp_fn_and_earliest_lead(runner):
    ev = {"node_id": "SHA-001", "event_type": "CONGESTION", "confirmation_date": CONF}
    # WARNING on day 5, WATCH on day 10: lead must use the EARLIEST (day 5 -> 26 days)
    p = ["NORMAL"] * 41
    p[4], p[9] = "WARNING", "WATCH"
    r = runner.score_timeline(ev, tl(p))
    assert r["outcome"] == "TRUE_POSITIVE" and r["lead_time_days"] == 26
    post_only = ["NORMAL"] * 31 + ["CRITICAL"] * 10
    assert runner.score_timeline(ev, tl(post_only))["outcome"] == "FALSE_NEGATIVE"


def test_lead_time_calculator_uses_min():
    d = {"first_watch": date(2023, 3, 10), "first_warning": date(2023, 3, 5), "first_critical": None}
    assert LeadTimeCalculator.get_first_escalation_date(d) == date(2023, 3, 5)
    assert LeadTimeCalculator.calculate_lead_time(date(2023, 3, 5), CONF) == 26
    assert LeadTimeCalculator.calculate_lead_time(date(2023, 4, 5), CONF) is None


def test_metrics_from_actual_counts():
    rows = ([{"outcome": "TRUE_POSITIVE", "lead_time_days": 10, "escalated_days": 5, "window_days": 41}] * 6
            + [{"outcome": "FALSE_NEGATIVE", "escalated_days": 0, "window_days": 41}] * 2
            + [{"outcome": "FALSE_POSITIVE", "escalated_days": 4, "window_days": 41}] * 2
            + [{"outcome": "TRUE_NEGATIVE", "escalated_days": 0, "window_days": 41}] * 3)
    m = MetricsCalculator().compute_metrics(rows)
    assert (m["true_positives"], m["false_negatives"], m["false_positives"], m["true_negatives"]) == (6, 2, 2, 3)
    assert m["precision"] == pytest.approx(6 / 8) and m["recall"] == pytest.approx(6 / 8)
    assert m["false_positive_rate"] == pytest.approx(2 / 5) and m["miss_rate"] == pytest.approx(2 / 8)
    assert m["f1_score"] == pytest.approx(0.75)
    assert m["escalated_day_rate_controls"] == pytest.approx(8 / (5 * 41))


def test_metrics_source_has_no_hardcoded_false_positives():
    src = (ROOT / "backtesting/metrics.py").read_text()
    assert "false_positives = 0" not in src


def test_runner_replays_through_shared_pipeline(make_pipeline):
    w = FakeWeather(storms={"SHA-001": [("2023-03-20", 28.0, 140.0), ("2023-03-21", 28.0, 140.0)]})
    # a real disruption: storm AND port calls collapse (healthy throughput would suppress weather-only alerts)
    t = FakeTelemetry(drops={"SHA-001": [(f"2023-03-{d}", 0) for d in range(20, 26)]})
    p = make_pipeline(weather=w, telemetry=t)
    events = [{"node_id": "SHA-001", "event_type": "HURRICANE_SHUTDOWN", "confirmation_date": CONF},
              {"node_id": "RTM-001", "event_type": "NO_DISRUPTION", "confirmation_date": CONF}]
    out = BacktestRunner(pipeline=p, events=events).run_backtest(output_dir=None)
    by = {r["node_id"]: r for r in out["event_results"]}
    # acute event: first escalation inside [T-3, T+3] is T-3 (the storm began on T-11)
    assert by["SHA-001"]["outcome"] == "TRUE_POSITIVE" and by["SHA-001"]["detection_offset_days"] == -3
    assert by["RTM-001"]["outcome"] == "TRUE_NEGATIVE"
    assert out["metrics"]["false_positive_rate_defined"] and out["metrics"]["precision"] == 1.0
    assert [c[0] for c in w.calls] == [["SHA-001"], ["RTM-001"]]   # target node only


def test_runner_has_no_forked_pipeline_code():
    src = (ROOT / "backtesting/runner.py").read_text()
    for forbidden in ("compute_oci(", "gate_osint_signals(", "compute_postures_batch(", "flag_risks("):
        assert forbidden not in src


def test_ablation_writes_comparison(tmp_path, make_pipeline):
    events = [{"node_id": "SHA-001", "event_type": "CONGESTION", "confirmation_date": CONF}]
    res = BacktestRunner(pipeline=make_pipeline(), events=events).run_ablation(output_dir=str(tmp_path))
    assert set(res) == {"weather_only", "osint_only", "oci_no_flow_suppression", "full_v1"}
    md = (tmp_path / "ablation_summary.md").read_text()
    for name in res:
        assert f"`{name}`" in md
    assert not res["osint_only"]["event_results"][0]["posture_timeline"][0]["data_status"] in ("OK", "PARTIAL")


def test_event_type_gate_classes():
    assert gate_event_class("HURRICANE_SHUTDOWN") == "WEATHER"
    assert gate_event_class("DOCKWORKER_STRIKE") == "STRIKE"
    assert gate_event_class("EXPORT_CONGESTION") == "CONGESTION"
    assert gate_event_class("WAR_SHUTDOWN") is None


def test_ground_truth_contains_controls():
    from backtesting.runner import load_events
    from backtesting.metrics import is_negative_control
    ev = load_events("backtesting/ground_truth_events.json")
    assert sum(is_negative_control(e) for e in ev) >= 2


def test_calibration_respects_ranges_and_uses_real_metrics(tmp_path, make_pipeline):
    from calibration.oci_weights import OCIWeightsCalibrator
    from features.oci import WEIGHT_KEYS
    events = [{"node_id": "SHA-001", "event_type": "CONGESTION", "confirmation_date": CONF},
              {"node_id": "RTM-001", "event_type": "NO_DISRUPTION", "confirmation_date": CONF}]
    cal = OCIWeightsCalibrator(runner=BacktestRunner(pipeline=make_pipeline(), events=events))
    cal.n_iterations, cal.every_nth, cal.weights_path = 8, 2, tmp_path / "w.json"
    for w in cal.candidates():
        assert sum(w.values()) == pytest.approx(1.0) and cal.in_ranges(w)
    rec = cal.calibrate()
    assert (tmp_path / "w.json").exists() and set(rec["calibrated_weights"]) == set(WEIGHT_KEYS)
    assert rec["train_metrics"]["total_events"] + rec["validation_metrics"]["total_events"] == 2
    assert "score = 0.5" not in (ROOT / "calibration/oci_weights.py").read_text()
