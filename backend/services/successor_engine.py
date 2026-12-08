"""Successor recommendation engine using read-only parameterized Cypher.

Ranks Active candidates (excluding the target employee and all Departed staff)
by weighted score across 6 factors:
- skill_similarity (0.35)
- project_experience (0.25)
- domain_knowledge (0.15)
- experience_level (0.10)
- availability (0.10)
- transfer_readiness (0.05)
"""

from __future__ import annotations

from typing import Any, Optional

from backend.config import Settings, get_settings
from backend.database import Neo4jDatabase
from backend.services.impact_analyzer import EmployeeNotFoundError

TARGET_PROFILE_QUERY = """
MATCH (e:Employee {id: $employee_id})
OPTIONAL MATCH (e)-[:WORKS_IN]->(d:Department)
OPTIONAL MATCH (e)-[sr:HAS_SKILL]->(sk:Skill)
WITH e, d,
     [x IN collect(DISTINCT CASE WHEN sk IS NULL THEN NULL ELSE {
         id: sk.id, name: sk.name, proficiency: sr.proficiency
     } END) WHERE x IS NOT NULL] AS skills
OPTIONAL MATCH (e)-[:MANAGES|WORKED_ON]->(p:Project)
WITH e, d, skills, collect(DISTINCT p.id) AS project_ids
OPTIONAL MATCH (e)-[:HANDLES]->(c:Client)
WITH e, d, skills, project_ids, collect(DISTINCT c.id) AS client_ids
OPTIONAL MATCH (e)-[:OWNS_PROCESS]->(pr:Process)
WITH e, d, skills, project_ids, client_ids, collect(DISTINCT pr.id) AS process_ids
OPTIONAL MATCH (e)-[:OWNS_PROCESS|MANAGES|WORKED_ON]->(parent)-[:DEPENDS_ON]->(sys:System)
WHERE parent:Process OR parent:Project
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
       project_ids,
       client_ids,
       process_ids,
       collect(DISTINCT sys.id) AS system_ids
"""

CANDIDATES_FEATURES_QUERY = """
MATCH (target:Employee {id: $employee_id})
MATCH (c:Employee)
WHERE c.id <> $employee_id AND c.status = "Active"
OPTIONAL MATCH (c)-[:WORKS_IN]->(d:Department)
OPTIONAL MATCH (c)-[sr:HAS_SKILL]->(sk:Skill)
WITH target, c, d,
     [x IN collect(DISTINCT CASE WHEN sk IS NULL THEN NULL ELSE {
         id: sk.id, name: sk.name, proficiency: sr.proficiency
     } END) WHERE x IS NOT NULL] AS skills
OPTIONAL MATCH (c)-[:MANAGES|WORKED_ON|BACKUP_FOR]->(p:Project)
WITH target, c, d, skills, collect(DISTINCT p.id) AS project_ids
OPTIONAL MATCH (c)-[:HANDLES]->(cli:Client)
WITH target, c, d, skills, project_ids, collect(DISTINCT cli.id) AS client_ids
OPTIONAL MATCH (c)-[:OWNS_PROCESS|BACKUP_FOR]->(pr:Process)
WITH target, c, d, skills, project_ids, client_ids, collect(DISTINCT pr.id) AS process_ids
OPTIONAL MATCH (c)-[:BACKUP_FOR]->(sys:System)
WITH target, c, d, skills, project_ids, client_ids, process_ids, collect(DISTINCT sys.id) AS backed_system_ids
RETURN c.id AS id,
       c.name AS name,
       c.role AS role,
       c.experience AS experience,
       c.status AS status,
       c.availability AS availability,
       coalesce(d.id, c.department_id) AS department_id,
       d.name AS department_name,
       c.email AS email,
       skills,
       project_ids,
       client_ids,
       process_ids,
       backed_system_ids,
       EXISTS { MATCH (target)-[:MENTORS]->(c) } AS mentored_by_target
"""


def _clamp_100(value: float) -> float:
    return round(max(0.0, min(100.0, value)), 2)


def recommend_successors(
    db: Neo4jDatabase,
    employee_id: str,
    top_k: int = 5,
    settings: Optional[Settings] = None,
) -> dict[str, Any]:
    """Rank top-K Active successor candidates for an employee."""
    cfg = settings or get_settings()

    target_rows = db.run_query(TARGET_PROFILE_QUERY, {"employee_id": employee_id})
    if not target_rows:
        raise EmployeeNotFoundError(f"Employee '{employee_id}' was not found.")
    target = target_rows[0]

    target_skills = {s["id"]: int(s["proficiency"]) for s in target.get("skills", [])}
    target_skill_names = {s["id"]: s["name"] for s in target.get("skills", [])}
    target_projects = set(target.get("project_ids", []))
    target_clients = set(target.get("client_ids", []))
    target_processes = set(target.get("process_ids", []))
    target_systems = set(target.get("system_ids", []))
    target_dept = target.get("department_id")
    target_exp = max(int(target.get("experience", 1)), 1)

    candidate_rows = db.run_query(CANDIDATES_FEATURES_QUERY, {"employee_id": employee_id})

    scored: list[dict[str, Any]] = []
    for row in candidate_rows:
        c_skills = {s["id"]: int(s["proficiency"]) for s in row.get("skills", [])}
        c_projects = set(row.get("project_ids", []))
        c_clients = set(row.get("client_ids", []))
        c_processes = set(row.get("process_ids", []))
        c_systems = set(row.get("backed_system_ids", []))

        # 1. Skill similarity (0-100)
        if target_skills:
            matched_weight = sum(
                min(c_skills[sid], t_prof) / max(t_prof, 1)
                for sid, t_prof in target_skills.items()
                if sid in c_skills
            )
            skill_similarity = _clamp_100(100.0 * matched_weight / len(target_skills))
        else:
            skill_similarity = 0.0

        # 2. Project experience (0-100)
        shared_proj_ids = sorted(target_projects & c_projects)
        if target_projects:
            denom = min(len(target_projects), 4)
            shared_ratio = min(1.0, len(shared_proj_ids) / denom)
        else:
            shared_ratio = 0.0
        general_proj_ratio = min(1.0, len(c_projects) / 5.0)
        project_experience = _clamp_100(100.0 * (0.75 * shared_ratio + 0.25 * general_proj_ratio))

        # 3. Domain knowledge (0-100): same dept (45) + shared clients (25) + shared processes/systems (30)
        dept_pts = 45.0 if (target_dept and row.get("department_id") == target_dept) else 0.0
        if target_clients:
            client_pts = 25.0 * min(1.0, len(target_clients & c_clients) / min(len(target_clients), 2))
        else:
            client_pts = 0.0
        domain_assets = target_processes | target_systems
        if domain_assets:
            shared_assets = len((target_processes & c_processes) | (target_systems & c_systems))
            asset_pts = 30.0 * min(1.0, shared_assets / min(len(domain_assets), 3))
        else:
            asset_pts = 0.0
        domain_knowledge = _clamp_100(dept_pts + client_pts + asset_pts)

        # 4. Experience level (0-100)
        experience_level = _clamp_100(100.0 * min(1.0, int(row.get("experience", 0)) / target_exp))

        # 5. Availability (0-100)
        availability = _clamp_100(float(row.get("availability", 0)))

        # 6. Transfer readiness (0-100): mentored by target (60) + existing backup on target items (40)
        mentored = bool(row.get("mentored_by_target", False))
        mentor_pts = 60.0 if mentored else 0.0
        has_existing_backup = bool(shared_proj_ids or (target_processes & c_processes) or (target_systems & c_systems))
        backup_pts = 40.0 if has_existing_backup else 0.0
        transfer_readiness = _clamp_100(mentor_pts + backup_pts)

        total_score = _clamp_100(
            cfg.successor_weight_skill * skill_similarity
            + cfg.successor_weight_project * project_experience
            + cfg.successor_weight_domain * domain_knowledge
            + cfg.successor_weight_experience * experience_level
            + cfg.successor_weight_availability * availability
            + cfg.successor_weight_transfer * transfer_readiness
        )

        shared_skill_names = sorted(
            target_skill_names[sid] for sid in (set(target_skills) & set(c_skills))
        )

        scored.append(
            {
                "employee": {
                    "id": row["id"],
                    "name": row["name"],
                    "role": row["role"],
                    "experience": row["experience"],
                    "status": row["status"],
                    "availability": row["availability"],
                    "department_id": row.get("department_id"),
                    "department_name": row.get("department_name"),
                    "email": row.get("email"),
                },
                "total_score": total_score,
                "factors": {
                    "skill_similarity": skill_similarity,
                    "project_experience": project_experience,
                    "domain_knowledge": domain_knowledge,
                    "experience_level": experience_level,
                    "availability": availability,
                    "transfer_readiness": transfer_readiness,
                },
                "shared_skills": shared_skill_names,
                "shared_projects": shared_proj_ids,
                "mentored_by_target": mentored,
            }
        )

    scored.sort(key=lambda item: (-item["total_score"], item["employee"]["id"]))

    return {
        "target_employee": {
            "id": target["id"],
            "name": target["name"],
            "role": target["role"],
            "experience": target["experience"],
            "status": target["status"],
            "availability": target["availability"],
            "department_id": target.get("department_id"),
            "department_name": target.get("department_name"),
            "email": target.get("email"),
        },
        "k": top_k,
        "total_eligible_candidates": len(scored),
        "weights": {
            "skill_similarity": cfg.successor_weight_skill,
            "project_experience": cfg.successor_weight_project,
            "domain_knowledge": cfg.successor_weight_domain,
            "experience_level": cfg.successor_weight_experience,
            "availability": cfg.successor_weight_availability,
            "transfer_readiness": cfg.successor_weight_transfer,
        },
        "candidates": scored[:top_k],
    }
