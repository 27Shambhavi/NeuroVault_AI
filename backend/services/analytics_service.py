"""Read-only organizational resilience and graph neighborhood queries."""

from __future__ import annotations

from typing import Any, Optional

from backend.database import Neo4jDatabase
from backend.services.risk_engine import calculate_knowledge_risk

ORG_COUNTS_QUERY = """
MATCH (e:Employee)
RETURN count(CASE WHEN e.status = "Active" THEN 1 END) AS active_employees,
       count(CASE WHEN e.status = "Departed" THEN 1 END) AS departed_employees
"""

BACKUP_COVERAGE_QUERY = """
CALL {
  MATCH (p:Project)
  RETURN "Project" AS kind, count(p) AS total,
         count(CASE WHEN EXISTS {
           MATCH (b:Employee)-[:BACKUP_FOR]->(p) WHERE b.status = "Active"
         } THEN 1 END) AS backed
  UNION ALL
  MATCH (pr:Process)
  RETURN "Process" AS kind, count(pr) AS total,
         count(CASE WHEN EXISTS {
           MATCH (b:Employee)-[:BACKUP_FOR]->(pr) WHERE b.status = "Active"
         } THEN 1 END) AS backed
  UNION ALL
  MATCH (sys:System)
  RETURN "System" AS kind, count(sys) AS total,
         count(CASE WHEN EXISTS {
           MATCH (b:Employee)-[:BACKUP_FOR]->(sys) WHERE b.status = "Active"
         } THEN 1 END) AS backed
}
RETURN kind, total, backed
"""

UNDOCUMENTED_PROCESSES_QUERY = """
MATCH (pr:Process)
WHERE NOT (pr)-[:DOCUMENTED_IN]->(:Document)
OPTIONAL MATCH (owner:Employee)-[:OWNS_PROCESS]->(pr)
OPTIONAL MATCH (owner)-[:WORKS_IN]->(d:Department)
WITH pr, owner, coalesce(d.id, owner.department_id) AS dept_id
WHERE ($department_id IS NULL OR dept_id = $department_id)
RETURN pr.id AS id,
       pr.name AS name,
       pr.criticality AS criticality,
       owner.id AS owner_id,
       owner.name AS owner_name,
       dept_id AS department_id
ORDER BY pr.criticality DESC, pr.id ASC
"""

UNIQUE_SKILLS_ORG_QUERY = """
MATCH (e:Employee)-[:HAS_SKILL]->(s:Skill)
WHERE e.status = "Active"
WITH s, collect(e) AS holders
WHERE size(holders) = 1
WITH s, holders[0] AS sole
OPTIONAL MATCH (sole)-[:WORKS_IN]->(d:Department)
WITH s, sole, coalesce(d.id, sole.department_id) AS dept_id
WHERE ($department_id IS NULL OR dept_id = $department_id)
RETURN s.id AS skill_id,
       s.name AS skill_name,
       s.category AS category,
       sole.id AS sole_holder_id,
       sole.name AS sole_holder_name,
       dept_id AS department_id
ORDER BY s.id ASC
"""

DEPARTMENT_SUMMARY_QUERY = """
MATCH (d:Department)
WHERE ($department_id IS NULL OR d.id = $department_id)
OPTIONAL MATCH (e:Employee)-[:WORKS_IN]->(d)
WHERE e.status = "Active"
WITH d, collect(e) AS active_emps
RETURN d.id AS department_id,
       d.name AS department_name,
       size(active_emps) AS active_employee_count,
       [x IN active_emps | x.id] AS employee_ids
ORDER BY d.id ASC
"""

TOP_CANDIDATE_RISK_EMPLOYEES_QUERY = """
MATCH (e:Employee)
WHERE e.status = "Active"
  AND ($department_id IS NULL OR e.department_id = $department_id)
WITH e,
     COUNT { MATCH (e)-[:MANAGES]->(:Project) } AS proj_cnt,
     COUNT { MATCH (e)-[:OWNS_PROCESS]->(:Process) } AS proc_cnt,
     COUNT { MATCH (e)-[:HANDLES]->(:Client) } AS cli_cnt
RETURN e.id AS id,
       (proj_cnt * 3 + proc_cnt * 2 + cli_cnt * 2) AS load_score
ORDER BY load_score DESC, e.id ASC
LIMIT $limit
"""

GRAPH_NODE_PICKER_QUERY = """
MATCH (n)
WHERE n.id IS NOT NULL
  AND (
    ($label = "Employee" AND n:Employee AND ($department_id IS NULL OR n.department_id = $department_id))
    OR ($label = "Project" AND n:Project)
    OR ($label = "System" AND n:System)
    OR ($label = "Process" AND n:Process)
  )
RETURN n.id AS id,
       coalesce(n.name, n.title, n.id) AS name,
       labels(n)[0] AS label
ORDER BY n.id ASC
LIMIT $limit
"""

GRAPH_NEIGHBORHOOD_QUERY = """
MATCH (center {id: $node_id})
WHERE center:Employee OR center:Project OR center:System OR center:Process OR center:Client OR center:Department
OPTIONAL MATCH (center)-[r]-(neighbor)
WITH center, r, neighbor
LIMIT $limit
WITH center,
     collect(DISTINCT neighbor) AS neighbors,
     collect(DISTINCT CASE WHEN r IS NOT NULL THEN {
         source: startNode(r).id,
         target: endNode(r).id,
         type: type(r)
     } ELSE NULL END) AS raw_edges
WITH [center] + [n IN neighbors WHERE n IS NOT NULL] AS all_nodes,
     [e IN raw_edges WHERE e IS NOT NULL] AS edges
RETURN [n IN all_nodes | {
    id: n.id,
    name: coalesce(n.name, n.title, n.id),
    group: labels(n)[0],
    status: n.status,
    criticality: n.criticality
}] AS nodes,
edges
"""


def get_org_resilience_summary(
    db: Neo4jDatabase,
    department_id: Optional[str] = None,
) -> dict[str, Any]:
    """Compute org resilience KPIs, backup coverage, undocumented processes, and dept risk."""
    counts_rows = db.run_query(ORG_COUNTS_QUERY)
    counts = counts_rows[0] if counts_rows else {"active_employees": 0, "departed_employees": 0}

    cov_rows = db.run_query(BACKUP_COVERAGE_QUERY)
    backup_coverage: dict[str, dict[str, Any]] = {}
    total_assets = 0
    total_backed = 0
    for r in cov_rows:
        tot = int(r["total"])
        bk = int(r["backed"])
        total_assets += tot
        total_backed += bk
        backup_coverage[r["kind"]] = {
            "total": tot,
            "backed": bk,
            "coverage_pct": round((100.0 * bk / tot) if tot > 0 else 0.0, 1),
        }
    overall_cov_pct = round((100.0 * total_backed / total_assets) if total_assets > 0 else 0.0, 1)

    undoc_procs = db.run_query(UNDOCUMENTED_PROCESSES_QUERY, {"department_id": department_id})
    unique_skills = db.run_query(UNIQUE_SKILLS_ORG_QUERY, {"department_id": department_id})

    # Compute KRS for highest-load employees (reusing Phase 3 calculate_knowledge_risk)
    top_loaded = db.run_query(
        TOP_CANDIDATE_RISK_EMPLOYEES_QUERY,
        {"department_id": department_id, "limit": 12},
    )
    top_risk_employees: list[dict[str, Any]] = []
    krs_by_emp: dict[str, float] = {}
    for row in top_loaded:
        krs_res = calculate_knowledge_risk(db=db, employee_id=row["id"])
        krs_by_emp[row["id"]] = krs_res["knowledge_risk_score"]
        top_risk_employees.append(
            {
                "id": krs_res["employee"]["id"],
                "name": krs_res["employee"]["name"],
                "role": krs_res["employee"]["role"],
                "department_id": krs_res["employee"].get("department_id"),
                "department_name": krs_res["employee"].get("department_name"),
                "knowledge_risk_score": krs_res["knowledge_risk_score"],
                "risk_level": krs_res["risk_level"],
            }
        )
    top_risk_employees.sort(key=lambda x: (-x["knowledge_risk_score"], x["id"]))

    # Department breakdown
    dept_rows = db.run_query(DEPARTMENT_SUMMARY_QUERY, {"department_id": department_id})
    department_risk: list[dict[str, Any]] = []
    for d in dept_rows:
        did = d["department_id"]
        dept_undoc = sum(1 for p in undoc_procs if p.get("department_id") == did)
        dept_uniq = sum(1 for s in unique_skills if s.get("department_id") == did)
        # Sample up to 3 top employees per department for avg KRS when not already computed
        dept_emp_ids = d.get("employee_ids", [])
        dept_scores = [krs_by_emp[eid] for eid in dept_emp_ids if eid in krs_by_emp]
        for eid in dept_emp_ids[:3]:
            if eid not in krs_by_emp:
                dept_scores.append(calculate_knowledge_risk(db=db, employee_id=eid)["knowledge_risk_score"])
        avg_krs = round(sum(dept_scores) / len(dept_scores), 2) if dept_scores else 0.0
        department_risk.append(
            {
                "department_id": did,
                "department_name": d["department_name"],
                "active_employees": int(d["active_employee_count"]),
                "undocumented_processes": dept_undoc,
                "unique_skills": dept_uniq,
                "avg_krs_score": avg_krs,
            }
        )

    return {
        "active_employees": int(counts["active_employees"]),
        "departed_employees": int(counts["departed_employees"]),
        "overall_backup_coverage_pct": overall_cov_pct,
        "backup_coverage": backup_coverage,
        "undocumented_processes_count": len(undoc_procs),
        "undocumented_processes": undoc_procs,
        "unique_skills_count": len(unique_skills),
        "unique_skills": unique_skills,
        "department_risk": department_risk,
        "top_risk_employees": top_risk_employees[:10],
    }


def list_graph_nodes(
    db: Neo4jDatabase,
    label: str = "Employee",
    department_id: Optional[str] = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """List selectable center nodes for the Graph Explorer."""
    return db.run_query(
        GRAPH_NODE_PICKER_QUERY,
        {"label": label, "department_id": department_id, "limit": limit},
    )


def get_graph_neighborhood(
    db: Neo4jDatabase,
    node_id: str,
    limit: int = 50,
) -> Optional[dict[str, Any]]:
    """Return a bounded 1-hop neighborhood subgraph around `node_id` for PyVis."""
    rows = db.run_query(GRAPH_NEIGHBORHOOD_QUERY, {"node_id": node_id, "limit": limit})
    if not rows:
        return None
    row = rows[0]
    if not row.get("nodes"):
        return None
    return {
        "center_id": node_id,
        "node_count": len(row["nodes"]),
        "edge_count": len(row["edges"]),
        "nodes": row["nodes"],
        "edges": row["edges"],
    }
