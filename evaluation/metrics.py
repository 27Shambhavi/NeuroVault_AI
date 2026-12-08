"""Pure metric calculation functions for Phase 6 evaluation.

Includes:
- Set-overlap Precision, Recall, F1 (with TP, FP, FN counts)
- Ranked retrieval Precision@K and NDCG@K
- Percentile latency (p50, p95)
- Deterministic RAG answer/citation/refusal/contact scoring
"""

from __future__ import annotations

import math
from typing import Any, Iterable


def compute_set_metrics(predicted: Iterable[str], expected: Iterable[str]) -> dict[str, Any]:
    """Compute TP, FP, FN, Precision, Recall, and F1 from set overlap."""
    pred_set = set(predicted)
    exp_set = set(expected)

    tp = len(pred_set & exp_set)
    fp = len(pred_set - exp_set)
    fn = len(exp_set - pred_set)

    precision = (tp / (tp + fp)) if (tp + fp) > 0 else (1.0 if not exp_set else 0.0)
    recall = (tp / (tp + fn)) if (tp + fn) > 0 else (1.0 if not pred_set else 0.0)
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def precision_at_k(ranked_ids: list[str], relevance_map: dict[str, int], k: int) -> float:
    """Fraction of top-K ranked IDs that have relevance >= 1."""
    if k <= 0:
        return 0.0
    top = ranked_ids[:k]
    if not top:
        return 0.0
    hits = sum(1 for item_id in top if relevance_map.get(item_id, 0) >= 1)
    return round(hits / k, 4)


def ndcg_at_k(ranked_ids: list[str], relevance_map: dict[str, int], k: int) -> float:
    """Normalized Discounted Cumulative Gain @ K using exponential gain (2^rel - 1)."""
    if k <= 0:
        return 0.0

    def _dcg(rels: list[int]) -> float:
        total = 0.0
        for idx, rel in enumerate(rels, start=1):
            total += ((2**rel) - 1) / math.log2(idx + 1)
        return total

    actual_rels = [relevance_map.get(item_id, 0) for item_id in ranked_ids[:k]]
    ideal_rels = sorted(relevance_map.values(), reverse=True)[:k]
    idcg = _dcg(ideal_rels)
    if idcg == 0.0:
        return 0.0
    return round(_dcg(actual_rels) / idcg, 4)


def percentile(values_ms: list[float], pct: float) -> float:
    """Compute linear-interpolated percentile (0-100) over a list of timings."""
    if not values_ms:
        return 0.0
    ordered = sorted(values_ms)
    if len(ordered) == 1:
        return round(ordered[0], 2)
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = int(math.floor(rank))
    high = int(math.ceil(rank))
    if low == high:
        return round(ordered[low], 2)
    frac = rank - low
    return round(ordered[low] + frac * (ordered[high] - ordered[low]), 2)


def score_rag_response(item: dict[str, Any], response: dict[str, Any]) -> dict[str, Any]:
    """Deterministically score a GraphRAG or Vector RAG response against a benchmark item."""
    answer_text = (response.get("answer") or "").lower()
    grounded = bool(response.get("grounded", False))
    cited_doc_ids = {c["doc_id"] for c in response.get("cited_sources", []) if c.get("doc_id")}
    contact = response.get("recommended_contact")
    graph_paths = response.get("graph_paths_used", [])

    if not item["answerable"]:
        refusal_ok = (not grounded) and ("not enough information" in answer_text)
        return {
            "id": item["id"],
            "type": item["type"],
            "answerable": False,
            "fact_recall": 1.0 if refusal_ok else 0.0,
            "citation_hit": 1.0 if refusal_ok else 0.0,
            "refusal_correct": 1.0 if refusal_ok else 0.0,
            "contact_and_path_ok": 1.0 if refusal_ok else 0.0,
            "overall_pass": refusal_ok,
        }

    expected_facts = item.get("expected_facts", [])
    matched_facts = sum(1 for fact in expected_facts if fact.lower() in answer_text)
    fact_recall = (matched_facts / len(expected_facts)) if expected_facts else 1.0

    expected_docs = set(item.get("expected_doc_ids", []))
    citation_hit = 1.0 if (not expected_docs or bool(cited_doc_ids & expected_docs)) else 0.0

    contact_ok = True
    if item.get("require_active_contact"):
        forbidden = set(item.get("forbidden_contact_ids", []))
        contact_ok = (
            contact is not None
            and contact.get("status") == "Active"
            and contact.get("id") not in forbidden
        )
    path_ok = True
    if item.get("require_graph_paths"):
        path_ok = len(graph_paths) > 0

    contact_and_path_ok = 1.0 if (contact_ok and path_ok) else 0.0
    overall_pass = (
        grounded
        and fact_recall >= 0.5
        and citation_hit == 1.0
        and contact_and_path_ok == 1.0
    )

    return {
        "id": item["id"],
        "type": item["type"],
        "answerable": True,
        "fact_recall": round(fact_recall, 4),
        "citation_hit": citation_hit,
        "refusal_correct": None,
        "contact_and_path_ok": contact_and_path_ok,
        "overall_pass": overall_pass,
    }
