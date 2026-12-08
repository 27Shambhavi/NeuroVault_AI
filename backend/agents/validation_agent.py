"""Validation Agent: human approval/rejection, validation checks, state machine guards,
and atomic Neo4j ownership transfer on completion.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from neo4j import WRITE_ACCESS

from backend.database import Neo4jDatabase


class HandoverNotFoundError(Exception):
    """Raised when a HandoverCase ID does not exist."""


class InvalidHandoverTransitionError(Exception):
    """Raised when an action violates the HandoverCase state machine (HTTP 409)."""


GET_CASE_CYPHER = """
MATCH (hc:HandoverCase {id: $case_id})
OPTIONAL MATCH (hc)-[:HAS_TASK]->(ht:HandoverTask)
WITH hc, ht
ORDER BY ht.id ASC
WITH hc, collect(ht) AS raw_tasks
RETURN hc {
    .*,
    tasks: [t IN raw_tasks WHERE t IS NOT NULL | t { .* }]
} AS case_data
"""

LIST_CASES_CYPHER = """
MATCH (hc:HandoverCase)-[:FOR_EMPLOYEE]->(e:Employee)
OPTIONAL MATCH (e)-[:WORKS_IN]->(d:Department)
WITH hc, e, coalesce(d.id, e.department_id) AS dept_id
WHERE ($department_id IS NULL OR dept_id = $department_id)
OPTIONAL MATCH (hc)-[:HAS_TASK]->(ht:HandoverTask)
WITH hc, ht
ORDER BY ht.id ASC
WITH hc, collect(ht) AS raw_tasks
RETURN hc {
    .*,
    tasks: [t IN raw_tasks WHERE t IS NOT NULL | t { .* }]
} AS case_data
ORDER BY hc.initiated_at DESC
LIMIT $limit
"""

APPROVE_CASE_CYPHER = """
MATCH (hc:HandoverCase {id: $case_id})
SET hc.status = "APPROVED",
    hc.approved_by = $approver_id,
    hc.approved_at = $approved_at,
    hc.approval_reason = $reason
WITH hc
UNWIND $decisions AS d
MATCH (hc)-[:HAS_TASK]->(ht:HandoverTask {id: d.task_id})
SET ht.status = CASE WHEN d.approved THEN "APPROVED" ELSE "REJECTED" END,
    ht.approval_reason = coalesce(d.reason, $reason),
    ht.approved_by = $approver_id,
    ht.approved_at = $approved_at,
    ht.assigned_successor_id = coalesce(d.successor_id, ht.assigned_successor_id)
"""

REJECT_CASE_CYPHER = """
MATCH (hc:HandoverCase {id: $case_id})
SET hc.status = "REJECTED",
    hc.rejected_by = $approver_id,
    hc.rejected_at = $rejected_at,
    hc.rejection_reason = $reason
WITH hc
MATCH (hc)-[:HAS_TASK]->(ht:HandoverTask)
SET ht.status = "REJECTED",
    ht.approval_reason = $reason,
    ht.approved_by = $approver_id,
    ht.approved_at = $rejected_at
"""

VALIDATE_TASKS_CYPHER = """
MATCH (hc:HandoverCase {id: $case_id})
SET hc.status = "VALIDATING"
WITH hc
UNWIND $task_ids AS tid
MATCH (hc)-[:HAS_TASK]->(ht:HandoverTask {id: tid})
WHERE ht.status IN ["APPROVED", "VALIDATED"]
SET ht.status = "VALIDATED",
    ht.validated_by = $validator_id,
    ht.validated_at = $validated_at,
    ht.validation_notes = $notes
"""

COMPLETE_OWNERSHIP_TRANSFER_QUERIES = {
    "MANAGES": """
        MATCH (succ:Employee {id: $successor_id}), (p:Project {id: $target_id})
        MERGE (succ)-[r:MANAGES]->(p)
        ON CREATE SET r.source = "handover", r.case_id = $case_id
    """,
    "OWNS_PROCESS": """
        MATCH (succ:Employee {id: $successor_id}), (pr:Process {id: $target_id})
        MERGE (succ)-[r:OWNS_PROCESS]->(pr)
        ON CREATE SET r.source = "handover", r.case_id = $case_id
    """,
    "BACKUP_FOR": """
        MATCH (succ:Employee {id: $successor_id}), (sys:System {id: $target_id})
        MERGE (succ)-[r:BACKUP_FOR]->(sys)
        ON CREATE SET r.source = "handover", r.case_id = $case_id
    """,
    "HANDLES": """
        MATCH (succ:Employee {id: $successor_id}), (c:Client {id: $target_id})
        MERGE (succ)-[r:HANDLES]->(c)
        ON CREATE SET r.source = "handover", r.case_id = $case_id
    """,
}

MARK_EMPLOYEE_DEPARTED_CYPHER = """
MATCH (e:Employee {id: $employee_id})
SET e.status = "Departed",
    e.availability = 0
"""

MARK_CASE_COMPLETED_CYPHER = """
MATCH (hc:HandoverCase {id: $case_id})
SET hc.status = "COMPLETED",
    hc.completed_at = $completed_at
WITH hc
MATCH (hc)-[:HAS_TASK]->(ht:HandoverTask)
WHERE ht.status = "VALIDATED"
SET ht.status = "COMPLETED"
"""


def _format_case(raw: dict[str, Any]) -> dict[str, Any]:
    gaps = json.loads(raw.get("knowledge_gaps_json") or "{}")
    recovery = json.loads(raw.get("recovery_bundle_json") or "{}")
    return {
        "case_id": raw["id"],
        "employee_id": raw["employee_id"],
        "employee_name": raw["employee_name"],
        "initiated_by": raw["initiated_by"],
        "initiated_at": raw["initiated_at"],
        "status": raw["status"],
        "no_notice_departure": bool(raw.get("no_notice_departure", False)),
        "checklist_summary": raw.get("checklist_summary", ""),
        "training_suggestions": raw.get("training_suggestions", []),
        "knowledge_gaps": gaps,
        "recovery_bundle": recovery,
        "approved_by": raw.get("approved_by"),
        "approved_at": raw.get("approved_at"),
        "approval_reason": raw.get("approval_reason"),
        "rejected_by": raw.get("rejected_by"),
        "rejected_at": raw.get("rejected_at"),
        "rejection_reason": raw.get("rejection_reason"),
        "completed_at": raw.get("completed_at"),
        "tasks": raw.get("tasks", []),
    }


def get_handover_case(db: Neo4jDatabase, case_id: str) -> dict[str, Any]:
    rows = db.run_query(GET_CASE_CYPHER, {"case_id": case_id})
    if not rows or not rows[0].get("case_data"):
        raise HandoverNotFoundError(f"HandoverCase '{case_id}' was not found.")
    return _format_case(rows[0]["case_data"])


def list_handover_cases(
    db: Neo4jDatabase,
    department_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    rows = db.run_query(LIST_CASES_CYPHER, {"department_id": department_id, "limit": limit})
    return [_format_case(r["case_data"]) for r in rows if r.get("case_data")]


def approve_handover_case(
    db: Neo4jDatabase,
    case_id: str,
    approver_id: str,
    reason: str,
    decisions: list[dict[str, Any]],
) -> dict[str, Any]:
    case = get_handover_case(db, case_id)
    if case["status"] != "PLAN_READY":
        raise InvalidHandoverTransitionError(
            f"Cannot approve case '{case_id}' in status '{case['status']}'. Expected 'PLAN_READY'."
        )

    existing_task_ids = {t["id"] for t in case["tasks"]}
    if existing_task_ids and not decisions:
        raise InvalidHandoverTransitionError(
            "Explicit per-responsibility approval decisions are required."
        )
    for d in decisions:
        if d["task_id"] not in existing_task_ids:
            raise InvalidHandoverTransitionError(
                f"Task '{d['task_id']}' does not belong to case '{case_id}'."
            )

    if existing_task_ids and not any(d["approved"] for d in decisions):
        raise InvalidHandoverTransitionError(
            "At least one responsibility must be approved (use /reject to reject the entire case)."
        )

    approved_at = datetime.now(timezone.utc).isoformat()
    db.run_write(
        APPROVE_CASE_CYPHER,
        {
            "case_id": case_id,
            "approver_id": approver_id,
            "approved_at": approved_at,
            "reason": reason,
            "decisions": decisions,
        },
    )
    return get_handover_case(db, case_id)


def reject_handover_case(
    db: Neo4jDatabase,
    case_id: str,
    approver_id: str,
    reason: str,
) -> dict[str, Any]:
    case = get_handover_case(db, case_id)
    if case["status"] not in {"PLAN_READY", "APPROVED", "VALIDATING"}:
        raise InvalidHandoverTransitionError(
            f"Cannot reject case '{case_id}' in status '{case['status']}'."
        )

    rejected_at = datetime.now(timezone.utc).isoformat()
    db.run_write(
        REJECT_CASE_CYPHER,
        {
            "case_id": case_id,
            "approver_id": approver_id,
            "rejected_at": rejected_at,
            "reason": reason,
        },
    )
    return get_handover_case(db, case_id)


def validate_handover_tasks(
    db: Neo4jDatabase,
    case_id: str,
    validator_id: str,
    completed_task_ids: list[str],
    notes: str = "",
) -> dict[str, Any]:
    case = get_handover_case(db, case_id)
    if case["status"] not in {"APPROVED", "VALIDATING"}:
        raise InvalidHandoverTransitionError(
            f"Cannot validate tasks for case '{case_id}' in status '{case['status']}'. Expected 'APPROVED' or 'VALIDATING'."
        )

    approved_tasks = {
        t["id"]: t for t in case["tasks"] if t["status"] in {"APPROVED", "VALIDATED"}
    }
    if not approved_tasks:
        raise InvalidHandoverTransitionError("No approved tasks exist to validate.")

    if validator_id == case["employee_id"]:
        raise InvalidHandoverTransitionError(
            "Departing employee cannot validate successor handover tasks."
        )

    for tid in completed_task_ids:
        if tid not in approved_tasks:
            raise InvalidHandoverTransitionError(
                f"Task '{tid}' is not an approved task in case '{case_id}'."
            )
        assigned_succ = approved_tasks[tid].get("assigned_successor_id")
        if assigned_succ and validator_id != assigned_succ:
            raise InvalidHandoverTransitionError(
                f"Task '{tid}' must be validated by assigned successor '{assigned_succ}', not '{validator_id}'."
            )

    validated_at = datetime.now(timezone.utc).isoformat()
    db.run_write(
        VALIDATE_TASKS_CYPHER,
        {
            "case_id": case_id,
            "validator_id": validator_id,
            "validated_at": validated_at,
            "notes": notes,
            "task_ids": completed_task_ids,
        },
    )
    return get_handover_case(db, case_id)


def complete_handover_case(db: Neo4jDatabase, case_id: str) -> dict[str, Any]:
    """Atomically apply approved & validated ownership transfers and mark employee Departed."""
    case = get_handover_case(db, case_id)
    if case["status"] != "VALIDATING":
        raise InvalidHandoverTransitionError(
            f"Cannot complete case '{case_id}' in status '{case['status']}'. Expected 'VALIDATING'."
        )

    unvalidated = [
        t["id"] for t in case["tasks"] if t["status"] == "APPROVED"
    ]
    if unvalidated:
        raise InvalidHandoverTransitionError(
            f"Cannot complete case '{case_id}'; unvalidated approved task(s) remain: {unvalidated}"
        )

    validated_tasks = [t for t in case["tasks"] if t["status"] == "VALIDATED"]
    completed_at = datetime.now(timezone.utc).isoformat()

    def _run_atomic_ops(executor) -> None:
        # 1. Create new ownership/backup edges for approved & validated non-recovery tasks
        for t in validated_tasks:
            rel_type = t.get("responsibility_rel")
            succ_id = t.get("assigned_successor_id")
            if rel_type in COMPLETE_OWNERSHIP_TRANSFER_QUERIES and succ_id:
                executor(
                    COMPLETE_OWNERSHIP_TRANSFER_QUERIES[rel_type],
                    {
                        "successor_id": succ_id,
                        "target_id": t["target_id"],
                        "case_id": case_id,
                    },
                )
        # 2. Mark departing employee status = "Departed" ONLY on completion (never delete)
        executor(
            MARK_EMPLOYEE_DEPARTED_CYPHER,
            {"employee_id": case["employee_id"]},
        )
        # 3. Mark case & tasks COMPLETED
        executor(
            MARK_CASE_COMPLETED_CYPHER,
            {"case_id": case_id, "completed_at": completed_at},
        )

    if hasattr(db, "driver") and isinstance(db, Neo4jDatabase):
        # Real Neo4j: execute all writes inside ONE atomic transaction
        def _tx_fn(tx):
            _run_atomic_ops(lambda cypher, params: tx.run(cypher, params))

        with db.driver.session(
            database=db.settings.neo4j_database,
            default_access_mode=WRITE_ACCESS,
        ) as session:
            session.execute_write(_tx_fn)
    elif hasattr(db, "run_atomic_write"):
        db.run_atomic_write(_run_atomic_ops)
    else:
        _run_atomic_ops(lambda cypher, params: db.run_write(cypher, params))

    return get_handover_case(db, case_id)
