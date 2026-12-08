"""Read-only analytics & graph explorer endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.database import Neo4jDatabase, get_db
from backend.schemas import (
    AuthenticatedUser,
    GraphNeighborhoodResponse,
    GraphNodeOption,
    OrgResilienceResponse,
)
from backend.services.analytics_service import (
    get_graph_neighborhood,
    get_org_resilience_summary,
    list_graph_nodes,
)
from backend.services.audit_service import record_audit_event
from backend.services.auth_service import enforce_employee_scope, require_roles

router = APIRouter(tags=["Analytics & Graph Explorer"])


@router.get("/analytics/resilience", response_model=OrgResilienceResponse)
def read_org_resilience(
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Return org/department resilience metrics, backup coverage, undocumented processes, and top risk staff."""
    dept_scope = current_user.department_id if current_user.role == "Manager" else None
    result = get_org_resilience_summary(db=db, department_id=dept_scope)
    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="VIEW_RESILIENCE_DASHBOARD",
        target=dept_scope or "ORG",
        result="SUCCESS",
    )
    return result


@router.get("/graph/nodes", response_model=list[GraphNodeOption])
def read_graph_nodes(
    label: Literal["Employee", "Project", "System", "Process"] = Query(default="Employee"),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """List selectable center nodes for the interactive Graph Explorer."""
    dept_scope = current_user.department_id if current_user.role == "Manager" else None
    return list_graph_nodes(db=db, label=label, department_id=dept_scope, limit=limit)


@router.get("/graph/neighborhood/{node_id}", response_model=GraphNeighborhoodResponse)
def read_graph_neighborhood(
    node_id: str,
    limit: int = Query(default=50, ge=5, le=120),
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Return a bounded 1-hop neighborhood around a chosen node (no Cypher in frontend)."""
    if node_id.startswith("EMP-"):
        enforce_employee_scope(
            db=db, user=current_user, employee_id=node_id, action="VIEW_GRAPH_NEIGHBORHOOD"
        )
    data = get_graph_neighborhood(db=db, node_id=node_id, limit=limit)
    if data is None:
        raise HTTPException(status_code=404, detail=f"Node '{node_id}' not found.")
    return data
