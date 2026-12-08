"""FastAPI router for the Agentic Handover Workflow (/handover)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.agents.handover_agent import run_handover_initiation
from backend.agents.validation_agent import (
    HandoverNotFoundError,
    InvalidHandoverTransitionError,
    approve_handover_case,
    complete_handover_case,
    get_handover_case,
    list_handover_cases,
    reject_handover_case,
    validate_handover_tasks,
)
from backend.database import Neo4jDatabase, get_db
from backend.schemas import (
    AuthenticatedUser,
    HandoverApproveRequest,
    HandoverCaseResponse,
    HandoverInitiateRequest,
    HandoverRejectRequest,
    HandoverValidateRequest,
)
from backend.services.audit_service import record_audit_event
from backend.services.auth_service import enforce_case_department_scope, require_roles
from backend.services.impact_analyzer import EmployeeNotFoundError

router = APIRouter(prefix="/handover", tags=["Agentic Handover"])


@router.get("", response_model=list[HandoverCaseResponse])
def read_handover_cases(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """List HandoverCases (Managers scoped to their department; HR sees all)."""
    dept_scope = current_user.department_id if current_user.role == "Manager" else None
    return list_handover_cases(db=db, department_id=dept_scope, limit=limit)


@router.post("/initiate", response_model=HandoverCaseResponse)
def initiate_handover(
    payload: HandoverInitiateRequest,
    current_user: AuthenticatedUser = Depends(require_roles("HR")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Initiate a LangGraph handover workflow and persist HandoverCase + HandoverTasks (HR only)."""
    try:
        case = run_handover_initiation(
            db=db,
            employee_id=payload.employee_id,
            initiated_by=payload.initiated_by or current_user.username,
        )
    except EmployeeNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="HANDOVER_INITIATE",
        target=case["case_id"],
        result="SUCCESS",
        detail=f"employee={payload.employee_id}",
    )
    return case


@router.get("/{case_id}", response_model=HandoverCaseResponse)
def read_handover_case(
    case_id: str,
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Retrieve a persisted HandoverCase and all its HandoverTasks."""
    enforce_case_department_scope(db=db, user=current_user, case_id=case_id, action="HANDOVER_VIEW")
    try:
        case = get_handover_case(db=db, case_id=case_id)
    except HandoverNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="HANDOVER_VIEW",
        target=case_id,
        result="SUCCESS",
    )
    return case


@router.post("/{case_id}/approve", response_model=HandoverCaseResponse)
def approve_handover(
    case_id: str,
    payload: HandoverApproveRequest,
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Approve responsibilities per task with approver ID and reason (does not mutate graph ownership yet)."""
    enforce_case_department_scope(db=db, user=current_user, case_id=case_id, action="HANDOVER_APPROVE")
    try:
        case = approve_handover_case(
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
    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="HANDOVER_APPROVE",
        target=case_id,
        result="SUCCESS",
        detail=payload.reason[:120],
    )
    return case


@router.post("/{case_id}/reject", response_model=HandoverCaseResponse)
def reject_handover(
    case_id: str,
    payload: HandoverRejectRequest,
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Reject a handover plan with reason and approver ID."""
    enforce_case_department_scope(db=db, user=current_user, case_id=case_id, action="HANDOVER_REJECT")
    try:
        case = reject_handover_case(
            db=db,
            case_id=case_id,
            approver_id=payload.approver_id,
            reason=payload.reason,
        )
    except HandoverNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidHandoverTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="HANDOVER_REJECT",
        target=case_id,
        result="SUCCESS",
        detail=payload.reason[:120],
    )
    return case


@router.post("/{case_id}/validate", response_model=HandoverCaseResponse)
def validate_handover(
    case_id: str,
    payload: HandoverValidateRequest,
    current_user: AuthenticatedUser = Depends(require_roles("HR", "Manager")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Successor confirms completion of approved handover checklist tasks."""
    enforce_case_department_scope(db=db, user=current_user, case_id=case_id, action="HANDOVER_VALIDATE")
    try:
        case = validate_handover_tasks(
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
    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="HANDOVER_VALIDATE",
        target=case_id,
        result="SUCCESS",
        detail=f"validator={payload.validator_id}",
    )
    return case


@router.post("/{case_id}/complete", response_model=HandoverCaseResponse)
def complete_handover(
    case_id: str,
    current_user: AuthenticatedUser = Depends(require_roles("HR")),
    db: Neo4jDatabase = Depends(get_db),
):
    """Atomically apply approved ownership transfers and set departing employee status to Departed (HR only)."""
    try:
        case = complete_handover_case(db=db, case_id=case_id)
    except HandoverNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidHandoverTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    record_audit_event(
        db=db,
        user=current_user.username,
        role=current_user.role,
        action="HANDOVER_COMPLETE",
        target=case_id,
        result="SUCCESS",
    )
    return case
