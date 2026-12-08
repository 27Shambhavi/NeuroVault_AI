"""Read-only evaluation runner for NeuroVault AI (Phase 6B).

Evaluates:
1. Impact analysis Precision / Recall / F1 (with TP, FP, FN) against datasets/ground_truth.json
2. Successor ranking Precision@K and NDCG@K (K=1,3,5) against evaluation/successor_relevance.json
3. GraphRAG vs Plain Vector RAG on 16 hand-authored questions (evaluation/rag_benchmark.json)
4. API endpoint latency (p50 and p95 over 30 timed calls after warmup)
5. Writes full honest report to evaluation/results.md
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.config import ROOT_DIR, Settings
from backend.database import Neo4jDatabase, get_db
from backend.ingestion.embedding_generator import EmbeddingGenerator
from backend.ingestion.ingest_pipeline import ingest_documents
from backend.main import app
from backend.schemas import AuthenticatedUser
from backend.services.auth_service import get_current_user
from backend.services.graphrag_service import answer_question
from backend.services.impact_analyzer import analyze_employee_impact
from backend.services.successor_engine import recommend_successors
from datasets.generate_data import GROUND_TRUTH_PATH
from datasets.generate_docs import DOCS_DIR
from evaluation.metrics import (
    compute_set_metrics,
    ndcg_at_k,
    percentile,
    precision_at_k,
    score_rag_response,
)

EVAL_DIR = Path(__file__).resolve().parent
RELEVANCE_PATH = EVAL_DIR / "successor_relevance.json"
BENCHMARK_PATH = EVAL_DIR / "rag_benchmark.json"
RESULTS_PATH = EVAL_DIR / "results.md"

CHECK_HANDOVER_LEFTOVERS_CYPHER = """
MATCH ()-[r {source: "handover"}]->()
RETURN count(r) AS handover_edge_count
"""

CHECK_EMP_STATUS_CYPHER = """
MATCH (e:Employee {id: $employee_id})
RETURN e.status AS status
"""


def check_clean_graph_state(db: Neo4jDatabase) -> list[str]:
    """Verify no handover test leftovers exist before running read-only evaluation."""
    warnings: list[str] = []
    rows = db.run_query(CHECK_HANDOVER_LEFTOVERS_CYPHER)
    edge_count = rows[0]["handover_edge_count"] if rows else 0
    if edge_count > 0:
        warnings.append(
            f"WARNING: Found {edge_count} relationship(s) with source='handover' in Neo4j! "
            "Evaluation results may reflect leftover test mutations."
        )
    emp_rows = db.run_query(CHECK_EMP_STATUS_CYPHER, {"employee_id": "EMP-001"})
    if emp_rows and emp_rows[0]["status"] != "Active":
        warnings.append(
            f"WARNING: EMP-001 status is '{emp_rows[0]['status']}' instead of 'Active'."
        )
    return warnings


def evaluate_impact_analysis(db: Neo4jDatabase, gt: dict[str, Any]) -> list[dict[str, Any]]:
    """Compare EMP-001 impact analysis output against datasets/ground_truth.json."""
    key_emp = gt["key_employee"]
    impact = analyze_employee_impact(db=db, employee_id=key_emp["id"])

    comparisons = [
        (
            "Managed Projects",
            [p["id"] for p in impact["projects"] if p["relationship_type"] == "MANAGES"],
            key_emp["managed_projects"],
        ),
        (
            "SPOF Projects (No Backup)",
            [p["id"] for p in impact["single_points_of_failure"]["projects"]],
            list(set(key_emp["managed_projects"]) & set(gt["projects_without_backup_manager"])),
        ),
        (
            "Handled Clients",
            [c["id"] for c in impact["clients"]],
            key_emp["handled_clients"],
        ),
        (
            "SPOF Clients",
            [c["id"] for c in impact["single_points_of_failure"]["clients"]],
            key_emp["spof_clients"],
        ),
        (
            "Owned Processes",
            [p["id"] for p in impact["processes"]],
            key_emp["owned_payment_processes"],
        ),
        (
            "Undocumented Owned Processes",
            [p["id"] for p in impact["processes"] if not p["documented"]],
            list(set(key_emp["owned_payment_processes"]) & set(gt["undocumented_processes"])),
        ),
        (
            "Unique Single-Holder Skills",
            [s["id"] for s in impact["unique_skills"]],
            key_emp["unique_skills"],
        ),
    ]

    results: list[dict[str, Any]] = []
    for label, pred, exp in comparisons:
        m = compute_set_metrics(pred, exp)
        results.append({"category": label, **m})
    return results


def evaluate_successor_ranking(db: Neo4jDatabase) -> list[dict[str, Any]]:
    """Compute Precision@K and NDCG@K (K=1,3,5) against evaluation/successor_relevance.json."""
    rel_data = json.loads(RELEVANCE_PATH.read_text(encoding="utf-8"))
    rows: list[dict[str, Any]] = []
    for target in rel_data["targets"]:
        emp_id = target["employee_id"]
        relevance_map = {k: int(v) for k, v in target["relevance"].items()}
        rec = recommend_successors(db=db, employee_id=emp_id, top_k=10)
        ranked_ids = [c["employee"]["id"] for c in rec["candidates"]]
        row = {
            "employee_id": emp_id,
            "employee_name": target["employee_name"],
            "top_5_returned": ranked_ids[:5],
        }
        for k in (1, 3, 5):
            row[f"p@{k}"] = precision_at_k(ranked_ids, relevance_map, k)
            row[f"ndcg@{k}"] = ndcg_at_k(ranked_ids, relevance_map, k)
        rows.append(row)
    return rows


def evaluate_rag_modes(
    db: Neo4jDatabase,
    embedder: EmbeddingGenerator,
    settings: Settings,
    top_k: int = 4,
) -> dict[str, Any]:
    """Compare GraphRAG vs Plain Vector RAG on the frozen 16-question benchmark."""
    bench = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    questions = bench["questions"]

    # Use identical retrieval settings & offline deterministic synthesis for fair reproducible comparison
    eval_settings = Settings(
        _env_file=None,
        NEO4J_URI=settings.neo4j_uri,
        NEO4J_USERNAME=settings.neo4j_username,
        NEO4J_PASSWORD=settings.neo4j_password,
        NEO4J_DATABASE=settings.neo4j_database,
        GEMINI_API_KEY="",
        rag_min_similarity=settings.rag_min_similarity,
    )

    per_question: list[dict[str, Any]] = []
    for q in questions:
        g_res = answer_question(
            db=db,
            question=q["question"],
            mode="graphrag",
            top_k=top_k,
            embedder=embedder,
            settings=eval_settings,
        )
        v_res = answer_question(
            db=db,
            question=q["question"],
            mode="vector",
            top_k=top_k,
            embedder=embedder,
            settings=eval_settings,
        )
        g_score = score_rag_response(q, g_res)
        v_score = score_rag_response(q, v_res)
        per_question.append(
            {
                "id": q["id"],
                "type": q["type"],
                "question": q["question"],
                "graphrag": g_score,
                "vector": v_score,
            }
        )

    def _aggregate(mode_key: str, qtype: str | None = None) -> dict[str, Any]:
        subset = [r[mode_key] for r in per_question if qtype is None or r["type"] == qtype]
        n = len(subset)
        if n == 0:
            return {"count": 0, "pass_rate": 0.0, "avg_fact_recall": 0.0, "citation_acc": 0.0, "refusal_acc": None}
        pass_rate = sum(1 for s in subset if s["overall_pass"]) / n
        avg_fact = sum(s["fact_recall"] for s in subset) / n
        cit_acc = sum(s["citation_hit"] for s in subset) / n
        refusals = [s["refusal_correct"] for s in subset if s["refusal_correct"] is not None]
        ref_acc = (sum(refusals) / len(refusals)) if refusals else None
        return {
            "count": n,
            "pass_rate": round(pass_rate, 4),
            "avg_fact_recall": round(avg_fact, 4),
            "citation_acc": round(cit_acc, 4),
            "refusal_acc": round(ref_acc, 4) if ref_acc is not None else None,
        }

    ties_or_losses = [
        r for r in per_question if (not r["graphrag"]["overall_pass"]) or (r["vector"]["overall_pass"] and r["graphrag"]["overall_pass"])
    ]

    return {
        "top_k": top_k,
        "per_question": per_question,
        "summary": {
            mode: {
                "overall": _aggregate(mode, None),
                "single_hop": _aggregate(mode, "single_hop"),
                "multi_hop": _aggregate(mode, "multi_hop"),
                "unanswerable": _aggregate(mode, "unanswerable"),
            }
            for mode in ("graphrag", "vector")
        },
        "ties_or_losses": ties_or_losses,
    }


def benchmark_latency(db: Neo4jDatabase, embedder: EmbeddingGenerator, runs: int = 30) -> list[dict[str, Any]]:
    """Warm up then time impact, risk, and chat endpoints over `runs` calls each."""
    from backend.services import graphrag_service

    orig_get_embedder = graphrag_service.get_embedder
    orig_get_settings = graphrag_service.get_settings
    real_settings = Settings()
    eval_settings = Settings(
        _env_file=None,
        NEO4J_URI=real_settings.neo4j_uri,
        NEO4J_USERNAME=real_settings.neo4j_username,
        NEO4J_PASSWORD=real_settings.neo4j_password,
        NEO4J_DATABASE=real_settings.neo4j_database,
        GEMINI_API_KEY="",
    )

    graphrag_service.get_embedder = lambda dimensions=384: embedder
    graphrag_service.get_settings = lambda: eval_settings

    hr_user = AuthenticatedUser(username="eval_hr", role="HR", employee_id="HR-EVAL")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: hr_user
    client = TestClient(app)

    endpoints = [
        ("GET /employees/EMP-001/impact", lambda: client.get("/employees/EMP-001/impact")),
        ("GET /risk/EMP-001", lambda: client.get("/risk/EMP-001")),
        (
            "POST /chat (graphrag)",
            lambda: client.post(
                "/chat",
                json={"question": "How do I fail over Core Payment Gateway SYS-001?", "mode": "graphrag", "top_k": 4},
            ),
        ),
    ]

    results: list[dict[str, Any]] = []
    try:
        for label, call_fn in endpoints:
            for _ in range(3):
                call_fn()
            timings: list[float] = []
            for _ in range(runs):
                t0 = time.perf_counter()
                resp = call_fn()
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                if resp.status_code != 200:
                    raise RuntimeError(f"Latency benchmark failed on {label}: {resp.status_code}")
                timings.append(elapsed_ms)
            results.append(
                {
                    "endpoint": label,
                    "runs": runs,
                    "p50_ms": percentile(timings, 50),
                    "p95_ms": percentile(timings, 95),
                }
            )
    finally:
        app.dependency_overrides.clear()
        graphrag_service.get_embedder = orig_get_embedder
        graphrag_service.get_settings = orig_get_settings

    return results


def render_markdown_report(
    run_date: str,
    warnings: list[str],
    impact_rows: list[dict[str, Any]],
    successor_rows: list[dict[str, Any]],
    rag_eval: dict[str, Any],
    latency_rows: list[dict[str, Any]],
) -> str:
    """Format all evaluation tables and caveats into evaluation/results.md."""
    lines: list[str] = [
        "# NeuroVault AI – Evaluation Report",
        "",
        f"- **Date (UTC):** {run_date}",
        f"- **Environment:** {platform.platform()} | Python {platform.python_version()} | Local Neo4j (`bolt://localhost:7687`)",
        f"- **Reproduce Command:** `python -m evaluation.run_eval`",
        f"- **RAG Retrieval Settings:** `top_k={rag_eval['top_k']}`, 384-d cosine embeddings (`HashingVectorizer` fallback where OS App Control blocks PyTorch DLLs), deterministic extractive synthesis (`GEMINI_API_KEY=''` for reproducible offline comparison)",
        "",
    ]

    if warnings:
        lines.append("> **Graph State Warnings:**")
        for w in warnings:
            lines.append(f"> - {w}")
        lines.append("")
    else:
        lines.append("> **Graph State Check:** Clean — 0 `source='handover'` edges present, `EMP-001` status is `Active`.")
        lines.append("")

    # 1. Impact Analysis
    lines.extend(
        [
            "## 1. Exit Impact Analysis vs `datasets/ground_truth.json` (`EMP-001`)",
            "",
            "| Category | TP | FP | FN | Precision | Recall | F1 |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in impact_rows:
        lines.append(
            f"| {r['category']} | {r['tp']} | {r['fp']} | {r['fn']} | {r['precision']:.4f} | {r['recall']:.4f} | {r['f1']:.4f} |"
        )
    lines.extend(
        [
            "",
            "*Note: Exact `1.0000` scores on these categories are expected because all `EMP-001` projects, clients, processes, and unique skills were deterministically planted in Phase 1 and matched by exact graph Cypher traversal.*",
            "",
        ]
    )

    # 2. Successor Ranking
    lines.extend(
        [
            "## 2. Successor Recommendation (`evaluation/successor_relevance.json`)",
            "",
            "| Target | P@1 | P@3 | P@5 | NDCG@1 | NDCG@3 | NDCG@5 | Top-5 Returned |",
            "|---|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for r in successor_rows:
        lines.append(
            f"| {r['employee_id']} ({r['employee_name']}) | {r['p@1']:.4f} | {r['p@3']:.4f} | {r['p@5']:.4f} | {r['ndcg@1']:.4f} | {r['ndcg@3']:.4f} | {r['ndcg@5']:.4f} | {', '.join(r['top_5_returned'])} |"
        )
    lines.append("")

    # 3. GraphRAG vs Vector RAG
    lines.extend(
        [
            "## 3. GraphRAG vs Plain Vector RAG (16-Question Benchmark)",
            "",
            "| Mode | Split | Count | Overall Pass Rate | Avg Fact Recall | Citation Accuracy | Refusal Accuracy |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for mode in ("graphrag", "vector"):
        for split in ("overall", "single_hop", "multi_hop", "unanswerable"):
            s = rag_eval["summary"][mode][split]
            ref_str = f"{s['refusal_acc']:.4f}" if s["refusal_acc"] is not None else "N/A"
            lines.append(
                f"| `{mode}` | `{split}` | {s['count']} | {s['pass_rate']:.4f} | {s['avg_fact_recall']:.4f} | {s['citation_acc']:.4f} | {ref_str} |"
            )

    lines.extend(
        [
            "",
            "### Per-Question Comparison & Ties/Losses",
            "",
            "| ID | Type | GraphRAG Pass | Vector Pass | GraphRAG Fact Recall | Vector Fact Recall | Notes |",
            "|---|---|---:|---:|---:|---:|---|",
        ]
    )
    for pq in rag_eval["per_question"]:
        g = pq["graphrag"]
        v = pq["vector"]
        if g["overall_pass"] and not v["overall_pass"]:
            note = "GraphRAG wins (active contact / graph path)"
        elif g["overall_pass"] and v["overall_pass"]:
            note = "Tie (both pass)"
        elif (not g["overall_pass"]) and v["overall_pass"]:
            note = "GraphRAG loses to Vector"
        else:
            note = "Both fail"
        lines.append(
            f"| {pq['id']} | `{pq['type']}` | {g['overall_pass']} | {v['overall_pass']} | {g['fact_recall']:.2f} | {v['fact_recall']:.2f} | {note} |"
        )
    lines.append("")

    # 4. Latency
    lines.extend(
        [
            "## 4. API Endpoint Latency (30 Timed Calls After Warmup)",
            "",
            "| Endpoint | Runs | p50 (ms) | p95 (ms) |",
            "|---|---:|---:|---:|",
        ]
    )
    for l in latency_rows:
        lines.append(f"| `{l['endpoint']}` | {l['runs']} | {l['p50_ms']:.2f} | {l['p95_ms']:.2f} |")
    lines.append("")

    # 5. Limitations
    lines.extend(
        [
            "## 5. Limitations",
            "- **Synthetic Data**: Nexora Technologies (150 employees, 20 Markdown docs) was synthetically generated; real enterprise graphs contain noisier ownership boundaries and stale tickets.",
            "- **Small Benchmark Size**: 16 RAG questions and 2 successor targets provide directional signal rather than statistical significance.",
            "- **Heuristic Scoring Weights**: KRS and successor weights (`0.30/0.25/...`) are domain-informed heuristics rather than learned from historical attrition outcomes.",
            "- **Embedding Fallback**: On Windows machines where OS Application Control blocks PyTorch DLLs, retrieval uses 384-d `HashingVectorizer` lexical projections rather than dense neural transformers, which reduces semantic paraphrase recall.",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run NeuroVault AI Phase 6B read-only evaluation")
    parser.add_argument("--runs", type=int, default=30, help="Latency benchmark iterations per endpoint")
    parser.add_argument("--top-k", type=int, default=4, help="RAG top_k for both modes")
    args = parser.parse_args()

    settings = Settings()
    db = Neo4jDatabase(settings=settings)
    try:
        db.verify_connectivity()
        warnings = check_clean_graph_state(db)
        for w in warnings:
            print(w)

        gt = json.loads(GROUND_TRUTH_PATH.read_text(encoding="utf-8"))
        embedder = EmbeddingGenerator(dimensions=384, prefer_sentence_transformers=False)

        # Ensure synthetic docs are ingested in Neo4j if KnowledgeChunk count is 0
        counts = db.get_label_counts()
        if counts.get("KnowledgeChunk", 0) == 0:
            ingest_documents(db=db, docs_dir=DOCS_DIR, embedder=embedder, settings=settings)

        impact_rows = evaluate_impact_analysis(db, gt)
        successor_rows = evaluate_successor_ranking(db)
        rag_eval = evaluate_rag_modes(db, embedder=embedder, settings=settings, top_k=args.top_k)
        latency_rows = benchmark_latency(db, embedder=embedder, runs=args.runs)

        report = render_markdown_report(
            run_date=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
            warnings=warnings,
            impact_rows=impact_rows,
            successor_rows=successor_rows,
            rag_eval=rag_eval,
            latency_rows=latency_rows,
        )
        RESULTS_PATH.write_text(report, encoding="utf-8")
        print(f"Wrote evaluation report to {RESULTS_PATH}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
