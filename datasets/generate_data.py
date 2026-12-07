"""Generate the synthetic enterprise dataset for "Nexora Technologies".

Produces deterministic, reproducible JSON files under `datasets/data/` and
saves `datasets/ground_truth.json` documenting all deliberately planted
knowledge-continuity risks for evaluation in later phases.

Entity counts (exact):
- 150 Employees (149 Active, 1 Departed)
-   8 Departments
-  40 Projects
-  25 Clients
-  80 Skills
- 300 Documents
-  30 Systems
- 200 Incidents
-  60 Processes
- 100 Decisions
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from faker import Faker

DATA_DIR = Path(__file__).resolve().parent / "data"
GROUND_TRUTH_PATH = Path(__file__).resolve().parent / "ground_truth.json"

SEED = 42


def _slug(index: int, prefix: str) -> str:
    return f"{prefix}-{index:03d}"


def generate_dataset(output_dir: Path = DATA_DIR, seed: int = SEED) -> dict[str, Any]:
    """Generate Nexora Technologies synthetic graph data and ground truth."""
    rng = random.Random(seed)
    fake = Faker("en_IN")
    fake.seed_instance(seed)

    output_dir.mkdir(parents=True, exist_ok=True)

    # -------------------------------------------------------------------------
    # 1. Departments (8)
    # -------------------------------------------------------------------------
    department_names = [
        "Payments & Core Banking",
        "Cloud & Platform Infrastructure",
        "Data & AI Engineering",
        "Enterprise Security & Compliance",
        "Client Delivery & Solutions",
        "Core Product Engineering",
        "Site Reliability Engineering",
        "QA & Release Automation",
    ]
    departments = [
        {"id": _slug(i + 1, "DEPT"), "name": name}
        for i, name in enumerate(department_names)
    ]

    # -------------------------------------------------------------------------
    # 2. Skills (80) - mix of common, domain, and planted single-holder skills
    # -------------------------------------------------------------------------
    unique_skills_planted = [
        # 4 held ONLY by Rajesh Sharma
        ("SKL-001", "ISO-8583 Payment Protocol", "Payments", "EMP-001"),
        ("SKL-002", "HSM Key Ceremony Management", "Security", "EMP-001"),
        ("SKL-003", "NPCI UPI Switch Reconciliation", "Payments", "EMP-001"),
        ("SKL-004", "Legacy COBOL Settlement Bridge", "Payments", "EMP-001"),
        # 2 held ONLY by other single specialists
        ("SKL-005", "SAP Treasury SWIFT Adapter", "Enterprise", "EMP-010"),
        ("SKL-006", "Zero-Downtime Cassandra Shard Split", "Data", "EMP-011"),
    ]

    core_skill_catalog = [
        ("Python", "Backend"), ("FastAPI", "Backend"), ("Java", "Backend"),
        ("Spring Boot", "Backend"), ("Go", "Backend"), ("Node.js", "Backend"),
        ("TypeScript", "Frontend"), ("React", "Frontend"), ("PostgreSQL", "Data"),
        ("Redis", "Data"), ("Apache Kafka", "Streaming"), ("Neo4j", "Data"),
        ("Kubernetes", "Cloud"), ("Docker", "Cloud"), ("Terraform", "Cloud"),
        ("AWS Architecture", "Cloud"), ("GCP BigQuery", "Data"), ("CI/CD Pipelines", "DevOps"),
        ("Payment Gateway Architecture", "Payments"), ("PCI-DSS Compliance", "Security"),
        ("OAuth2 & OIDC", "Security"), ("Fraud Scoring Models", "AI/ML"),
        ("PyTorch", "AI/ML"), ("GraphRAG Systems", "AI/ML"), ("Prompt Engineering", "AI/ML"),
        ("Prometheus & Grafana", "SRE"), ("OpenTelemetry", "SRE"), ("Incident Triage", "SRE"),
        ("Load Testing (k6)", "QA"), ("Playwright Automation", "QA"),
        ("API Security Testing", "Security"), ("Microservices Design", "Architecture"),
        ("Event-Driven Architecture", "Architecture"), ("gRPC", "Backend"),
        ("GraphQL", "Backend"), ("Snowflake", "Data"), ("dbt", "Data"),
        ("Apache Airflow", "Data"), ("Spark Streaming", "Data"), ("Elasticsearch", "Data"),
        ("HashiCorp Vault", "Security"), ("TLS/PKI Infrastructure", "Security"),
        ("SOC2 Auditing", "Security"), ("ISO-27001 Controls", "Security"),
        ("Settlement Batch Processing", "Payments"), ("Card Tokenization", "Payments"),
        ("3DS2 Authentication", "Payments"), ("Chargeback Dispute Workflows", "Payments"),
        ("ACH & Wire Clearing", "Payments"), ("FX Rate Engine", "Payments"),
        ("Ledger Double-Entry Accounting", "Payments"), ("Webhook Reliability", "Backend"),
        ("Rate Limiting & API Gateway", "Architecture"), ("Service Mesh (Istio)", "Cloud"),
        ("Helm Charts", "Cloud"), ("Linux Kernel Tuning", "SRE"),
        ("Disaster Recovery Drills", "SRE"), ("Chaos Engineering", "SRE"),
        ("SQL Performance Tuning", "Data"), ("Database Replication", "Data"),
        ("Client Technical Advisory", "Delivery"), ("SLA Governance", "Delivery"),
        ("Solution Architecture", "Architecture"), ("Technical Documentation", "Delivery"),
        ("Release Management", "DevOps"), ("FinOps Cost Optimization", "Cloud"),
        ("Mobile SDK Integration", "Frontend"), ("Android Kotlin", "Frontend"),
        ("iOS Swift", "Frontend"), ("Contract Testing (Pact)", "QA"),
        ("Selenium Grid", "QA"), ("Threat Modeling", "Security"),
        ("SIEM Correlation", "Security"), ("RBAC Policy Design", "Security"),
    ]
    skills: list[dict[str, Any]] = []
    for sid, sname, cat, _ in unique_skills_planted:
        skills.append({"id": sid, "name": sname, "category": cat})
    for idx, (sname, cat) in enumerate(core_skill_catalog, start=len(unique_skills_planted) + 1):
        skills.append({"id": _slug(idx, "SKL"), "name": sname, "category": cat})
    assert len(skills) == 80, f"Expected 80 skills, got {len(skills)}"

    # -------------------------------------------------------------------------
    # 3. Employees (150) - including Rajesh Sharma, successors, & departed emp
    # -------------------------------------------------------------------------
    roles_by_dept = {
        "DEPT-001": ["Payment Systems Engineer", "Staff Payment Architect", "Settlement Engineer"],
        "DEPT-002": ["Cloud Infrastructure Engineer", "Platform Architect", "Kubernetes Engineer"],
        "DEPT-003": ["Data Engineer", "Senior ML Engineer", "Analytics Architect"],
        "DEPT-004": ["Security Engineer", "Compliance Lead", "AppSec Specialist"],
        "DEPT-005": ["Solutions Architect", "Technical Account Manager", "Delivery Lead"],
        "DEPT-006": ["Backend Engineer", "Frontend Engineer", "Senior Software Engineer"],
        "DEPT-007": ["Site Reliability Engineer", "Observability Lead", "Production Engineer"],
        "DEPT-008": ["SDET", "QA Automation Lead", "Release Engineer"],
    }

    employees: list[dict[str, Any]] = [
        {
            "id": "EMP-001",
            "name": "Rajesh Sharma",
            "role": "Principal Payment Architect",
            "experience": 8,
            "status": "Active",
            "availability": 20,
            "department_id": "DEPT-001",
            "email": "rajesh.sharma@nexora.tech",
        },
        # Planted overlapping-expertise successor candidates
        {
            "id": "EMP-002",
            "name": "Priya Nair",
            "role": "Staff Payment Architect",
            "experience": 7,
            "status": "Active",
            "availability": 75,
            "department_id": "DEPT-001",
            "email": "priya.nair@nexora.tech",
        },
        {
            "id": "EMP-003",
            "name": "Vikram Patel",
            "role": "Senior Payment Systems Engineer",
            "experience": 6,
            "status": "Active",
            "availability": 80,
            "department_id": "DEPT-001",
            "email": "vikram.patel@nexora.tech",
        },
        {
            "id": "EMP-004",
            "name": "Meera Krishnan",
            "role": "Principal Cloud Architect",
            "experience": 9,
            "status": "Active",
            "availability": 65,
            "department_id": "DEPT-002",
            "email": "meera.krishnan@nexora.tech",
        },
        {
            "id": "EMP-005",
            "name": "Arjun Deshmukh",
            "role": "Lead Security Engineer",
            "experience": 7,
            "status": "Active",
            "availability": 70,
            "department_id": "DEPT-004",
            "email": "arjun.deshmukh@nexora.tech",
        },
    ]

    used_names = {e["name"] for e in employees}
    for i in range(6, 150):
        dept = departments[(i - 1) % len(departments)]
        dept_id = dept["id"]
        role = rng.choice(roles_by_dept[dept_id])
        name = fake.name()
        while name in used_names:
            name = fake.name()
        used_names.add(name)
        slug_name = name.lower().replace(" ", ".").replace("'", "")
        employees.append(
            {
                "id": _slug(i, "EMP"),
                "name": name,
                "role": role,
                "experience": rng.randint(1, 14),
                "status": "Active",
                "availability": rng.randint(35, 95),
                "department_id": dept_id,
                "email": f"{slug_name}.{i}@nexora.tech",
            }
        )

    # Planted already-departed employee (EMP-150)
    employees.append(
        {
            "id": "EMP-150",
            "name": "Ananya Verma",
            "role": "Staff Data Engineer",
            "experience": 6,
            "status": "Departed",
            "availability": 0,
            "department_id": "DEPT-003",
            "email": "ananya.verma@nexora.tech",
        }
    )
    assert len(employees) == 150, f"Expected 150 employees, got {len(employees)}"

    # -------------------------------------------------------------------------
    # 4. Clients (25) - first 5 handled by Rajesh Sharma
    # -------------------------------------------------------------------------
    planted_clients = [
        ("CLI-001", "FinPay India Ltd", "Fintech", "Enterprise"),
        ("CLI-002", "Apex Merchant Bank", "Banking", "Enterprise"),
        ("CLI-003", "QuickCart Retail", "E-Commerce", "Enterprise"),
        ("CLI-004", "MetroRail Transit Corp", "Public Sector", "Strategic"),
        ("CLI-005", "GlobalRemit FX", "Cross-Border Payments", "Enterprise"),
    ]
    industries = ["Fintech", "Banking", "Insurance", "Retail", "Healthcare", "Logistics", "SaaS"]
    tiers = ["Enterprise", "Strategic", "Mid-Market"]
    clients = [
        {"id": cid, "name": cname, "industry": ind, "tier": tier}
        for cid, cname, ind, tier in planted_clients
    ]
    for i in range(6, 26):
        clients.append(
            {
                "id": _slug(i, "CLI"),
                "name": fake.company(),
                "industry": rng.choice(industries),
                "tier": rng.choice(tiers),
            }
        )
    assert len(clients) == 25

    # -------------------------------------------------------------------------
    # 5. Systems (30) - SYS-001..SYS-004 are Rajesh's payment infrastructure
    # -------------------------------------------------------------------------
    planted_systems = [
        ("SYS-001", "Core Payment Gateway", 10, "Production", "Payments"),
        ("SYS-002", "UPI Settlement Engine", 10, "Production", "Payments"),
        ("SYS-003", "PCI-DSS Token Vault", 9, "Production", "Security"),
        ("SYS-004", "Fraud & Chargeback Pipeline", 9, "Production", "Payments"),
        ("SYS-005", "Merchant Onboarding Portal", 8, "Production", "Payments"),
        ("SYS-006", "Enterprise Ledger Core", 9, "Production", "Finance"),
    ]
    system_templates = [
        "Identity SSO Broker", "Notification Dispatch Bus", "Kafka Event Backbone",
        "Customer Analytics Warehouse", "Feature Store API", "Audit Log Vault",
        "Kubernetes Ingress Mesh", "API Rate Limiter", "Webhook Delivery Worker",
        "Document Search Index", "Billing & Invoicing Engine", "FX Quote Service",
        "KYC Verification Hub", "Sandbox Test Simulator", "Partner SFTP Gateway",
        "Telemetry Collector", "Alerting Escalation Router", "Release Artifact Registry",
        "Secrets KMS Service", "Compliance Evidence Portal", "Mobile BFF Gateway",
        "Batch Scheduler Grid", "Dispute Evidence Store", "Report Export Worker",
    ]
    systems = [
        {
            "id": sid,
            "name": name,
            "criticality": crit,
            "environment": env,
            "category": cat,
        }
        for sid, name, crit, env, cat in planted_systems
    ]
    for idx, sname in enumerate(system_templates, start=7):
        systems.append(
            {
                "id": _slug(idx, "SYS"),
                "name": sname,
                "criticality": rng.randint(4, 9),
                "environment": rng.choice(["Production", "Production", "Staging"]),
                "category": rng.choice(["Platform", "Data", "Security", "Delivery"]),
            }
        )
    assert len(systems) == 30

    # -------------------------------------------------------------------------
    # 6. Projects (40) - PRJ-001..PRJ-012 are Rajesh's 12 critical projects
    # -------------------------------------------------------------------------
    rajesh_projects_meta = [
        ("PRJ-001", "UPI 2.0 Instant Settlement Migration", 10),
        ("PRJ-002", "Core Payment Gateway v4 Cutover", 10),
        ("PRJ-003", "PCI-DSS 4.0 Token Vault Hardening", 9),
        ("PRJ-004", "FinPay Real-Time Payout Rail", 9),
        ("PRJ-005", "Apex Bank ISO-8583 Acquirer Bridge", 9),
        ("PRJ-006", "QuickCart 3DS2 Frictionless Checkout", 8),
        ("PRJ-007", "MetroRail Tap-to-Pay Clearing", 9),
        ("PRJ-008", "GlobalRemit Multi-Currency Settlement", 8),
        ("PRJ-009", "Real-Time Fraud Rule Engine", 8),
        ("PRJ-010", "Automated Chargeback Arbitration", 8),
        ("PRJ-011", "Merchant Recon Dashboard Overhaul", 7),
        ("PRJ-012", "HSM Key Rotation Automation", 9),
    ]
    projects: list[dict[str, Any]] = []
    for pid, pname, crit in rajesh_projects_meta:
        projects.append(
            {
                "id": pid,
                "name": pname,
                "criticality": crit,
                "status": "Active",
                "description": f"Mission-critical payment initiative: {pname}.",
            }
        )

    other_project_domains = [
        "Cloud FinOps", "Zero-Trust Mesh", "Data Lakehouse", "Customer 360",
        "AI Support Copilot", "Chaos Drill Platform", "Contract Test Suite",
        "IAM Federation", "Observability v2", "Merchant Portal",
        "DR Failover Automation", "Compliance Evidence Lake", "API Gateway Migration",
        "Mobile SDK v3",
    ]
    for idx in range(13, 41):
        domain = other_project_domains[(idx - 13) % len(other_project_domains)]
        projects.append(
            {
                "id": _slug(idx, "PRJ"),
                "name": f"{domain} Initiative {idx}",
                "criticality": rng.randint(3, 9),
                "status": rng.choice(["Active", "Active", "Active", "Maintenance"]),
                "description": f"Enterprise delivery project for {domain}.",
            }
        )
    assert len(projects) == 40

    # -------------------------------------------------------------------------
    # 7. Processes (60) - 12 intentionally undocumented (PROC-001..PROC-004 for Rajesh)
    # -------------------------------------------------------------------------
    undocumented_process_ids = {f"PROC-{i:03d}" for i in range(1, 5)} | {
        f"PROC-{i:03d}" for i in range(7, 15)
    }
    planted_processes = [
        ("PROC-001", "NPCI Daily Settlement Cutover", 10, False),
        ("PROC-002", "HSM Root Key Split Ceremony", 10, False),
        ("PROC-003", "Emergency Payment Gateway Failover", 9, False),
        ("PROC-004", "ISO-8583 Partner Bank Onboarding", 8, False),
        ("PROC-005", "Automated Merchant Payout Reconciliation", 9, True),
        ("PROC-006", "PCI-DSS Quarterly Token Audit", 9, True),
    ]
    processes = [
        {
            "id": pid,
            "name": pname,
            "criticality": crit,
            "documented": documented,
        }
        for pid, pname, crit, documented in planted_processes
    ]
    for idx in range(7, 61):
        pid = _slug(idx, "PROC")
        documented = pid not in undocumented_process_ids
        processes.append(
            {
                "id": pid,
                "name": f"{rng.choice(['Deployment', 'Incident', 'Compliance', 'Data', 'Billing', 'Security'])} Workflow {idx}",
                "criticality": rng.randint(3, 9),
                "documented": documented,
            }
        )
    assert len(processes) == 60

    # -------------------------------------------------------------------------
    # 8. Documents (300)
    # -------------------------------------------------------------------------
    doc_types = ["Runbook", "SOP", "Architecture Doc", "Postmortem", "Meeting Notes"]
    documents: list[dict[str, Any]] = []
    planted_docs = [
        ("DOC-001", "Core Payment Gateway Failover Runbook", "Runbook"),
        ("DOC-002", "UPI Settlement Engine Reconciliation SOP", "SOP"),
        ("DOC-003", "PCI-DSS Token Vault Key Rotation Guide", "Architecture Doc"),
        ("DOC-004", "FinPay Payout Latency Postmortem", "Postmortem"),
        ("DOC-005", "Apex Bank ISO-8583 Integration Notes", "Meeting Notes"),
        ("DOC-006", "Ananya Verma Data Pipeline Handover Notes", "SOP"),
    ]
    for did, title, dtype in planted_docs:
        documents.append(
            {
                "id": did,
                "title": title,
                "doc_type": dtype,
                "created_at": fake.date_between(start_date="-2y", end_date="today").isoformat(),
                "summary": f"Technical documentation covering {title}.",
                "file_path": "",
            }
        )
    for idx in range(7, 301):
        dtype = rng.choice(doc_types)
        topic = rng.choice([s["name"] for s in systems] + [p["name"] for p in projects])
        documents.append(
            {
                "id": _slug(idx, "DOC"),
                "title": f"{dtype}: {topic} (#{idx})",
                "doc_type": dtype,
                "created_at": fake.date_between(start_date="-2y", end_date="today").isoformat(),
                "summary": f"{dtype} detailing operational procedures and design for {topic}.",
                "file_path": "",
            }
        )
    assert len(documents) == 300

    # -------------------------------------------------------------------------
    # 9. Incidents (200)
    # -------------------------------------------------------------------------
    incidents: list[dict[str, Any]] = []
    severities = ["SEV-1", "SEV-2", "SEV-3", "SEV-4"]
    for idx in range(1, 201):
        sev = "SEV-1" if idx <= 15 else rng.choice(severities)
        incidents.append(
            {
                "id": _slug(idx, "INC"),
                "title": f"{sev} {rng.choice(['Latency Spike', 'Settlement Delay', 'Auth Timeout', 'Queue Backlog', 'TLS Handshake Error'])} #{idx}",
                "severity": sev,
                "resolved_at": fake.date_between(start_date="-18m", end_date="today").isoformat(),
                "status": "Resolved",
            }
        )
    assert len(incidents) == 200

    # -------------------------------------------------------------------------
    # 10. Decisions (100)
    # -------------------------------------------------------------------------
    decisions: list[dict[str, Any]] = []
    for idx in range(1, 101):
        decisions.append(
            {
                "id": _slug(idx, "DEC"),
                "title": f"ADR-{idx:03d}: {rng.choice(['Adopt Active-Active Failover', 'Enforce Idempotency Keys', 'Migrate Token Store', 'Partition Settlement Kafka Topics', 'Zero-Trust mTLS Policy'])}",
                "date": fake.date_between(start_date="-2y", end_date="today").isoformat(),
                "rationale": fake.sentence(nb_words=14),
            }
        )
    assert len(decisions) == 100

    # =========================================================================
    # Relationships
    # =========================================================================
    relationships: dict[str, list[dict[str, Any]]] = {
        "WORKS_IN": [],
        "HAS_SKILL": [],
        "MANAGES": [],
        "WORKED_ON": [],
        "MENTORS": [],
        "HANDLES": [],
        "AUTHORED": [],
        "AUTHORED_DECISION": [],
        "RESOLVED": [],
        "OWNS_PROCESS": [],
        "BACKUP_FOR_PROJECT": [],
        "BACKUP_FOR_PROCESS": [],
        "BACKUP_FOR_SYSTEM": [],
        "REQUIRES_PROJECT": [],
        "REQUIRES_PROCESS": [],
        "DEPENDS_ON_PROJECT_SYSTEM": [],
        "DEPENDS_ON_PROCESS_SYSTEM": [],
        "DEPENDS_ON_SYSTEM_SYSTEM": [],
        "SERVES": [],
        "DOCUMENTED_IN_PROJECT": [],
        "DOCUMENTED_IN_PROCESS": [],
        "DOCUMENTED_IN_SYSTEM": [],
        "AFFECTS_SYSTEM": [],
        "AFFECTS_PROJECT": [],
    }

    # WORKS_IN: every employee belongs to a department
    for emp in employees:
        relationships["WORKS_IN"].append(
            {"from_id": emp["id"], "to_id": emp["department_id"]}
        )

    # HAS_SKILL: enforce single-holder skills cleanly, plus overlapping expertise
    single_holder_map = {sid: owner for sid, _, _, owner in unique_skills_planted}
    common_skills = [s for s in skills if s["id"] not in single_holder_map]

    # Rajesh Sharma's skills (4 unique + 6 core payment/platform skills)
    rajesh_core_skills = ["SKL-007", "SKL-008", "SKL-015", "SKL-019", "SKL-025", "SKL-026"]
    for sid in ["SKL-001", "SKL-002", "SKL-003", "SKL-004"] + rajesh_core_skills:
        relationships["HAS_SKILL"].append(
            {"from_id": "EMP-001", "to_id": sid, "proficiency": 5, "experience_years": 8}
        )

    # Overlapping expertise for Priya Nair (EMP-002) and Vikram Patel (EMP-003)
    for sid in rajesh_core_skills + ["SKL-020", "SKL-051", "SKL-052"]:
        relationships["HAS_SKILL"].append(
            {"from_id": "EMP-002", "to_id": sid, "proficiency": 4, "experience_years": 6}
        )
    for sid in ["SKL-007", "SKL-008", "SKL-015", "SKL-025", "SKL-027", "SKL-053"]:
        relationships["HAS_SKILL"].append(
            {"from_id": "EMP-003", "to_id": sid, "proficiency": 4, "experience_years": 5}
        )

    # Planted unique skill owners EMP-010 and EMP-011
    relationships["HAS_SKILL"].append(
        {"from_id": "EMP-010", "to_id": "SKL-005", "proficiency": 5, "experience_years": 6}
    )
    relationships["HAS_SKILL"].append(
        {"from_id": "EMP-011", "to_id": "SKL-006", "proficiency": 5, "experience_years": 5}
    )

    # Assign 4-7 common skills to all remaining employees (EMP-004..EMP-150)
    for emp in employees:
        if emp["id"] in {"EMP-001", "EMP-002", "EMP-003"}:
            continue
        chosen = rng.sample(common_skills, k=rng.randint(4, 7))
        for sk in chosen:
            relationships["HAS_SKILL"].append(
                {
                    "from_id": emp["id"],
                    "to_id": sk["id"],
                    "proficiency": rng.randint(2, 5),
                    "experience_years": min(emp["experience"], rng.randint(1, 8)),
                }
            )

    # MANAGES & WORKED_ON & BACKUP_FOR_PROJECT
    # Planted: PRJ-001..PRJ-012 managed ONLY by Rajesh Sharma (EMP-001)
    # PRJ-001..PRJ-008 have NO backup manager (SPOF projects!)
    # PRJ-009..PRJ-012 have backup managers (EMP-002 / EMP-003)
    no_backup_projects = {f"PRJ-{i:03d}" for i in range(1, 9)} | {"PRJ-013", "PRJ-014", "PRJ-015", "PRJ-016"}

    for idx in range(1, 13):
        pid = _slug(idx, "PRJ")
        relationships["MANAGES"].append({"from_id": "EMP-001", "to_id": pid})
        if idx >= 9:
            backup_emp = "EMP-002" if idx % 2 == 1 else "EMP-003"
            relationships["BACKUP_FOR_PROJECT"].append({"from_id": backup_emp, "to_id": pid})
            relationships["WORKED_ON"].append({"from_id": backup_emp, "to_id": pid})

    # Remaining projects PRJ-013..PRJ-040
    active_non_rajesh = [e for e in employees if e["status"] == "Active" and e["id"] != "EMP-001"]
    for idx in range(13, 41):
        pid = _slug(idx, "PRJ")
        mgr = active_non_rajesh[(idx - 13) % len(active_non_rajesh)]
        relationships["MANAGES"].append({"from_id": mgr["id"], "to_id": pid})
        # Assign 2-4 contributors
        contributors = rng.sample(active_non_rajesh, k=rng.randint(2, 4))
        for c in contributors:
            if c["id"] != mgr["id"]:
                relationships["WORKED_ON"].append({"from_id": c["id"], "to_id": pid})
        # Assign backup only if not in no_backup_projects
        if pid not in no_backup_projects:
            backup_candidates = [c for c in contributors if c["id"] != mgr["id"]]
            backup_emp = backup_candidates[0] if backup_candidates else active_non_rajesh[(idx + 5) % len(active_non_rajesh)]
            relationships["BACKUP_FOR_PROJECT"].append({"from_id": backup_emp["id"], "to_id": pid})

    # Already-departed employee EMP-150 worked on PRJ-020 and PRJ-021
    relationships["WORKED_ON"].append({"from_id": "EMP-150", "to_id": "PRJ-020"})
    relationships["WORKED_ON"].append({"from_id": "EMP-150", "to_id": "PRJ-021"})

    # HANDLES (Employee -> Client): Rajesh handles CLI-001..CLI-005 (exclusively CLI-001..CLI-003)
    for cid in ["CLI-001", "CLI-002", "CLI-003", "CLI-004", "CLI-005"]:
        relationships["HANDLES"].append({"from_id": "EMP-001", "to_id": cid})
    # Priya Nair co-handles CLI-004 and CLI-005 so CLI-001..CLI-003 are Rajesh-only SPOF
    relationships["HANDLES"].append({"from_id": "EMP-002", "to_id": "CLI-004"})
    relationships["HANDLES"].append({"from_id": "EMP-002", "to_id": "CLI-005"})

    delivery_pool = [e for e in active_non_rajesh if e["department_id"] in {"DEPT-005", "DEPT-001", "DEPT-006"}]
    for idx in range(6, 26):
        cid = _slug(idx, "CLI")
        handlers = rng.sample(delivery_pool, k=rng.randint(1, 2))
        for h in handlers:
            relationships["HANDLES"].append({"from_id": h["id"], "to_id": cid})

    # SERVES (Project -> Client)
    for idx in range(1, 6):
        relationships["SERVES"].append({"from_id": _slug(idx, "PRJ"), "to_id": _slug(idx, "CLI")})
    for idx in range(6, 41):
        cid = _slug(((idx - 1) % 25) + 1, "CLI")
        relationships["SERVES"].append({"from_id": _slug(idx, "PRJ"), "to_id": cid})

    # OWNS_PROCESS & BACKUP_FOR_PROCESS
    # Rajesh owns PROC-001..PROC-006 (PROC-001..PROC-004 undocumented & no backup)
    for idx in range(1, 7):
        proc_id = _slug(idx, "PROC")
        relationships["OWNS_PROCESS"].append({"from_id": "EMP-001", "to_id": proc_id})
        if idx >= 5:
            relationships["BACKUP_FOR_PROCESS"].append({"from_id": "EMP-002", "to_id": proc_id})

    # Departed employee EMP-150 owned PROC-012 (undocumented, awaiting handover)
    relationships["OWNS_PROCESS"].append({"from_id": "EMP-150", "to_id": "PROC-012"})

    for idx in range(7, 61):
        if idx == 12:
            continue
        proc_id = _slug(idx, "PROC")
        owner = active_non_rajesh[(idx * 3) % len(active_non_rajesh)]
        relationships["OWNS_PROCESS"].append({"from_id": owner["id"], "to_id": proc_id})
        if idx > 12:
            backup = active_non_rajesh[(idx * 3 + 1) % len(active_non_rajesh)]
            relationships["BACKUP_FOR_PROCESS"].append({"from_id": backup["id"], "to_id": proc_id})

    # DEPENDS_ON: Projects -> Systems, Processes -> Systems, Systems -> Systems
    for idx in range(1, 13):
        pid = _slug(idx, "PRJ")
        # Rajesh's projects depend on his payment infrastructure SYS-001..SYS-004
        sys_id = _slug(((idx - 1) % 4) + 1, "SYS")
        relationships["DEPENDS_ON_PROJECT_SYSTEM"].append({"from_id": pid, "to_id": sys_id})
        if idx % 2 == 0:
            relationships["DEPENDS_ON_PROJECT_SYSTEM"].append({"from_id": pid, "to_id": "SYS-006"})

    for idx in range(13, 41):
        pid = _slug(idx, "PRJ")
        for sys_node in rng.sample(systems[4:], k=rng.randint(1, 2)):
            relationships["DEPENDS_ON_PROJECT_SYSTEM"].append({"from_id": pid, "to_id": sys_node["id"]})

    for idx in range(1, 7):
        relationships["DEPENDS_ON_PROCESS_SYSTEM"].append(
            {"from_id": _slug(idx, "PROC"), "to_id": _slug(((idx - 1) % 4) + 1, "SYS")}
        )
    for idx in range(7, 61):
        relationships["DEPENDS_ON_PROCESS_SYSTEM"].append(
            {"from_id": _slug(idx, "PROC"), "to_id": _slug(((idx - 1) % 26) + 5, "SYS")}
        )

    # System -> System dependencies (payment gateway -> token vault & ledger)
    relationships["DEPENDS_ON_SYSTEM_SYSTEM"].extend([
        {"from_id": "SYS-001", "to_id": "SYS-003"},
        {"from_id": "SYS-001", "to_id": "SYS-006"},
        {"from_id": "SYS-002", "to_id": "SYS-001"},
        {"from_id": "SYS-004", "to_id": "SYS-001"},
        {"from_id": "SYS-005", "to_id": "SYS-001"},
    ])
    for idx in range(7, 25):
        relationships["DEPENDS_ON_SYSTEM_SYSTEM"].append(
            {"from_id": _slug(idx, "SYS"), "to_id": _slug(((idx + 2) % 29) + 1, "SYS")}
        )

    # BACKUP_FOR_SYSTEM (SYS-001..SYS-004 have no backup except SYS-004 -> EMP-002)
    relationships["BACKUP_FOR_SYSTEM"].append({"from_id": "EMP-002", "to_id": "SYS-004"})
    for idx in range(5, 31):
        backup = active_non_rajesh[(idx * 5) % len(active_non_rajesh)]
        relationships["BACKUP_FOR_SYSTEM"].append({"from_id": backup["id"], "to_id": _slug(idx, "SYS")})

    # REQUIRES: Project -> Skill, Process -> Skill
    for idx in range(1, 13):
        pid = _slug(idx, "PRJ")
        req_skills = ["SKL-019", "SKL-007", "SKL-015"]
        if idx <= 4:
            req_skills.append(_slug(idx, "SKL"))  # Links Rajesh's unique skills to PRJ-001..004
        for sid in req_skills:
            relationships["REQUIRES_PROJECT"].append({"from_id": pid, "to_id": sid})

    for idx in range(13, 41):
        pid = _slug(idx, "PRJ")
        for sk in rng.sample(common_skills, k=rng.randint(2, 4)):
            relationships["REQUIRES_PROJECT"].append({"from_id": pid, "to_id": sk["id"]})

    for idx in range(1, 61):
        proc_id = _slug(idx, "PROC")
        sk = common_skills[idx % len(common_skills)]
        relationships["REQUIRES_PROCESS"].append({"from_id": proc_id, "to_id": sk["id"]})

    # MENTORS (Employee -> Employee)
    relationships["MENTORS"].append({"from_id": "EMP-001", "to_id": "EMP-002"})
    relationships["MENTORS"].append({"from_id": "EMP-001", "to_id": "EMP-003"})
    for idx in range(4, 40):
        mentor = employees[idx % 20]
        mentee = employees[(idx * 3 + 7) % 149]
        if mentor["id"] != mentee["id"]:
            relationships["MENTORS"].append({"from_id": mentor["id"], "to_id": mentee["id"]})

    # AUTHORED (Employee -> Document) & DOCUMENTED_IN
    relationships["AUTHORED"].extend([
        {"from_id": "EMP-001", "to_id": "DOC-001"},
        {"from_id": "EMP-001", "to_id": "DOC-002"},
        {"from_id": "EMP-001", "to_id": "DOC-003"},
        {"from_id": "EMP-001", "to_id": "DOC-004"},
        {"from_id": "EMP-002", "to_id": "DOC-005"},
        {"from_id": "EMP-150", "to_id": "DOC-006"},
    ])
    for idx in range(7, 301):
        author = employees[(idx * 7) % 150]
        relationships["AUTHORED"].append({"from_id": author["id"], "to_id": _slug(idx, "DOC")})

    # DOCUMENTED_IN: link documented processes, projects, and systems (NEVER link undocumented_process_ids!)
    relationships["DOCUMENTED_IN_SYSTEM"].extend([
        {"from_id": "SYS-001", "to_id": "DOC-001"},
        {"from_id": "SYS-002", "to_id": "DOC-002"},
        {"from_id": "SYS-003", "to_id": "DOC-003"},
    ])
    for idx in range(1, 41):
        relationships["DOCUMENTED_IN_PROJECT"].append(
            {"from_id": _slug(idx, "PRJ"), "to_id": _slug(((idx - 1) % 290) + 7, "DOC")}
        )
    for proc in processes:
        if proc["documented"]:
            doc_idx = ((int(proc["id"].split("-")[1]) * 3) % 290) + 7
            relationships["DOCUMENTED_IN_PROCESS"].append(
                {"from_id": proc["id"], "to_id": _slug(doc_idx, "DOC")}
            )
    for idx in range(4, 31):
        relationships["DOCUMENTED_IN_SYSTEM"].append(
            {"from_id": _slug(idx, "SYS"), "to_id": _slug(((idx * 5) % 290) + 7, "DOC")}
        )

    # RESOLVED (Employee -> Incident) & AFFECTS (Incident -> System / Project)
    for idx in range(1, 201):
        inc_id = _slug(idx, "INC")
        if idx <= 12:
            resolver = "EMP-001"
            sys_id = _slug(((idx - 1) % 4) + 1, "SYS")
            prj_id = _slug(idx, "PRJ")
        elif idx <= 16:
            resolver = "EMP-150"
            sys_id = "SYS-010"
            prj_id = "PRJ-020"
        else:
            resolver = active_non_rajesh[(idx * 11) % len(active_non_rajesh)]["id"]
            sys_id = _slug(((idx - 1) % 26) + 5, "SYS")
            prj_id = _slug(((idx - 1) % 28) + 13, "PRJ")
        relationships["RESOLVED"].append({"from_id": resolver, "to_id": inc_id})
        relationships["AFFECTS_SYSTEM"].append({"from_id": inc_id, "to_id": sys_id})
        relationships["AFFECTS_PROJECT"].append({"from_id": inc_id, "to_id": prj_id})

    # Decisions -> AUTHORED_DECISION (Employee -> Decision) & AFFECTS
    for idx in range(1, 101):
        dec_id = _slug(idx, "DEC")
        author = "EMP-001" if idx <= 10 else active_non_rajesh[(idx * 4) % len(active_non_rajesh)]["id"]
        relationships["AUTHORED_DECISION"].append({"from_id": author, "to_id": dec_id})

    # Save JSON files
    nodes_payload = {
        "departments": departments,
        "skills": skills,
        "employees": employees,
        "clients": clients,
        "systems": systems,
        "projects": projects,
        "processes": processes,
        "documents": documents,
        "incidents": incidents,
        "decisions": decisions,
    }
    (output_dir / "nodes.json").write_text(json.dumps(nodes_payload, indent=2), encoding="utf-8")
    (output_dir / "relationships.json").write_text(json.dumps(relationships, indent=2), encoding="utf-8")

    # Ground-truth scenarios for automated Phase 2-6 evaluation
    ground_truth = {
        "company": "Nexora Technologies",
        "counts": {k: len(v) for k, v in nodes_payload.items()},
        "key_employee": {
            "id": "EMP-001",
            "name": "Rajesh Sharma",
            "experience": 8,
            "managed_projects": [f"PRJ-{i:03d}" for i in range(1, 13)],
            "handled_clients": [f"CLI-{i:03d}" for i in range(1, 6)],
            "spof_clients": ["CLI-001", "CLI-002", "CLI-003"],
            "owned_payment_processes": [f"PROC-{i:03d}" for i in range(1, 7)],
            "payment_systems": ["SYS-001", "SYS-002", "SYS-003", "SYS-004"],
            "unique_skills": ["SKL-001", "SKL-002", "SKL-003", "SKL-004"],
            "expected_top_successors": ["EMP-002", "EMP-003"],
        },
        "projects_without_backup_manager": sorted(no_backup_projects),
        "single_holder_skills": [
            {"skill_id": sid, "skill_name": sname, "sole_holder_id": owner}
            for sid, sname, _, owner in unique_skills_planted
        ],
        "undocumented_processes": sorted(undocumented_process_ids),
        "already_departed_employees": ["EMP-150"],
    }
    GROUND_TRUTH_PATH.write_text(json.dumps(ground_truth, indent=2), encoding="utf-8")

    return {"nodes": nodes_payload, "relationships": relationships, "ground_truth": ground_truth}


if __name__ == "__main__":
    result = generate_dataset()
    print("Generated Nexora Technologies synthetic dataset:")
    for label, items in result["nodes"].items():
        print(f"  {label}: {len(items)}")
    print(f"Saved ground truth to {GROUND_TRUTH_PATH}")
