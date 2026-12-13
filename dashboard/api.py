"""
SentinelRisk v1.0 dashboard API (FastAPI).

    uvicorn dashboard.api:app --port 8000

Nodes come from config/watchlist.yaml (source of truth) enriched with the latest
DB posture. Settings updates require the X-Admin-API-Key header to match the
ADMIN_API_KEY environment variable; when ADMIN_API_KEY is unset, updates are disabled.
"""

from __future__ import annotations

import hmac
import logging
import os
import shutil
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import psycopg2
import yaml
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from psycopg2.extras import Json, RealDictCursor
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from config.load_env import load_environment
from dashboard.db import get_connection
from pipeline.config import DEFAULT_CONFIG, load_watchlist

load_environment()
logger = logging.getLogger(__name__)

app = FastAPI(title="SentinelRisk v1.0 API",
              description="Port and chokepoint operational risk postures from open data (NASA POWER, IMF PortWatch, "
                          "GDELT, RSS). Descriptive assessments only; no forecasts.",
              version="1.0.0")
app.add_middleware(CORSMiddleware,
                   allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")],
                   allow_methods=["GET", "POST", "PUT"], allow_headers=["Content-Type", "X-Admin-API-Key"])

POSTURE_PATTERN = "^(NORMAL|WATCH|WARNING|CRITICAL)$"
STATUS_FIELDS = ["posture", "oci", "confidence", "timestamp", "escalation_state", "escalated_by",
                 "escalation_comment", "unacknowledged_alert_count", "load_index", "flow_index", "wait_pressure",
                 "posture_reasoning", "risk_type", "data_status", "decision_hint", "explanation",
                 "baseline_comparison", "contributing_signals", "data_latency_seconds"]


# ============================================================================ models
class NodeStatus(BaseModel):
    node_id: str
    node_name: str
    lat: float
    lon: float
    infra_type: str
    country: Optional[str] = None
    region: Optional[str] = None
    priority: str = "medium"
    posture: str = "NORMAL"
    oci: float = 0.5
    confidence: str = "LOW"
    timestamp: Optional[datetime] = None
    escalation_state: Optional[str] = None
    escalated_by: Optional[str] = None
    escalation_comment: Optional[str] = None
    unacknowledged_alert_count: int = 0
    load_index: Optional[float] = None
    flow_index: Optional[float] = None
    wait_pressure: Optional[float] = None
    posture_reasoning: Optional[Dict[str, Any]] = None
    risk_type: Optional[str] = None
    data_status: Optional[str] = None
    decision_hint: Optional[str] = None
    explanation: Optional[str] = None
    baseline_comparison: Optional[str] = None
    contributing_signals: List[str] = []
    data_latency_seconds: Optional[int] = None


class PostureHistory(BaseModel):
    node_id: str
    timestamp: datetime
    posture: str
    oci: float
    confidence: str
    contributing_signals: List[str] = []
    explanation: Optional[str] = None
    load_index: Optional[float] = None
    flow_index: Optional[float] = None
    wait_pressure: Optional[float] = None
    data_status: Optional[str] = None


class Alert(BaseModel):
    id: int
    node_id: str
    node_name: Optional[str] = None
    alert_type: str
    severity: str
    title: str
    message: str
    payload: Optional[Dict[str, Any]] = None
    acknowledged: bool
    acknowledged_by: Optional[str] = None
    acknowledged_at: Optional[datetime] = None
    acknowledgment_comment: Optional[str] = None
    created_at: datetime


class AcknowledgeAlertRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=100)
    comment: Optional[str] = None


class EscalationRequest(BaseModel):
    escalation_state: str = Field(..., pattern="^(under_review|escalated|resolved)$")
    escalated_by: str = Field(..., min_length=1, max_length=100)
    comment: Optional[str] = None


class AuditLogEntry(BaseModel):
    id: int
    timestamp: datetime
    event_type: str
    node_id: Optional[str] = None
    user_id: Optional[str] = None
    action: str
    details: Optional[Dict[str, Any]] = None


class _Section(BaseModel):
    model_config = ConfigDict(extra="allow")


class DecisionSettings(_Section):
    oci_normal: float = Field(..., ge=0, le=1)
    oci_watch: float = Field(..., ge=0, le=1)
    oci_warning: float = Field(..., ge=0, le=1)
    min_signals_watch: int = Field(..., ge=1)
    min_signals_warning: int = Field(..., ge=1)
    min_signals_critical: int = Field(..., ge=1)
    persistence_watch: int = Field(..., ge=1)
    persistence_warning: int = Field(..., ge=1)
    persistence_critical: int = Field(..., ge=1)

    @model_validator(mode="after")
    def ordered(self):
        if not self.oci_normal > self.oci_watch > self.oci_warning:
            raise ValueError("require oci_normal > oci_watch > oci_warning")
        if not self.persistence_watch <= self.persistence_warning <= self.persistence_critical:
            raise ValueError("require persistence_watch <= persistence_warning <= persistence_critical")
        return self


class ZScoreSettings(_Section):
    weak: float = Field(..., gt=0)
    strong: float = Field(..., gt=0)

    @model_validator(mode="after")
    def ordered(self):
        if not self.weak < self.strong:
            raise ValueError("require weak < strong")
        return self


class AnomalySettings(_Section):
    zscore: ZScoreSettings


class OCISettings(_Section):
    default_weights: Dict[str, float]

    @field_validator("default_weights")
    @classmethod
    def sums_to_one(cls, w):
        from features.oci import check_weights
        check_weights(w)
        return w


class GateSettings(_Section):
    confidence_threshold: float = Field(..., ge=0, le=1)
    min_sources: int = Field(..., ge=1)
    min_persistence_days: int = Field(..., ge=1)


class SettingsUpdate(_Section):
    decision: DecisionSettings
    anomaly_thresholds: AnomalySettings
    oci: OCISettings
    osint_gate: GateSettings


# ============================================================================ helpers
def _db_rows(query: str, params=()) -> List[Dict]:
    conn = get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, params)
            return [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()


def _watchlist_nodes() -> Dict[str, Dict]:
    return {n["node_id"]: {"node_id": n["node_id"], "node_name": n["name"], "lat": float(n["lat"]),
                           "lon": float(n["lon"]), "infra_type": n["infra_type"], "country": n.get("country"),
                           "region": n.get("region"), "priority": n.get("priority", "medium")}
            for n in load_watchlist()}


def _merge_status(base: Dict, db: Optional[Dict]) -> Dict:
    node = dict(base)
    if db:
        for f in STATUS_FIELDS:
            if db.get(f) is not None:
                node[f] = float(db[f]) if f == "oci" else db[f]
    return node


def _status_map() -> Dict[str, Dict]:
    try:
        return {r["node_id"]: r for r in _db_rows("SELECT * FROM node_status")}
    except psycopg2.OperationalError as e:
        logger.info(f"Database unavailable, serving watchlist defaults: {e}")
        return {}


# ============================================================================ nodes
@app.get("/api/v1/nodes", response_model=List[NodeStatus])
def get_nodes(posture: Optional[str] = Query(None, pattern=POSTURE_PATTERN), infra_type: Optional[str] = None,
              country: Optional[str] = None):
    """All watchlist nodes with their latest posture. Filters apply to the MERGED status."""
    status = _status_map()
    nodes = [_merge_status(base, status.get(nid)) for nid, base in _watchlist_nodes().items()]
    if posture:
        nodes = [n for n in nodes if n.get("posture", "NORMAL") == posture]
    if infra_type:
        nodes = [n for n in nodes if n["infra_type"] == infra_type]
    if country:
        nodes = [n for n in nodes if n.get("country") == country]
    return sorted(nodes, key=lambda n: n["node_name"])


@app.get("/api/v1/nodes/{node_id}", response_model=NodeStatus)
def get_node(node_id: str):
    base = _watchlist_nodes().get(node_id)
    if base is None:
        raise HTTPException(status_code=404, detail="Node not found")
    return _merge_status(base, _status_map().get(node_id))


@app.get("/api/v1/nodes/{node_id}/posture-history", response_model=List[PostureHistory])
def get_posture_history(node_id: str, days: int = Query(90, ge=1, le=365)):
    try:
        return _db_rows("""
            SELECT node_id, timestamp, posture, oci::float AS oci, confidence,
                   COALESCE(contributing_signals, '[]'::jsonb) AS contributing_signals, explanation,
                   load_index, flow_index, wait_pressure, data_status
            FROM node_postures
            WHERE node_id = %s AND timestamp >= %s AND timestamp > '1970-01-01'
            ORDER BY timestamp DESC
        """, (node_id, datetime.utcnow() - timedelta(days=days)))
    except psycopg2.OperationalError:
        return []


# ============================================================================ alerts
@app.get("/api/v1/alerts", response_model=List[Alert])
def get_alerts(acknowledged: Optional[bool] = None,
               severity: Optional[str] = Query(None, pattern=POSTURE_PATTERN),
               node_id: Optional[str] = None, limit: int = Query(100, ge=1, le=1000)):
    q, params = "SELECT a.*, n.name AS node_name FROM alerts a JOIN nodes n ON a.node_id = n.node_id WHERE 1=1", []
    for cond, val in (("a.acknowledged = %s", acknowledged), ("a.severity = %s", severity), ("a.node_id = %s", node_id)):
        if val is not None:
            q += f" AND {cond}"
            params.append(val)
    try:
        return _db_rows(q + " ORDER BY a.created_at DESC LIMIT %s", (*params, limit))
    except psycopg2.OperationalError:
        return []


@app.post("/api/v1/alerts/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: int, request: AcknowledgeAlertRequest):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT acknowledge_alert(%s, %s, %s)", (alert_id, request.user_id, request.comment))
            ok = cur.fetchone()[0]
        if not ok:
            conn.rollback()
            raise HTTPException(status_code=404, detail="Alert not found or already acknowledged")
        conn.commit()
        return {"status": "acknowledged", "alert_id": alert_id}
    finally:
        conn.close()


@app.get("/api/v1/feed/changes")
def get_change_feed(hours: int = Query(24, ge=1, le=168),
                    change_type: Optional[str] = Query(None, pattern="^(posture_upgrade|posture_downgrade|new_disruption)$")):
    q = """SELECT a.id, a.node_id, n.name AS node_name, a.alert_type AS change_type, a.severity,
                  a.severity AS posture, a.title, a.message, (a.payload->>'oci')::float AS oci,
                  a.created_at, a.acknowledged
           FROM alerts a JOIN nodes n ON a.node_id = n.node_id WHERE a.created_at >= %s"""
    params: list = [datetime.utcnow() - timedelta(hours=hours)]
    if change_type:
        q += " AND a.alert_type = %s"
        params.append(change_type)
    try:
        return _db_rows(q + " ORDER BY a.created_at DESC", params)
    except psycopg2.OperationalError:
        return []


# ============================================================================ escalation
@app.get("/api/v1/nodes/{node_id}/escalation")
def get_escalation(node_id: str):
    rows = _db_rows("""SELECT * FROM node_escalations WHERE node_id = %s AND resolved_at IS NULL
                       ORDER BY created_at DESC LIMIT 1""", (node_id,))
    return rows[0] if rows else None


@app.post("/api/v1/nodes/{node_id}/escalation")
def create_escalation(node_id: str, request: EscalationRequest):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM nodes WHERE node_id = %s", (node_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Node not found")
            cur.execute("UPDATE node_escalations SET resolved_at = CURRENT_TIMESTAMP "
                        "WHERE node_id = %s AND resolved_at IS NULL", (node_id,))
            cur.execute("""INSERT INTO node_escalations (node_id, escalation_state, escalated_by, comment, resolved_at)
                           VALUES (%s, %s, %s, %s, CASE WHEN %s = 'resolved' THEN CURRENT_TIMESTAMP END) RETURNING id""",
                        (node_id, request.escalation_state, request.escalated_by, request.comment,
                         request.escalation_state))
            escalation_id = cur.fetchone()[0]
            cur.execute("INSERT INTO audit_log (event_type, node_id, user_id, action, details) VALUES (%s, %s, %s, %s, %s)",
                        ("escalation_resolved" if request.escalation_state == "resolved" else "escalation_created",
                         node_id, request.escalated_by, f"escalation_{request.escalation_state}",
                         Json({"escalation_id": escalation_id, "comment": request.comment})))
        conn.commit()
        return {"status": "created", "escalation_id": escalation_id}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ============================================================================ audit / health
@app.get("/api/v1/audit", response_model=List[AuditLogEntry])
def get_audit_log(node_id: Optional[str] = None, event_type: Optional[str] = None,
                  start_date: Optional[datetime] = None, end_date: Optional[datetime] = None,
                  limit: int = Query(1000, ge=1, le=10000)):
    q, params = "SELECT id, timestamp, event_type, node_id, user_id, action, details FROM audit_log WHERE 1=1", []
    for cond, val in (("node_id = %s", node_id), ("event_type = %s", event_type),
                      ("timestamp >= %s", start_date), ("timestamp <= %s", end_date)):
        if val is not None:
            q += f" AND {cond}"
            params.append(val)
    return _db_rows(q + " ORDER BY timestamp DESC LIMIT %s", (*params, limit))


@app.get("/api/v1/health")
def health_check():
    try:
        get_connection().close()
        return {"status": "healthy", "database": "connected", "nodes": len(load_watchlist())}
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"database unavailable: {e}")


# ============================================================================ settings
@app.get("/api/v1/settings")
def get_settings():
    with open(DEFAULT_CONFIG) as f:
        return yaml.safe_load(f)


def require_admin(key: Optional[str]):
    expected = os.getenv("ADMIN_API_KEY")
    if not expected:
        raise HTTPException(status_code=403, detail="Settings updates are disabled: set ADMIN_API_KEY on the server")
    if not key or not hmac.compare_digest(key, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Admin-API-Key header")


@app.put("/api/v1/settings")
def update_settings(settings: SettingsUpdate, x_admin_api_key: Optional[str] = Header(None)):
    require_admin(x_admin_api_key)
    backup = DEFAULT_CONFIG.with_suffix(".yaml.backup")
    shutil.copy2(DEFAULT_CONFIG, backup)
    try:
        with open(DEFAULT_CONFIG, "w") as f:
            yaml.safe_dump(settings.model_dump(), f, default_flow_style=False, sort_keys=False, allow_unicode=True)
    except Exception as e:
        shutil.copy2(backup, DEFAULT_CONFIG)
        raise HTTPException(status_code=500, detail=f"Failed to write settings: {e}")
    return {"status": "success", "message": "Settings updated (backup: settings.yaml.backup)"}
