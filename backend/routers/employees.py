"""FastAPI routes for employees and exit impact simulation."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.database import Neo4jDatabase, get_db
from backend.schemas import (
    EmployeeDetail,
    EmployeeSummary,
    ImpactReport,
    SimulateExitResponse,
)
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
    db: Neo4jDatabase = Depends(get_db),
):
    """List employees in the organizational knowledge graph."""
    return list_employees(
        db=db,
        status=status,
        department_id=department_id,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get("/employees/{employee_id}", response_model=EmployeeDetail)
def read_employee(employee_id: str, db: Neo4jDatabase = Depends(get_db)):
    """Get detailed profile, skills, and responsibility counts for an employee."""
    employee = get_employee_detail(db=db, employee_id=employee_id)
    if employee is None:
        raise HTTPException(status_code=404, detail=f"Employee '{employee_id}' not found.")
    return employee


@router.get("/employees/{employee_id}/impact", response_model=ImpactReport)
def read_employee_impact(employee_id: str, db: Neo4jDatabase = Depends(get_db)):
    """Analyze what projects, clients, systems, processes, and unique skills are at risk."""
    try:
        return analyze_employee_impact(db=db, employee_id=employee_id)
    except EmployeeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/simulate-exit/{employee_id}", response_model=SimulateExitResponse)
def simulate_employee_exit(employee_id: str, db: Neo4jDatabase = Depends(get_db)):
    """Simulate an employee's departure without mutating any graph data."""
    try:
        impact = analyze_employee_impact(db=db, employee_id=employee_id)
    except EmployeeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return {
        "simulation_mode": True,
        "data_mutated": False,
        "simulated_status": "Departed",
        "impact": impact,
    }
