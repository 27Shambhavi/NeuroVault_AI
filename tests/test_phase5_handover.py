"""Phase 5 tests: LangGraph handover workflow, state machine, atomic rollback,
no-notice recovery, and live Neo4j cleanup.
"""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.agents.handover_agent import run_handover_initiation
from backend.agents.validation_agent import (
    COMPLETE_OWNERSHIP_TRANSFER_QUERIES,
    MARK_CASE_COMPLETED_CYPHER,
    MARK_EMPLOYEE_DEPARTED_CYPHER,
    complete_handover_case,
)
from backend.config import ROOT_DIR, Settings
from backend.database import Neo4jDatabase, get_db
from backend.main import app
from datasets.generate_data import GROUND_TRUTH_PATH
from tests.test_phase2_impact import _load_dataset_and_truth
from tests.test_phase4_graphrag import Phase4InMemoryGraphDB


class Phase5InMemoryGraphDB(Phase4InMemoryGraphDB):
    """Extends Phase 4 in-memory graph with HandoverCase, HandoverTask, and atomic rollback support."""

    def __init__(self, nodes: dict[str, Any], rels: dict[str, Any]) -> None:
        super().__init__(nodes, rels)
        self.cases: dict[str, dict[str, Any]] = {}
        self.tasks: dict[str, dict[str, Any]] = {}
        self.handover_edges: set[tuple[str, str, str, str]] = set()
        self.fail_on_mark_departed = False

    def run_atomic_write(self, fn) -> None:
        """Snapshot graph state and roll back entirely if any operation raises."""
        backup_nodes = copy.deepcopy(self.nodes)
        backup_rels = copy.deepcopy(self.rels)
        backup_cases = copy.deepcopy(self.cases)
        backup_tasks = copy.deepcopy(self.tasks)
        backup_edges = copy.deepcopy(self.handover_edges)
        backup_emp = copy.deepcopy(self.emp_by_id)
        try:
            fn(lambda cypher, params: self.run_write(cypher, params))
        except Exception:
            self.nodes = backup_nodes
            self.rels = backup_rels
            self.cases = backup_cases
            self.tasks = backup_tasks
            self.handover_edges = backup_edges
            self.emp_by_id = backup_emp
            raise

    def run_write(self, cypher: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        params = parameters or {}

        if "MERGE (hc:HandoverCase {id: $case_id})" in cypher:
            cid = params["case_id"]
            self.cases[cid] = {
                "id": cid,
                "employee_id": params["employee_id"],
                "employee_name": params["employee_name"],
                "initiated_by": params["initiated_by"],
                "initiated_at": params["initiated_at"],
                "status": params["status"],
                "no_notice_departure": params["no_notice_departure"],
                "checklist_summary": params["checklist_summary"],
                "training_suggestions": params["training_suggestions"],
                "knowledge_gaps_json": params["knowledge_gaps_json"],
                "recovery_bundle_json": params["recovery_bundle_json"],
                "approved_by": None,
                "approved_at": None,
                "approval_reason": None,
                "rejected_by": None,
                "rejected_at": None,
                "rejection_reason": None,
                "completed_at": None,
            }
            for row in params.get("tasks", []):
                self.tasks[row["id"]] = {**dict(row), "case_id": cid}
            return []

        if "SET hc.status = \"APPROVED\"" in cypher:
            hc = self.cases[params["case_id"]]
            hc["status"] = "APPROVED"
            hc["approved_by"] = params["approver_id"]
            hc["approved_at"] = params["approved_at"]
            hc["approval_reason"] = params["reason"]
            for d in params["decisions"]:
                ht = self.tasks[d["task_id"]]
                ht["status"] = "APPROVED" if d["approved"] else "REJECTED"
                ht["approval_reason"] = d.get("reason") or params["reason"]
                ht["approved_by"] = params["approver_id"]
                ht["approved_at"] = params["approved_at"]
                if d.get("successor_id"):
                    ht["assigned_successor_id"] = d["successor_id"]
            return []

        if "SET hc.status = \"REJECTED\"" in cypher:
            hc = self.cases[params["case_id"]]
            hc["status"] = "REJECTED"
            hc["rejected_by"] = params["approver_id"]
            hc["rejected_at"] = params["rejected_at"]
            hc["rejection_reason"] = params["reason"]
            for ht in self.tasks.values():
                if ht["case_id"] == params["case_id"]:
                    ht["status"] = "REJECTED"
                    ht["approval_reason"] = params["reason"]
            return []

        if "SET hc.status = \"VALIDATING\"" in cypher:
            hc = self.cases[params["case_id"]]
            hc["status"] = "VALIDATING"
            for tid in params["task_ids"]:
                ht = self.tasks[tid]
                if ht["status"] in {"APPROVED", "VALIDATED"}:
                    ht["status"] = "VALIDATED"
                    ht["validated_by"] = params["validator_id"]
                    ht["validated_at"] = params["validated_at"]
                    ht["validation_notes"] = params["notes"]
            return []

        for rel_type in ("MANAGES", "OWNS_PROCESS", "BACKUP_FOR", "HANDLES"):
            if f"MERGE (succ)-[r:{rel_type}]->" in cypher:
                edge = (rel_type, params["successor_id"], params["target_id"], params["case_id"])
                if edge not in self.handover_edges:
                    self.handover_edges.add(edge)
                    rel_bucket = {
                        "MANAGES": "MANAGES",
                        "OWNS_PROCESS": "OWNS_PROCESS",
                        "BACKUP_FOR": "BACKUP_FOR_SYSTEM",
                        "HANDLES": "HANDLES",
                    }[rel_type]
                    self.rels[rel_bucket].append(
                        {"from_id": params["successor_id"], "to_id": params["target_id"]}
                    )
                return []

        if "SET e.status = \"Departed\"" in cypher:
            if self.fail_on_mark_departed:
                raise RuntimeError("Simulated database failure during atomic completion")
            e = self.emp_by_id[params["employee_id"]]
            e["status"] = "Departed"
            e["availability"] = 0
            return []

        if "SET hc.status = \"COMPLETED\"" in cypher:
            hc = self.cases[params["case_id"]]
            hc["status"] = "COMPLETED"
            hc["completed_at"] = params["completed_at"]
            for ht in self.tasks.values():
                if ht["case_id"] == params["case_id"] and ht["status"] == "VALIDATED":
                    ht["status"] = "COMPLETED"
            return []

        return super().run_write(cypher, parameters)

    def run_query(self, cypher: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        params = parameters or {}
        if "MATCH (hc:HandoverCase {id: $case_id})" in cypher:
            cid = params["case_id"]
            hc = self.cases.get(cid)
            if not hc:
                return []
            case_tasks = sorted(
                [copy.deepcopy(t) for t in self.tasks.values() if t["case_id"] == cid],
                key=lambda x: x["id"],
            )
            return [{"case_data": {**copy.deepcopy(hc), "tasks": case_tasks}}]

        if "OPTIONAL MATCH (e)-[:AUTHORED]->(doc:Document)" in cypher:
            return self._eval_recovery_context(params["employee_id"])

        return super().run_query(cypher, parameters)

    def _eval_recovery_context(self, emp_id: str) -> list[dict[str, Any]]:
        doc_ids = {r["to_id"] for r in self.rels["AUTHORED"] if r["from_id"] == emp_id}
        authored_documents = [
            {
                "id": d["id"],
                "title": d["title"],
                "doc_type": d["doc_type"],
                "created_at": d["created_at"],
            }
            for d in self.nodes["documents"]
            if d["id"] in doc_ids
        ]
        inc_by_id = {i["id"]: i for i in self.nodes["incidents"]}
        inc_ids = [r["to_id"] for r in self.rels["RESOLVED"] if r["from_id"] == emp_id]
        resolved_incidents = []
        for iid in inc_ids:
            inc = inc_by_id[iid]
            sys_links = [r["to_id"] for r in self.rels["AFFECTS_SYSTEM"] if r["from_id"] == iid]
            sys_id = sys_links[0] if sys_links else None
            resolved_incidents.append(
                {
                    "id": iid,
                    "title": inc["title"],
                    "severity": inc["severity"],
                    "resolved_at": inc["resolved_at"],
                    "system_id": sys_id,
                    "system_name": self.sys_by_id[sys_id]["name"] if sys_id else None,
                }
            )
        active_ids = self._active_emp_ids()
        emp_projects = {
            r["to_id"]
            for r in (self.rels["WORKED_ON"] + self.rels["MANAGES"])
            if r["from_id"] == emp_id
        }
        peer_ids: set[str] = set()
        for r in self.rels["MENTORS"]:
            if r["from_id"] == emp_id and r["to_id"] in active_ids:
                peer_ids.add(r["to_id"])
            if r["to_id"] == emp_id and r["from_id"] in active_ids:
                peer_ids.add(r["from_id"])
        for r in self.rels["WORKED_ON"] + self.rels["MANAGES"] + self.rels["BACKUP_FOR_PROJECT"]:
            if r["to_id"] in emp_projects and r["from_id"] in active_ids and r["from_id"] != emp_id:
                peer_ids.add(r["from_id"])
        emp = self.emp_by_id[emp_id]
        for other in self.nodes["employees"]:
            if (
                other["status"] == "Active"
                and other["department_id"] == emp["department_id"]
                and other["id"] != emp_id
            ):
                peer_ids.add(other["id"])
                if len(peer_ids) >= 5:
                    break
        colleagues = [
            {
                "id": pid,
                "name": self.emp_by_id[pid]["name"],
                "role": self.emp_by_id[pid]["role"],
                "status": self.emp_by_id[pid]["status"],
                "relationship_hint": "Colleague/Mentor",
            }
            for pid in sorted(peer_ids)
        ]
        return [
            {
                "authored_documents": authored_documents,
                "resolved_incidents": resolved_incidents,
                "collaborating_colleagues": colleagues,
            }
        ]


@pytest.fixture()
def phase5_context():
    nodes, rels, gt = _load_dataset_and_truth()
    db = Phase5InMemoryGraphDB(nodes, rels)
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    yield client, db, gt
    app.dependency_overrides.clear()


def test_happy_path_and_original_graph_unchanged_before_approval(phase5_context):
    client, db, gt = phase5_context
    emp_id = gt["key_employee"]["id"]

    before_rels = copy.deepcopy(db.rels)
    before_status = db.emp_by_id[emp_id]["status"]

    # 1. Initiate handover (LangGraph pipeline -> PLAN_READY)
    init_resp = client.post("/handover/initiate", json={"employee_id": emp_id, "initiated_by": "HR-001"})
    assert init_resp.status_code == 200
    case = init_resp.json()
    case_id = case["case_id"]
    assert case["status"] == "PLAN_READY"
    assert case["no_notice_departure"] is False
    assert len(case["tasks"]) >= 12
    # Original graph must be UNCHANGED after initiate
    assert db.rels == before_rels
    assert db.emp_by_id[emp_id]["status"] == before_status == "Active"

    # 2. Approve all responsibilities explicitly
    decisions = [
        {"task_id": t["id"], "approved": True, "successor_id": t["proposed_successor_id"]}
        for t in case["tasks"]
    ]
    app_resp = client.post(
        f"/handover/{case_id}/approve",
        json={"approver_id": "MGR-001", "reason": "Approved succession assignments", "decisions": decisions},
    )
    assert app_resp.status_code == 200
    approved_case = app_resp.json()
    assert approved_case["status"] == "APPROVED"
    assert approved_case["approved_by"] == "MGR-001"
    # Original graph must STILL be unchanged after approve
    assert db.rels == before_rels
    assert db.emp_by_id[emp_id]["status"] == "Active"

    # 3. Successors validate their assigned tasks
    tasks_by_succ: dict[str, list[str]] = {}
    for t in approved_case["tasks"]:
        tasks_by_succ.setdefault(t["assigned_successor_id"], []).append(t["id"])

    for succ_id, tids in tasks_by_succ.items():
        val_resp = client.post(
            f"/handover/{case_id}/validate",
            json={"validator_id": succ_id, "completed_task_ids": tids, "notes": "Verified runbooks & access"},
        )
        assert val_resp.status_code == 200
        assert val_resp.json()["status"] == "VALIDATING"

    # 4. Complete handover -> atomic ownership transfer + status="Departed"
    comp_resp = client.post(f"/handover/{case_id}/complete")
    assert comp_resp.status_code == 200
    completed = comp_resp.json()
    assert completed["status"] == "COMPLETED"
    assert db.emp_by_id[emp_id]["status"] == "Departed"
    assert len(db.handover_edges) >= 12
    # Original employee node & existing relationships were NEVER deleted
    assert len(db.nodes["employees"]) == gt["counts"]["employees"]
    assert len(db.rels["MANAGES"]) > len(before_rels["MANAGES"])


def test_rejection_path_leaves_graph_unchanged(phase5_context):
    client, db, gt = phase5_context
    emp_id = gt["key_employee"]["id"]
    before_rels = copy.deepcopy(db.rels)

    case = client.post("/handover/initiate", json={"employee_id": emp_id}).json()
    case_id = case["case_id"]

    rej_resp = client.post(
        f"/handover/{case_id}/reject",
        json={"approver_id": "MGR-001", "reason": "Wrong successor pairing for payment systems"},
    )
    assert rej_resp.status_code == 200
    rej_data = rej_resp.json()
    assert rej_data["status"] == "REJECTED"
    assert rej_data["rejected_by"] == "MGR-001"
    assert db.rels == before_rels
    assert db.emp_by_id[emp_id]["status"] == "Active"


def test_invalid_transitions_and_404_errors(phase5_context):
    client, _, gt = phase5_context
    emp_id = gt["key_employee"]["id"]

    assert client.get("/handover/HC-DOESNOTEXIST").status_code == 404
    assert client.post("/handover/initiate", json={"employee_id": "EMP-999"}).status_code == 404

    case = client.post("/handover/initiate", json={"employee_id": emp_id}).json()
    cid = case["case_id"]
    first_task = case["tasks"][0]

    # Cannot validate or complete before approval -> 409
    assert (
        client.post(
            f"/handover/{cid}/validate",
            json={"validator_id": first_task["proposed_successor_id"], "completed_task_ids": [first_task["id"]]},
        ).status_code
        == 409
    )
    assert client.post(f"/handover/{cid}/complete").status_code == 409

    # Approve, then verify departing employee cannot self-validate -> 409
    decisions = [{"task_id": t["id"], "approved": True} for t in case["tasks"]]
    assert client.post(
        f"/handover/{cid}/approve",
        json={"approver_id": "MGR-001", "reason": "Approved handover plan", "decisions": decisions},
    ).status_code == 200
    assert (
        client.post(
            f"/handover/{cid}/validate",
            json={"validator_id": emp_id, "completed_task_ids": [first_task["id"]]},
        ).status_code
        == 409
    )
    # Cannot complete while approved tasks remain unvalidated -> 409
    assert client.post(f"/handover/{cid}/complete").status_code == 409

    # Validate all tasks and complete
    by_succ: dict[str, list[str]] = {}
    for t in case["tasks"]:
        by_succ.setdefault(t["proposed_successor_id"], []).append(t["id"])
    for sid, tids in by_succ.items():
        assert client.post(
            f"/handover/{cid}/validate",
            json={"validator_id": sid, "completed_task_ids": tids},
        ).status_code == 200
    assert client.post(f"/handover/{cid}/complete").status_code == 200

    # Cannot approve, reject, or complete a COMPLETED case -> 409
    assert client.post(
        f"/handover/{cid}/approve",
        json={"approver_id": "MGR-001", "reason": "Retry", "decisions": decisions},
    ).status_code == 409
    assert client.post(
        f"/handover/{cid}/reject",
        json={"approver_id": "MGR-001", "reason": "Too late"},
    ).status_code == 409
    assert client.post(f"/handover/{cid}/complete").status_code == 409


def test_atomic_rollback_and_idempotent_completion(phase5_context):
    client, db, gt = phase5_context
    emp_id = gt["key_employee"]["id"]
    before_rels = copy.deepcopy(db.rels)

    case = client.post("/handover/initiate", json={"employee_id": emp_id}).json()
    cid = case["case_id"]
    decisions = [{"task_id": t["id"], "approved": True} for t in case["tasks"]]
    assert client.post(
        f"/handover/{cid}/approve",
        json={"approver_id": "MGR-001", "reason": "Approved handover plan", "decisions": decisions},
    ).status_code == 200
    by_succ: dict[str, list[str]] = {}
    for t in case["tasks"]:
        by_succ.setdefault(t["proposed_successor_id"], []).append(t["id"])
    for sid, tids in by_succ.items():
        client.post(f"/handover/{cid}/validate", json={"validator_id": sid, "completed_task_ids": tids})

    # Force a mid-transaction failure -> must roll back ALL ownership edges & status!
    db.fail_on_mark_departed = True
    with pytest.raises(RuntimeError, match="Simulated database failure"):
        complete_handover_case(db=db, case_id=cid)
    assert db.rels == before_rels
    assert db.emp_by_id[emp_id]["status"] == "Active"
    assert db.cases[cid]["status"] == "VALIDATING"
    assert len(db.handover_edges) == 0

    # Recover and complete cleanly
    db.fail_on_mark_departed = False
    completed = complete_handover_case(db=db, case_id=cid)
    assert completed["status"] == "COMPLETED"
    edge_count_after_first = len(db.handover_edges)
    manages_count_after_first = len(db.rels["MANAGES"])

    # Re-run completion transfer queries idempotently -> zero duplicate edges
    for t in completed["tasks"]:
        rel_type = t["responsibility_rel"]
        if rel_type in COMPLETE_OWNERSHIP_TRANSFER_QUERIES and t["assigned_successor_id"]:
            db.run_write(
                COMPLETE_OWNERSHIP_TRANSFER_QUERIES[rel_type],
                {"successor_id": t["assigned_successor_id"], "target_id": t["target_id"], "case_id": cid},
            )
    db.run_write(MARK_EMPLOYEE_DEPARTED_CYPHER, {"employee_id": emp_id})
    assert len(db.handover_edges) == edge_count_after_first
    assert len(db.rels["MANAGES"]) == manages_count_after_first


def test_no_notice_already_departed_employee_recovery(phase5_context):
    client, db, gt = phase5_context
    departed_id = gt["already_departed_employees"][0]

    resp = client.post("/handover/initiate", json={"employee_id": departed_id, "initiated_by": "HR-001"})
    assert resp.status_code == 200
    case = resp.json()
    assert case["no_notice_departure"] is True
    assert all(t["task_type"] == "KNOWLEDGE_RECOVERY" for t in case["tasks"])

    recovery = case["recovery_bundle"]
    assert len(recovery["authored_documents"]) >= 1
    assert len(recovery["resolved_incidents"]) >= 1
    assert len(recovery["collaborating_colleagues"]) >= 1
    assert len(recovery["undocumented_processes"]) >= 1


def test_mocked_gemini_wording_and_injection_guard(phase5_context):
    _, db, gt = phase5_context

    class MockModels:
        def generate_content(self, **kwargs):
            assert "<UNTRUSTED_DOCUMENT_DATA>" in kwargs["contents"]
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "checklist_summary": "Structured continuity plan for Rajesh Sharma.",
                        "training_suggestions": ["Payment Gateway Failover Walkthrough"],
                        "task_descriptions": {},
                    }
                )
            )

    case = run_handover_initiation(
        db=db,
        employee_id=gt["key_employee"]["id"],
        initiated_by="HR-001",
        gemini_client=SimpleNamespace(models=MockModels()),
    )
    assert case["checklist_summary"] == "Structured continuity plan for Rajesh Sharma."
    assert case["training_suggestions"] == ["Payment Gateway Failover Walkthrough"]


def test_live_neo4j_handover_with_strict_cleanup_if_configured():
    """Run full handover workflow against live Neo4j and clean up all test mutations afterwards."""
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        pytest.skip(".env not configured; skipping live Neo4j Phase 5 test")
    settings = Settings()
    if not settings.neo4j_password or settings.neo4j_password == "your_neo4j_password_here":
        pytest.skip("NEO4J_PASSWORD not set; skipping live Neo4j Phase 5 test")

    db = Neo4jDatabase(settings=settings)
    try:
        db.verify_connectivity()
        if db.get_label_counts().get("Employee", 0) == 0:
            pytest.skip("Neo4j database is empty; skipping live Neo4j Phase 5 test")
    except Exception as exc:
        db.close()
        pytest.skip(f"Neo4j unreachable ({exc}); skipping live Neo4j Phase 5 test")

    gt = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    emp_id = gt["key_employee"]["id"]
    case_id = None

    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    try:
        case = client.post("/handover/initiate", json={"employee_id": emp_id, "initiated_by": "HR-TEST"}).json()
        case_id = case["case_id"]
        assert case["status"] == "PLAN_READY"

        decisions = [{"task_id": t["id"], "approved": True} for t in case["tasks"]]
        assert client.post(
            f"/handover/{case_id}/approve",
            json={"approver_id": "MGR-TEST", "reason": "Live test approval", "decisions": decisions},
        ).status_code == 200

        by_succ: dict[str, list[str]] = {}
        for t in case["tasks"]:
            by_succ.setdefault(t["proposed_successor_id"], []).append(t["id"])
        for sid, tids in by_succ.items():
            assert client.post(
                f"/handover/{case_id}/validate",
                json={"validator_id": sid, "completed_task_ids": tids},
            ).status_code == 200

        comp = client.post(f"/handover/{case_id}/complete")
        assert comp.status_code == 200
        assert comp.json()["status"] == "COMPLETED"
    finally:
        # Clean up ONLY test HandoverCase, HandoverTask, handover-tagged edges, and restore EMP-001 Active
        if case_id:
            db.run_write(
                """
                MATCH ()-[r {source: "handover", case_id: $case_id}]->()
                DELETE r
                """,
                {"case_id": case_id},
            )
            db.run_write(
                """
                MATCH (hc:HandoverCase {id: $case_id})
                OPTIONAL MATCH (hc)-[:HAS_TASK]->(ht:HandoverTask)
                DETACH DELETE hc, ht
                """,
                {"case_id": case_id},
            )
            db.run_write(
                """
                MATCH (e:Employee {id: $employee_id})
                SET e.status = "Active", e.availability = 20
                """,
                {"employee_id": emp_id},
            )
        app.dependency_overrides.clear()
        db.close()
