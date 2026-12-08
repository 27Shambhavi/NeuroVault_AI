"""Exit impact analysis service using strict read-only parameterized Cypher.

SPOF Definitions (single source of truth):
- Project SPOF: Employee MANAGES the project AND no other Active employee has
  [:MANAGES] or [:BACKUP_FOR] on that project.
- Client SPOF: Employee HANDLES the client AND no other Active employee has
  [:HANDLES] on that client. (Note: BACKUP_FOR on Client does not exist in our schema.)
- System SPOF: System is depended on by a process owned by or project managed/worked on
  by the employee, AND no other Active employee has [:BACKUP_FOR] directly on that System.
- Process SPOF: Employee OWNS_PROCESS AND no other Active employee has
  [:OWNS_PROCESS] or [:BACKUP_FOR] on that process.
- Unique Skill SPOF: Employee HAS_SKILL AND no other Active employee has [:HAS_SKILL].
Departed employees (status <> "Active") NEVER count as active owners or backups.
"""

from __future__ import annotations

from typing import Any

from backend.database import Neo4jDatabase


class EmployeeNotFoundError(Exception):
    """Raised when an employee ID does not exist in the knowledge graph."""


EMPLOYEE_SUMMARY_QUERY = """
MATCH (e:Employee {id: $employee_id})
OPTIONAL MATCH (e)-[:WORKS_IN]->(d:Department)
RETURN e.id AS id,
       e.name AS name,
       e.role AS role,
       e.experience AS experience,
       e.status AS status,
       e.availability AS availability,
       coalesce(d.id, e.department_id) AS department_id,
       d.name AS department_name,
       e.email AS email
"""

PROJECTS_IMPACT_QUERY = """
MATCH (e:Employee {id: $employee_id})-[r:MANAGES|WORKED_ON]->(p:Project)
WITH e, p, collect(DISTINCT type(r)) AS rel_types
OPTIONAL MATCH (other:Employee)-[:MANAGES|BACKUP_FOR]->(p)
WHERE other.id <> e.id AND other.status = "Active"
WITH p, rel_types, count(DISTINCT other) AS active_backup_count
RETURN p.id AS id,
       p.name AS name,
       p.criticality AS criticality,
       p.status AS status,
       CASE WHEN "MANAGES" IN rel_types THEN "MANAGES" ELSE "WORKED_ON" END AS relationship_type,
       active_backup_count,
       ("MANAGES" IN rel_types AND active_backup_count = 0) AS is_spof
ORDER BY p.criticality DESC, p.id ASC
"""

CLIENTS_IMPACT_QUERY = """
MATCH (e:Employee {id: $employee_id})-[:HANDLES]->(c:Client)
OPTIONAL MATCH (other:Employee)-[:HANDLES]->(c)
WHERE other.id <> e.id AND other.status = "Active"
WITH c, count(DISTINCT other) AS active_handler_count
RETURN c.id AS id,
       c.name AS name,
       c.industry AS industry,
       c.tier AS tier,
       active_handler_count,
       (active_handler_count = 0) AS is_spof
ORDER BY CASE c.tier
           WHEN "Strategic" THEN 3
           WHEN "Enterprise" THEN 2
           ELSE 1
         END DESC,
         c.id ASC
"""

SYSTEMS_IMPACT_QUERY = """
MATCH (e:Employee {id: $employee_id})-[:OWNS_PROCESS|MANAGES|WORKED_ON]->(parent)-[:DEPENDS_ON]->(sys:System)
WHERE parent:Process OR parent:Project
WITH e, sys, collect(DISTINCT CASE
    WHEN parent:Process THEN "Process:" + parent.id
    ELSE "Project:" + parent.id
END) AS via
OPTIONAL MATCH (other:Employee)-[:BACKUP_FOR]->(sys)
WHERE other.id <> e.id AND other.status = "Active"
WITH sys, via, count(DISTINCT other) AS active_backup_count
RETURN sys.id AS id,
       sys.name AS name,
       sys.criticality AS criticality,
       sys.environment AS environment,
       sys.category AS category,
       via,
       active_backup_count,
       (active_backup_count = 0) AS is_spof
ORDER BY sys.criticality DESC, sys.id ASC
"""

PROCESSES_IMPACT_QUERY = """
MATCH (e:Employee {id: $employee_id})-[:OWNS_PROCESS]->(pr:Process)
OPTIONAL MATCH (other:Employee)-[:OWNS_PROCESS|BACKUP_FOR]->(pr)
WHERE other.id <> e.id AND other.status = "Active"
WITH pr, count(DISTINCT other) AS active_backup_count
RETURN pr.id AS id,
       pr.name AS name,
       pr.criticality AS criticality,
       EXISTS { MATCH (pr)-[:DOCUMENTED_IN]->(:Document) } AS documented,
       active_backup_count,
       (active_backup_count = 0) AS is_spof
ORDER BY pr.criticality DESC, pr.id ASC
"""

UNIQUE_SKILLS_QUERY = """
MATCH (e:Employee {id: $employee_id})-[r:HAS_SKILL]->(sk:Skill)
WHERE NOT EXISTS {
  MATCH (other:Employee)-[:HAS_SKILL]->(sk)
  WHERE other.id <> e.id AND other.status = "Active"
}
RETURN sk.id AS id,
       sk.name AS name,
       sk.category AS category,
       r.proficiency AS proficiency,
       r.experience_years AS experience_years
ORDER BY r.experience_years DESC, sk.id ASC
"""


def analyze_employee_impact(db: Neo4jDatabase, employee_id: str) -> dict[str, Any]:
    """Compute exit impact and single points of failure for an employee (read-only)."""
    params = {"employee_id": employee_id}

    emp_rows = db.run_query(EMPLOYEE_SUMMARY_QUERY, params)
    if not emp_rows:
        raise EmployeeNotFoundError(f"Employee '{employee_id}' was not found.")

    employee = emp_rows[0]
    already_departed = employee.get("status") == "Departed"

    projects = db.run_query(PROJECTS_IMPACT_QUERY, params)
    clients = db.run_query(CLIENTS_IMPACT_QUERY, params)
    systems = db.run_query(SYSTEMS_IMPACT_QUERY, params)
    processes = db.run_query(PROCESSES_IMPACT_QUERY, params)
    unique_skills = db.run_query(UNIQUE_SKILLS_QUERY, params)

    for sys_item in systems:
        sys_item["via"] = sorted(sys_item.get("via", []))

    spof_projects = [p for p in projects if p["is_spof"]]
    spof_clients = [c for c in clients if c["is_spof"]]
    spof_systems = [s for s in systems if s["is_spof"]]
    spof_processes = [pr for pr in processes if pr["is_spof"]]
    undocumented_processes = [pr for pr in processes if not pr["documented"]]

    has_responsibilities = bool(projects or clients or systems or processes)

    warnings: list[str] = []
    if already_departed:
        warnings.append(
            f"Employee {employee['name']} ({employee_id}) already has status 'Departed'. "
            "Showing retained historical dependencies still requiring continuity review."
        )
    if not has_responsibilities:
        warnings.append(
            f"Employee {employee['name']} ({employee_id}) currently has no assigned projects, "
            "clients, systems, or processes."
        )

    total_spof = (
        len(spof_projects)
        + len(spof_clients)
        + len(spof_systems)
        + len(spof_processes)
        + len(unique_skills)
    )

    return {
        "employee": employee,
        "already_departed": already_departed,
        "has_responsibilities": has_responsibilities,
        "warnings": warnings,
        "projects": projects,
        "clients": clients,
        "systems": systems,
        "processes": processes,
        "unique_skills": unique_skills,
        "single_points_of_failure": {
            "projects": spof_projects,
            "clients": spof_clients,
            "systems": spof_systems,
            "processes": spof_processes,
            "unique_skills": unique_skills,
            "total_spof_count": total_spof,
        },
        "summary": {
            "affected_projects": len(projects),
            "affected_clients": len(clients),
            "affected_systems": len(systems),
            "affected_processes": len(processes),
            "spof_projects": len(spof_projects),
            "spof_clients": len(spof_clients),
            "spof_systems": len(spof_systems),
            "spof_processes": len(spof_processes),
            "undocumented_processes": len(undocumented_processes),
            "unique_skills": len(unique_skills),
        },
    }
