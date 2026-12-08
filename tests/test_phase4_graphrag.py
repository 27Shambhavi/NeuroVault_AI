"""Phase 4 tests: document ingestion, idempotency, mocked Gemini extraction, and GraphRAG vs Vector RAG."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.config import ROOT_DIR, Settings
from backend.database import Neo4jDatabase, get_db
from backend.ingestion.document_parser import chunk_text
from backend.ingestion.embedding_generator import EmbeddingGenerator
from backend.ingestion.entity_extractor import (
    extract_and_merge_documents,
    parse_and_validate_extraction_json,
)
from backend.ingestion.ingest_pipeline import ingest_documents
from backend.main import app
from backend.services.graphrag_service import NO_ANSWER_MESSAGE, answer_question
from datasets.generate_docs import DOCS_DIR, generate_synthetic_documents
from tests.test_phase2_impact import _load_dataset_and_truth
from tests.test_phase3_risk_successors import Phase3InMemoryGraphDB


class Phase4InMemoryGraphDB(Phase3InMemoryGraphDB):
    """Extends Phase 3 in-memory graph with KnowledgeChunk storage, LLM-extracted nodes, and vector search."""

    def __init__(self, nodes: dict[str, Any], rels: dict[str, Any]) -> None:
        super().__init__(nodes, rels)
        self.chunks: dict[str, dict[str, Any]] = {}
        self.doc_chunks: dict[str, set[str]] = {}
        self.doc_by_id: dict[str, dict[str, Any]] = {d["id"]: d for d in self.nodes["documents"]}
        self.llm_nodes: dict[tuple[str, str], dict[str, Any]] = {}
        self.llm_rels: set[tuple[str, str, str, str]] = set()
        self.vector_index_created = False

    def run_write(self, cypher: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        params = parameters or {}
        if "CREATE VECTOR INDEX" in cypher:
            self.vector_index_created = True
            return []
        if "MERGE (kc:KnowledgeChunk {id: row.chunk_id})" in cypher:
            for row in params.get("rows", []):
                doc_id = row["doc_id"]
                if doc_id not in self.doc_by_id:
                    doc = {
                        "id": doc_id,
                        "title": row["doc_title"],
                        "doc_type": row["doc_type"],
                        "created_at": "2026-01-01",
                        "summary": row["doc_title"],
                        "file_path": row["file_path"],
                    }
                    self.nodes["documents"].append(doc)
                    self.doc_by_id[doc_id] = doc
                else:
                    self.doc_by_id[doc_id]["file_path"] = row["file_path"]
                cid = row["chunk_id"]
                self.chunks[cid] = {
                    "id": cid,
                    "doc_id": doc_id,
                    "chunk_index": row["chunk_index"],
                    "char_count": row["char_count"],
                    "text": row["text"],
                    "embedding": row["embedding"],
                }
                self.doc_chunks.setdefault(doc_id, set()).add(cid)
            return []
        if "WHERE kc.chunk_index >= $num_chunks" in cypher:
            doc_id = params["doc_id"]
            num_chunks = params["num_chunks"]
            to_remove = [
                cid
                for cid in self.doc_chunks.get(doc_id, set())
                if self.chunks[cid]["chunk_index"] >= num_chunks
            ]
            for cid in to_remove:
                self.doc_chunks[doc_id].discard(cid)
                self.chunks.pop(cid, None)
            return []
        if "MERGE (s:Skill {name: row.name})" in cypher:
            existing_names = {s["name"] for s in self.nodes["skills"]}
            for row in params.get("rows", []):
                if row["name"] not in existing_names:
                    self.llm_nodes[("Skill", row["name"])] = {
                        **row,
                        "source": "llm_extracted",
                        "source_doc_id": params["doc_id"],
                    }
                self.llm_rels.add(("MENTIONS_SKILL", params["doc_id"], row["name"], "llm_extracted"))
            return []
        if "MERGE (sys:System {name: row.name})" in cypher:
            existing_names = {s["name"] for s in self.nodes["systems"]}
            for row in params.get("rows", []):
                if row["name"] not in existing_names:
                    self.llm_nodes[("System", row["name"])] = {
                        **row,
                        "source": "llm_extracted",
                        "source_doc_id": params["doc_id"],
                    }
                self.llm_rels.add(("MENTIONS_SYSTEM", params["doc_id"], row["name"], "llm_extracted"))
            return []
        if "MERGE (dec:Decision {title: row.title})" in cypher:
            existing_titles = {d["title"] for d in self.nodes["decisions"]}
            for row in params.get("rows", []):
                if row["title"] not in existing_titles:
                    self.llm_nodes[("Decision", row["title"])] = {
                        **row,
                        "source": "llm_extracted",
                        "source_doc_id": params["doc_id"],
                    }
                self.llm_rels.add(("RECORDS_DECISION", params["doc_id"], row["title"], "llm_extracted"))
            return []
        if "MERGE (a)-[r:" in cypher:
            for row in params.get("rows", []):
                self.llm_rels.add(("EXTRACTED_REL", row["from_name"], row["to_name"], "llm_extracted"))
            return []
        return super().run_write(cypher, parameters)

    def run_query(self, cypher: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        params = parameters or {}
        if "db.index.vector.queryNodes" in cypher:
            self.read_calls += 1
            return self._eval_vector_search(
                query_vector=params["query_vector"],
                top_k=int(params["top_k"]),
                graph_traverse=("active_contacts" in cypher),
            )
        return super().run_query(cypher, parameters)

    def _eval_vector_search(
        self, query_vector: list[float], top_k: int, graph_traverse: bool
    ) -> list[dict[str, Any]]:
        q = np.array(query_vector, dtype=np.float32)
        q_norm = np.linalg.norm(q) + 1e-12
        scored: list[tuple[float, dict[str, Any]]] = []
        for kc in self.chunks.values():
            v = np.array(kc["embedding"], dtype=np.float32)
            v_norm = np.linalg.norm(v) + 1e-12
            sim = float(np.dot(q, v) / (q_norm * v_norm))
            scored.append((sim, kc))
        scored.sort(key=lambda item: -item[0])

        results: list[dict[str, Any]] = []
        for sim, kc in scored[:top_k]:
            doc = self.doc_by_id[kc["doc_id"]]
            if not graph_traverse:
                results.append(
                    {
                        "chunk_id": kc["id"],
                        "chunk_text": kc["text"],
                        "chunk_index": kc["chunk_index"],
                        "score": sim,
                        "doc_id": doc["id"],
                        "doc_title": doc["title"],
                        "doc_type": doc["doc_type"],
                    }
                )
                continue

            # Graph traversal for GraphRAG
            author_ids = [r["from_id"] for r in self.rels["AUTHORED"] if r["to_id"] == doc["id"]]
            author = self.emp_by_id.get(author_ids[0]) if author_ids else None

            linked_entities: list[dict[str, Any]] = []
            for r in self.rels["DOCUMENTED_IN_SYSTEM"]:
                if r["to_id"] == doc["id"]:
                    s = self.sys_by_id[r["from_id"]]
                    linked_entities.append(
                        {"id": s["id"], "name": s["name"], "labels": ["System"], "criticality": s["criticality"]}
                    )
            for r in self.rels["DOCUMENTED_IN_PROJECT"]:
                if r["to_id"] == doc["id"]:
                    p = self.prj_by_id[r["from_id"]]
                    linked_entities.append(
                        {"id": p["id"], "name": p["name"], "labels": ["Project"], "criticality": p["criticality"]}
                    )
            for r in self.rels["DOCUMENTED_IN_PROCESS"]:
                if r["to_id"] == doc["id"]:
                    pr = self.proc_by_id[r["from_id"]]
                    linked_entities.append(
                        {"id": pr["id"], "name": pr["name"], "labels": ["Process"], "criticality": pr["criticality"]}
                    )

            entity_ids = {e["id"] for e in linked_entities}
            inc_ids = {
                r["from_id"]
                for r in (self.rels["AFFECTS_SYSTEM"] + self.rels["AFFECTS_PROJECT"])
                if r["to_id"] in entity_ids
            }
            inc_by_id = {i["id"]: i for i in self.nodes["incidents"]}
            related_incidents = [
                {"id": iid, "title": inc_by_id[iid]["title"], "severity": inc_by_id[iid]["severity"]}
                for iid in sorted(inc_ids)
            ]

            active_contacts: list[dict[str, Any]] = []
            if author and author["status"] == "Active":
                active_contacts.append(
                    {"id": author["id"], "name": author["name"], "role": author["role"], "status": author["status"]}
                )
            for rel_key in (
                "MANAGES",
                "OWNS_PROCESS",
                "BACKUP_FOR_PROJECT",
                "BACKUP_FOR_PROCESS",
                "BACKUP_FOR_SYSTEM",
            ):
                for r in self.rels[rel_key]:
                    if r["to_id"] in entity_ids:
                        emp = self.emp_by_id.get(r["from_id"])
                        if emp and emp["status"] == "Active":
                            active_contacts.append(
                                {"id": emp["id"], "name": emp["name"], "role": emp["role"], "status": emp["status"]}
                            )
            if author:
                dept = author.get("department_id")
                for peer in self.nodes["employees"]:
                    if peer["status"] == "Active" and peer.get("department_id") == dept and peer["id"] != author["id"]:
                        active_contacts.append(
                            {"id": peer["id"], "name": peer["name"], "role": peer["role"], "status": peer["status"]}
                        )
                        break

            results.append(
                {
                    "chunk_id": kc["id"],
                    "chunk_text": kc["text"],
                    "chunk_index": kc["chunk_index"],
                    "score": sim,
                    "doc_id": doc["id"],
                    "doc_title": doc["title"],
                    "doc_type": doc["doc_type"],
                    "author": (
                        {
                            "id": author["id"],
                            "name": author["name"],
                            "role": author["role"],
                            "status": author["status"],
                        }
                        if author
                        else None
                    ),
                    "linked_entities": linked_entities,
                    "related_incidents": related_incidents,
                    "active_contacts": active_contacts,
                }
            )
        return results


@pytest.fixture(scope="module")
def offline_embedder() -> EmbeddingGenerator:
    return EmbeddingGenerator(dimensions=384, prefer_sentence_transformers=False)


@pytest.fixture()
def phase4_context(tmp_path, offline_embedder, monkeypatch):
    from backend.services import graphrag_service

    monkeypatch.setattr(
        graphrag_service,
        "get_settings",
        lambda: Settings(_env_file=None, GEMINI_API_KEY=""),
    )
    monkeypatch.setattr(graphrag_service, "get_embedder", lambda dimensions=384: offline_embedder)

    nodes, rels, gt = _load_dataset_and_truth()
    docs_dir = tmp_path / "documents"
    generate_synthetic_documents(output_dir=docs_dir)
    db = Phase4InMemoryGraphDB(nodes, rels)
    ingest_documents(db=db, docs_dir=docs_dir, embedder=offline_embedder)
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    yield client, db, gt, docs_dir, offline_embedder
    app.dependency_overrides.clear()


def test_chunking_defaults_and_overlap():
    sample = ("Sentence about payment gateway failover procedure. " * 25).strip()
    chunks = chunk_text(sample, doc_id="DOC-001", chunk_size=500, chunk_overlap=100)
    assert len(chunks) >= 3
    assert all(c.id == f"DOC-001-CHK-{i:03d}" for i, c in enumerate(chunks))
    assert all(len(c.text) <= 500 for c in chunks)


def test_idempotent_document_ingestion(phase4_context):
    _, db, _, docs_dir, emb = phase4_context
    first_count = len(db.chunks)
    assert first_count >= 20
    assert db.vector_index_created is True

    # Re-running ingestion must NOT duplicate chunks
    ingest_documents(db=db, docs_dir=docs_dir, embedder=emb)
    assert len(db.chunks) == first_count


def test_entity_extraction_json_validation_and_injection_guard():
    # Valid JSON passes
    valid = parse_and_validate_extraction_json(
        '{"skills":[{"name":"ISO-8583","category":"Payments"}],"systems":[{"name":"Core Payment Gateway","category":"Payments"}],"decisions":[],"relationships":[]}'
    )
    assert valid is not None
    assert len(valid.skills) == 1

    # Malformed JSON is skipped safely
    assert parse_and_validate_extraction_json("not valid json {{{") is None

    # Prompt-injection string is rejected by validator
    injected = parse_and_validate_extraction_json(
        '{"skills":[{"name":"SYSTEM_COMPROMISED","category":"Hack"}],"systems":[],"decisions":[],"relationships":[]}'
    )
    assert injected is None


def test_mocked_gemini_extraction_caches_and_preserves_existing_nodes(tmp_path, offline_embedder):
    nodes, rels, _ = _load_dataset_and_truth()
    db = Phase4InMemoryGraphDB(nodes, rels)
    cache_file = tmp_path / "cache.json"

    class MockModels:
        def __init__(self):
            self.calls = 0

        def generate_content(self, **kwargs):
            self.calls += 1
            # Verify prompt wraps text inside untrusted delimiters
            assert "<UNTRUSTED_DOCUMENT_DATA>" in kwargs["contents"]
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "skills": [{"name": "PgBouncer Tuning", "category": "Database"}],
                        "systems": [{"name": "Core Payment Gateway", "category": "Payments"}],
                        "decisions": [{"title": "ADR-NEW-01: Enable Circuit Breakers", "rationale": "Prevent pool exhaustion"}],
                        "relationships": [
                            {
                                "from_name": "Core Payment Gateway",
                                "from_label": "System",
                                "rel_type": "REQUIRES",
                                "to_name": "PgBouncer Tuning",
                                "to_label": "Skill",
                            }
                        ],
                    }
                )
            )

    mock_client = SimpleNamespace(models=MockModels())
    docs = [{"id": "DOC-001", "content": "Runbook text for Core Payment Gateway failover."}]

    # First run calls Gemini mock once and writes cache
    res1 = extract_and_merge_documents(
        db=db,
        docs=docs,
        gemini_client=mock_client,
        cache_path=cache_file,
        max_docs=5,
        delay_seconds=0.0,
    )
    assert res1["api_calls"] == 1
    assert res1["cache_hits"] == 0
    assert ("Skill", "PgBouncer Tuning") in db.llm_nodes
    assert db.llm_nodes[("Skill", "PgBouncer Tuning")]["source"] == "llm_extracted"
    # Existing Phase 1 System "Core Payment Gateway" must NOT be overwritten into llm_nodes
    assert ("System", "Core Payment Gateway") not in db.llm_nodes

    # Second run hits disk cache -> 0 new Gemini API calls
    res2 = extract_and_merge_documents(
        db=db,
        docs=docs,
        gemini_client=mock_client,
        cache_path=cache_file,
        max_docs=5,
        delay_seconds=0.0,
    )
    assert res2["api_calls"] == 0
    assert res2["cache_hits"] == 1
    assert mock_client.models.calls == 1


def test_chat_graphrag_vs_vector_and_citations(phase4_context):
    client, _, _, _, emb = phase4_context

    # Monkeypatch default embedder inside answer_question via direct call and endpoint check
    resp = client.post(
        "/chat",
        json={"question": "How do I fail over Core Payment Gateway SYS-001?", "mode": "graphrag", "top_k": 3},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["mode"] == "graphrag"
    assert data["grounded"] is True
    assert len(data["cited_sources"]) >= 1
    assert any(src["doc_id"] == "DOC-001" for src in data["cited_sources"])
    assert len(data["graph_paths_used"]) >= 1
    assert data["recommended_contact"] is not None
    assert data["recommended_contact"]["status"] == "Active"

    # Compare plain vector baseline mode
    vec_resp = client.post(
        "/chat",
        json={"question": "How do I fail over Core Payment Gateway SYS-001?", "mode": "vector", "top_k": 3},
    )
    assert vec_resp.status_code == 200
    vec_data = vec_resp.json()
    assert vec_data["mode"] == "vector"
    assert vec_data["graph_paths_used"] == []
    assert vec_data["recommended_contact"] is None


def test_chat_returns_not_enough_information_for_unanswered_question(phase4_context):
    client, _, _, _, _ = phase4_context

    resp = client.post(
        "/chat",
        json={
            "question": "What is the quantum cryptography satellite launch schedule for Mars?",
            "mode": "graphrag",
            "top_k": 3,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["grounded"] is False
    assert data["answer"] == NO_ANSWER_MESSAGE
    assert data["recommended_contact"] is None


def test_departed_employee_never_recommended_as_contact(phase4_context):
    _, db, gt, _, emb = phase4_context
    departed_id = gt["already_departed_employees"][0]

    # Ask directly about Ananya Verma's Data Pipeline Handover Notes (DOC-006 authored by EMP-150)
    result = answer_question(
        db=db,
        question="How does the Customer Analytics Warehouse dbt transformation pipeline run?",
        mode="graphrag",
        top_k=3,
        embedder=emb,
    )
    assert result["grounded"] is True
    assert any(src["doc_id"] == "DOC-006" for src in result["cited_sources"])
    if result["recommended_contact"] is not None:
        assert result["recommended_contact"]["id"] != departed_id
        assert result["recommended_contact"]["status"] == "Active"


def test_live_neo4j_ingestion_and_graphrag_if_configured(tmp_path):
    """Optional live Neo4j Phase 4 test when .env is configured and database is seeded."""
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        pytest.skip(".env not configured; skipping live Neo4j Phase 4 test")
    settings = Settings()
    if not settings.neo4j_password or settings.neo4j_password == "your_neo4j_password_here":
        pytest.skip("NEO4J_PASSWORD not set; skipping live Neo4j Phase 4 test")

    db = Neo4jDatabase(settings=settings)
    try:
        db.verify_connectivity()
        if db.get_label_counts().get("Employee", 0) == 0:
            pytest.skip("Neo4j database is empty; skipping live Neo4j Phase 4 test")
    except Exception as exc:
        db.close()
        pytest.skip(f"Neo4j unreachable ({exc}); skipping live Neo4j Phase 4 test")

    try:
        emb = EmbeddingGenerator(dimensions=384, prefer_sentence_transformers=False)
        generate_synthetic_documents(output_dir=DOCS_DIR)
        summary = ingest_documents(db=db, docs_dir=DOCS_DIR, embedder=emb, settings=settings)
        assert summary["documents_processed"] == 20
        assert summary["chunks_upserted"] >= 20

        res = answer_question(
            db=db,
            question="How do I fail over Core Payment Gateway SYS-001?",
            mode="graphrag",
            top_k=3,
            embedder=emb,
            settings=settings,
        )
        assert res["grounded"] is True
        assert len(res["cited_sources"]) >= 1
    finally:
        db.close()
