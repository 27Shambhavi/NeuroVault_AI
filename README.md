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
