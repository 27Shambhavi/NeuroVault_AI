"""Phase 2 tests: Exit impact simulator, FastAPI endpoints, read-only enforcement, and ground truth checks."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from neo4j import READ_ACCESS

from backend.config import ROOT_DIR, Settings
from backend.database import Neo4jDatabase, get_db
from backend.main import app
from datasets.generate_data import DATA_DIR, GROUND_TRUTH_PATH, generate_dataset


def _load_dataset_and_truth() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    if not (DATA_DIR / "nodes.json").exists() or not GROUND_TRUTH_PATH.exists():
        generate_dataset(output_dir=DATA_DIR, seed=42)
    nodes = json.loads((DATA_DIR / "nodes.json").read_text(encoding="utf-8"))
    rels = json.loads((DATA_DIR / "relationships.json").read_text(encoding="utf-8"))
    gt = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    return nodes, rels, gt


class InMemoryGraphDB:
    """Read-only in-memory evaluator backed by the real datasets/data JSON graph.

    Enforces read-only execution (rejects any mutating Cypher) and evaluates
    Phase 2 queries directly from the loaded nodes/relationships without
    hardcoding expected results.
    """

    WRITE_KEYWORDS = re.compile(r"\b(CREATE|MERGE|SET|DELETE|DETACH|REMOVE|DROP)\b", re.IGNORECASE)

    def __init__(self, nodes: dict[str, Any], rels: dict[str, Any]) -> None:
        self.nodes = json.loads(json.dumps(nodes))
        self.rels = json.loads(json.dumps(rels))
        self.write_calls = 0
        self.read_calls = 0

        self.emp_by_id = {e["id"]: e for e in self.nodes["employees"]}
        self.dept_by_id = {d["id"]: d for d in self.nodes["departments"]}
        self.prj_by_id = {p["id"]: p for p in self.nodes["projects"]}
        self.cli_by_id = {c["id"]: c for c in self.nodes["clients"]}
        self.sys_by_id = {s["id"]: s for s in self.nodes["systems"]}
        self.proc_by_id = {p["id"]: p for p in self.nodes["processes"]}
        self.skill_by_id = {s["id"]: s for s in self.nodes["skills"]}

    def _active_emp_ids(self) -> set[str]:
        return {e["id"] for e in self.nodes["employees"] if e["status"] == "Active"}

    def snapshot_counts(self) -> dict[str, Any]:
        return {
            "node_counts": {k: len(v) for k, v in self.nodes.items()},
            "rel_counts": {k: len(v) for k, v in self.rels.items()},
            "emp_statuses": {e["id"]: e["status"] for e in self.nodes["employees"]},
        }

    def verify_connectivity(self) -> dict[str, Any]:
        return {"connected": True, "mode": "in-memory"}

    def run_write(self, cypher: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        if "CREATE (a:AuditLog" in cypher:
            return []
        self.write_calls += 1
        raise PermissionError("Write transactions are forbidden during read-only simulation.")

    def run_query(self, cypher: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        self.read_calls += 1
        if self.WRITE_KEYWORDS.search(cypher):
            raise PermissionError(f"Mutating Cypher blocked in read-only mode: {cypher}")
        params = parameters or {}

        # Dispatch based on query structure
        if "SKIP $offset" in cypher and "MATCH (e:Employee)" in cypher:
            return self._eval_list_employees(params)
        if "managed_project_count" in cypher:
            return self._eval_employee_detail(params["employee_id"])
        if "RETURN e.id AS id" in cypher and "OPTIONAL MATCH (e)-[:WORKS_IN]" in cypher:
            return self._eval_employee_summary(params["employee_id"])
        if "MATCH (e:Employee {id: $employee_id})-[r:MANAGES|WORKED_ON]->(p:Project)" in cypher:
            return self._eval_projects_impact(params["employee_id"])
        if "MATCH (e:Employee {id: $employee_id})-[:HANDLES]->(c:Client)" in cypher:
            return self._eval_clients_impact(params["employee_id"])
        if "-[:OWNS_PROCESS|MANAGES|WORKED_ON]->(parent)-[:DEPENDS_ON]->(sys:System)" in cypher:
            return self._eval_systems_impact(params["employee_id"])
        if "MATCH (e:Employee {id: $employee_id})-[:OWNS_PROCESS]->(pr:Process)" in cypher:
            return self._eval_processes_impact(params["employee_id"])
        if "MATCH (e:Employee {id: $employee_id})-[r:HAS_SKILL]->(sk:Skill)" in cypher:
            return self._eval_unique_skills(params["employee_id"])
        raise ValueError(f"Unhandled query in test mock: {cypher}")

    def _eval_list_employees(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        status = params.get("status")
        dept_id = params.get("department_id")
        search = params.get("search")
        offset = int(params.get("offset", 0))
        limit = int(params.get("limit", 100))

        rows = []
        for e in sorted(self.nodes["employees"], key=lambda x: x["id"]):
            if status is not None and e["status"] != status:
                continue
            if dept_id is not None and e.get("department_id") != dept_id:
                continue
            if search is not None:
                s = search.lower()
                if s not in e["name"].lower() and s not in e["role"].lower() and s not in e["id"].lower():
                    continue
            d = self.dept_by_id.get(e.get("department_id"), {})
            rows.append({**e, "department_name": d.get("name")})
        return rows[offset : offset + limit]

    def _eval_employee_summary(self, emp_id: str) -> list[dict[str, Any]]:
        e = self.emp_by_id.get(emp_id)
        if not e:
            return []
        d = self.dept_by_id.get(e.get("department_id"), {})
        return [{**e, "department_name": d.get("name")}]

    def _eval_employee_detail(self, emp_id: str) -> list[dict[str, Any]]:
        base = self._eval_employee_summary(emp_id)
        if not base:
            return []
        skills = [
            {
                "id": r["to_id"],
                "name": self.skill_by_id[r["to_id"]]["name"],
                "category": self.skill_by_id[r["to_id"]]["category"],
                "proficiency": r["proficiency"],
                "experience_years": r["experience_years"],
            }
            for r in self.rels["HAS_SKILL"]
            if r["from_id"] == emp_id
        ]
        return [
            {
                **base[0],
                "skills": skills,
                "managed_project_count": sum(1 for r in self.rels["MANAGES"] if r["from_id"] == emp_id),
                "worked_on_project_count": sum(1 for r in self.rels["WORKED_ON"] if r["from_id"] == emp_id),
                "handled_client_count": sum(1 for r in self.rels["HANDLES"] if r["from_id"] == emp_id),
                "owned_process_count": sum(1 for r in self.rels["OWNS_PROCESS"] if r["from_id"] == emp_id),
                "authored_document_count": sum(1 for r in self.rels["AUTHORED"] if r["from_id"] == emp_id),
                "resolved_incident_count": sum(1 for r in self.rels["RESOLVED"] if r["from_id"] == emp_id),
            }
        ]

    def _eval_projects_impact(self, emp_id: str) -> list[dict[str, Any]]:
        active_ids = self._active_emp_ids()
        rel_map: dict[str, set[str]] = {}
        for r in self.rels["MANAGES"]:
            if r["from_id"] == emp_id:
                rel_map.setdefault(r["to_id"], set()).add("MANAGES")
        for r in self.rels["WORKED_ON"]:
            if r["from_id"] == emp_id:
                rel_map.setdefault(r["to_id"], set()).add("WORKED_ON")

        rows = []
        for pid, rtypes in rel_map.items():
            p = self.prj_by_id[pid]
            other_active = {
                r["from_id"]
                for r in (self.rels["MANAGES"] + self.rels["BACKUP_FOR_PROJECT"])
                if r["to_id"] == pid and r["from_id"] != emp_id and r["from_id"] in active_ids
            }
            rel_type = "MANAGES" if "MANAGES" in rtypes else "WORKED_ON"
            rows.append(
                {
                    "id": p["id"],
                    "name": p["name"],
                    "criticality": p["criticality"],
                    "status": p["status"],
                    "relationship_type": rel_type,
                    "active_backup_count": len(other_active),
                    "is_spof": rel_type == "MANAGES" and len(other_active) == 0,
                }
            )
        rows.sort(key=lambda x: (-x["criticality"], x["id"]))
        return rows

    def _eval_clients_impact(self, emp_id: str) -> list[dict[str, Any]]:
        active_ids = self._active_emp_ids()
        handled = {r["to_id"] for r in self.rels["HANDLES"] if r["from_id"] == emp_id}
        tier_rank = {"Strategic": 3, "Enterprise": 2}
        rows = []
        for cid in handled:
            c = self.cli_by_id[cid]
            other_active = {
                r["from_id"]
                for r in self.rels["HANDLES"]
                if r["to_id"] == cid and r["from_id"] != emp_id and r["from_id"] in active_ids
            }
            rows.append(
                {
                    "id": c["id"],
                    "name": c["name"],
                    "industry": c["industry"],
                    "tier": c["tier"],
                    "active_handler_count": len(other_active),
                    "is_spof": len(other_active) == 0,
                }
            )
        rows.sort(key=lambda x: (-tier_rank.get(x["tier"], 1), x["id"]))
        return rows

    def _eval_systems_impact(self, emp_id: str) -> list[dict[str, Any]]:
        active_ids = self._active_emp_ids()
        owned_procs = {r["to_id"] for r in self.rels["OWNS_PROCESS"] if r["from_id"] == emp_id}
        emp_projects = {
            r["to_id"]
            for r in (self.rels["MANAGES"] + self.rels["WORKED_ON"])
            if r["from_id"] == emp_id
        }
        sys_via: dict[str, set[str]] = {}
        for r in self.rels["DEPENDS_ON_PROCESS_SYSTEM"]:
            if r["from_id"] in owned_procs:
                sys_via.setdefault(r["to_id"], set()).add(f"Process:{r['from_id']}")
        for r in self.rels["DEPENDS_ON_PROJECT_SYSTEM"]:
            if r["from_id"] in emp_projects:
                sys_via.setdefault(r["to_id"], set()).add(f"Project:{r['from_id']}")

        rows = []
        for sid, via in sys_via.items():
            s = self.sys_by_id[sid]
            other_active = {
                r["from_id"]
                for r in self.rels["BACKUP_FOR_SYSTEM"]
                if r["to_id"] == sid and r["from_id"] != emp_id and r["from_id"] in active_ids
            }
            rows.append(
                {
                    "id": s["id"],
                    "name": s["name"],
                    "criticality": s["criticality"],
                    "environment": s["environment"],
                    "category": s["category"],
                    "via": sorted(via),
                    "active_backup_count": len(other_active),
                    "is_spof": len(other_active) == 0,
                }
            )
        rows.sort(key=lambda x: (-x["criticality"], x["id"]))
        return rows

    def _eval_processes_impact(self, emp_id: str) -> list[dict[str, Any]]:
        active_ids = self._active_emp_ids()
        owned = {r["to_id"] for r in self.rels["OWNS_PROCESS"] if r["from_id"] == emp_id}
        documented_ids = {r["from_id"] for r in self.rels["DOCUMENTED_IN_PROCESS"]}
        rows = []
        for prid in owned:
            pr = self.proc_by_id[prid]
            other_active = {
                r["from_id"]
                for r in (self.rels["OWNS_PROCESS"] + self.rels["BACKUP_FOR_PROCESS"])
                if r["to_id"] == prid and r["from_id"] != emp_id and r["from_id"] in active_ids
            }
            rows.append(
                {
                    "id": pr["id"],
                    "name": pr["name"],
                    "criticality": pr["criticality"],
                    "documented": prid in documented_ids,
                    "active_backup_count": len(other_active),
                    "is_spof": len(other_active) == 0,
                }
            )
        rows.sort(key=lambda x: (-x["criticality"], x["id"]))
        return rows

    def _eval_unique_skills(self, emp_id: str) -> list[dict[str, Any]]:
        active_ids = self._active_emp_ids()
        emp_skills = [r for r in self.rels["HAS_SKILL"] if r["from_id"] == emp_id]
        rows = []
        for r in emp_skills:
            sid = r["to_id"]
            other_active = [
                x["from_id"]
                for x in self.rels["HAS_SKILL"]
                if x["to_id"] == sid and x["from_id"] != emp_id and x["from_id"] in active_ids
            ]
            if not other_active:
                sk = self.skill_by_id[sid]
                rows.append(
                    {
                        "id": sk["id"],
                        "name": sk["name"],
                        "category": sk["category"],
                        "proficiency": r["proficiency"],
                        "experience_years": r["experience_years"],
                    }
                )
        rows.sort(key=lambda x: (-x["experience_years"], x["id"]))
        return rows


@pytest.fixture()
def graph_context():
    nodes, rels, gt = _load_dataset_and_truth()
    db = InMemoryGraphDB(nodes, rels)
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    yield client, db, gt
    app.dependency_overrides.clear()


def test_list_and_get_employee_endpoints(graph_context):
    client, _, gt = graph_context

    resp = client.get("/employees", params={"limit": 200})
    assert resp.status_code == 200
    employees = resp.json()
    assert len(employees) == gt["counts"]["employees"]

    rajesh_resp = client.get(f"/employees/{gt['key_employee']['id']}")
    assert rajesh_resp.status_code == 200
    rajesh = rajesh_resp.json()
    assert rajesh["name"] == gt["key_employee"]["name"]
    assert rajesh["experience"] == gt["key_employee"]["experience"]
    assert rajesh["managed_project_count"] == len(gt["key_employee"]["managed_projects"])
    assert rajesh["handled_client_count"] == len(gt["key_employee"]["handled_clients"])


def test_rajesh_impact_matches_ground_truth(graph_context):
    client, _, gt = graph_context
    key_emp = gt["key_employee"]
    emp_id = key_emp["id"]

    resp = client.get(f"/employees/{emp_id}/impact")
    assert resp.status_code == 200
    data = resp.json()

    assert data["employee"]["id"] == emp_id
    assert data["already_departed"] is False
    assert data["has_responsibilities"] is True

    # Projects: compare against ground_truth.json managed_projects & projects_without_backup_manager
    returned_project_ids = [p["id"] for p in data["projects"]]
    assert set(returned_project_ids) == set(key_emp["managed_projects"])
    # Ordered by criticality descending
    crits = [p["criticality"] for p in data["projects"]]
    assert crits == sorted(crits, reverse=True)

    expected_spof_projects = set(key_emp["managed_projects"]) & set(gt["projects_without_backup_manager"])
    actual_spof_projects = {p["id"] for p in data["single_points_of_failure"]["projects"]}
    assert actual_spof_projects == expected_spof_projects

    # Clients: compare against ground_truth.json handled_clients & spof_clients
    assert {c["id"] for c in data["clients"]} == set(key_emp["handled_clients"])
    assert {c["id"] for c in data["single_points_of_failure"]["clients"]} == set(key_emp["spof_clients"])

    # Systems: all payment_systems from ground truth must appear, ordered by criticality DESC
    returned_sys_ids = {s["id"] for s in data["systems"]}
    assert set(key_emp["payment_systems"]).issubset(returned_sys_ids)
    sys_crits = [s["criticality"] for s in data["systems"]]
    assert sys_crits == sorted(sys_crits, reverse=True)

    # Processes & undocumented processes against ground_truth.json
    returned_proc_ids = {p["id"] for p in data["processes"]}
    assert returned_proc_ids == set(key_emp["owned_payment_processes"])
    expected_undoc = set(key_emp["owned_payment_processes"]) & set(gt["undocumented_processes"])
    actual_undoc = {p["id"] for p in data["processes"] if not p["documented"]}
    assert actual_undoc == expected_undoc

    # Unique skills against ground_truth.json
    assert {s["id"] for s in data["unique_skills"]} == set(key_emp["unique_skills"])


def test_simulate_exit_is_strictly_read_only(graph_context):
    client, db, gt = graph_context
    emp_id = gt["key_employee"]["id"]

    before = db.snapshot_counts()
    resp = client.post(f"/simulate-exit/{emp_id}")
    after = db.snapshot_counts()

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["simulation_mode"] is True
    assert payload["data_mutated"] is False
    assert payload["simulated_status"] == "Departed"
    assert payload["impact"]["employee"]["status"] == "Active"
    assert db.write_calls == 0
    assert before == after


def test_driver_level_read_only_enforcement():
    """Verify Neo4jDatabase.run_query opens session with READ_ACCESS and execute_read."""
    mock_driver = MagicMock()
    mock_session = MagicMock()
    mock_driver.session.return_value.__enter__.return_value = mock_session
    mock_session.execute_read.return_value = [{"ok": 1}]

    db = Neo4jDatabase(settings=Settings(_env_file=None, NEO4J_PASSWORD="dummy"))
    db._driver = mock_driver

    res = db.run_query("MATCH (n) RETURN count(n) AS ok", {"x": 1})
    assert res == [{"ok": 1}]
    mock_driver.session.assert_called_once_with(
        database="neo4j",
        default_access_mode=READ_ACCESS,
    )
    mock_session.execute_read.assert_called_once()
    mock_session.execute_write.assert_not_called()


def test_edge_cases_404_departed_and_no_responsibilities(graph_context):
    client, db, gt = graph_context

    # 1. Unknown employee -> 404
    assert client.get("/employees/EMP-999").status_code == 404
    assert client.get("/employees/EMP-999/impact").status_code == 404
    assert client.post("/simulate-exit/EMP-999").status_code == 404

    # 2. Already departed employee (from ground_truth)
    departed_id = gt["already_departed_employees"][0]
    dep_resp = client.get(f"/employees/{departed_id}/impact")
    assert dep_resp.status_code == 200
    dep_data = dep_resp.json()
    assert dep_data["already_departed"] is True
    assert len(dep_data["warnings"]) >= 1
    assert len(dep_data["processes"]) >= 1

    # 3. Employee with zero responsibilities
    db.nodes["employees"].append(
        {
            "id": "EMP-900",
            "name": "New Joiner",
            "role": "Junior Engineer",
            "experience": 1,
            "status": "Active",
            "availability": 100,
            "department_id": "DEPT-006",
            "email": "new.joiner@nexora.tech",
        }
    )
    db.emp_by_id["EMP-900"] = db.nodes["employees"][-1]
    empty_resp = client.get("/employees/EMP-900/impact")
    assert empty_resp.status_code == 200
    empty_data = empty_resp.json()
    assert empty_data["has_responsibilities"] is False
    assert empty_data["single_points_of_failure"]["total_spof_count"] == 0


def test_departed_colleague_never_counts_as_backup(graph_context):
    """If EMP-150 (Departed) is the ONLY BACKUP_FOR an item, it must still be flagged as SPOF."""
    client, db, gt = graph_context
    departed_id = gt["already_departed_employees"][0]

    # Make EMP-150 the sole BACKUP_FOR on PRJ-001 (managed by EMP-001, no active backup),
    # PROC-001 (owned by EMP-001, no active backup), and SYS-001 (no active backup).
    db.rels["BACKUP_FOR_PROJECT"].append({"from_id": departed_id, "to_id": "PRJ-001"})
    db.rels["BACKUP_FOR_PROCESS"].append({"from_id": departed_id, "to_id": "PROC-001"})
    db.rels["BACKUP_FOR_SYSTEM"].append({"from_id": departed_id, "to_id": "SYS-001"})

    resp = client.get("/employees/EMP-001/impact")
    assert resp.status_code == 200
    data = resp.json()

    prj_001 = next(p for p in data["projects"] if p["id"] == "PRJ-001")
    proc_001 = next(p for p in data["processes"] if p["id"] == "PROC-001")
    sys_001 = next(s for s in data["systems"] if s["id"] == "SYS-001")

    assert prj_001["active_backup_count"] == 0
    assert prj_001["is_spof"] is True
    assert proc_001["active_backup_count"] == 0
    assert proc_001["is_spof"] is True
    assert sys_001["active_backup_count"] == 0
    assert sys_001["is_spof"] is True


def test_live_neo4j_impact_and_simulate_exit_if_configured():
    """Optional live Neo4j integration test when .env is configured and database is seeded."""
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        pytest.skip(".env not configured; skipping live Neo4j Phase 2 test")
    settings = Settings()
    if not settings.neo4j_password or settings.neo4j_password == "your_neo4j_password_here":
        pytest.skip("NEO4J_PASSWORD not set; skipping live Neo4j Phase 2 test")

    db = Neo4jDatabase(settings=settings)
    try:
        db.verify_connectivity()
        counts = db.get_label_counts()
        if counts.get("Employee", 0) == 0:
            pytest.skip("Neo4j database is empty; run `python -m datasets.load_neo4j` first")
    except Exception as exc:
        db.close()
        pytest.skip(f"Neo4j unreachable ({exc}); skipping live Neo4j Phase 2 test")

    gt = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    emp_id = gt["key_employee"]["id"]

    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    try:
        before_labels = db.get_label_counts()
        before_rels = db.get_relationship_counts()
        before_emp = client.get(f"/employees/{emp_id}").json()

        sim_resp = client.post(f"/simulate-exit/{emp_id}")
        assert sim_resp.status_code == 200
        sim_data = sim_resp.json()
        assert sim_data["data_mutated"] is False

        impact = sim_data["impact"]
        assert set(gt["key_employee"]["managed_projects"]).issubset(
            {p["id"] for p in impact["projects"]}
        )
        expected_spof_projects = set(gt["key_employee"]["managed_projects"]) & set(
            gt["projects_without_backup_manager"]
        )
        assert {p["id"] for p in impact["single_points_of_failure"]["projects"]} == expected_spof_projects
        assert {c["id"] for c in impact["clients"]} == set(gt["key_employee"]["handled_clients"])
        assert {c["id"] for c in impact["single_points_of_failure"]["clients"]} == set(
            gt["key_employee"]["spof_clients"]
        )
        assert {s["id"] for s in impact["unique_skills"]} == set(gt["key_employee"]["unique_skills"])

        after_labels = db.get_label_counts()
        after_rels = db.get_relationship_counts()
        after_emp = client.get(f"/employees/{emp_id}").json()

        before_domain_labels = {k: v for k, v in before_labels.items() if k != "AuditLog"}
        after_domain_labels = {k: v for k, v in after_labels.items() if k != "AuditLog"}
        assert before_domain_labels == after_domain_labels
        assert before_rels == after_rels
        assert before_emp["status"] == after_emp["status"] == "Active"
    finally:
        app.dependency_overrides.clear()
        db.close()
