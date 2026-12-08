"""Read-only graph query helpers for employee directory and profile views."""

from __future__ import annotations

from typing import Any, Optional

from backend.database import Neo4jDatabase


LIST_EMPLOYEES_QUERY = """
MATCH (e:Employee)
WHERE ($status IS NULL OR e.status = $status)
  AND (
    $search IS NULL
    OR toLower(e.name) CONTAINS toLower($search)
    OR toLower(e.role) CONTAINS toLower($search)
    OR toLower(e.id) CONTAINS toLower($search)
  )
OPTIONAL MATCH (e)-[:WORKS_IN]->(d:Department)
WITH e, d
WHERE ($department_id IS NULL OR d.id = $department_id OR e.department_id = $department_id)
RETURN e.id AS id,
       e.name AS name,
       e.role AS role,
       e.experience AS experience,
       e.status AS status,
       e.availability AS availability,
       coalesce(d.id, e.department_id) AS department_id,
       d.name AS department_name,
       e.email AS email
ORDER BY e.id ASC
SKIP $offset
LIMIT $limit
"""

GET_EMPLOYEE_DETAIL_QUERY = """
MATCH (e:Employee {id: $employee_id})
OPTIONAL MATCH (e)-[:WORKS_IN]->(d:Department)
OPTIONAL MATCH (e)-[sr:HAS_SKILL]->(sk:Skill)
WITH e, d,
     [s IN collect(DISTINCT CASE WHEN sk IS NULL THEN NULL ELSE {
         id: sk.id,
         name: sk.name,
         category: sk.category,
         proficiency: sr.proficiency,
         experience_years: sr.experience_years
     } END) WHERE s IS NOT NULL] AS skills
RETURN e.id AS id,
       e.name AS name,
       e.role AS role,
       e.experience AS experience,
       e.status AS status,
       e.availability AS availability,
       coalesce(d.id, e.department_id) AS department_id,
       d.name AS department_name,
       e.email AS email,
       skills,
       COUNT { MATCH (e)-[:MANAGES]->(:Project) } AS managed_project_count,
       COUNT { MATCH (e)-[:WORKED_ON]->(:Project) } AS worked_on_project_count,
       COUNT { MATCH (e)-[:HANDLES]->(:Client) } AS handled_client_count,
       COUNT { MATCH (e)-[:OWNS_PROCESS]->(:Process) } AS owned_process_count,
       COUNT { MATCH (e)-[:AUTHORED]->(:Document) } AS authored_document_count,
       COUNT { MATCH (e)-[:RESOLVED]->(:Incident) } AS resolved_incident_count
"""


def list_employees(
    db: Neo4jDatabase,
    status: Optional[str] = None,
    department_id: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Return a paginated list of employees with optional status/department/search filters."""
    return db.run_query(
        LIST_EMPLOYEES_QUERY,
        {
            "status": status,
            "department_id": department_id,
            "search": search,
            "limit": limit,
            "offset": offset,
        },
    )


def get_employee_detail(db: Neo4jDatabase, employee_id: str) -> Optional[dict[str, Any]]:
    """Return detailed profile and relationship counts for a single employee, or None."""
    rows = db.run_query(GET_EMPLOYEE_DETAIL_QUERY, {"employee_id": employee_id})
    if not rows:
        return None
    record = rows[0]
    record["skills"] = sorted(
        record.get("skills", []),
        key=lambda item: (-int(item.get("proficiency", 0)), item.get("id", "")),
    )
    return record
