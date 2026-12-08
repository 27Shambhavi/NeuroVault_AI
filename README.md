# NeuroVault AI – Enterprise Knowledge Continuity & Employee Dependency Intelligence System

**NeuroVault AI** addresses **organizational knowledge loss**: when senior engineers or domain specialists leave, enterprises often discover too late which critical systems, client accounts, undocumented operational procedures, and single-holder skills are exposed. Instead of a plain document chatbot, NeuroVault AI models **Nexora Technologies** as a **Neo4j Knowledge Graph** paired with risk scoring, successor recommendation, GraphRAG Q&A, LangGraph-orchestrated handovers, and role-based governance.

---

## Architecture

```mermaid
flowchart LR
    UI["Streamlit Dashboard\n(frontend/app.py & 5 pages)"] -->|"HTTP + JWT Bearer"| API["FastAPI Backend\n(backend/main.py)"]
    API -->|"RBAC & PBKDF2 Auth"| AUTH["Auth & Immutable Audit\n(auth_service, audit_service)"]
    API -->|"Read-Only Cypher"| IMP["Impact, Risk & Successors\n(impact_analyzer, risk_engine, successor_engine)"]
    API -->|"Vector + Graph Traversal"| RAG["GraphRAG & Vector Baseline\n(neo4j-graphrag + graphrag_service)"]
    API -->|"LangGraph StateGraph"| HO["Handover Agents\n(knowledge, handover, validation)"]
    IMP --> DB[("Neo4j Knowledge Graph\n& Vector Index")]
    RAG --> DB
    HO --> DB
    AUTH --> DB
    RAG -->|"Optional Synthesis"| GEM["Google Gemini API\n(google-genai)"]
    HO -->|"Wording Only (Fallback Safe)"| GEM
```

---

## Graph Schema

- **Core Nodes**: `Employee(id, name, role, experience, status, availability)`, `Department(id, name)`, `Project(id, name, criticality)`, `Skill(id, name, category)`, `Client(id, name, industry, tier)`, `Document(id, title, doc_type, created_at, file_path)`, `System(id, name, criticality, environment)`, `Process(id, name, criticality, documented)`, `Incident(id, title, severity, resolved_at)`, `Decision(id, title, date, rationale)`, `KnowledgeChunk(id, text, chunk_index, embedding)`, `HandoverTask(id, title, status, priority, due_date)`.
- **Workflow & Governance Nodes**: `HandoverCase`, `UserAccount`, `AuditLog`.
- **Core Relationships**: `HAS_SKILL{proficiency, experience_years}`, `WORKS_IN`, `MANAGES`, `WORKED_ON`, `MENTORS`, `HANDLES`, `AUTHORED`, `RESOLVED`, `OWNS_PROCESS`, `BACKUP_FOR`, `REQUIRES`, `DEPENDS_ON`, `SERVES`, `DOCUMENTED_IN`, `HAS_CHUNK`, `AFFECTS`.
- **Provenance Tags**: Gemini-extracted entities/edges are tagged `source = "llm_extracted"` + `source_doc_id`; completed handover edges are tagged `source = "handover"` + `case_id`.

---

## Features by Phase

- **Phase 1 – Database & Synthetic Data**: Neo4j constraints/indexes ([cypher/constraints.cypher](cypher/constraints.cypher)), deterministic Faker generator for **Nexora Technologies** (150 employees, 8 departments, 40 projects, 25 clients, 80 skills, 300 documents, 30 systems, 200 incidents, 60 processes, 100 decisions), planted risks (`EMP-001` Rajesh Sharma, `EMP-150` Ananya Verma Departed, SPOFs, undocumented processes), and [datasets/ground_truth.json](datasets/ground_truth.json).
- **Phase 2 – Exit Impact Simulator**: Read-only (`READ_ACCESS` + `execute_read`) impact & SPOF analyzer (`backend/services/impact_analyzer.py`) with `Departed` backup exclusion and `/simulate-exit/{id}`.
- **Phase 3 – Risk Scoring & Successor Recommendation**: Configurable Knowledge Risk Score (`risk_engine.py`) and 6-factor active-only successor ranking (`successor_engine.py`).
- **Phase 4 – Document Ingestion & GraphRAG**: 20 synthetic Markdown runbooks/SOPs/postmortems (`datasets/generate_docs.py`), idempotent 500/100 chunking + 384-d Neo4j vector index (`ingest_pipeline.py`), safe Gemini entity extraction with disk caching & `<UNTRUSTED_DOCUMENT_DATA>` injection guard, and `neo4j-graphrag` `VectorCypherRetriever` vs `VectorRetriever` (`POST /chat`).
- **Phase 5 – Agentic Handover Workflow**: LangGraph `StateGraph` (`INITIATED -> ANALYZED -> PLAN_READY -> APPROVED/REJECTED -> VALIDATING -> COMPLETED`), no-notice `Departed` recovery mode, per-responsibility human approval, successor checklist validation, and atomic single-transaction ownership transfer.
- **Phase 6 – Auth, Audit, Evaluation & Dashboard**: JWT + PBKDF2-HMAC-SHA256 RBAC (`HR`, `Manager`, `Employee`), append-only `:AuditLog`, read-only evaluation suite (`evaluation/run_eval.py`), and 5-page Streamlit dashboard (`frontend/`).

---

## Scoring Formulas

### Knowledge Risk Score (KRS)
$$\text{KRS} = 0.30 \cdot \text{Dependency} + 0.25 \cdot \text{UniqueKnowledge} + 0.20 \cdot \text{BackupShortage} + 0.15 \cdot \text{DocumentationGaps} + 0.10 \cdot \text{TransferDeficit}$$
- **Risk Thresholds** (`backend/config.py`): `Critical` ($\ge 75$), `High` ($\ge 50$), `Medium` ($\ge 25$), `Low` ($< 25$).

### Successor Score (`Active`, non-target employees only)
$$\text{Score} = 0.35 \cdot \text{SkillSim} + 0.25 \cdot \text{ProjectExp} + 0.15 \cdot \text{Domain} + 0.10 \cdot \text{ExpLevel} + 0.10 \cdot \text{Availability} + 0.05 \cdot \text{TransferReady}$$

---

## API Endpoints & Required Roles

| Method & Path | Purpose | Required Role |
|---|---|---|
| `GET /health` | API & Neo4j connectivity status | Public |
| `POST /auth/login` | Issue JWT Bearer token | Public |
| `GET /auth/me` | Current user claims | `HR`, `Manager`, `Employee` |
| `GET /audit` | Read immutable audit logs | `HR` |
| `GET /analytics/resilience` | Org/department resilience KPIs & risk | `HR`, `Manager` (dept-scoped) |
| `GET /graph/nodes` | Selectable nodes for Graph Explorer | `HR`, `Manager` (dept-scoped) |
| `GET /graph/neighborhood/{node_id}` | Bounded 1-hop subgraph | `HR`, `Manager` (dept-scoped) |
| `GET /employees` | List employees | `HR`, `Manager` (dept-scoped) |
| `GET /employees/{id}` | Employee profile & skill counts | `HR`, `Manager` (dept-scoped) |
| `GET /employees/{id}/impact` | Exit impact & SPOF breakdown | `HR`, `Manager` (dept-scoped) |
| `POST /simulate-exit/{id}` | Read-only exit simulation | `HR`, `Manager` (dept-scoped) |
| `GET /risk/{employee_id}` | KRS score & factor breakdown | `HR`, `Manager` (dept-scoped) |
| `GET /successors/{employee_id}?k=5` | Top-K active successors | `HR`, `Manager` (dept-scoped) |
| `POST /chat` | GraphRAG or Vector RAG Q&A | `HR`, `Manager`, `Employee` |
| `GET /handover` | List handover cases | `HR`, `Manager` (dept-scoped) |
| `POST /handover/initiate` | Start LangGraph handover plan | `HR` |
| `GET /handover/{case_id}` | View case & tasks | `HR`, `Manager` (dept-scoped) |
| `POST /handover/{case_id}/approve` | Approve per responsibility | `HR`, `Manager` (dept-scoped) |
| `POST /handover/{case_id}/reject` | Reject handover plan | `HR`, `Manager` (dept-scoped) |
| `POST /handover/{case_id}/validate` | Successor checklist validation | `HR`, `Manager` (dept-scoped) |
| `POST /handover/{case_id}/complete` | Atomic ownership transfer & `Departed` | `HR` |

---

## Fresh-Clone Setup & How to Run Each Part

> **Windows Note:** On this machine, standalone `.exe` shims (`uvicorn.exe`, `pytest.exe`, `pip.exe`) are blocked by Application Control policy; run all tools via `python -m ...`.

1. **Create & activate virtual environment (Python 3.10+)**:
   ```powershell
   python --version
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```
2. **Configure environment variables**:
   ```powershell
   Copy-Item .env.example .env
   ```
   Fill `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, `NEO4J_DATABASE`, `JWT_SECRET`, and (optionally) `GEMINI_API_KEY` in `.env`.
3. **Start local Neo4j**, then apply constraints and load Nexora Technologies:
   ```powershell
   python -m backend.database --apply-constraints
   python -m datasets.generate_data
   python -m datasets.load_neo4j
   ```
4. **Generate & ingest synthetic Markdown documents into the vector index**:
   ```powershell
   python -m datasets.generate_docs
   python -m backend.ingestion.ingest_pipeline
   ```
5. **Seed demo RBAC users** (prints one-time random passwords unless `DEMO_HR_PASSWORD` / `DEMO_MANAGER_PASSWORD` / `DEMO_EMPLOYEE_PASSWORD` are set):
   ```powershell
   python -m backend.services.auth_service --seed
   ```
6. **Start FastAPI backend** (Terminal 1):
   ```powershell
   python -m uvicorn backend.main:app --reload --port 8000
   ```
7. **Start Streamlit dashboard** (Terminal 2):
   ```powershell
   python -m streamlit run frontend/app.py
   ```
8. **Run tests & read-only evaluation**:
   ```powershell
   python -m pytest -v
   python -m evaluation.run_eval
   ```

> **Warning – Handover Completion Mutates the Graph:** Completing a handover case via `POST /handover/{case_id}/complete` (or the Handover Manager UI) writes new ownership relationships (`source="handover"`) and sets the departing employee's `status = "Departed"`. To restore the clean baseline dataset:
> ```powershell
> python -m datasets.reset_db --reload
> python -m backend.ingestion.ingest_pipeline
> python -m backend.services.auth_service --seed
> ```

---

## Evaluation Summary (from `evaluation/results.md`, 2026-12-08)

- **Exit Impact (`EMP-001` vs `datasets/ground_truth.json`)**:
  - Managed Projects: `TP=12, FP=0, FN=0, F1=1.0000`
  - SPOF Projects (No Backup): `TP=8, FP=0, FN=0, F1=1.0000`
  - Handled Clients: `TP=5, FP=0, FN=0, F1=1.0000`
  - SPOF Clients: `TP=3, FP=0, FN=0, F1=1.0000`
  - Owned Processes: `TP=6, FP=0, FN=0, F1=1.0000`
  - Undocumented Owned Processes: `TP=4, FP=0, FN=0, F1=1.0000`
  - Unique Single-Holder Skills: `TP=4, FP=0, FN=0, F1=1.0000`
- **Successor Ranking (`evaluation/successor_relevance.json`)**:
  - `EMP-001` (Rajesh Sharma): `P@1=1.0000, P@3=0.6667, P@5=0.4000, NDCG@1=1.0000, NDCG@3=0.9468, NDCG@5=0.9053`
  - `EMP-002` (Priya Nair): `P@1=1.0000, P@3=0.6667, P@5=0.4000, NDCG@1=1.0000, NDCG@3=0.9468, NDCG@5=0.9053`
- **GraphRAG vs Plain Vector RAG (`top_k=4`, 16 questions, offline extractive synthesis)**:
  - `graphrag`: Overall `0.8125` (13/16), `single_hop` `1.0000` (5/5), `multi_hop` `0.7143` (5/7), `unanswerable` refusal `0.7500` (3/4), Citation Accuracy `0.9375`
  - `vector`: Overall `0.5000` (8/16), `single_hop` `1.0000` (5/5), `multi_hop` `0.0000` (0/7), `unanswerable` refusal `0.7500` (3/4), Citation Accuracy `0.9375`
- **API Latency (30 timed calls after 3 warmup calls, local Neo4j)**:
  - `GET /employees/EMP-001/impact`: `p50=39.79 ms`, `p95=163.41 ms`
  - `GET /risk/EMP-001`: `p50=38.96 ms`, `p95=44.57 ms`
  - `POST /chat (graphrag)`: `p50=37.65 ms`, `p95=50.17 ms`

See [evaluation/results.md](evaluation/results.md) for the full per-question breakdown including ties and failures (`Q08`, `Q12`, `Q15`).

---

## Limitations
- **Synthetic Data**: Nexora Technologies (150 employees, 20 Markdown documents) was synthetically generated; real enterprise graphs have noisier ownership and stale records.
- **Heuristic Scoring Weights**: KRS and successor weights are domain-informed heuristics, not calibrated on historical attrition outcomes.
- **Small Question Set**: 16 RAG benchmark questions and 2 successor targets provide directional signal rather than statistical significance.
- **Free-Tier LLM & Windows DLL Constraints**: Gemini extraction is rate-limited/capped (`extraction_max_docs=6`). On Windows machines where OS Application Control blocks PyTorch/optree native DLLs (`_C`), `EmbeddingGenerator` automatically falls back from `sentence-transformers` to a 384-d `HashingVectorizer`, lowering semantic paraphrase recall.

---

## Privacy & Security
- **Synthetic Data Only**: Zero real employee PII or proprietary enterprise data is stored.
- **Secrets in `.env`**: `NEO4J_PASSWORD`, `GEMINI_API_KEY`, and `JWT_SECRET` are loaded strictly from `.env` (`.env` is gitignored and untracked). Demo user passwords are read from env vars or generated once at seed time.
- **RBAC & Immutable Audit Log**: FastAPI enforces JWT expiry and role/department checks (`HR`, `Manager`, `Employee`) and appends `:AuditLog` events with no edit/delete API endpoints.
- **Read-Only Simulation & Human Gate**: Exit simulation uses Neo4j `READ_ACCESS` transactions (`execute_read`). Graph ownership updates occur only after explicit human approval and successor validation. Document text is isolated in `<UNTRUSTED_DOCUMENT_DATA>` tags to defend against prompt injection.

---

## Screenshots
> **TODO:** No screenshots exist in `docs/screenshots/` yet. Once captured from the running Streamlit app, place them in `docs/screenshots/` and reference them here (for example: `docs/screenshots/org_resilience.png`, `docs/screenshots/exit_simulator.png`, `docs/screenshots/graph_explorer.png`, `docs/screenshots/knowledge_assistant.png`, `docs/screenshots/handover_manager.png`).

---

## License
This project is licensed under the [MIT License](LICENSE).
