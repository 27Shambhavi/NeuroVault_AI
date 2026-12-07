"""Phase 1 tests: synthetic dataset generation, ground truth, constraints, and Neo4j integration."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from backend.config import ROOT_DIR, Settings
from backend.database import Neo4jDatabase
from datasets.generate_data import DATA_DIR, GROUND_TRUTH_PATH, generate_dataset


@pytest.fixture(scope="module")
def generated_bundle(tmp_path_factory):
    """Generate synthetic dataset into an isolated temp folder for deterministic unit checks."""
    out_dir = tmp_path_factory.mktemp("nexora_data")
    return generate_dataset(output_dir=out_dir, seed=42)


def test_exact_entity_counts(generated_bundle):
    nodes = generated_bundle["nodes"]
    assert len(nodes["employees"]) == 150
    assert len(nodes["departments"]) == 8
    assert len(nodes["projects"]) == 40
    assert len(nodes["clients"]) == 25
    assert len(nodes["skills"]) == 80
    assert len(nodes["documents"]) == 300
    assert len(nodes["systems"]) == 30
    assert len(nodes["incidents"]) == 200
    assert len(nodes["processes"]) == 60
    assert len(nodes["decisions"]) == 100


def test_rajesh_sharma_planted_scenario(generated_bundle):
    nodes = generated_bundle["nodes"]
    rels = generated_bundle["relationships"]

    rajesh = next(e for e in nodes["employees"] if e["id"] == "EMP-001")
    assert rajesh["name"] == "Rajesh Sharma"
    assert rajesh["experience"] == 8
    assert rajesh["status"] == "Active"

    managed_by_rajesh = [r["to_id"] for r in rels["MANAGES"] if r["from_id"] == "EMP-001"]
    assert len(managed_by_rajesh) == 12

    clients_handled = [r["to_id"] for r in rels["HANDLES"] if r["from_id"] == "EMP-001"]
    assert len(clients_handled) == 5

    # Rajesh owns payment processes tied to SYS-001..SYS-004
    rajesh_procs = {r["to_id"] for r in rels["OWNS_PROCESS"] if r["from_id"] == "EMP-001"}
    assert len(rajesh_procs) == 6
    payment_systems = {
        r["to_id"]
        for r in rels["DEPENDS_ON_PROCESS_SYSTEM"]
        if r["from_id"] in rajesh_procs
    }
    assert {"SYS-001", "SYS-002", "SYS-003", "SYS-004"}.issubset(payment_systems)


def test_planted_risks_and_ground_truth(generated_bundle):
    nodes = generated_bundle["nodes"]
    rels = generated_bundle["relationships"]

    # 1. Projects with no backup manager
    backed_projects = {r["to_id"] for r in rels["BACKUP_FOR_PROJECT"]}
    no_backup = [p["id"] for p in nodes["projects"] if p["id"] not in backed_projects]
    assert len(no_backup) >= 12
    for pid in [f"PRJ-{i:03d}" for i in range(1, 9)]:
        assert pid in no_backup

    # 2. Skills held by only one active employee
    active_ids = {e["id"] for e in nodes["employees"] if e["status"] == "Active"}
    skill_holders: dict[str, set[str]] = {}
    for r in rels["HAS_SKILL"]:
        if r["from_id"] in active_ids:
            skill_holders.setdefault(r["to_id"], set()).add(r["from_id"])
    single_holder_skills = {sid for sid, holders in skill_holders.items() if len(holders) == 1}
    assert {"SKL-001", "SKL-002", "SKL-003", "SKL-004", "SKL-005", "SKL-006"}.issubset(
        single_holder_skills
    )

    # 3. Undocumented processes
    documented_proc_ids = {r["from_id"] for r in rels["DOCUMENTED_IN_PROCESS"]}
    undocumented_proc_ids = {
        p["id"] for p in nodes["processes"] if p["id"] not in documented_proc_ids
    }
    assert {"PROC-001", "PROC-002", "PROC-003", "PROC-004"}.issubset(undocumented_proc_ids)
    assert len(undocumented_proc_ids) == 12

    # 4. Already-departed employee preserved
    departed = [e for e in nodes["employees"] if e["status"] == "Departed"]
    assert len(departed) == 1
    assert departed[0]["id"] == "EMP-150"
    assert departed[0]["name"] == "Ananya Verma"

    # 5. Overlapping expertise (Priya Nair & Vikram Patel share core skills with Rajesh)
    rajesh_skills = {r["to_id"] for r in rels["HAS_SKILL"] if r["from_id"] == "EMP-001"}
    priya_skills = {r["to_id"] for r in rels["HAS_SKILL"] if r["from_id"] == "EMP-002"}
    assert len(rajesh_skills & priya_skills) >= 6

    # 6. Ground truth file exists and matches
    assert GROUND_TRUTH_PATH.exists()
    gt = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
    assert gt["key_employee"]["id"] == "EMP-001"
    assert len(gt["key_employee"]["managed_projects"]) == 12


def test_constraints_file_covers_all_12_labels():
    constraints_text = (ROOT_DIR / "cypher" / "constraints.cypher").read_text(encoding="utf-8")
    expected_labels = [
        "Employee", "Department", "Project", "Skill", "Client", "Document",
        "System", "Process", "Incident", "Decision", "KnowledgeChunk", "HandoverTask",
    ]
    for label in expected_labels:
        assert f":{label})" in constraints_text
        assert "IS UNIQUE" in constraints_text


def test_no_hardcoded_credentials_in_config():
    settings = Settings(_env_file=None)
    assert settings.neo4j_password == ""
    assert settings.gemini_api_key == ""


def test_loader_uses_parameterized_cypher_only(tmp_path):
    """Verify load_into_neo4j executes parameterized UNWIND queries without string interpolation."""
    from datasets.load_neo4j import NODE_MERGE_QUERIES, REL_MERGE_QUERIES, load_into_neo4j

    class FakeDB:
        def __init__(self):
            self.queries = []

        def verify_connectivity(self):
            return {"connected": True}

        def apply_constraints(self):
            return 17

        def run_write(self, cypher, parameters=None):
            assert "$" in cypher, "Write query must be parameterized"
            assert parameters is not None and "rows" in parameters
            self.queries.append((cypher, len(parameters["rows"])))
            return []

        def get_label_counts(self):
            return {"Employee": 150, "Project": 40}

        def get_relationship_counts(self):
            return {"MANAGES": 40}

    data_dir = tmp_path / "data"
    generate_dataset(output_dir=data_dir, seed=42)
    fake_db = FakeDB()
    summary = load_into_neo4j(fake_db, data_dir=data_dir)
    assert summary["labels"]["Employee"] == 150
    assert len(fake_db.queries) == len(NODE_MERGE_QUERIES) + len(REL_MERGE_QUERIES)


def test_neo4j_live_verification_if_configured():
    """Optional live Neo4j test: runs automatically when .env has NEO4J_PASSWORD."""
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        pytest.skip(".env not configured yet; skipping live Neo4j connectivity check")
    settings = Settings()
    if not settings.neo4j_password or settings.neo4j_password == "your_neo4j_password_here":
        pytest.skip("NEO4J_PASSWORD not set in .env; skipping live Neo4j connectivity check")

    db = Neo4jDatabase(settings=settings)
    try:
        info = db.verify_connectivity()
        assert info["connected"] is True
        counts = db.get_label_counts()
        if counts:
            assert counts.get("Employee") == 150
            assert counts.get("Project") == 40
    finally:
        db.close()
