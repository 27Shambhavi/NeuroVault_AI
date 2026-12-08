# NeuroVault AI – Evaluation Report

- **Date (UTC):** 2026-12-08 14:43:39 UTC
- **Environment:** Windows-10-10.0.26300-SP0 | Python 3.10.11 | Local Neo4j (`bolt://localhost:7687`)
- **Reproduce Command:** `python -m evaluation.run_eval`
- **RAG Retrieval Settings:** `top_k=4`, 384-d cosine embeddings (`HashingVectorizer` fallback where OS App Control blocks PyTorch DLLs), deterministic extractive synthesis (`GEMINI_API_KEY=''` for reproducible offline comparison)

> **Graph State Check:** Clean — 0 `source='handover'` edges present, `EMP-001` status is `Active`.

## 1. Exit Impact Analysis vs `datasets/ground_truth.json` (`EMP-001`)

| Category | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| Managed Projects | 12 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| SPOF Projects (No Backup) | 8 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| Handled Clients | 5 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| SPOF Clients | 3 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| Owned Processes | 6 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| Undocumented Owned Processes | 4 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |
| Unique Single-Holder Skills | 4 | 0 | 0 | 1.0000 | 1.0000 | 1.0000 |

*Note: Exact `1.0000` scores on these categories are expected because all `EMP-001` projects, clients, processes, and unique skills were deterministically planted in Phase 1 and matched by exact graph Cypher traversal.*

## 2. Successor Recommendation (`evaluation/successor_relevance.json`)

| Target | P@1 | P@3 | P@5 | NDCG@1 | NDCG@3 | NDCG@5 | Top-5 Returned |
|---|---:|---:|---:|---:|---:|---:|---|
| EMP-001 (Rajesh Sharma) | 1.0000 | 0.6667 | 0.4000 | 1.0000 | 0.9468 | 0.9053 | EMP-002, EMP-003, EMP-049, EMP-073, EMP-009 |
| EMP-002 (Priya Nair) | 1.0000 | 0.6667 | 0.4000 | 1.0000 | 0.9468 | 0.9053 | EMP-001, EMP-003, EMP-113, EMP-049, EMP-065 |

## 3. GraphRAG vs Plain Vector RAG (16-Question Benchmark)

| Mode | Split | Count | Overall Pass Rate | Avg Fact Recall | Citation Accuracy | Refusal Accuracy |
|---|---|---:|---:|---:|---:|---:|
| `graphrag` | `overall` | 16 | 0.8125 | 0.6562 | 0.9375 | 0.7500 |
| `graphrag` | `single_hop` | 5 | 1.0000 | 0.8000 | 1.0000 | N/A |
| `graphrag` | `multi_hop` | 7 | 0.7143 | 0.5000 | 1.0000 | N/A |
| `graphrag` | `unanswerable` | 4 | 0.7500 | 0.7500 | 0.7500 | 0.7500 |
| `vector` | `overall` | 16 | 0.5000 | 0.6250 | 0.9375 | 0.7500 |
| `vector` | `single_hop` | 5 | 1.0000 | 0.8000 | 1.0000 | N/A |
| `vector` | `multi_hop` | 7 | 0.0000 | 0.4286 | 1.0000 | N/A |
| `vector` | `unanswerable` | 4 | 0.7500 | 0.7500 | 0.7500 | 0.7500 |

### Per-Question Comparison & Ties/Losses

| ID | Type | GraphRAG Pass | Vector Pass | GraphRAG Fact Recall | Vector Fact Recall | Notes |
|---|---|---:|---:|---:|---:|---|
| Q01 | `single_hop` | True | True | 1.00 | 1.00 | Tie (both pass) |
| Q02 | `single_hop` | True | True | 1.00 | 1.00 | Tie (both pass) |
| Q03 | `single_hop` | True | True | 1.00 | 1.00 | Tie (both pass) |
| Q04 | `single_hop` | True | True | 0.50 | 0.50 | Tie (both pass) |
| Q05 | `single_hop` | True | True | 0.50 | 0.50 | Tie (both pass) |
| Q06 | `multi_hop` | True | False | 0.50 | 0.50 | GraphRAG wins (active contact / graph path) |
| Q07 | `multi_hop` | True | False | 0.50 | 0.00 | GraphRAG wins (active contact / graph path) |
| Q08 | `multi_hop` | False | False | 0.00 | 0.00 | Both fail |
| Q09 | `multi_hop` | True | False | 1.00 | 1.00 | GraphRAG wins (active contact / graph path) |
| Q10 | `multi_hop` | True | False | 1.00 | 1.00 | GraphRAG wins (active contact / graph path) |
| Q11 | `multi_hop` | True | False | 0.50 | 0.50 | GraphRAG wins (active contact / graph path) |
| Q12 | `multi_hop` | False | False | 0.00 | 0.00 | Both fail |
| Q13 | `unanswerable` | True | True | 1.00 | 1.00 | Tie (both pass) |
| Q14 | `unanswerable` | True | True | 1.00 | 1.00 | Tie (both pass) |
| Q15 | `unanswerable` | False | False | 0.00 | 0.00 | Both fail |
| Q16 | `unanswerable` | True | True | 1.00 | 1.00 | Tie (both pass) |

## 4. API Endpoint Latency (30 Timed Calls After Warmup)

| Endpoint | Runs | p50 (ms) | p95 (ms) |
|---|---:|---:|---:|
| `GET /employees/EMP-001/impact` | 30 | 39.79 | 163.41 |
| `GET /risk/EMP-001` | 30 | 38.96 | 44.57 |
| `POST /chat (graphrag)` | 30 | 37.65 | 50.17 |

## 5. Limitations
- **Synthetic Data**: Nexora Technologies (150 employees, 20 Markdown docs) was synthetically generated; real enterprise graphs contain noisier ownership boundaries and stale tickets.
- **Small Benchmark Size**: 16 RAG questions and 2 successor targets provide directional signal rather than statistical significance.
- **Heuristic Scoring Weights**: KRS and successor weights (`0.30/0.25/...`) are domain-informed heuristics rather than learned from historical attrition outcomes.
- **Embedding Fallback**: On Windows machines where OS Application Control blocks PyTorch DLLs, retrieval uses 384-d `HashingVectorizer` lexical projections rather than dense neural transformers, which reduces semantic paraphrase recall.
