"""Knowledge Agent: dependency analysis, knowledge gap detection, successor ranking,
and no-notice knowledge recovery using existing Phase 2 & Phase 3 services.
"""

from __future__ import annotations

from typing import Any

from backend.database import Neo4jDatabase
from backend.services.impact_analyzer import analyze_employee_impact
from backend.services.successor_engine import recommend_successors

RECOVERY_CONTEXT_QUERY = """
MATCH (e:Employee {id: $employee_id})
OPTIONAL MATCH (e)-[:AUTHORED]->(doc:Document)
WITH e,
     [d IN collect(DISTINCT CASE WHEN doc IS NULL THEN NULL ELSE {
         id: doc.id, title: doc.title, doc_type: doc.doc_type, created_at: doc.created_at
     } END) WHERE d IS NOT NULL] AS authored_documents
OPTIONAL MATCH (e)-[:RESOLVED]->(inc:Incident)
OPTIONAL MATCH (inc)-[:AFFECTS]->(sys:System)
WITH e, authored_documents,
     [x IN collect(DISTINCT CASE WHEN inc IS NULL THEN NULL ELSE {
         id: inc.id, title: inc.title, severity: inc.severity,
         resolved_at: inc.resolved_at, system_id: sys.id, system_name: sys.name
     } END) WHERE x IS NOT NULL] AS resolved_incidents
OPTIONAL MATCH (e)-[:MENTORS]-(mentor_peer:Employee)
WHERE mentor_peer.status = "Active" AND mentor_peer.id <> e.id
OPTIONAL MATCH (e)-[:WORKED_ON|MANAGES]->(p:Project)<-[:WORKED_ON|MANAGES|BACKUP_FOR]-(proj_peer:Employee)
WHERE proj_peer.status = "Active" AND proj_peer.id <> e.id
OPTIONAL MATCH (e)-[:WORKS_IN]->(dept:Department)<-[:WORKS_IN]-(dept_peer:Employee)
WHERE dept_peer.status = "Active" AND dept_peer.id <> e.id
WITH authored_documents, resolved_incidents,
     collect(DISTINCT mentor_peer) + collect(DISTINCT proj_peer) + collect(DISTINCT dept_peer)[0..3] AS raw_peers
RETURN authored_documents,
       resolved_incidents,
       [c IN raw_peers WHERE c IS NOT NULL | {
           id: c.id, name: c.name, role: c.role, status: c.status, relationship_hint: "Colleague/Mentor"
       }] AS collaborating_colleagues
"""


def assess_knowledge_continuity(
    db: Neo4jDatabase,
    employee_id: str,
    top_k_successors: int = 5,
) -> dict[str, Any]:
    """Reuse Phase 2 impact_analyzer and Phase 3 successor_engine to detect gaps and candidates."""
    impact = analyze_employee_impact(db=db, employee_id=employee_id)
    employee = impact["employee"]
    is_departed = employee.get("status") == "Departed"

    undocumented_processes = [pr for pr in impact["processes"] if not pr["documented"]]
    spof = impact["single_points_of_failure"]

    knowledge_gaps = {
        "undocumented_processes": undocumented_processes,
        "unique_skills": impact["unique_skills"],
        "spof_projects": spof["projects"],
        "spof_systems": spof["systems"],
        "spof_clients": spof["clients"],
        "spof_processes": spof["processes"],
        "total_gap_count": (
            len(undocumented_processes)
            + len(impact["unique_skills"])
            + len(spof["projects"])
            + len(spof["systems"])
            + len(spof["clients"])
        ),
    }

    recovery_bundle: dict[str, Any] = {
        "authored_documents": [],
        "resolved_incidents": [],
        "collaborating_colleagues": [],
        "undocumented_processes": undocumented_processes,
    }

    if is_departed:
        # "Already left, no notice": prioritize knowledge recovery over live transfer
        rows = db.run_query(RECOVERY_CONTEXT_QUERY, {"employee_id": employee_id})
        if rows:
            rec = rows[0]
            seen_peers: set[str] = set()
            dedup_peers: list[dict[str, Any]] = []
            for p in rec.get("collaborating_colleagues", []):
                if p["id"] not in seen_peers:
                    seen_peers.add(p["id"])
                    dedup_peers.append(p)
            recovery_bundle["authored_documents"] = rec.get("authored_documents", [])
            recovery_bundle["resolved_incidents"] = rec.get("resolved_incidents", [])
            recovery_bundle["collaborating_colleagues"] = dedup_peers
        successors_result = {"candidates": []}
    else:
        successors_result = recommend_successors(
            db=db,
            employee_id=employee_id,
            top_k=top_k_successors,
        )

    return {
        "employee": employee,
        "no_notice_departure": is_departed,
        "impact": impact,
        "knowledge_gaps": knowledge_gaps,
        "successor_candidates": successors_result.get("candidates", []),
        "recovery_bundle": recovery_bundle,
    }
