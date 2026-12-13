"""v1.1-experiment: throughput continuity proxy, headline matching, two-regime scoring, 46-window benchmark."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from backtesting.metrics import MetricsCalculator, is_negative_control, onset_type
from backtesting.runner import BacktestRunner, load_events
from conftest import FakeTelemetry, FakeWeather
from decision.posture import RuleBasedPostureDecision
from features.oci import OCICalculator
from features.operational_load import OperationalLoadCalculator
from ingest.gdelt_adapter import article_domain, attribute_articles
from osint.entity_matcher import EntityMatcher
from osint.gate import OSINTGate
from pipeline.config import load_watchlist

START, END = "2023-03-01", "2023-03-20"


# ---------------------------------------------------------------- throughput continuity proxy
def _frame(arrivals, volume=None, departures=None, conf="HIGH"):
    n = len(arrivals)
    return pd.DataFrame({"node_id": "A", "timestamp": pd.date_range("2023-01-01", periods=n),
                         "vessel_arrivals": arrivals, "vessel_departures": departures if departures is not None else np.nan,
                         "vessels_in_port": np.nan, "vessels_at_anchor": np.nan,
                         "cargo_volume": volume if volume is not None else np.nan, "telemetry_confidence": conf})


BASE = pd.DataFrame({"node_id": ["A", "A"], "metric": ["vessel_arrivals", "cargo_volume"], "mean": [20.0, 1000.0],
                     "std": [2.0, 100.0], "median": [20.0, 1000.0], "sample_count": [365, 365]})


def test_throughput_proxy_tracks_rolling_portcalls_vs_median():
    out = OperationalLoadCalculator().compute_all_metrics(_frame([20.0] * 10 + [6.0] * 7), BASE)
    assert out["flow_basis"].iloc[9] == "throughput_proxy" and out["has_flow_data"].iloc[9]
    assert out["flow_index"].iloc[9] == pytest.approx(1.0)
    assert out["flow_index"].iloc[-1] == pytest.approx(0.3)          # 7 days at 30% of median
    assert out["load_index"].iloc[-1] == pytest.approx(0.3)
    assert np.isnan(out["flow_index"].iloc[0])                         # < 4 valid days in the window


def test_throughput_proxy_blends_volume_equally():
    out = OperationalLoadCalculator().compute_all_metrics(_frame([20.0] * 7, volume=[500.0] * 7), BASE)
    assert out["flow_index"].iloc[-1] == pytest.approx((1.0 + 0.5) / 2)


def test_departures_ratio_preferred_and_missing_means_no_flow():
    calc = OperationalLoadCalculator()
    ratio = calc.compute_all_metrics(_frame([20.0] * 7, departures=[10.0] * 7), BASE)
    assert ratio["flow_basis"].iloc[-1] == "departures_ratio" and ratio["flow_index"].iloc[-1] == pytest.approx(0.5)
    missing = calc.compute_all_metrics(_frame([np.nan] * 7, conf="MISSING"), BASE)
    assert not missing["has_flow_data"].any() and missing["flow_index"].isna().all()


def test_oci_flow_thresholds():
    c = OCICalculator()
    comp = pd.DataFrame([dict(node_id="A", timestamp=pd.Timestamp("2023-01-01"), weather_stress=0.0, disruption_score=0.0,
                              operational_load_score=0.0, flow_continuity_score=0.0, waiting_pressure_score=0.0,
                              persistence_score=0.0, has_flow_data=True, flow_index=0.85, has_weather=True,
                              has_telemetry=True)])
    assert c.combine(comp)["flow_suppression"].item() == 0.1
    assert c.combine(comp.assign(flow_index=0.84))["flow_suppression"].item() == 0.0
    frame = pd.DataFrame({"node_id": ["A"], "timestamp": pd.to_datetime(["2023-01-01"]), "flow_index": [0.6],
                          "has_flow_data": [True], "telemetry_confidence": ["HIGH"], "adverse_signal_count": [0]})
    assert c.component_scores(frame)["flow_continuity_score"].item() == pytest.approx((0.75 - 0.6) / 0.75)


# ---------------------------------------------------------------- "busy/stormy != failing"
P = RuleBasedPostureDecision()


def test_weather_only_escalation_suppressed_when_throughput_intact():
    args = dict(oci=0.45, anomaly_flags=[True] * 3, anomaly_scores=[3.0, 3.0, 1.6], persistence_days=4,
                flow_index=0.95, flow_basis="throughput_proxy", anomaly_categories=["weather", "weather"])
    p, why = P.compute_posture(**args)
    assert p == "NORMAL" and why["rule"] == "throughput_intact" and why["suppressed_posture"] == "WARNING"
    # port-activity anomaly, confirmed OSINT, or disabled suppression -> not suppressed
    assert P.compute_posture(**{**args, "anomaly_categories": ["weather", "port_activity"]})[0] == "WARNING"
    assert P.compute_posture(**args, disruption_confirmed=True)[0] == "WARNING"
    assert RuleBasedPostureDecision(throughput_suppression=False).compute_posture(**args)[0] == "WARNING"
    # CRITICAL is never suppressed
    assert P.compute_posture(**{**args, "anomaly_scores": [3, 3, 3, 3], "anomaly_flags": [True] * 4})[0] == "CRITICAL"


@pytest.mark.parametrize("flow,expected", [(0.9, "NORMAL"), (0.6, "WATCH"), (0.35, "WARNING")])
def test_throughput_drop_escalates_in_calm_weather(flow, expected):
    assert P.compute_posture(0.95, [], [], 0, flow_index=flow, flow_basis="throughput_proxy")[0] == expected


def test_pipeline_storm_with_healthy_throughput_stays_normal(make_pipeline):
    storms = [(f"2023-03-{d:02d}", 26.0, 120.0) for d in range(10, 13)]
    p = make_pipeline(weather=FakeWeather(storms={"SHA-001": storms}))
    f = p.run(START, END, ["SHA-001"]).set_index("timestamp")
    row = f.loc["2023-03-12"]
    assert row["risk_flag"] and row["flow_basis"] == "throughput_proxy" and row["flow_index"] >= 0.85
    assert row["posture"] == "NORMAL" and row["posture_reasoning"]["rule"] == "throughput_intact"


def test_pipeline_throughput_drop_escalates_without_weather(make_pipeline):
    drops = [(f"2023-03-{d:02d}", 9) for d in range(5, 21)]   # ~45% of normal calls for two weeks
    f = make_pipeline(telemetry=FakeTelemetry(drops={"SHA-001": drops})).run(START, END, ["SHA-001"]).set_index("timestamp")
    assert f.loc["2023-03-14", "flow_index"] < 0.65
    assert f.loc["2023-03-14", "posture"] in ("WATCH", "WARNING", "CRITICAL")


# ---------------------------------------------------------------- headline matching
@pytest.fixture(scope="module")
def matcher():
    from pipeline.config import load_config
    oc = load_config()["osint"]
    return EntityMatcher(load_watchlist(), oc["allow_country_match"], oc["maritime_terms"])


def test_new_terminal_and_waterway_aliases(matcher):
    assert matcher.match("Meishan terminal hit by outbreak") == [("NGB-001", "alias")]
    assert matcher.match("Ships queue at Miraflores locks") == [("PAN-001", "alias")]
    assert matcher.match("Yangshan reopens after typhoon") == [("SHA-001", "alias")]


def test_city_needs_context_token(matcher):
    assert matcher.match("Typhoon forces Shanghai to halt container operations") == [("SHA-001", "city")]
    assert matcher.match("Shanghai stock market rallies") == []
    assert matcher.match("Hamburg dockworkers strike") == [("HAM-001", "city")]
    assert matcher.match("Liverpool striker signs new deal") == []     # 'striker' is not the token 'strike'


def test_alias_beats_city_in_same_headline(matcher):
    assert matcher.match("Yantian port in Shenzhen suspends operations") == [("YAN-001", "alias")]


def test_domain_extraction_and_syndication_dedupe(matcher):
    class A:  # minimal article record
        def __init__(self, **kw):
            self.__dict__.update(kw)
    assert article_domain(A(domain="WWW.Reuters.com")) == "reuters.com"
    assert article_domain(A(domain=None, source=None, url="https://www.gcaptain.com/x")) == "gcaptain.com"
    arts = pd.DataFrame({"timestamp": pd.to_datetime(["2021-03-24 08:00", "2021-03-24 09:00", "2021-03-24 10:00"]),
                         "title": ["Suez Canal blocked"] * 3, "domain": ["reuters.com", "reuters.com", "bbc.co.uk"]})
    out = attribute_articles(arts, matcher, "gdelt", 0.4, 0.25, 0.3)
    assert sorted(out["source"]) == ["gdelt:bbc.co.uk", "gdelt:reuters.com"]


# ---------------------------------------------------------------- multi-domain corroboration
def _osint(rows):
    df = pd.DataFrame(rows, columns=["node_id", "timestamp", "title", "source", "confidence", "match_type"])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df


CTX = pd.DataFrame([{"node_id": "SUE-001", "timestamp": pd.Timestamp("2021-03-24"), "wind_speed_ms": 5.0,
                     "precipitation_mm": 0.0, "flow_index": 1.0, "has_flow_data": True, "load_index": 1.0}])


def test_gdelt_only_needs_three_domains_within_48h():
    gate = OSINTGate(mode="backtest")
    three = [("SUE-001", "2021-03-23", "Giant container ship blocks Suez Canal", "gdelt:reuters.com", 0.4, "alias"),
             ("SUE-001", "2021-03-24", "Suez Canal authority suspends navigation", "gdelt:bbc.co.uk", 0.4, "alias"),
             ("SUE-001", "2021-03-24", "Tankers queue as Ever Given stays stuck", "gdelt:lloydslist.com", 0.4, "alias")]
    out = gate.gate_osint_signals(_osint(three), CTX)
    assert out["timestamp"].dt.strftime("%Y-%m-%d").tolist() == ["2021-03-24"] and out["source_count"].item() == 3
    two = three[:2]
    assert gate.gate_osint_signals(_osint(two), CTX).empty
    # outside 48h: the first article is 3 days earlier, so only 2 domains are inside the window
    far = [("SUE-001", "2021-03-21", *three[0][2:])] + three[1:]
    assert gate.gate_osint_signals(_osint(far), CTX).empty
    # same outlet repeated does not count as corroboration
    same = [("SUE-001", d, f"Suez story {i}", "gdelt:reuters.com", 0.4, "alias")
            for i, d in enumerate(("2021-03-23", "2021-03-24", "2021-03-24"))]
    assert gate.gate_osint_signals(_osint(same), CTX).empty


def test_gate_never_receives_event_type_by_default(make_pipeline):
    seen = []
    p = make_pipeline()
    orig = p.gate.gate_osint_signals
    p.gate.gate_osint_signals = lambda *a, **k: seen.append(a[3] if len(a) > 3 else k.get("event_type")) or orig(*a, **k)
    BacktestRunner(pipeline=p, events=[{"node_id": "SHA-001", "event_type": "DOCKWORKER_STRIKE",
                                         "confirmation_date": date(2023, 3, 20)}]).run_backtest(output_dir=None)
    assert seen == [None]


# ---------------------------------------------------------------- two-regime scoring + 46 windows
def tl(postures, start=date(2023, 3, 1)):
    return [{"date": start + pd.Timedelta(days=i), "posture": p, "oci": 0.9, "risk_flag": False,
             "disruption_confirmed": False, "anomalous_signals": [], "data_status": "OK"} for i, p in enumerate(postures)]


T = date(2023, 3, 31)   # index 30 in a timeline starting 2023-03-01


@pytest.fixture
def runner(make_pipeline):
    return BacktestRunner(pipeline=make_pipeline(), events=[])


def _p(*idx, n=41, level="WATCH"):
    p = ["NORMAL"] * n
    for i in idx:
        p[i] = level
    return p


def test_gradual_window_is_t_minus_30_to_t(runner):
    ev = {"node_id": "LAX-001", "event_type": "CONGESTION", "confirmation_date": T}
    r = runner.score_timeline(ev, tl(_p(10)))
    assert r["onset_type"] == "gradual" and r["outcome"] == "TRUE_POSITIVE" and r["detection_offset_days"] == -20
    assert runner.score_timeline(ev, tl(_p(31)))["outcome"] == "FALSE_NEGATIVE"   # T+1 is too late


def test_acute_window_is_t_plus_minus_3(runner):
    ev = {"node_id": "SUE-001", "event_type": "GROUNDING", "confirmation_date": T}
    early = runner.score_timeline(ev, tl(_p(10)))           # T-20: outside [T-3, T+3]
    assert early["onset_type"] == "acute" and early["outcome"] == "FALSE_NEGATIVE"
    post = runner.score_timeline(ev, tl(_p(32)))            # T+2
    assert post["outcome"] == "TRUE_POSITIVE" and post["detection_offset_days"] == 2 and post["lead_time_days"] is None
    same = runner.score_timeline(ev, tl(_p(27, 30)))        # T-3 counts
    assert same["detection_offset_days"] == -3 and same["lead_time_days"] == 3


def test_new_control_types_score_tn_fp(runner):
    for t in ("CONTROL_NORMAL", "CONTROL_WEATHER_STRESS"):
        ev = {"node_id": "RTM-001", "event_type": t, "confirmation_date": T}
        assert onset_type(ev) == "control"
        assert runner.score_timeline(ev, tl(_p()))["outcome"] == "TRUE_NEGATIVE"
        assert runner.score_timeline(ev, tl(_p(40)))["outcome"] == "FALSE_POSITIVE"


def test_stratified_metrics_and_specificity():
    rows = ([{"outcome": "TRUE_POSITIVE", "onset_type": "gradual", "detection_offset_days": -10, "lead_time_days": 10}] * 3
            + [{"outcome": "TRUE_POSITIVE", "onset_type": "acute", "detection_offset_days": 2}]
            + [{"outcome": "FALSE_NEGATIVE", "onset_type": "acute"}] * 3
            + [{"outcome": "TRUE_NEGATIVE"}] * 18 + [{"outcome": "FALSE_POSITIVE"}] * 5)
    m = MetricsCalculator().compute_metrics(rows)
    assert m["specificity"] == pytest.approx(18 / 23) and m["false_positive_rate"] == pytest.approx(5 / 23)
    assert m["by_onset"]["gradual"]["recall"] == 1.0 and m["by_onset"]["gradual"]["median_offset_days"] == -10
    assert m["by_onset"]["acute"]["recall"] == pytest.approx(0.25) and m["by_onset"]["acute"]["mean_offset_days"] == 2


def test_balanced_46_window_ground_truth():
    ev = load_events("backtesting/ground_truth_events.json")
    controls = [e for e in ev if is_negative_control(e)]
    events = [e for e in ev if not is_negative_control(e)]
    assert len(ev) == 46 and len(controls) == 23 and len(events) == 23
    assert all(e["onset_type"] in ("gradual", "acute") for e in events)
    added = [e for e in controls if e["event_type"].startswith("CONTROL_")]
    assert len(added) == 21
    for e in added:
        assert date(2019, 1, 1) <= e["start_date"] and e["end_date"] <= date(2024, 12, 31)
        assert (e["end_date"] - e["start_date"]).days == 40
    nodes = {n["node_id"] for n in load_watchlist()}
    assert {e["node_id"] for e in ev} <= nodes


def test_calibration_split_is_stratified(make_pipeline):
    from calibration.oci_weights import OCIWeightsCalibrator
    ev = load_events("backtesting/ground_truth_events.json")
    cal = OCIWeightsCalibrator(runner=BacktestRunner(pipeline=make_pipeline(), events=ev))
    train, val = cal.split(ev)
    assert sorted(train + val) == list(range(46)) and not set(train) & set(val)
    n_ctrl = lambda idx: sum(is_negative_control(ev[i]) for i in idx)
    assert n_ctrl(val) == len(val) - n_ctrl(val) == 5
