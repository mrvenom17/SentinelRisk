"""PostgreSQL schema/functions, services and FastAPI payloads (Phase 5)."""

from __future__ import annotations

from datetime import datetime

import psycopg2
import pytest
from fastapi.testclient import TestClient
from psycopg2.extras import RealDictCursor

import dashboard.api as api
from conftest import ROOT
from dashboard.alert_service import AlertService
from dashboard.dashboard_service import DashboardService


def snap(service, node, ts, posture, **kw):
    return service.record_posture_snapshot(node_id=node, timestamp=datetime.fromisoformat(ts), posture=posture,
                                           oci=kw.pop("oci", 0.8), confidence="LOW", contributing_signals=[],
                                           explanation="t", baseline_comparison="", signal_details=[], **kw)


def q(conn, sql, params=()):
    conn.rollback()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


# ---------------------------------------------------------------- SQL
def test_severity_rank_is_numeric(db):
    r = q(db, "SELECT severity_rank('WATCH') a, severity_rank('WARNING') b, severity_rank('CRITICAL') c, "
              "'WATCH' <= 'WARNING' AS lexicographic")[0]
    assert (r["a"], r["b"], r["c"]) == (1, 2, 3) and r["lexicographic"] is False


@pytest.mark.parametrize("target", ["WATCH", "WARNING", "CRITICAL"])
def test_upgrades_emit_alerts_for_all_severities(db, target):
    s = AlertService()
    snap(s, "SHA-001", "2023-01-01", "NORMAL")
    snap(s, "SHA-001", "2023-01-02", target)
    alerts = q(db, "SELECT alert_type, severity FROM alerts WHERE node_id = 'SHA-001'")
    assert alerts == [{"alert_type": "posture_upgrade", "severity": target}]


def test_backfilled_snapshots_do_not_alert(db):
    s = AlertService()
    snap(s, "HKG-001", "2023-01-05", "NORMAL")
    snap(s, "HKG-001", "2023-01-01", "CRITICAL")  # older than newest
    assert q(db, "SELECT COUNT(*) n FROM alerts WHERE node_id = 'HKG-001'")[0]["n"] == 0


def test_upsert_is_idempotent_and_stores_operational_fields(db):
    s = AlertService()
    for _ in range(2):
        snap(s, "SIN-001", "2023-02-01", "WATCH", load_index=1.7, flow_index=None, wait_pressure=1.2,
             posture_reasoning={"rule": "multi_factor"}, data_latency_seconds=3600, risk_type="logistics_risk",
             data_status="PARTIAL", decision_hint="Review schedules")
    rows = q(db, "SELECT * FROM node_postures WHERE node_id = 'SIN-001' AND timestamp > '1970-01-01'")
    assert len(rows) == 1
    status = q(db, "SELECT load_index, flow_index, wait_pressure, posture_reasoning, data_status FROM node_status "
                   "WHERE node_id = 'SIN-001'")[0]
    assert status == {"load_index": 1.7, "flow_index": None, "wait_pressure": 1.2,
                      "posture_reasoning": {"rule": "multi_factor"}, "data_status": "PARTIAL"}


def test_placeholder_never_shadows_real_snapshot(db):
    ph = q(db, "SELECT timestamp FROM node_postures WHERE node_id = 'RTM-001'")
    assert [r["timestamp"] for r in ph] == [datetime(1970, 1, 1)]
    snap(AlertService(), "RTM-001", "2022-03-01", "WARNING")
    cur = q(db, "SELECT posture FROM current_postures WHERE node_id = 'RTM-001'")[0]
    assert cur["posture"] == "WARNING"


def test_sync_uses_real_h3_cells(db):
    from spatial.h3_index import H3Indexer
    rows = {r["node_id"]: r["h3_cell"] for r in q(db, "SELECT node_id, h3_cell FROM nodes")}
    assert len(rows) == 32 and rows["SHA-001"] == H3Indexer().cell(31.2304, 121.4737)
    assert not any(v.startswith("h3_") for v in rows.values())


def test_schema_is_idempotent_and_audit_log_append_only(db):
    from dashboard.db import apply_schema
    apply_schema(db)
    apply_schema(db)
    assert q(db, "SELECT COUNT(*) n FROM alert_rules")[0]["n"] == 3
    db.rollback()
    with db.cursor() as cur:
        cur.execute("INSERT INTO audit_log (event_type, action) VALUES ('t', 't')")
        db.commit()
        with pytest.raises(psycopg2.Error, match="append-only"):
            cur.execute("DELETE FROM audit_log")
    db.rollback()


def test_dashboard_summary_uses_dict_rows(db):
    snap(AlertService(), "SHA-001", "2023-01-02", "WARNING")
    s = DashboardService().get_dashboard_summary()
    assert s["total_nodes"] == 32 and s["posture_counts"]["WARNING"] == 1


def test_sync_briefs_upserts(db, make_pipeline):
    from conftest import FakeWeather
    from output.brief_generator import BriefGenerator
    f = make_pipeline(weather=FakeWeather(storms={"SHA-001": [("2023-03-10", 26.0, 120.0), ("2023-03-11", 26.0, 120.0)]})) \
        .run("2023-03-01", "2023-03-20", ["SHA-001"])
    bg = BriefGenerator()
    briefs = bg.generate_briefs(f) + bg.snapshots(f)
    n = DashboardService().sync_briefs_to_dashboard(briefs)
    assert n == len(briefs)
    assert q(db, "SELECT timestamp FROM current_postures WHERE node_id = 'SHA-001'")[0]["timestamp"] == datetime(2023, 3, 20)


# ---------------------------------------------------------------- API
@pytest.fixture
def client():
    return TestClient(api.app)


def test_nodes_endpoint_returns_all_32_without_db(client, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none?connect_timeout=1")
    r = client.get("/api/v1/nodes")
    assert r.status_code == 200 and len(r.json()) == 32
    assert all(n["posture"] == "NORMAL" and n["load_index"] is None for n in r.json())


def test_posture_filter_uses_merged_status(client, monkeypatch):
    monkeypatch.setattr(api, "_status_map", lambda: {"SHA-001": {"posture": "WARNING", "oci": 0.4},
                                                     "HKG-001": {"posture": "CRITICAL", "oci": 0.2}})
    normal = {n["node_id"] for n in client.get("/api/v1/nodes?posture=NORMAL").json()}
    assert "SHA-001" not in normal and "HKG-001" not in normal and len(normal) == 30
    warn = client.get("/api/v1/nodes?posture=WARNING").json()
    assert [n["node_id"] for n in warn] == ["SHA-001"]


def test_node_detail_exposes_operational_fields(db, client):
    snap(AlertService(), "SHA-001", "2023-01-02", "WATCH", load_index=1.9, wait_pressure=1.6)
    n = client.get("/api/v1/nodes/SHA-001").json()
    assert n["posture"] == "WATCH" and n["load_index"] == 1.9 and n["wait_pressure"] == 1.6 and n["flow_index"] is None
    assert client.get("/api/v1/nodes/NOPE-001").status_code == 404


def test_escalation_writes_json_audit_details(db, client):
    r = client.post("/api/v1/nodes/SHA-001/escalation",
                    json={"escalation_state": "under_review", "escalated_by": "op", "comment": "check"})
    assert r.status_code == 200, r.text
    d = q(db, "SELECT details FROM audit_log WHERE event_type = 'escalation_created'")[0]["details"]
    assert d["comment"] == "check" and d["escalation_id"] == r.json()["escalation_id"]
    assert client.get("/api/v1/nodes/SHA-001").json()["escalation_state"] == "under_review"
    assert client.post("/api/v1/nodes/SHA-001/escalation", json={"escalation_state": "bogus", "escalated_by": "x"}).status_code == 422


def test_alert_acknowledge_flow(db, client):
    s = AlertService()
    snap(s, "SHA-001", "2023-01-01", "NORMAL")
    snap(s, "SHA-001", "2023-01-02", "CRITICAL")
    alerts = client.get("/api/v1/alerts?acknowledged=false").json()
    assert alerts and alerts[0]["severity"] == "CRITICAL"
    assert client.post(f"/api/v1/alerts/{alerts[0]['id']}/acknowledge", json={"user_id": "op"}).status_code == 200
    assert client.post(f"/api/v1/alerts/{alerts[0]['id']}/acknowledge", json={"user_id": "op"}).status_code == 404
    feed = client.get("/api/v1/feed/changes?hours=24").json()
    assert feed[0]["posture"] == "CRITICAL" and feed[0]["oci"] == pytest.approx(0.8)


def test_settings_update_requires_admin_key_and_validates(client, monkeypatch, tmp_path):
    import shutil
    import yaml
    cfg_path = tmp_path / "settings.yaml"
    shutil.copy(ROOT / "config/settings.yaml", cfg_path)
    monkeypatch.setattr(api, "DEFAULT_CONFIG", cfg_path)
    settings = client.get("/api/v1/settings").json()
    monkeypatch.delenv("ADMIN_API_KEY", raising=False)
    assert client.put("/api/v1/settings", json=settings).status_code == 403
    monkeypatch.setenv("ADMIN_API_KEY", "s3cret")
    assert client.put("/api/v1/settings", json=settings).status_code == 401
    assert client.put("/api/v1/settings", json=settings, headers={"X-Admin-API-Key": "wrong"}).status_code == 401
    bad = yaml.safe_load(cfg_path.read_text())
    bad["oci"]["default_weights"]["weather_weight"] = 0.9
    assert client.put("/api/v1/settings", json=bad, headers={"X-Admin-API-Key": "s3cret"}).status_code == 422
    settings["decision"]["oci_watch"] = 0.55
    r = client.put("/api/v1/settings", json=settings, headers={"X-Admin-API-Key": "s3cret"})
    assert r.status_code == 200
    assert yaml.safe_load(cfg_path.read_text())["decision"]["oci_watch"] == 0.55


def test_level5_endpoints_removed(client):
    paths = {r.path for r in api.app.routes}
    for p in ("/api/v1/scenarios", "/api/v1/influence-graph", "/api/v1/models", "/api/v1/change-control",
              "/api/v1/redteam-tests"):
        assert p not in paths
    assert api.app.version == "1.0.0"
