"""FastAPI router for Successor Recommendation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.database import Neo4jDatabase, get_db
from backend.schemas import SuccessorListResponse
from backend.services.impact_analyzer import EmployeeNotFoundError
from backend.services.successor_engine import recommend_successors

router = APIRouter(tags=["Successors"])


@router.get("/successors/{employee_id}", response_model=SuccessorListResponse)
def get_employee_successors(
    employee_id: str,
    k: int = Query(default=5, ge=1, le=50, description="Number of top candidates to return"),
    db: Neo4jDatabase = Depends(get_db),
):
    """Recommend top-K Active successor candidates for an employee."""
    try:
        return recommend_successors(db=db, employee_id=employee_id, top_k=k)
    except EmployeeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
