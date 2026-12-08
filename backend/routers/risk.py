"""FastAPI router for Knowledge Risk Score endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from backend.database import Neo4jDatabase, get_db
from backend.schemas import AuthenticatedUser, RiskScoreResponse
from backend.services.audit_service import record_audit_event
from backend.services.auth_service import enforce_employee_scope, require_roles
from backend.services.impact_analyzer import EmployeeNotFoundError
from backend.services.risk_engine import calculate_knowledge_risk

router = APIRouter(tags=["Knowledge Risk"])


@router.get("/risk/{employee_id}", response_model=RiskScoreResponse)
def get_employee_risk(
    employee_id: str,
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Compute the Knowledge Risk Score (KRS) and factor breakdown for an employee."""
    enforce_employee_scope(db=db, user=current_user, employee_id=employee_id, action="VIEW_RISK")
    try:
        res = calculate_knowledge_risk(db=db, employee_id=employee_id)
    except EmployeeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="VIEW_RISK",
        target=employee_id,
        result="SUCCESS",
    )
    return res
