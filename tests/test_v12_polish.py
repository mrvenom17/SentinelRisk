"""v1.2-polish: syndicated-headline dedup, leak-free k-day persistence, control audit."""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date

import pandas as pd
import pytest

from backtesting.runner import BacktestRunner, alert_days, max_streak
from conftest import ROOT, FakeTelemetry, FakeWeather
from osint.dedup import cluster_stories, independent_sources, normalize_title, title_tokens
from osint.gate import OSINTGate

NINGBO = [
    ("news.southcn.com", "空箱堆港 ？ 记者实地探访宁波舟山港真实情况 _ 南方网"),
    ("stcn.com", "空箱堆港 ？ 记者实地探访宁波舟山港真实情况"),
    ("news.cnnb.com.cn", "空箱堆港 ？ 央视记者实地探访宁波舟山港真实情况 - 新闻中心 - 中国宁波网"),
    ("sohu.com", "空箱堆港 ？ 记者实地探访宁波舟山港真实情况 _ 集装箱 _ 港口 _ 码头"),
    ("news.cyol.com", "空箱堆港 ？ 记者实地探访宁波舟山港真实情况"),
    ("news.cnfol.com", "空箱堆港 ？ 记者实地探访宁波舟山港真实情况 _ 国内财经 _ 财经 _ 中金在线"),
    ("chinanews.com.cn", "空箱堆港 ？ 记者实地探访宁波舟山港真实情况 - 中新网"),
]
DISTINCT = [
    ("reuters.com", "Giant container ship blocks Suez Canal - Reuters"),
    ("bbc.co.uk", "Suez Canal authority suspends navigation | BBC News"),
    ("lloydslist.com", "Tankers reroute around Cape as Ever Given stays stuck"),
]


def _osint(node, items, day="2023-03-20"):
    df = pd.DataFrame([{"node_id": node, "timestamp": pd.Timestamp(day), "title": t, "source": f"gdelt:{d}",
                        "confidence": 0.4, "match_type": "alias"} for d, t in items])
    return df


# ---------------------------------------------------------------- dedup
def test_normalization_strips_publisher_suffixes_only():
    assert normalize_title("Giant container ship blocks Suez Canal - Reuters") == "giant container ship blocks suez canal"
    assert normalize_title("Suez Canal authority suspends navigation | BBC News") == "suez canal authority suspends navigation"
    assert normalize_title("Port of LA - congestion eases") == "port of la congestion eases"   # short headline kept whole
    assert "the" not in title_tokens("The port of Rotterdam reopens")


def test_seven_syndicated_reprints_are_one_source():
    clusters = cluster_stories([{"title": t, "source": f"gdelt:{d}", "timestamp": pd.Timestamp("2023-03-20")}
                                for d, t in NINGBO], 0.75)
    assert len(clusters) == 1 and clusters[0]["size"] == 7 and len(independent_sources(clusters)) == 1


def test_three_distinct_headlines_stay_three_sources():
    clusters = cluster_stories([{"title": t, "source": f"gdelt:{d}", "timestamp": pd.Timestamp("2021-03-24")}
                                for d, t in DISTINCT], 0.75)
    assert len(clusters) == 3 and len(independent_sources(clusters)) == 3


def test_gate_blocks_syndication_but_passes_corroboration():
    gate = OSINTGate(mode="backtest")
    ctx = pd.DataFrame([{"node_id": "NGB-001", "timestamp": pd.Timestamp("2023-03-20"), "wind_speed_ms": 20.5,
                         "precipitation_mm": 0, "flow_index": 1.0, "has_flow_data": True, "load_index": 1.0}])
    assert gate.gate_osint_signals(_osint("NGB-001", NINGBO), ctx).empty   # 7 outlets, 1 story
    rows = pd.concat([_osint("SUE-001", DISTINCT[:1], "2021-03-23"), _osint("SUE-001", DISTINCT[1:], "2021-03-24")])
    ctx2 = ctx.assign(node_id="SUE-001", timestamp=pd.Timestamp("2021-03-24"))
    out = gate.gate_osint_signals(rows, ctx2)
    assert len(out) == 1 and out["source_count"].item() == 3 and out["raw_source_count"].item() == 3
    assert [c["size"] for c in out["story_clusters"].item()] == [1, 1, 1]


def test_cluster_keeps_earliest_timestamp_and_outlet():
    items = [{"title": NINGBO[1][1], "source": "gdelt:b.com", "timestamp": pd.Timestamp("2023-03-21")},
             {"title": NINGBO[0][1], "source": "gdelt:a.com", "timestamp": pd.Timestamp("2023-03-20")}]
    c = cluster_stories(items, 0.75)[0]
    assert c["earliest"] == pd.Timestamp("2023-03-20") and c["source"] == "gdelt:a.com" and c["size"] == 2


# ---------------------------------------------------------------- k-day persistence (no look-ahead)
def tl(postures, start=date(2023, 3, 1)):
    return [{"date": start + pd.Timedelta(days=i), "posture": p, "oci": 0.9, "risk_flag": False,
             "disruption_confirmed": False, "anomalous_signals": [], "data_status": "OK"} for i, p in enumerate(postures)]


def test_alert_triggers_on_kth_day_of_streak():
    t = tl(["NORMAL", "WATCH", "WATCH", "WATCH", "NORMAL", "WARNING", "NORMAL"])
    d = lambda i: date(2023, 3, 1) + pd.Timedelta(days=i)
    assert alert_days(t, 1) == [d(1), d(2), d(3), d(5)]
    assert alert_days(t, 2) == [d(2), d(3)]          # trigger = day 2 of the streak, not day 1
    assert alert_days(t, 3) == [d(3)]
    assert alert_days(t, 4) == []
    assert max_streak(t) == 3


def test_alert_days_ignore_isolated_blips_and_gaps():
    blips = tl(["WATCH", "NORMAL", "WATCH", "NORMAL", "WARNING"])
    assert alert_days(blips, 2) == []
    gap = [{"date": date(2023, 3, 1), "posture": "WATCH"}, {"date": date(2023, 3, 3), "posture": "WATCH"}]
    assert alert_days(gap, 2) == []                   # non-contiguous calendar days do not form a streak


def test_no_lookahead_prefix_invariance():
    """The alert status of day d never depends on days after d."""
    p = ["NORMAL", "WATCH", "WATCH", "NORMAL", "WATCH", "WATCH", "WATCH", "NORMAL"]
    for k in (1, 2, 3):
        full = alert_days(tl(p), k)
        for cut in range(1, len(p) + 1):
            prefix = alert_days(tl(p[:cut]), k)
            assert prefix == [x for x in full if x < date(2023, 3, 1) + pd.Timedelta(days=cut)]


@pytest.fixture
def runner(make_pipeline):
    return BacktestRunner(pipeline=make_pipeline(), events=[])


T = date(2023, 3, 31)  # index 30


def test_k_scoring_uses_kth_day_offsets(runner):
    p = ["NORMAL"] * 41
    p[29] = p[30] = p[31] = "WATCH"                   # streak T-1 .. T+1
    acute = {"node_id": "SUE-001", "event_type": "GROUNDING", "confirmation_date": T}
    assert runner.score_timeline(acute, tl(p), 1)["detection_offset_days"] == -1
    assert runner.score_timeline(acute, tl(p), 2)["detection_offset_days"] == 0
    assert runner.score_timeline(acute, tl(p), 3)["detection_offset_days"] == 1
    assert runner.score_timeline(acute, tl(p), 4)["outcome"] == "FALSE_NEGATIVE"
    gradual = {"node_id": "LAX-001", "event_type": "CONGESTION", "confirmation_date": T}
    # streak starting T-1: k=3 trigger is T+1, outside [T-30, T] -> FN (no credit for future days)
    assert runner.score_timeline(gradual, tl(p), 3)["outcome"] == "FALSE_NEGATIVE"


def test_controls_with_blips_become_tn_at_higher_k(runner):
    p = ["NORMAL"] * 41
    p[5] = "WATCH"
    p[20] = p[21] = "WARNING"
    ctrl = {"node_id": "RTM-001", "event_type": "CONTROL_NORMAL", "confirmation_date": T}
    assert [runner.score_timeline(ctrl, tl(p), k)["outcome"] for k in (1, 2, 3)] == \
           ["FALSE_POSITIVE", "FALSE_POSITIVE", "TRUE_NEGATIVE"]


def test_persistence_sensitivity_rescoring(make_pipeline):
    events = [{"node_id": "SHA-001", "event_type": "CONTROL_NORMAL", "confirmation_date": date(2023, 3, 31)}]
    out = BacktestRunner(pipeline=make_pipeline(), events=events).run_backtest(output_dir=None)
    assert set(out["persistence_sensitivity"]) == {"1", "2", "3"}
    assert out["persistence_sensitivity"]["1"]["true_negatives"] + out["persistence_sensitivity"]["1"]["false_positives"] == 1


# ---------------------------------------------------------------- control audit
def test_audit_controls_script(tmp_path, make_pipeline):
    storms = [(f"2023-03-{d:02d}", 26.0, 120.0) for d in range(10, 14)]
    p = make_pipeline(weather=FakeWeather(storms={"RTM-001": storms}),
                      telemetry=FakeTelemetry(missing_nodes={"RTM-001"}))
    gt = [{"node_id": "RTM-001", "event_type": "CONTROL_WEATHER_STRESS", "onset_type": "control",
           "start_date": "2023-03-01", "confirmation_date": "2023-03-31", "end_date": "2023-04-10",
           "description": "test window", "verification": "unverified (test)"}]
    (tmp_path / "gt.json").write_text(json.dumps(gt))
    from backtesting.runner import load_events
    BacktestRunner(pipeline=p, events=load_events(str(tmp_path / "gt.json"))).run_backtest(output_dir=str(tmp_path))
    out = tmp_path / "control_audit.md"
    r = subprocess.run([sys.executable, "scripts/audit_controls.py", "--results", str(tmp_path / "backtest_results.json"),
                        "--ground-truth", str(tmp_path / "gt.json"), "--output", str(out)],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    md = out.read_text()
    assert "RTM-001" in md and "unverified (test)" in md and "NW Europe winter storm season" in md
    assert "Max streak" in md and "z wind" in md


def test_audit_runs_on_repository_results(tmp_path):
    if not (ROOT / "backtesting/reports/backtest_results.json").exists():
        pytest.skip("no backtest results yet")
    r = subprocess.run([sys.executable, "scripts/audit_controls.py", "--output", str(tmp_path / "audit.md")],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (tmp_path / "audit.md").read_text().startswith("# Control-window audit")
