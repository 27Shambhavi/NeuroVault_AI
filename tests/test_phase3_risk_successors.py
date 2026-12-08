"""Phase 3 tests: Knowledge Risk Score (KRS) and Successor Recommendation."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.config import ROOT_DIR, Settings
from backend.database import Neo4jDatabase, get_db
from backend.main import app
from backend.services.risk_engine import calculate_knowledge_risk
from backend.services.successor_engine import recommend_successors
from datasets.generate_data import GROUND_TRUTH_PATH
from tests.test_phase2_impact import InMemoryGraphDB, _load_dataset_and_truth


class Phase3InMemoryGraphDB(InMemoryGraphDB):
    """Extends Phase 2 read-only in-memory graph evaluator with Phase 3 Cypher queries."""

    def run_query(self, cypher: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        params = parameters or {}
        if "undocumented_managed_projects" in cypher:
            self.read_calls += 1
            return self._eval_risk_supplemental(params["employee_id"])
        if "MATCH (e:Employee {id: $employee_id})" in cypher and "system_ids" in cypher:
            self.read_calls += 1
            return self._eval_target_profile(params["employee_id"])
        if "WHERE c.id <> $employee_id AND c.status = \"Active\"" in cypher:
            self.read_calls += 1
            return self._eval_candidates_features(params["employee_id"])
        return super().run_query(cypher, parameters)

    def _eval_risk_supplemental(self, emp_id: str) -> list[dict[str, Any]]:
        if emp_id not in self.emp_by_id:
            return []
        active_ids = self._active_emp_ids()
        doc_projects = {r["from_id"] for r in self.rels["DOCUMENTED_IN_PROJECT"]}
        managed = [r["to_id"] for r in self.rels["MANAGES"] if r["from_id"] == emp_id]
        return [
            {
                "total_skills": sum(1 for r in self.rels["HAS_SKILL"] if r["from_id"] == emp_id),
                "authored_docs": sum(1 for r in self.rels["AUTHORED"] if r["from_id"] == emp_id),
                "resolved_incidents": sum(1 for r in self.rels["RESOLVED"] if r["from_id"] == emp_id),
                "active_mentees": sum(
                    1
                    for r in self.rels["MENTORS"]
                    if r["from_id"] == emp_id and r["to_id"] in active_ids
                ),
                "undocumented_managed_projects": sum(1 for pid in managed if pid not in doc_projects),
            }
        ]

    def _eval_target_profile(self, emp_id: str) -> list[dict[str, Any]]:
        e = self.emp_by_id.get(emp_id)
        if not e:
            return []
        d = self.dept_by_id.get(e.get("department_id"), {})
        skills = [
            {
                "id": r["to_id"],
                "name": self.skill_by_id[r["to_id"]]["name"],
                "proficiency": r["proficiency"],
            }
            for r in self.rels["HAS_SKILL"]
            if r["from_id"] == emp_id
        ]
        project_ids = list(
            {
                r["to_id"]
                for r in (self.rels["MANAGES"] + self.rels["WORKED_ON"])
                if r["from_id"] == emp_id
            }
        )
        client_ids = list({r["to_id"] for r in self.rels["HANDLES"] if r["from_id"] == emp_id})
        process_ids = list({r["to_id"] for r in self.rels["OWNS_PROCESS"] if r["from_id"] == emp_id})
        system_ids = list(
            {
                r["to_id"]
                for r in self.rels["DEPENDS_ON_PROCESS_SYSTEM"]
                if r["from_id"] in process_ids
            }
            | {
                r["to_id"]
                for r in self.rels["DEPENDS_ON_PROJECT_SYSTEM"]
                if r["from_id"] in project_ids
            }
        )
        return [
            {
                **e,
                "department_name": d.get("name"),
                "skills": skills,
                "project_ids": project_ids,
                "client_ids": client_ids,
                "process_ids": process_ids,
                "system_ids": system_ids,
            }
        ]

    def _eval_candidates_features(self, target_id: str) -> list[dict[str, Any]]:
        if target_id not in self.emp_by_id:
            return []
        mentored = {r["to_id"] for r in self.rels["MENTORS"] if r["from_id"] == target_id}
        rows = []
        for e in self.nodes["employees"]:
            if e["id"] == target_id or e["status"] != "Active":
                continue
            eid = e["id"]
            d = self.dept_by_id.get(e.get("department_id"), {})
            skills = [
                {
                    "id": r["to_id"],
                    "name": self.skill_by_id[r["to_id"]]["name"],
                    "proficiency": r["proficiency"],
                }
                for r in self.rels["HAS_SKILL"]
                if r["from_id"] == eid
            ]
            project_ids = list(
                {
                    r["to_id"]
                    for r in (
                        self.rels["MANAGES"]
                        + self.rels["WORKED_ON"]
                        + self.rels["BACKUP_FOR_PROJECT"]
                    )
                    if r["from_id"] == eid
                }
            )
            client_ids = list({r["to_id"] for r in self.rels["HANDLES"] if r["from_id"] == eid})
            process_ids = list(
                {
                    r["to_id"]
                    for r in (self.rels["OWNS_PROCESS"] + self.rels["BACKUP_FOR_PROCESS"])
                    if r["from_id"] == eid
                }
            )
            backed_system_ids = list(
                {r["to_id"] for r in self.rels["BACKUP_FOR_SYSTEM"] if r["from_id"] == eid}
            )
            rows.append(
                {
                    **e,
                    "department_name": d.get("name"),
                    "skills": skills,
                    "project_ids": project_ids,
                    "client_ids": client_ids,
                    "process_ids": process_ids,
                    "backed_system_ids": backed_system_ids,
                    "mentored_by_target": eid in mentored,
                }
            )
        return rows


@pytest.fixture()
def phase3_context():
    nodes, rels, gt = _load_dataset_and_truth()
    db = Phase3InMemoryGraphDB(nodes, rels)
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    yield client, db, gt
    app.dependency_overrides.clear()


def test_weights_sum_to_one():
    settings = Settings(_env_file=None)
    krs_sum = (
        settings.krs_weight_dependency
        + settings.krs_weight_unique_knowledge
        + settings.krs_weight_backup_shortage
        + settings.krs_weight_documentation_gaps
        + settings.krs_weight_transfer_deficit
    )
    succ_sum = (
        settings.successor_weight_skill
        + settings.successor_weight_project
        + settings.successor_weight_domain
        + settings.successor_weight_experience
        + settings.successor_weight_availability
        + settings.successor_weight_transfer
    )
    assert krs_sum == pytest.approx(1.0, abs=1e-9)
    assert succ_sum == pytest.approx(1.0, abs=1e-9)


def test_hand_built_fixture_exact_krs_and_successor_math():
    """Independently compute KRS and Successor values on a tiny hand-built graph."""
    nodes = {
        "departments": [{"id": "D1", "name": "Core"}],
        "skills": [
            {"id": "S1", "name": "UniqueProto", "category": "Payments"},
            {"id": "S2", "name": "Python", "category": "Backend"},
        ],
        "employees": [
            {
                "id": "E1", "name": "Alice", "role": "Lead", "experience": 10,
                "status": "Active", "availability": 20, "department_id": "D1", "email": "a@nexora.tech",
            },
            {
                "id": "E2", "name": "Bob", "role": "Senior", "experience": 5,
                "status": "Active", "availability": 80, "department_id": "D1", "email": "b@nexora.tech",
            },
            {
                "id": "E3", "name": "Charlie", "role": "Left", "experience": 8,
                "status": "Departed", "availability": 0, "department_id": "D1", "email": "c@nexora.tech",
            },
        ],
        "clients": [],
        "systems": [],
        "projects": [
            {"id": "P1", "name": "PayCore", "criticality": 10, "status": "Active", "description": ""},
        ],
        "processes": [
            {"id": "PR1", "name": "Settlement", "criticality": 10, "documented": False},
        ],
        "documents": [],
        "incidents": [],
        "decisions": [],
    }
    rels = {
        "WORKS_IN": [
            {"from_id": "E1", "to_id": "D1"},
            {"from_id": "E2", "to_id": "D1"},
            {"from_id": "E3", "to_id": "D1"},
        ],
        "HAS_SKILL": [
            {"from_id": "E1", "to_id": "S1", "proficiency": 5, "experience_years": 8},
            {"from_id": "E1", "to_id": "S2", "proficiency": 5, "experience_years": 8},
            {"from_id": "E2", "to_id": "S2", "proficiency": 5, "experience_years": 5},
            {"from_id": "E3", "to_id": "S1", "proficiency": 5, "experience_years": 6},  # Departed!
        ],
        "MANAGES": [{"from_id": "E1", "to_id": "P1"}],
        "WORKED_ON": [{"from_id": "E2", "to_id": "P1"}],
        "BACKUP_FOR_PROJECT": [],
        "HANDLES": [],
        "OWNS_PROCESS": [{"from_id": "E1", "to_id": "PR1"}],
        "BACKUP_FOR_PROCESS": [],
        "BACKUP_FOR_SYSTEM": [],
        "DEPENDS_ON_PROCESS_SYSTEM": [],
        "DEPENDS_ON_PROJECT_SYSTEM": [],
        "DOCUMENTED_IN_PROJECT": [],  # P1 undocumented
        "DOCUMENTED_IN_PROCESS": [],  # PR1 undocumented
        "AUTHORED": [],
        "RESOLVED": [],
        "MENTORS": [{"from_id": "E1", "to_id": "E2"}],
    }
    db = Phase3InMemoryGraphDB(nodes, rels)
    settings = Settings(_env_file=None)

    # Hand-calculated KRS for E1:
    # - P1 (crit 10, SPOF) + PR1 (crit 10, SPOF): spof_crit=20, total_crit=20 -> share=1.0, vol=0.20
    #   Dependency = 100 * (0.5 * 1.0 + 0.5 * 0.20) = 60.0
    # - UniqueKnowledge: S1 is unique (E3 is Departed), total_skills=2
    #   count_score = 1/4 = 0.25, ratio_score = 1/2 = 0.50 -> 100 * (0.6*0.25 + 0.4*0.50) = 35.0
    # - BackupShortage: 2/2 items have no backup = 100.0
    # - DocumentationGaps: 1/1 proc undoc & 1/1 proj undoc -> 100.0
    # - TransferDeficit: 0/2 backed (0.0), 1/3 mentees (0.3333), 0/5 docs (0.0)
    #   readiness = 0.30 * (1/3) = 0.10 -> TransferDeficit = 90.0
    # KRS = 0.30*60 + 0.25*35 + 0.20*100 + 0.15*100 + 0.10*90 = 18 + 8.75 + 20 + 15 + 9 = 70.75 (High)
    risk = calculate_knowledge_risk(db, "E1", settings=settings)
    assert risk["factors"]["dependency"] == pytest.approx(60.0, abs=0.01)
    assert risk["factors"]["unique_knowledge"] == pytest.approx(35.0, abs=0.01)
    assert risk["factors"]["backup_shortage"] == pytest.approx(100.0, abs=0.01)
    assert risk["factors"]["documentation_gaps"] == pytest.approx(100.0, abs=0.01)
    assert risk["factors"]["transfer_deficit"] == pytest.approx(90.0, abs=0.01)
    assert risk["knowledge_risk_score"] == pytest.approx(70.75, abs=0.01)
    assert risk["risk_level"] == "High"

    # Hand-calculated Successor for E1 -> only E2 is Active (E3 Departed must be excluded!)
    # - skill_similarity: 1 of 2 skills matched at 5/5 -> 50.0
    # - project_experience: shared 1/1 (1.0), general min(1/5, 1)=0.2 -> 100*(0.75*1.0 + 0.25*0.2) = 80.0
    # - domain_knowledge: same dept (45) + 0 clients + 0/1 process backed -> 45.0
    # - experience_level: 5 / 10 = 50.0
    # - availability: 80.0
    # - transfer_readiness: mentored (60) + shared project (40) = 100.0
    # Total = 0.35*50 + 0.25*80 + 0.15*45 + 0.10*50 + 0.10*80 + 0.05*100
    #       = 17.5 + 20.0 + 6.75 + 5.0 + 8.0 + 5.0 = 62.25
    succ = recommend_successors(db, "E1", top_k=5, settings=settings)
    assert succ["total_eligible_candidates"] == 1
    assert len(succ["candidates"]) == 1
    cand = succ["candidates"][0]
    assert cand["employee"]["id"] == "E2"
    assert cand["factors"]["skill_similarity"] == pytest.approx(50.0, abs=0.01)
    assert cand["factors"]["project_experience"] == pytest.approx(80.0, abs=0.01)
    assert cand["factors"]["domain_knowledge"] == pytest.approx(45.0, abs=0.01)
    assert cand["factors"]["experience_level"] == pytest.approx(50.0, abs=0.01)
    assert cand["factors"]["availability"] == pytest.approx(80.0, abs=0.01)
    assert cand["factors"]["transfer_readiness"] == pytest.approx(100.0, abs=0.01)
    assert cand["total_score"] == pytest.approx(62.25, abs=0.01)


def test_rajesh_risk_high_or_critical_and_bounds(phase3_context):
    client, db, gt = phase3_context
    rajesh_id = gt["key_employee"]["id"]

    # Add a low-dependency employee (no managed projects, no processes, no unique skills)
    db.nodes["employees"].append(
        {
            "id": "EMP-901",
            "name": "Low Risk Dev",
            "role": "Junior Engineer",
            "experience": 1,
            "status": "Active",
            "availability": 95,
            "department_id": "DEPT-006",
            "email": "low@nexora.tech",
        }
    )
    db.emp_by_id["EMP-901"] = db.nodes["employees"][-1]

    r_resp = client.get(f"/risk/{rajesh_id}")
    assert r_resp.status_code == 200
    r_data = r_resp.json()
    assert r_data["risk_level"] in {"High", "Critical"}
    assert 0.0 <= r_data["knowledge_risk_score"] <= 100.0
    for val in r_data["factors"].values():
        assert 0.0 <= val <= 100.0
    assert len(r_data["explanation"]) > 20

    low_resp = client.get("/risk/EMP-901")
    assert low_resp.status_code == 200
    low_data = low_resp.json()
    assert low_data["knowledge_risk_score"] < r_data["knowledge_risk_score"]
    assert low_data["risk_level"] == "Low"
    assert db.write_calls == 0


def test_rajesh_successors_exclude_departed_and_include_planted_experts(phase3_context):
    client, db, gt = phase3_context
    rajesh_id = gt["key_employee"]["id"]
    departed_ids = set(gt["already_departed_employees"])
    expected_top = set(gt["key_employee"]["expected_top_successors"])

    resp = client.get(f"/successors/{rajesh_id}", params={"k": 5})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["candidates"]) == 5

    returned_ids = [c["employee"]["id"] for c in data["candidates"]]
    assert rajesh_id not in returned_ids
    assert departed_ids.isdisjoint(returned_ids)
    for c in data["candidates"]:
        assert c["employee"]["status"] == "Active"
        for val in c["factors"].values():
            assert 0.0 <= val <= 100.0

    # Check ALL active candidates too to confirm EMP-150 never appears even at k=50
    all_resp = client.get(f"/successors/{rajesh_id}", params={"k": 50})
    all_ids = {c["employee"]["id"] for c in all_resp.json()["candidates"]}
    assert departed_ids.isdisjoint(all_ids)

    # Planted overlapping experts EMP-002 (Priya) and EMP-003 (Vikram) must be in top 5
    assert expected_top.issubset(set(returned_ids))
    assert db.write_calls == 0


def test_phase3_404_for_unknown_employee(phase3_context):
    client, _, _ = phase3_context
    assert client.get("/risk/EMP-999").status_code == 404
    assert client.get("/successors/EMP-999").status_code == 404


def test_live_neo4j_risk_and_successors_if_configured():
    """Optional live Neo4j integration test when .env is configured and database is seeded."""
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        pytest.skip(".env not configured; skipping live Neo4j Phase 3 test")
    settings = Settings()
    if not settings.neo4j_password or settings.neo4j_password == "your_neo4j_password_here":
        pytest.skip("NEO4J_PASSWORD not set; skipping live Neo4j Phase 3 test")

    db = Neo4jDatabase(settings=settings)
    try:
        db.verify_connectivity()
        if db.get_label_counts().get("Employee", 0) == 0:
            pytest.skip("Neo4j database is empty; skipping live Neo4j Phase 3 test")
    except Exception as exc:
        db.close()
        pytest.skip(f"Neo4j unreachable ({exc}); skipping live Neo4j Phase 3 test")

    gt = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    emp_id = gt["key_employee"]["id"]
    expected_top = set(gt["key_employee"]["expected_top_successors"])
    departed_ids = set(gt["already_departed_employees"])

    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    try:
        risk_resp = client.get(f"/risk/{emp_id}")
        assert risk_resp.status_code == 200
        assert risk_resp.json()["risk_level"] in {"High", "Critical"}

        succ_resp = client.get(f"/successors/{emp_id}", params={"k": 5})
        assert succ_resp.status_code == 200
        cands = succ_resp.json()["candidates"]
        cand_ids = {c["employee"]["id"] for c in cands}
        assert emp_id not in cand_ids
        assert departed_ids.isdisjoint(cand_ids)
        assert expected_top.issubset(cand_ids)
    finally:
        app.dependency_overrides.clear()
        db.close()
