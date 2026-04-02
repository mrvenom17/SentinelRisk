"""
SentinelGrid Level-4 Operational Dashboard API

FastAPI backend for operational intelligence dashboard.
Provides REST endpoints for:
- Node status and posture history
- Alerts and notifications
- Human-in-loop acknowledgments
- Escalation states
- Audit log queries

NO prediction endpoints. NO autonomous actions.
"""

from fastapi import FastAPI, HTTPException, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta
from pydantic import BaseModel, Field
import psycopg2
from psycopg2.extras import RealDictCursor
import os
import logging
import yaml
from pathlib import Path

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    # Try multiple locations for .env file
    env_paths = [
        Path.cwd() / '.env',  # Current directory
        Path(__file__).parent.parent.parent / '.env',  # Project root
        Path.home() / '.env',  # Home directory
    ]
    for env_path in env_paths:
        if env_path.exists():
            load_dotenv(dotenv_path=env_path, override=False)
            break
except ImportError:
    # python-dotenv not installed, skip .env loading
    pass

logger = logging.getLogger(__name__)

app = FastAPI(
    title="SentinelGrid Operational Dashboard API",
    description="Level-4/Level-5 operational and strategic intelligence endpoints",
    version="5.0.0"
)

# CORS middleware for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Database connection cache (module-level)
_db_user_cache = None

def get_db_connection():
    """Get PostgreSQL connection with fallback to system user."""
    global _db_user_cache
    
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "5432")
    database = os.getenv("DB_NAME", "sentinelgrid")
    password = os.getenv("DB_PASSWORD", "")
    
    # Use cached user if available (avoids repeated warnings)
    if _db_user_cache is not None:
        try:
            conn = psycopg2.connect(
                host=host,
                port=port,
                database=database,
                user=_db_user_cache,
                password=password
            )
            return conn
        except psycopg2.OperationalError:
            # Cache invalid, reset and try again
            _db_user_cache = None
    
    # Try configured user first, then fallback to system username
    user = os.getenv("DB_USER", "postgres")
    system_user = os.getenv("USER", os.getenv("USERNAME", "postgres"))
    
    # Try primary user first
    try:
        conn = psycopg2.connect(
            host=host,
            port=port,
            database=database,
            user=user,
            password=password
        )
        # Cache successful user
        _db_user_cache = user
        return conn
    except psycopg2.OperationalError as e:
        # If "role does not exist" and we haven't tried system user yet
        if "does not exist" in str(e) and user != system_user:
            # Only log warning once (when cache is None)
            if _db_user_cache is None:
                logger.info(f"Using system user '{system_user}' (configured user '{user}' not found)")
            try:
                conn = psycopg2.connect(
                    host=host,
                    port=port,
                    database=database,
                    user=system_user,
                    password=password
                )
                # Cache successful user
                _db_user_cache = system_user
                return conn
            except psycopg2.OperationalError:
                # Re-raise original error
                raise e
        else:
            raise

# ============================================================================
# PYDANTIC MODELS
# ============================================================================

class NodeStatus(BaseModel):
    node_id: str
    node_name: str
    lat: float
    lon: float
    infra_type: str
    country: Optional[str]
    priority: str
    posture: str
    oci: float
    confidence: str
    escalation_state: Optional[str]
    unacknowledged_alert_count: int
    timestamp: datetime

class PostureHistory(BaseModel):
    node_id: str
    timestamp: datetime
    posture: str
    oci: float
    confidence: str
    contributing_signals: List[str]
    explanation: str

class Alert(BaseModel):
    id: int
    node_id: str
    node_name: Optional[str] = None
    alert_type: str
    severity: str
    title: str
    message: str
    acknowledged: bool
    acknowledged_by: Optional[str]
    acknowledged_at: Optional[datetime]
    created_at: datetime

class AcknowledgeAlertRequest(BaseModel):
    user_id: str
    comment: Optional[str] = None

class EscalationRequest(BaseModel):
    escalation_state: str = Field(..., pattern="^(under_review|escalated|resolved)$")
    escalated_by: str
    comment: Optional[str] = None

class AuditLogEntry(BaseModel):
    id: int
    timestamp: datetime
    event_type: str
    node_id: Optional[str]
    user_id: Optional[str]
    action: str
    details: Dict

# ============================================================================
# NODE ENDPOINTS
# ============================================================================

@app.get("/api/v1/nodes", response_model=List[NodeStatus])
async def get_nodes(
    posture: Optional[str] = Query(None, pattern="^(NORMAL|WATCH|WARNING|CRITICAL)$"),
    infra_type: Optional[str] = None,
    country: Optional[str] = None
):
    """
    Get all nodes with current status.
    
    Uses watchlist as source of truth, enriches with database status if available.
    This ensures all 20 nodes (including new operational nodes) are always returned.
    
    Filters:
    - posture: Filter by decision posture
    - infra_type: Filter by infrastructure type
    - country: Filter by country
    """
    # Always load from watchlist first (source of truth for all nodes)
    watchlist_nodes = {}
    try:
        import yaml
        from pathlib import Path
        
        # Resolve watchlist path - works whether API runs from project root or dashboard/
        script_dir = Path(__file__).parent  # dashboard/
        project_root = script_dir.parent    # project root
        watchlist_path = project_root / "config" / "watchlist.yaml"
        
        # Also try relative path (if running from project root)
        if not watchlist_path.exists():
            watchlist_path = Path("config/watchlist.yaml")
        
        if watchlist_path.exists():
            logger.info(f"Loading watchlist from: {watchlist_path}")
            with open(watchlist_path, 'r') as f:
                watchlist_data = yaml.safe_load(f)
            
            for node_data in watchlist_data.get('nodes', []):
                node_id = node_data.get('node_id')
                if not node_id:
                    continue
                    
                # Create base node from watchlist data
                watchlist_nodes[node_id] = {
                    'node_id': node_id,
                    'node_name': node_data.get('name'),
                    'lat': float(node_data.get('lat', 0)),
                    'lon': float(node_data.get('lon', 0)),
                    'infra_type': node_data.get('infra_type', 'harbour'),
                    'country': node_data.get('country'),
                    'priority': node_data.get('priority', 'medium'),
                    'posture': 'NORMAL',  # Default if no DB data
                    'oci': 0.5,  # Default if no DB data
                    'confidence': 'LOW',  # Default if no DB data
                    'escalation_state': None,
                    'unacknowledged_alert_count': 0,
                    'timestamp': datetime.now()
                }
            logger.info(f"Loaded {len(watchlist_nodes)} nodes from watchlist")
        else:
            logger.error(f"Watchlist file not found at: {watchlist_path}")
            logger.error(f"Tried paths: {project_root / 'config' / 'watchlist.yaml'}, {Path('config/watchlist.yaml')}")
    except Exception as e:
        logger.error(f"Failed to load nodes from watchlist: {e}", exc_info=True)
    
    # Try to enrich with database status if available
    db_status_map = {}
    try:
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                query = """
                    SELECT * FROM node_status
                    WHERE 1=1
                """
                params = []
                
                if posture:
                    query += " AND posture = %s"
                    params.append(posture)
                
                if infra_type:
                    query += " AND infra_type = %s"
                    params.append(infra_type)
                
                if country:
                    query += " AND country = %s"
                    params.append(country)
                
                query += " ORDER BY node_name"
                
                cur.execute(query, params)
                rows = cur.fetchall()
                
                # Create map of node_id -> status data
                for row in rows:
                    node_id = row.get('node_id')
                    if node_id:
                        db_status_map[node_id] = dict(row)
        finally:
            conn.close()
    except psycopg2.OperationalError as e:
        logger.info(f"Database unavailable, using watchlist only: {e}")
    except Exception as e:
        logger.warning(f"Database error, using watchlist only: {e}")
    
    # Merge: use watchlist as base, enrich with DB status where available
    nodes = []
    for node_id, base_node in watchlist_nodes.items():
        # Start with watchlist data
        node = base_node.copy()
        
        # Enrich with database status if available
        if node_id in db_status_map:
            db_data = db_status_map[node_id]
            # Update status fields from DB, but keep watchlist lat/lon/name
            node.update({
                'posture': db_data.get('posture', 'NORMAL'),
                'oci': db_data.get('oci', 0.5),
                'confidence': db_data.get('confidence', 'LOW'),
                'escalation_state': db_data.get('escalation_state'),
                'unacknowledged_alert_count': db_data.get('unacknowledged_alert_count', 0),
                'timestamp': db_data.get('timestamp', datetime.now())
            })
        
        # Apply filters
        if posture and node['posture'] != posture:
            continue
        if infra_type and node['infra_type'] != infra_type:
            continue
        if country and node.get('country') != country:
            continue
        
        nodes.append(node)
    
    # Sort by node_name for consistency
    nodes.sort(key=lambda x: x.get('node_name', ''))
    
    logger.info(f"Loaded {len(nodes)} nodes (watchlist: {len(watchlist_nodes)}, DB enriched: {len(db_status_map)})")
    return nodes

@app.get("/api/v1/nodes/{node_id}", response_model=NodeStatus)
async def get_node(node_id: str):
    """
    Get single node with current status.
    
    Falls back to watchlist if node not in database.
    """
    # Try database first
    try:
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("SELECT * FROM node_status WHERE node_id = %s", (node_id,))
                row = cur.fetchone()
                
                if row:
                    return dict(row)
        finally:
            conn.close()
    except psycopg2.OperationalError:
        logger.info(f"Database unavailable, checking watchlist for node {node_id}")
    except Exception as e:
        logger.warning(f"Database error checking node {node_id}: {e}")
    
    # Fallback: Load from watchlist
    try:
        import yaml
        from pathlib import Path
        
        # Resolve watchlist path - works whether API runs from project root or dashboard/
        script_dir = Path(__file__).parent  # dashboard/
        project_root = script_dir.parent    # project root
        watchlist_path = project_root / "config" / "watchlist.yaml"
        
        # Also try relative path (if running from project root)
        if not watchlist_path.exists():
            watchlist_path = Path("config/watchlist.yaml")
        
        if watchlist_path.exists():
            with open(watchlist_path, 'r') as f:
                watchlist_data = yaml.safe_load(f)
            
            # Find the node in watchlist
            for node_data in watchlist_data.get('nodes', []):
                if node_data.get('node_id') == node_id:
                    # Create NodeStatus from watchlist data
                    node = {
                        'node_id': node_id,
                        'node_name': node_data.get('name'),
                        'lat': float(node_data.get('lat', 0)),
                        'lon': float(node_data.get('lon', 0)),
                        'infra_type': node_data.get('infra_type', 'harbour'),
                        'country': node_data.get('country'),
                        'priority': node_data.get('priority', 'medium'),
                        'posture': 'NORMAL',  # Default if no DB data
                        'oci': 0.5,  # Default if no DB data
                        'confidence': 'LOW',  # Default if no DB data
                        'escalation_state': None,
                        'unacknowledged_alert_count': 0,
                        'timestamp': datetime.now()
                    }
                    logger.info(f"Found node {node_id} in watchlist")
                    return node
            
            # Node not found in watchlist either
            raise HTTPException(status_code=404, detail=f"Node {node_id} not found in watchlist or database")
        else:
            raise HTTPException(status_code=404, detail=f"Watchlist file not found and node {node_id} not in database")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to load node {node_id} from watchlist: {e}")
        raise HTTPException(status_code=500, detail=f"Error loading node: {str(e)}")

@app.get("/api/v1/nodes/{node_id}/posture-history", response_model=List[PostureHistory])
async def get_posture_history(
    node_id: str,
    days: int = Query(90, ge=1, le=365)
):
    """
    Get posture history for a node.
    
    Returns last N days of posture snapshots.
    If node not in database, returns empty list (new nodes have no history yet).
    """
    try:
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                start_date = datetime.now() - timedelta(days=days)
                
                cur.execute("""
                    SELECT 
                        node_id,
                        timestamp,
                        posture,
                        oci,
                        confidence,
                        contributing_signals,
                        explanation
                    FROM node_postures
                    WHERE node_id = %s AND timestamp >= %s
                    ORDER BY timestamp DESC
                """, (node_id, start_date))
                
                rows = cur.fetchall()
                return [dict(row) for row in rows]
        finally:
            conn.close()
    except psycopg2.OperationalError:
        # Database unavailable - new nodes won't have history yet
        logger.info(f"Database unavailable for posture history of {node_id}, returning empty list")
        return []
    except Exception as e:
        logger.warning(f"Error fetching posture history for {node_id}: {e}")
        return []

# ============================================================================
# ALERT ENDPOINTS
# ============================================================================

@app.get("/api/v1/alerts", response_model=List[Alert])
async def get_alerts(
    acknowledged: Optional[bool] = None,
    severity: Optional[str] = Query(None, pattern="^(WATCH|WARNING|CRITICAL)$"),
    node_id: Optional[str] = None,
    limit: int = Query(100, ge=1, le=1000)
):
    """
    Get alerts.
    
    Filters:
    - acknowledged: Filter by acknowledgment status
    - severity: Filter by severity
    - node_id: Filter by node
    """
    try:
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                query = """
                    SELECT 
                        a.*,
                        n.name AS node_name
                    FROM alerts a
                    JOIN nodes n ON a.node_id = n.node_id
                    WHERE 1=1
                """
                params = []
                
                if acknowledged is not None:
                    query += " AND a.acknowledged = %s"
                    params.append(acknowledged)
                
                if severity:
                    query += " AND a.severity = %s"
                    params.append(severity)
                
                if node_id:
                    query += " AND a.node_id = %s"
                    params.append(node_id)
                
                query += " ORDER BY a.created_at DESC LIMIT %s"
                params.append(limit)
                
                cur.execute(query, params)
                rows = cur.fetchall()
                
                return [dict(row) for row in rows]
        finally:
            conn.close()
    except psycopg2.OperationalError as e:
        logger.error(f"Database connection error: {e}")
        return []
    except Exception as e:
        logger.error(f"Error fetching alerts: {e}")
        return []

@app.post("/api/v1/alerts/{alert_id}/acknowledge")
async def acknowledge_alert(alert_id: int, request: AcknowledgeAlertRequest):
    """
    Acknowledge an alert (human-in-loop).
    
    Records who acknowledged, when, and optional comment.
    """
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT acknowledge_alert(%s, %s, %s)", 
                       (alert_id, request.user_id, request.comment))
            result = cur.fetchone()[0]
            
            if not result:
                raise HTTPException(status_code=404, detail="Alert not found or already acknowledged")
            
            conn.commit()
            return {"status": "acknowledged", "alert_id": alert_id}
    finally:
        conn.close()

# ============================================================================
# ESCALATION ENDPOINTS
# ============================================================================

@app.get("/api/v1/nodes/{node_id}/escalation")
async def get_escalation(node_id: str):
    """Get current escalation state for a node."""
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT * FROM node_escalations
                WHERE node_id = %s AND resolved_at IS NULL
                ORDER BY created_at DESC
                LIMIT 1
            """, (node_id,))
            
            row = cur.fetchone()
            if row:
                return dict(row)
            return None
    finally:
        conn.close()

@app.post("/api/v1/nodes/{node_id}/escalation")
async def create_escalation(node_id: str, request: EscalationRequest):
    """
    Create or update escalation state for a node.
    
    Escalation states: under_review, escalated, resolved
    These do NOT change OCI - they reflect human workflow only.
    """
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            # Check if node exists
            cur.execute("SELECT 1 FROM nodes WHERE node_id = %s", (node_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Node not found")
            
            # Resolve existing escalation if creating new one
            if request.escalation_state != 'resolved':
                cur.execute("""
                    UPDATE node_escalations
                    SET resolved_at = CURRENT_TIMESTAMP
                    WHERE node_id = %s AND resolved_at IS NULL
                """, (node_id,))
            
            # Create new escalation
            cur.execute("""
                INSERT INTO node_escalations (node_id, escalation_state, escalated_by, comment)
                VALUES (%s, %s, %s, %s)
                RETURNING id
            """, (node_id, request.escalation_state, request.escalated_by, request.comment))
            
            escalation_id = cur.fetchone()[0]
            
            # Audit log
            cur.execute("""
                INSERT INTO audit_log (event_type, node_id, user_id, action, details)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                'escalation_created' if request.escalation_state != 'resolved' else 'escalation_resolved',
                node_id,
                request.escalated_by,
                'escalation_' + request.escalation_state,
                {'escalation_id': escalation_id, 'comment': request.comment}
            ))
            
            conn.commit()
            return {"status": "created", "escalation_id": escalation_id}
    finally:
        conn.close()

# ============================================================================
# AUDIT LOG ENDPOINTS
# ============================================================================

@app.get("/api/v1/audit", response_model=List[AuditLogEntry])
async def get_audit_log(
    node_id: Optional[str] = None,
    event_type: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    limit: int = Query(1000, ge=1, le=10000)
):
    """
    Query audit log.
    
    Immutable log of all system actions and human interactions.
    """
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            query = "SELECT * FROM audit_log WHERE 1=1"
            params = []
            
            if node_id:
                query += " AND node_id = %s"
                params.append(node_id)
            
            if event_type:
                query += " AND event_type = %s"
                params.append(event_type)
            
            if start_date:
                query += " AND timestamp >= %s"
                params.append(start_date)
            
            if end_date:
                query += " AND timestamp <= %s"
                params.append(end_date)
            
            query += " ORDER BY timestamp DESC LIMIT %s"
            params.append(limit)
            
            cur.execute(query, params)
            rows = cur.fetchall()
            
            return [dict(row) for row in rows]
    finally:
        conn.close()

# ============================================================================
# CHANGE FEED ENDPOINTS
# ============================================================================

@app.get("/api/v1/feed/changes")
async def get_change_feed(
    hours: int = Query(24, ge=1, le=168),  # Max 7 days
    change_type: Optional[str] = Query(None, pattern="^(posture_upgrade|posture_downgrade|new_disruption)$")
):
    """
    Get chronological change feed.
    
    Returns:
    - Posture upgrades (worsening)
    - Posture downgrades (improving)
    - New disruption detections
    
    This is NOT a news feed - it's operational change tracking.
    """
    try:
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                start_time = datetime.now() - timedelta(hours=hours)
                
                query = """
                    SELECT 
                        a.id,
                        a.node_id,
                        n.name AS node_name,
                        a.alert_type AS change_type,
                        a.severity,
                        a.title,
                        a.message,
                        a.created_at,
                        a.acknowledged
                    FROM alerts a
                    JOIN nodes n ON a.node_id = n.node_id
                    WHERE a.created_at >= %s
                """
                params = [start_time]
                
                if change_type:
                    query += " AND a.alert_type = %s"
                    params.append(change_type)
                
                query += " ORDER BY a.created_at DESC"
                
                cur.execute(query, params)
                rows = cur.fetchall()
                
                return [dict(row) for row in rows]
        finally:
            conn.close()
    except psycopg2.OperationalError as e:
        logger.error(f"Database connection error: {e}")
        return []
    except Exception as e:
        logger.error(f"Error fetching change feed: {e}")
        return []

# ============================================================================
# HEALTH CHECK
# ============================================================================

# ============================================================================
# LEVEL-5 STRATEGIC ENDPOINTS
# ============================================================================

class ScenarioEnvelope(BaseModel):
    scenario_id: int
    node_id: str
    time_horizon_days: int
    assumptions: List[str]
    drivers: List[Dict]
    best_case: Dict
    base_case: Dict
    worst_case: Dict
    confidence_bands: Dict
    uncertainty_factors: List[str]
    implications: List[str]
    label: str
    generated_at: datetime

@app.get("/api/v1/scenarios", response_model=List[ScenarioEnvelope])
async def get_scenarios(
    node_id: Optional[str] = None,
    limit: int = Query(100, ge=1, le=1000)
):
    """
    Get scenario envelopes (NOT predictions).
    
    Returns strategic scenario assessments with explicit uncertainty.
    """
    try:
        from strategic.scenario_service import ScenarioService
        service = ScenarioService()
        scenarios = service.list_scenarios(node_id=node_id, limit=limit)
        return scenarios
    except Exception as e:
        logger.error(f"Error fetching scenarios: {e}")
        return []

@app.post("/api/v1/scenarios/generate")
async def generate_scenario(
    node_id: str,
    time_horizon_days: int = Query(30, ge=1, le=90)
):
    """
    Generate scenario envelope for node.
    
    Uses real Level-4 data and policy-approved influence graph.
    """
    try:
        from strategic.scenario_service import ScenarioService
        service = ScenarioService()
        result = service.generate_scenario_for_node(node_id, time_horizon_days)
        return result
    except Exception as e:
        logger.error(f"Error generating scenario: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/v1/influence-graph")
async def get_influence_graph():
    """
    Get policy-approved influence graph.
    
    Returns all approved edges (no free discovery).
    """
    try:
        from strategic.influence_graph_manager import InfluenceGraphManager
        manager = InfluenceGraphManager()
        graph = manager.get_graph()
        validation = manager.validate_graph()
        return {
            'graph': graph,
            'validation': validation
        }
    except Exception as e:
        logger.error(f"Error fetching influence graph: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/v1/models", response_model=List[Dict])
async def get_models(
    approval_status: Optional[str] = Query(None, pattern="^(pending|approved|rejected)$"),
    model_type: Optional[str] = None
):
    """Get models from registry."""
    try:
        from governance.model_registry import ModelRegistry
        registry = ModelRegistry()
        models = registry.list_models(approval_status=approval_status, model_type=model_type)
        return models
    except Exception as e:
        logger.error(f"Error fetching models: {e}")
        return []

@app.get("/api/v1/change-control", response_model=List[Dict])
async def get_change_requests(
    review_status: Optional[str] = Query(None, pattern="^(pending|approved|rejected)$"),
    change_type: Optional[str] = None
):
    """Get change control requests."""
    try:
        from governance.change_control import ChangeControlBoard
        board = ChangeControlBoard()
        changes = board.list_changes(review_status=review_status, change_type=change_type)
        return changes
    except Exception as e:
        logger.error(f"Error fetching change requests: {e}")
        return []

@app.get("/api/v1/redteam-tests", response_model=List[Dict])
async def get_redteam_tests(
    model_id: Optional[int] = None,
    test_status: Optional[str] = Query(None, pattern="^(pending|passed|failed|conditional)$")
):
    """Get red-team test results."""
    try:
        conn = get_db_connection()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                query = "SELECT * FROM redteam_tests WHERE 1=1"
                params = []
                
                if model_id:
                    query += " AND model_id = %s"
                    params.append(model_id)
                
                if test_status:
                    query += " AND test_status = %s"
                    params.append(test_status)
                
                query += " ORDER BY tested_at DESC LIMIT 100"
                
                cur.execute(query, params)
                return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()
    except Exception as e:
        logger.error(f"Error fetching red-team tests: {e}")
        return []

# ============================================================================
# HEALTH CHECK
# ============================================================================

@app.get("/api/v1/health")
async def health_check():
    """Health check endpoint."""
    try:
        conn = get_db_connection()
        conn.close()
        return {"status": "healthy", "database": "connected"}
    except Exception as e:
        return JSONResponse(
            status_code=503,
            content={"status": "unhealthy", "error": str(e)}
        )

# Settings endpoints
@app.get("/api/v1/settings")
async def get_settings():
    """Get all system settings from config/settings.yaml"""
    try:
        # Resolve settings path - works whether API runs from project root or dashboard/
        script_dir = Path(__file__).parent  # dashboard/
        project_root = script_dir.parent    # project root
        config_path = project_root / "config" / "settings.yaml"
        
        # Also try relative path (if running from project root)
        if not config_path.exists():
            config_path = Path("config/settings.yaml")
        
        if not config_path.exists():
            raise HTTPException(status_code=404, detail="Settings file not found")
        
        with open(config_path, 'r') as f:
            settings = yaml.safe_load(f)
        
        return settings
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to load settings: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to load settings: {str(e)}")


@app.put("/api/v1/settings")
async def update_settings(settings: Dict[str, Any]):
    """Update system settings in config/settings.yaml"""
    backup_path = None
    try:
        # Resolve settings path
        script_dir = Path(__file__).parent  # dashboard/
        project_root = script_dir.parent    # project root
        config_path = project_root / "config" / "settings.yaml"
        
        # Also try relative path (if running from project root)
        if not config_path.exists():
            config_path = Path("config/settings.yaml")
        
        if not config_path.exists():
            raise HTTPException(status_code=404, detail="Settings file not found")
        
        # Backup original file
        backup_path = config_path.with_suffix('.yaml.backup')
        import shutil
        shutil.copy2(config_path, backup_path)
        
        # Write updated settings
        with open(config_path, 'w') as f:
            yaml.dump(settings, f, default_flow_style=False, sort_keys=False, indent=2, allow_unicode=True)
        
        logger.info("Settings updated successfully")
        return {"status": "success", "message": "Settings updated successfully"}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to update settings: {e}")
        # Restore backup on error if it exists
        if backup_path and backup_path.exists():
            try:
                import shutil
                shutil.copy2(backup_path, config_path)
            except:
                pass
        raise HTTPException(status_code=500, detail=f"Failed to update settings: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
