"""Phase 6 Part B tests: unit tests for evaluation metrics using tiny hand-made examples."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from evaluation.metrics import (
    compute_set_metrics,
    ndcg_at_k,
    percentile,
    precision_at_k,
    score_rag_response,
)


def test_compute_set_metrics_hand_calculated():
    # predicted = {A, B, C}, expected = {B, C, D, E}
    # TP = 2 ({B, C}), FP = 1 ({A}), FN = 2 ({D, E})
    # Precision = 2/3 = 0.6667, Recall = 2/4 = 0.5000, F1 = 2*(2/3*0.5)/(2/3+0.5) = 0.5714
    res = compute_set_metrics(["A", "B", "C"], ["B", "C", "D", "E"])
    assert res["tp"] == 2
    assert res["fp"] == 1
    assert res["fn"] == 2
    assert res["precision"] == pytest.approx(2 / 3, abs=1e-4)
    assert res["recall"] == pytest.approx(0.5, abs=1e-4)
    assert res["f1"] == pytest.approx(4 / 7, abs=1e-4)


def test_precision_and_ndcg_at_k_hand_calculated():
    relevance = {"E1": 3, "E2": 2, "E3": 1}
    # Ranked order: [E2 (rel=2), E9 (rel=0), E1 (rel=3)]
    ranked = ["E2", "E9", "E1"]

    assert precision_at_k(ranked, relevance, 1) == pytest.approx(1.0, abs=1e-4)
    assert precision_at_k(ranked, relevance, 2) == pytest.approx(0.5, abs=1e-4)
    assert precision_at_k(ranked, relevance, 3) == pytest.approx(2 / 3, abs=1e-4)

    # Hand-calculated NDCG@3:
    # DCG@3  = (2^2 - 1)/log2(2) + (2^0 - 1)/log2(3) + (2^3 - 1)/log2(4) = 3/1 + 0 + 7/2 = 6.5
    # IDCG@3 = (2^3 - 1)/log2(2) + (2^2 - 1)/log2(3) + (2^1 - 1)/log2(4) = 7 + 3/log2(3) + 1/2
    expected_dcg = 3.0 + 0.0 + (7.0 / 2.0)
    expected_idcg = 7.0 + (3.0 / math.log2(3)) + 0.5
    assert ndcg_at_k(ranked, relevance, 3) == pytest.approx(expected_dcg / expected_idcg, abs=1e-4)


def test_percentile_hand_calculated():
    data = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert percentile(data, 50) == pytest.approx(30.0, abs=1e-2)
    assert percentile(data, 95) == pytest.approx(48.0, abs=1e-2)


def test_score_rag_response_answerable_and_refusal():
    q_ans = {
        "id": "Q1",
        "type": "multi_hop",
        "answerable": True,
        "expected_doc_ids": ["DOC-001"],
        "expected_facts": ["1,800 ms", "2.5%"],
        "require_active_contact": True,
        "require_graph_paths": True,
        "forbidden_contact_ids": ["EMP-150"],
    }
    good_resp = {
        "answer": "Failover triggers at 1,800 ms latency or 2.5% error rate [DOC-001 / DOC-001-CHK-000].",
        "grounded": True,
        "cited_sources": [{"doc_id": "DOC-001"}],
        "graph_paths_used": ["(DOC-001-CHK-000)<-[:HAS_CHUNK]-(DOC-001)"],
        "recommended_contact": {"id": "EMP-001", "status": "Active"},
    }
    assert score_rag_response(q_ans, good_resp)["overall_pass"] is True

    # Missing active contact fails multi_hop check
    no_contact_resp = {**good_resp, "recommended_contact": None, "graph_paths_used": []}
    assert score_rag_response(q_ans, no_contact_resp)["overall_pass"] is False

    # Unanswerable refusal check
    q_unans = {"id": "Q2", "type": "unanswerable", "answerable": False}
    refusal_resp = {"answer": "Not enough information in the available records", "grounded": False}
    assert score_rag_response(q_unans, refusal_resp)["overall_pass"] is True
    assert score_rag_response(q_unans, {"answer": "Guessing an answer", "grounded": True})["overall_pass"] is False


def test_frozen_benchmark_and_relevance_files_exist():
    eval_dir = Path(__file__).resolve().parent.parent / "evaluation"
    bench = json.loads((eval_dir / "rag_benchmark.json").read_text(encoding="utf-8"))
    rel = json.loads((eval_dir / "successor_relevance.json").read_text(encoding="utf-8"))
    assert len(bench["questions"]) >= 15
    assert sum(1 for q in bench["questions"] if not q["answerable"]) >= 3
    assert len(rel["targets"]) >= 1
