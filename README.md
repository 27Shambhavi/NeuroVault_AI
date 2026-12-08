# NeuroVault AI – Enterprise Knowledge Continuity & Employee Dependency Intelligence System

NeuroVault AI models **Nexora Technologies** as a **Neo4j Knowledge Graph** so leadership, HR, and engineering teams can quantify departure risk, uncover single points of failure, recommend successors, orchestrate handovers, and query organizational memory through GraphRAG.

---

## Project Structure

```text
NeuroVault_AI/
├── backend/
│   ├── config.py          # Environment-driven Settings (.env)
│   └── database.py        # Parameterized Neo4j driver wrapper & CLI verifier
├── cypher/
│   ├── constraints.cypher # Uniqueness constraints & secondary indexes
│   ├── seed.cypher        # Reference showcase Cypher seed
│   └── queries.cypher     # Verification & graph exploration queries
├── datasets/
│   ├── generate_data.py   # Deterministic Faker dataset generator + ground truth
│   ├── load_neo4j.py      # Parameterized batch loader (UNWIND + MERGE)
│   ├── reset_db.py        # Safe database reset & reload CLI
│   └── ground_truth.json  # Planted scenarios for automated evaluation
├── tests/
│   └── test_phase1_data.py
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Setup (Prerequisites)

1. Copy `.env.example` to `.env` and fill in your local Neo4j credentials (`NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`) and `GEMINI_API_KEY`:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Install dependencies if needed:
   ```powershell
   python -m pip install -r requirements.txt
   ```

---

## Phase 1 – Database Schema & Synthetic Enterprise Data

### What You Learn in Phase 1
- **Graph Schema Design (`cypher/constraints.cypher`)**: Every entity (`Employee`, `Department`, `Project`, `Skill`, `Client`, `Document`, `System`, `Process`, `Incident`, `Decision`, `KnowledgeChunk`, `HandoverTask`) has a `UNIQUE` constraint on `id`. In Neo4j, uniqueness constraints automatically create backing range indexes so `MERGE` and `MATCH` stay fast as the graph grows.
- **Parameterized Cypher (`backend/database.py`, `datasets/load_neo4j.py`)**: All queries pass parameters via `$param` (such as `UNWIND $rows AS row`), preventing Cypher injection and allowing Neo4j to reuse compiled query execution plans.
- **No-Delete History Policy**: Departed employees (like `EMP-150`, *Ananya Verma*) keep their node and historical relationships (`WORKED_ON`, `AUTHORED`, `RESOLVED`, `OWNS_PROCESS`) with `status = "Departed"`.
- **Planted Scenarios (`datasets/generate_data.py` & `datasets/ground_truth.json`)**:
  - **Rajesh Sharma (`EMP-001`)**: 8 years experience, manages 12 critical projects (`PRJ-001`..`PRJ-012`), handles 5 clients (`CLI-001`..`CLI-005`), owns 6 payment processes (`PROC-001`..`PROC-006`) tied to core payment systems (`SYS-001`..`SYS-004`).
  - **Projects Without Backup Managers**: 12 projects (including `PRJ-001`..`PRJ-008` under Rajesh) have no active `BACKUP_FOR` manager.
  - **Single-Holder Skills**: 6 skills (`SKL-001`..`SKL-006`) are held by only one active employee (4 solely by Rajesh).
  - **Undocumented Processes**: 12 processes (`PROC-001`..`PROC-012`) lack `DOCUMENTED_IN` relationships.
  - **Overlapping Expertise**: `Priya Nair` (`EMP-002`) and `Vikram Patel` (`EMP-003`) share core payment/cloud skills with Rajesh to support realistic successor ranking.

### How to Run & Verify Phase 1

1. **Generate the synthetic dataset & ground truth**:
   ```powershell
   python -m datasets.generate_data
   ```
2. **Verify Neo4j connectivity and apply constraints**:
   ```powershell
   python -m backend.database --apply-constraints
   ```
3. **Load all 150 employees, 40 projects, and related entities into Neo4j**:
   ```powershell
   python -m datasets.load_neo4j
   ```
4. **Reset (and optionally reload) the Neo4j database anytime**:
   ```powershell
   python -m datasets.reset_db --reload
   ```
5. **Run Phase 1 tests**:
   ```powershell
   pytest tests/test_phase1_data.py -v
   ```
6. **Inspect Rajesh Sharma's graph in Neo4j Browser**:
   Run queries from `cypher/queries.cypher`, such as:
   ```cypher
   MATCH (e:Employee {id: "EMP-001"})-[r]-(neighbor)
   RETURN e, r, neighbor
   LIMIT 150;
   ```

---

## Phase 2 – Exit Impact Simulator

### What You Learn in Phase 2
- **Driver-Level Read-Only Guarantee (`backend/database.py`)**: `Neo4jDatabase.run_query` opens every session with `default_access_mode=READ_ACCESS` and runs inside `session.execute_read(...)`. That makes any accidental write inside `GET /employees/{id}/impact` or `POST /simulate-exit/{id}` impossible at the Neo4j driver/transaction layer.
- **Exact Single Point of Failure (SPOF) Rules (`backend/services/impact_analyzer.py`)**:
  - **Project SPOF**: Employee `MANAGES` the project AND no other `Active` employee has `[:MANAGES]` or `[:BACKUP_FOR]` on that project.
  - **Client SPOF**: Employee `HANDLES` the client AND no other `Active` employee has `[:HANDLES]` on that client (`BACKUP_FOR` is not used on `Client` in our schema).
  - **System SPOF**: System is depended on (`[:DEPENDS_ON]`) by a `Process` the employee owns or a `Project` the employee manages/worked on, AND no other `Active` employee has `[:BACKUP_FOR]` directly on that `System`. *Why this rule?* Direct `[:BACKUP_FOR]->(System)` models explicit operational/production backup ownership rather than assuming indirect project contributors hold production access.
  - **Process SPOF**: Employee `OWNS_PROCESS` AND no other `Active` employee has `[:OWNS_PROCESS]` or `[:BACKUP_FOR]` on that process.
  - **Unique Skill SPOF**: Employee `HAS_SKILL` AND no other `Active` employee has `[:HAS_SKILL]` on that skill.
  - **Departed Exclusion**: Every backup/co-owner check enforces `other.status = "Active"`, so `Departed` colleagues (like `EMP-150`) never mask a SPOF.

### Phase 2 Endpoints
- `GET /employees` — List employees (optional `status`, `department_id`, `search`, `limit`, `offset`)
- `GET /employees/{id}` — Full employee profile, skills, and responsibility counts
- `GET /employees/{id}/impact` — Directly affected projects, clients, systems, processes, unique skills, and SPOFs ordered by criticality
- `POST /simulate-exit/{id}` — Read-only departure simulation (`data_mutated: false`)

### How to Run & Verify Phase 2
1. **Start the FastAPI server**:
   ```powershell
   python -m uvicorn backend.main:app --reload --port 8000
   ```
2. **Open interactive Swagger UI or test with curl/browser**:
   - Swagger UI: `http://127.0.0.1:8000/docs`
   - Health check: `http://127.0.0.1:8000/health`
   - Rajesh impact: `http://127.0.0.1:8000/employees/EMP-001/impact`
   - Simulate exit: `POST http://127.0.0.1:8000/simulate-exit/EMP-001`
3. **Run Phase 2 tests**:
   ```powershell
   python -m pytest tests/test_phase2_impact.py -v
   ```

---

## Phase 3 – Risk Scoring & Successor Recommendation

### Knowledge Risk Score (KRS) Formula (`backend/services/risk_engine.py`)
All weights and thresholds live in `backend/config.py` (weights sum to `1.0`):

$$\text{KRS} = 0.30 \cdot \text{Dependency} + 0.25 \cdot \text{UniqueKnowledge} + 0.20 \cdot \text{BackupShortage} + 0.15 \cdot \text{DocumentationGaps} + 0.10 \cdot \text{TransferDeficit}$$

Each factor is normalized to `0–100`:
- **Dependency (0.30)**: Combines the criticality-weighted share of SPOF assets (`spof_criticality / total_criticality`) across managed projects, owned processes, connected systems, and handled clients with total SPOF criticality load (`min(1.0, spof_criticality / 100.0)`), averaged `50/50`.
- **UniqueKnowledge (0.25)**: Combines how many single-holder skills the employee holds (`min(1.0, unique_skills / 4.0)`, weighted `60%`) with the share of their skill profile that is unique (`unique_skills / total_skills`, weighted `40%`).
- **BackupShortage (0.20)**: Percentage of the employee's owned/managed projects, processes, systems, and clients that lack an `Active` backup or co-owner.
- **DocumentationGaps (0.15)**: Undocumented share across owned processes and managed projects (`70%` undocumented process ratio + `30%` undocumented managed project ratio when both exist).
- **TransferDeficit (0.10)**: `100 - transfer_readiness`, where `transfer_readiness` combines backup coverage on managed projects & owned processes (`50%`), active mentees (`30%`, benchmark `3`), and authored documents (`20%`, benchmark `5`).
- **Risk Levels** (configurable in `backend/config.py`): `Critical` (`>= 75`), `High` (`>= 50`), `Medium` (`>= 25`), `Low` (`< 25`).

### Successor Score Formula (`backend/services/successor_engine.py`)
Only `Active` employees (`c.id <> target.id AND c.status = "Active"`) are eligible; `Departed` employees are never recommended. Weights sum to `1.0`:

- **Skill Similarity (0.35)**: Proficiency-weighted match across the target employee's skills (`sum(min(cand_prof, target_prof) / target_prof) / len(target_skills) * 100`).
- **Project Experience (0.25)**: `75%` overlap on the target employee's projects (`MANAGES`/`WORKED_ON`/`BACKUP_FOR`) + `25%` overall project participation volume.
- **Domain Knowledge (0.15)**: Same department (`45` pts) + shared handled clients (`25` pts) + shared processes/backed systems (`30` pts).
- **Experience Level (0.10)**: `min(100, 100 * candidate.experience / target.experience)`.
- **Availability (0.10)**: Candidate's `availability` score (`0–100`).
- **Transfer Readiness (0.05)**: Already mentored by target (`60` pts) + already acting as backup/co-worker on target's projects, processes, or systems (`40` pts).

### Phase 3 Endpoints & How to Run
- `GET /risk/{employee_id}`
- `GET /successors/{employee_id}?k=5`

```powershell
python -m uvicorn backend.main:app --reload --port 8000
python -m pytest tests/test_phase3_risk_successors.py -v
```

---

## Phase 4 – Document Ingestion & GraphRAG

### Chunking & Embedding Choices
- **Chunking (`backend/ingestion/document_parser.py`)**: `chunk_size = 500` characters, `chunk_overlap = 100` characters (20%), snapping to `\n\n`, `\n`, or `. ` boundaries in the second half of each window. Technical runbooks and SOPs are made of compact ~350–600 char procedural steps; 500 chars keeps each step focused for vector search while 100-char overlap preserves context across section breaks.
- **Idempotent Storage (`backend/ingestion/ingest_pipeline.py`)**: Deterministic IDs (`DOC-001-CHK-000`) + `MERGE (kc:KnowledgeChunk {id: row.chunk_id})` + cleanup of stale higher-index chunks ensure re-running ingestion never creates duplicates.
- **Embeddings (`backend/ingestion/embedding_generator.py`)**: Uses 384-dimensional cosine-normalized vectors (`all-MiniLM-L6-v2` via `sentence-transformers` when available; automatically falls back to a 384-d `HashingVectorizer` when OS Application Control blocks PyTorch native DLLs).
- **Gemini Entity Extraction (`backend/ingestion/entity_extractor.py`)**: Wraps document text in `<UNTRUSTED_DOCUMENT_DATA>` tags (prompt-injection protection), validates JSON via Pydantic, caches by `(doc_id, sha256)` on disk, caps `max_docs` with delay/backoff for free-tier limits, and uses `ON CREATE SET ... source = "llm_extracted"` so Phase 1 nodes/relationships are never overwritten.

### GraphRAG vs Vector-Only Baseline (`backend/services/graphrag_service.py`)
- **`mode = "graphrag"`**: Uses `neo4j-graphrag` `VectorCypherRetriever` to retrieve top-$K$ `KnowledgeChunk` nodes and traverse `(Document)<-[:AUTHORED]-(Employee)`, `(System|Process|Project)-[:DOCUMENTED_IN]->(Document)`, connected `Incident`s, and `Active` owners/backups/resolvers (never `Departed` staff).
- **`mode = "vector"`**: Plain vector baseline using `neo4j-graphrag` `VectorRetriever` on `KnowledgeChunk` embeddings without graph traversal.
- **Grounded No-Answer Policy**: Returns `"Not enough information in the available records"` whenever similarity or keyword support is insufficient.

### How to Run Phase 4
```powershell
python -m datasets.generate_docs
python -m backend.ingestion.ingest_pipeline
python -m uvicorn backend.main:app --reload --port 8000
python -m pytest tests/test_phase4_graphrag.py -v
```

---

## Phase 5 – Agentic Handover Workflow

### Architecture & State Machine (`backend/agents/`)
Uses **LangGraph (`StateGraph`)** (`backend/agents/handover_agent.py`) orchestrated with `knowledge_agent.py` and `validation_agent.py`:

```text
INITIATED ──▶ ANALYZED ──▶ PLAN_READY ──▶ APPROVED ──▶ VALIDATING ──▶ COMPLETED
                                 │            │            │
                                 └────────────┴────────────┴──▶ REJECTED
```

- **Reuse of Phase 2 & 3**: `knowledge_agent.py` calls `analyze_employee_impact` and `recommend_successors` directly.
- **No-Notice Departure (`status == "Departed"`)**: Skips live responsibility transfer and builds a `recovery_bundle` (authored documents, resolved incidents, collaborating colleagues, undocumented processes).
- **Gemini Wording Guardrails**: Gemini only writes checklist wording and training suggestions; document titles are wrapped in `<UNTRUSTED_DOCUMENT_DATA>` tags, with deterministic template fallback.
- **Human Approval & Atomic Completion (`validation_agent.py`)**: Nothing in the original graph mutates before `/complete`. On `/complete` (only allowed after `/approve` and successor `/validate`), a single `session.execute_write` transaction idempotently creates `MANAGES`, `OWNS_PROCESS`, `BACKUP_FOR`, and `HANDLES` edges tagged `source = "handover"` and sets the departing employee's `status = "Departed"`.

### Phase 5 Endpoints
- `POST /handover/initiate`
- `GET /handover/{case_id}`
- `POST /handover/{case_id}/approve`
- `POST /handover/{case_id}/reject`
- `POST /handover/{case_id}/validate`
- `POST /handover/{case_id}/complete`




