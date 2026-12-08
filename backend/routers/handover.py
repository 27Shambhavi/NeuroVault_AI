"""FastAPI router for the Agentic Handover Workflow (/handover)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from backend.agents.handover_agent import run_handover_initiation
from backend.agents.validation_agent import (
    HandoverNotFoundError,
    InvalidHandoverTransitionError,
    approve_handover_case,
    complete_handover_case,
    get_handover_case,
    reject_handover_case,
    validate_handover_tasks,
)
from backend.database import Neo4jDatabase, get_db
from backend.schemas import (
    HandoverApproveRequest,
    HandoverCaseResponse,
    HandoverInitiateRequest,
    HandoverRejectRequest,
    HandoverValidateRequest,
)
from backend.services.impact_analyzer import EmployeeNotFoundError

router = APIRouter(prefix="/handover", tags=["Agentic Handover"])


@router.post("/initiate", response_model=HandoverCaseResponse)
def initiate_handover(payload: HandoverInitiateRequest, db: Neo4jDatabase = Depends(get_db)):
    """Initiate a LangGraph handover workflow and persist HandoverCase + HandoverTasks."""
    try:
        return run_handover_initiation(
            db=db,
            employee_id=payload.employee_id,
            initiated_by=payload.initiated_by,
        )
    except EmployeeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{case_id}", response_model=HandoverCaseResponse)
def read_handover_case(case_id: str, db: Neo4jDatabase = Depends(get_db)):
    """Retrieve a persisted HandoverCase and all its HandoverTasks."""
    try:
        return get_handover_case(db=db, case_id=case_id)
    except HandoverNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{case_id}/approve", response_model=HandoverCaseResponse)
def approve_handover(
    case_id: str,
    payload: HandoverApproveRequest,
    db: Neo4jDatabase = Depends(get_db),
):
    """Approve responsibilities per task with approver ID and reason (does not mutate graph ownership yet)."""
    try:
        return approve_handover_case(
            db=db,
            case_id=case_id,
            approver_id=payload.approver_id,
            reason=payload.reason,
            decisions=[d.model_dump() for d in payload.decisions],
        )
    except HandoverNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidHandoverTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{case_id}/reject", response_model=HandoverCaseResponse)
def reject_handover(
    case_id: str,
    payload: HandoverRejectRequest,
    db: Neo4jDatabase = Depends(get_db),
):
    """Reject a handover plan with reason and approver ID."""
    try:
        return reject_handover_case(
            db=db,
            case_id=case_id,
            approver_id=payload.approver_id,
            reason=payload.reason,
        )
    except HandoverNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidHandoverTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{case_id}/validate", response_model=HandoverCaseResponse)
def validate_handover(
    case_id: str,
    payload: HandoverValidateRequest,
    db: Neo4jDatabase = Depends(get_db),
):
    """Successor confirms completion of approved handover checklist tasks."""
    try:
        return validate_handover_tasks(
            db=db,
            case_id=case_id,
            validator_id=payload.validator_id,
            completed_task_ids=payload.completed_task_ids,
            notes=payload.notes,
        )
    except HandoverNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidHandoverTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{case_id}/complete", response_model=HandoverCaseResponse)
def complete_handover(case_id: str, db: Neo4jDatabase = Depends(get_db)):
    """Atomically apply approved ownership transfers and set departing employee status to Departed."""
    try:
        return complete_handover_case(db=db, case_id=case_id)
    except HandoverNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidHandoverTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
