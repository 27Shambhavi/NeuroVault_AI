"""FastAPI router for Successor Recommendation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.database import Neo4jDatabase, get_db
from backend.schemas import AuthenticatedUser, SuccessorListResponse
from backend.services.audit_service import record_audit_event
from backend.services.auth_service import enforce_employee_scope, require_roles
from backend.services.impact_analyzer import EmployeeNotFoundError
from backend.services.successor_engine import recommend_successors

router = APIRouter(tags=["Successors"])


@router.get("/successors/{employee_id}", response_model=SuccessorListResponse)
def get_employee_successors(
    employee_id: str,
    k: int = Query(default=5, ge=1, le=50, description="Number of top candidates to return"),
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Recommend top-K Active successor candidates for an employee."""
    enforce_employee_scope(db=db, user=current_user, employee_id=employee_id, action="VIEW_SUCCESSORS")
    try:
        res = recommend_successors(db=db, employee_id=employee_id, top_k=k)
    except EmployeeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="VIEW_SUCCESSORS",
        target=employee_id,
        result="SUCCESS",
    )
    return res
