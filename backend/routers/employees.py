"""FastAPI routes for employees and exit impact simulation."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.database import Neo4jDatabase, get_db
from backend.schemas import (
    AuthenticatedUser,
    EmployeeDetail,
    EmployeeSummary,
    ImpactReport,
    SimulateExitResponse,
)
from backend.services.audit_service import record_audit_event
from backend.services.auth_service import enforce_employee_scope, require_roles
from backend.services.graph_service import get_employee_detail, list_employees
from backend.services.impact_analyzer import EmployeeNotFoundError, analyze_employee_impact

router = APIRouter(tags=["Employees & Exit Impact"])


@router.get("/employees", response_model=list[EmployeeSummary])
def read_employees(
    status: Optional[str] = Query(default=None, description="Filter by status (Active or Departed)"),
    department_id: Optional[str] = Query(default=None, description="Filter by department ID"),
    search: Optional[str] = Query(default=None, description="Case-insensitive search on id, name, or role"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """List employees in the organizational knowledge graph (Manager scoped to own department)."""
    effective_dept = department_id
    if current_user.role == "Manager":
        if department_id and department_id != current_user.department_id:
            record_audit_event(
                db=db,
                user=current_user.username,
                role=current_user.role,
                action="ACCESS_DENIED",
                target=f"department:{department_id}",
                result="DENIED",
            )
            raise HTTPException(
                status_code=403,
                detail=f"Managers can only list employees in department '{current_user.department_id}'.",
            )
        effective_dept = current_user.department_id

    return list_employees(
        db=db,
        status=status,
        department_id=effective_dept,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get("/employees/{employee_id}", response_model=EmployeeDetail)
def read_employee(
    employee_id: str,
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Get detailed profile, skills, and responsibility counts for an employee."""
    enforce_employee_scope(db=db, user=current_user, employee_id=employee_id, action="VIEW_EMPLOYEE_DETAIL")
    employee = get_employee_detail(db=db, employee_id=employee_id)
    if employee is None:
        raise HTTPException(status_code=404, detail=f"Employee '{employee_id}' not found.")
    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="VIEW_EMPLOYEE_DETAIL",
        target=employee_id,
        result="SUCCESS",
    )
    return employee


@router.get("/employees/{employee_id}/impact", response_model=ImpactReport)
def read_employee_impact(
    employee_id: str,
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Analyze what projects, clients, systems, processes, and unique skills are at risk."""
    enforce_employee_scope(db=db, user=current_user, employee_id=employee_id, action="VIEW_IMPACT")
    try:
        report = analyze_employee_impact(db=db, employee_id=employee_id)
    except EmployeeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="VIEW_IMPACT",
        target=employee_id,
        result="SUCCESS",
    )
    return report


@router.post("/simulate-exit/{employee_id}", response_model=SimulateExitResponse)
def simulate_employee_exit(
    employee_id: str,
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Simulate an employee's departure without mutating any graph data."""
    enforce_employee_scope(db=db, user=current_user, employee_id=employee_id, action="SIMULATE_EXIT")
    try:
        impact = analyze_employee_impact(db=db, employee_id=employee_id)
    except EmployeeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="SIMULATE_EXIT",
        target=employee_id,
        result="SUCCESS",
    )
    return {
        "simulation_mode": True,
        "data_mutated": False,
        "simulated_status": "Departed",
        "impact": impact,
    }
