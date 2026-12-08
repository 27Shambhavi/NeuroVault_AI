"""FastAPI router for Knowledge Risk Score endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from backend.database import Neo4jDatabase, get_db
from backend.schemas import RiskScoreResponse
from backend.services.impact_analyzer import EmployeeNotFoundError
from backend.services.risk_engine import calculate_knowledge_risk

router = APIRouter(tags=["Knowledge Risk"])


@router.get("/risk/{employee_id}", response_model=RiskScoreResponse)
def get_employee_risk(employee_id: str, db: Neo4jDatabase = Depends(get_db)):
    """Compute the Knowledge Risk Score (KRS) and factor breakdown for an employee."""
    try:
        return calculate_knowledge_risk(db=db, employee_id=employee_id)
    except EmployeeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
