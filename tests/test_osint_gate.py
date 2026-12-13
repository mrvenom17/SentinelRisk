"""OSINT entity attribution and gate repair (Phase 3)."""

from __future__ import annotations

import pandas as pd
import pytest
import yaml

from conftest import ROOT
from ingest.gdelt_adapter import attribute_articles
from ingest.port_closure_adapter import PortClosureAdapter
from ingest.rss_ingest import entry_timestamp
from osint.entity_matcher import EntityMatcher
from osint.gate import OSINTGate
from pipeline.config import load_watchlist


def osint(rows):
    df = pd.DataFrame(rows, columns=["node_id", "timestamp", "title", "source", "confidence", "match_type"])
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df


def ctx(node="SHA-001", day="2023-01-02", **kw):
    return pd.DataFrame([{"node_id": node, "timestamp": pd.Timestamp(day), "wind_speed_ms": 5.0,
                          "precipitation_mm": 0.0, "flow_index": float("nan"), "has_flow_data": False,
                          "load_index": 1.0, **kw}])


CLOSE = ("SHA-001", "Typhoon closure", "port_closure_notice", 0.9, "validated")


# ---------------------------------------------------------------- entity matching
@pytest.fixture(scope="module")
def matcher():
    return EntityMatcher(load_watchlist(), allow_country_match=True,
                         maritime_terms=["port", "terminal", "shipping", "canal"])


def test_alias_matching_targets_specific_nodes(matcher):
    assert matcher.match("Typhoon shuts Yangshan terminals") == [("SHA-001", "alias")]
    assert matcher.match("Ever Given finally freed in the Suez Canal") == [("SUE-001", "alias")]
    assert set(n for n, _ in matcher.match("Congestion at the Port of Long Beach and Port of LA")) == {"LAX-001", "LGB-001"}
    assert matcher.match("上海港 恢复作业") == [("SHA-001", "alias")]


def test_no_broadcast_and_word_boundaries(matcher):
    assert matcher.match("Global shipping rates rise again") == []
    assert matcher.match("Liverpool beat Everton 2-0") == []           # alias is "Port of Liverpool", not "Liverpool"
    assert matcher.match("Suezmax tanker rates fall") == []             # 'Suez' must be a whole word
    assert matcher.match("George Santos indicted") == []


def test_country_match_only_for_unique_country(matcher):
    assert matcher.match("Germany port workers stage warning strike") == [("HAM-001", "country")]
    assert matcher.match("China port workers stage strike") == []       # 6 Chinese nodes -> ambiguous
    assert matcher.match("Germany wins the cup") == []                  # needs a maritime term


def test_attribute_articles_sets_publisher_sources(matcher):
    arts = pd.DataFrame({"timestamp": pd.to_datetime(["2021-03-24", "2021-03-24"]),
                         "title": ["Suez Canal blocked by Ever Given", "Football results"],
                         "domain": ["reuters.com", "bbc.co.uk"]})
    out = attribute_articles(arts, matcher, "gdelt", 0.4, 0.25)
    assert out[["node_id", "source", "match_type"]].values.tolist() == [["SUE-001", "gdelt:reuters.com", "alias"]]


def test_rss_undated_entries_dropped():
    assert entry_timestamp({"title": "x"}) is None
    assert entry_timestamp({"published": "Tue, 10 Jan 2023 08:00:00 GMT"}) == pd.Timestamp("2023-01-10 08:00:00")


def test_rss_feeds_are_xml_urls():
    feeds = yaml.safe_load((ROOT / "config/rss_feeds.yaml").read_text())["feeds"]
    assert len(feeds) >= 5
    for url in feeds.values():
        assert url.startswith("https://") and "rss-feeds" not in url


# ---------------------------------------------------------------- gate
def test_gate_output_carries_node_and_h3():
    g = OSINTGate(mode="backtest").gate_osint_signals(
        osint([(CLOSE[0], "2023-01-01", *CLOSE[1:]), (CLOSE[0], "2023-01-02", *CLOSE[1:])]),
        ctx(), {"SHA-001": "8430995ffffffff"})
    assert {"node_id", "h3_cell", "timestamp"} <= set(g.columns)
    assert g["h3_cell"].unique().tolist() == ["8430995ffffffff"]


def test_validated_incident_isin_fix_and_persistence_rule():
    gate = OSINTGate(mode="backtest")
    one_day = gate.gate_osint_signals(osint([(CLOSE[0], "2023-01-02", *CLOSE[1:])]), ctx())
    assert one_day.empty          # 0.5 + 0.25*(1/3) = 0.583 < 0.6 without cross-signal
    two_days = gate.gate_osint_signals(osint([(CLOSE[0], d, *CLOSE[1:]) for d in ("2023-01-01", "2023-01-02")]), ctx())
    assert two_days["timestamp"].dt.strftime("%Y-%m-%d").tolist() == ["2023-01-02"]  # day 1 has persistence 1
    assert two_days["has_validated_incident"].all()
    assert two_days["confidence"].iloc[-1] == pytest.approx(0.5 + 0.25 * 2 / 3)
    with_cross = gate.gate_osint_signals(osint([(CLOSE[0], "2023-01-02", *CLOSE[1:])]), ctx(wind_speed_ms=25.0))
    assert len(with_cross) == 1 and with_cross["has_weather_confirmation"].item()


def test_validated_closure_passes_live_gate_with_persistence():
    rows = [(CLOSE[0], d, *CLOSE[1:]) for d in ("2023-01-01", "2023-01-02")]
    assert len(OSINTGate(mode="live").gate_osint_signals(osint(rows), ctx())) == 1  # 2023-01-02 only (persistence 2)


def test_no_free_cross_signal_bonus_when_not_required():
    gate = OSINTGate(mode="backtest")
    rows = [("SHA-001", d, "t", "rss:gcaptain", 0.6, "alias") for d in ("2022-12-31", "2023-01-01", "2023-01-02")]
    assert gate.gate_osint_signals(osint(rows), ctx()).empty          # single source, no cross -> 0.25+0.25 = 0.5
    assert gate.compute_confidence(1, 3, cross_confirmed=False) == pytest.approx(0.5)
    passed = gate.gate_osint_signals(osint(rows), ctx(precipitation_mm=80.0))
    assert len(passed) == 1 and passed["confidence"].item() == pytest.approx(0.75)


def test_live_requires_multi_source_and_cross_signal():
    gate = OSINTGate(mode="live")
    rows = [("SHA-001", d, f"Shanghai port report {s} {d}", s, 0.4, "alias")
            for d in ("2023-01-01", "2023-01-02") for s in ("gdelt:a.com", "rss:gcaptain")]
    assert gate.gate_osint_signals(osint(rows), ctx()).empty               # no cross-signal
    out = gate.gate_osint_signals(osint(rows), ctx(load_index=0.2))       # port activity collapse
    assert len(out) == 1 and out["has_telemetry_confirmation"].item() and out["source_count"].item() == 2
    single = [r for r in rows if r[3] == "gdelt:a.com"]
    assert gate.gate_osint_signals(osint(single), ctx(load_index=0.2)).empty   # < min_sources


def test_event_type_overrides():
    gate = OSINTGate(mode="live")
    rows = [("SHA-001", d, f"Shanghai port report {s} {d}", s, 0.4, "alias")
            for d in ("2023-01-01", "2023-01-02") for s in ("gdelt:a.com", "rss:x")]
    assert gate.gate_osint_signals(osint(rows), ctx(), event_type="WEATHER").shape[0] == 1
    assert gate.gate_osint_signals(osint(rows), ctx(), event_type="STRIKE").empty


def test_closure_adapter_expands_incident_days():
    df = PortClosureAdapter().fetch("2021-07-20", "2021-07-31", [{"node_id": "SHA-001"}])
    assert df["timestamp"].dt.strftime("%Y-%m-%d").tolist() == ["2021-07-24", "2021-07-25", "2021-07-26", "2021-07-27"]
    assert (df["source"] == "port_closure_notice").all()


def test_backtest_pipeline_confirms_validated_closure(make_pipeline):
    from pipeline.core import PipelineOptions
    p = make_pipeline(options=PipelineOptions())   # OSINT on (local archives + validated incidents)
    f = p.run("2021-07-20", "2021-07-31", node_ids=["SHA-001"]).set_index("timestamp")
    assert f.loc["2021-07-25", "disruption_confirmed"] and f.loc["2021-07-25", "has_validated_incident"]
    assert f.loc["2021-07-25", "posture"] in ("WARNING", "CRITICAL")
    assert f.loc["2021-07-25", "disruption_score"] > 0
