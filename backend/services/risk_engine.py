"""Knowledge Risk Score (KRS) engine using read-only parameterized Cypher.

Formula:
  KRS = w_dep  * Dependency
      + w_uniq * UniqueKnowledge
      + w_bak  * BackupShortage
      + w_doc  * DocumentationGaps
      + w_trn  * TransferDeficit

All factors are normalized to [0, 100] and weights are loaded from Settings.
"""

from __future__ import annotations

from typing import Any, Optional

from backend.config import Settings, get_settings
from backend.database import Neo4jDatabase
from backend.services.impact_analyzer import EmployeeNotFoundError, analyze_employee_impact

RISK_SUPPLEMENTAL_QUERY = """
MATCH (e:Employee {id: $employee_id})
RETURN COUNT { MATCH (e)-[:HAS_SKILL]->(:Skill) } AS total_skills,
       COUNT { MATCH (e)-[:AUTHORED]->(:Document) } AS authored_docs,
       COUNT { MATCH (e)-[:RESOLVED]->(:Incident) } AS resolved_incidents,
       COUNT { MATCH (e)-[:MENTORS]->(m:Employee) WHERE m.status = "Active" } AS active_mentees,
       COUNT {
         MATCH (e)-[:MANAGES]->(p:Project)
         WHERE NOT EXISTS { MATCH (p)-[:DOCUMENTED_IN]->(:Document) }
       } AS undocumented_managed_projects
"""

TIER_CRITICALITY = {
    "Strategic": 10.0,
    "Enterprise": 8.0,
    "Mid-Market": 5.0,
}


def _clamp_100(value: float) -> float:
    return round(max(0.0, min(100.0, value)), 2)


def classify_risk_level(score: float, settings: Settings) -> str:
    """Map numeric KRS (0-100) to Low / Medium / High / Critical via config thresholds."""
    if score >= settings.risk_threshold_critical:
        return "Critical"
    if score >= settings.risk_threshold_high:
        return "High"
    if score >= settings.risk_threshold_medium:
        return "Medium"
    return "Low"


def calculate_knowledge_risk(
    db: Neo4jDatabase,
    employee_id: str,
    settings: Optional[Settings] = None,
) -> dict[str, Any]:
    """Compute Knowledge Risk Score (KRS), factor breakdown, risk level, and explanation."""
    cfg = settings or get_settings()

    impact = analyze_employee_impact(db=db, employee_id=employee_id)
    supp_rows = db.run_query(RISK_SUPPLEMENTAL_QUERY, {"employee_id": employee_id})
    if not supp_rows:
        raise EmployeeNotFoundError(f"Employee '{employee_id}' was not found.")
    supp = supp_rows[0]

    employee = impact["employee"]
    projects = impact["projects"]
    clients = impact["clients"]
    systems = impact["systems"]
    processes = impact["processes"]
    unique_skills = impact["unique_skills"]

    managed_projects = [p for p in projects if p["relationship_type"] == "MANAGES"]
    spof_projects = [p for p in managed_projects if p["is_spof"]]
    spof_clients = [c for c in clients if c["is_spof"]]
    spof_systems = [s for s in systems if s["is_spof"]]
    spof_processes = [pr for pr in processes if pr["is_spof"]]

    # 1. Dependency (0-100): combines criticality-weighted SPOF share with SPOF volume load
    total_crit = (
        sum(float(p["criticality"]) for p in managed_projects)
        + sum(float(pr["criticality"]) for pr in processes)
        + sum(float(s["criticality"]) for s in systems)
        + sum(TIER_CRITICALITY.get(c["tier"], 5.0) for c in clients)
    )
    spof_crit = (
        sum(float(p["criticality"]) for p in spof_projects)
        + sum(float(pr["criticality"]) for pr in spof_processes)
        + sum(float(s["criticality"]) for s in spof_systems)
        + sum(TIER_CRITICALITY.get(c["tier"], 5.0) for c in spof_clients)
    )
    if total_crit > 0 and spof_crit > 0:
        spof_share = spof_crit / total_crit
        volume_load = min(1.0, spof_crit / 100.0)
        dependency = _clamp_100(100.0 * (0.5 * spof_share + 0.5 * volume_load))
    else:
        dependency = 0.0

    # 2. UniqueKnowledge (0-100): single-holder skills count + ratio of employee's skill profile
    total_skills = int(supp["total_skills"])
    unique_count = len(unique_skills)
    if unique_count > 0:
        count_score = min(1.0, unique_count / 4.0)
        ratio_score = unique_count / max(total_skills, 1)
        unique_knowledge = _clamp_100(100.0 * (0.6 * count_score + 0.4 * ratio_score))
    else:
        unique_knowledge = 0.0

    # 3. BackupShortage (0-100): % of owned/managed projects, processes, systems, clients lacking Active backup
    total_owned_items = len(managed_projects) + len(processes) + len(systems) + len(clients)
    unbacked_items = len(spof_projects) + len(spof_processes) + len(spof_systems) + len(spof_clients)
    backup_shortage = _clamp_100((100.0 * unbacked_items / total_owned_items) if total_owned_items > 0 else 0.0)

    # 4. DocumentationGaps (0-100): undocumented share of owned processes and managed projects
    undoc_procs = sum(1 for pr in processes if not pr["documented"])
    undoc_projs = int(supp["undocumented_managed_projects"])
    if processes and managed_projects:
        proc_gap = undoc_procs / len(processes)
        proj_gap = undoc_projs / len(managed_projects)
        documentation_gaps = _clamp_100(100.0 * (0.7 * proc_gap + 0.3 * proj_gap))
    elif processes:
        documentation_gaps = _clamp_100(100.0 * (undoc_procs / len(processes)))
    elif managed_projects:
        documentation_gaps = _clamp_100(100.0 * (undoc_projs / len(managed_projects)))
    else:
        documentation_gaps = 0.0

    # 5. TransferDeficit (0-100): inverse of backup coverage + active mentees + authored docs
    owned_for_transfer = len(managed_projects) + len(processes)
    if not impact["has_responsibilities"]:
        transfer_deficit = 0.0
    else:
        backed_count = (len(managed_projects) - len(spof_projects)) + (len(processes) - len(spof_processes))
        backup_readiness = (backed_count / owned_for_transfer) if owned_for_transfer > 0 else 1.0
        mentorship_readiness = min(1.0, int(supp["active_mentees"]) / 3.0)
        doc_readiness = min(1.0, int(supp["authored_docs"]) / 5.0)
        readiness = 0.50 * backup_readiness + 0.30 * mentorship_readiness + 0.20 * doc_readiness
        transfer_deficit = _clamp_100(100.0 * (1.0 - readiness))

    krs = _clamp_100(
        cfg.krs_weight_dependency * dependency
        + cfg.krs_weight_unique_knowledge * unique_knowledge
        + cfg.krs_weight_backup_shortage * backup_shortage
        + cfg.krs_weight_documentation_gaps * documentation_gaps
        + cfg.krs_weight_transfer_deficit * transfer_deficit
    )
    risk_level = classify_risk_level(krs, cfg)

    explanation_parts = [
        f"{employee['name']} ({employee['id']}) carries a {risk_level} Knowledge Risk Score of {krs}/100.",
        f"{len(spof_projects)}/{len(managed_projects)} managed projects, "
        f"{len(spof_processes)}/{len(processes)} owned processes, "
        f"{len(spof_systems)}/{len(systems)} connected systems, and "
        f"{len(spof_clients)}/{len(clients)} handled clients currently have no active backup/co-owner.",
    ]
    if unique_count:
        names = ", ".join(s["name"] for s in unique_skills[:4])
        explanation_parts.append(
            f"Holds {unique_count} single-holder skill(s) ({names}) with no active backup specialist."
        )
    if undoc_procs:
        explanation_parts.append(
            f"{undoc_procs} of {len(processes)} owned operational processes lack linked documentation."
        )

    return {
        "employee": employee,
        "knowledge_risk_score": krs,
        "risk_level": risk_level,
        "factors": {
            "dependency": dependency,
            "unique_knowledge": unique_knowledge,
            "backup_shortage": backup_shortage,
            "documentation_gaps": documentation_gaps,
            "transfer_deficit": transfer_deficit,
        },
        "weights": {
            "dependency": cfg.krs_weight_dependency,
            "unique_knowledge": cfg.krs_weight_unique_knowledge,
            "backup_shortage": cfg.krs_weight_backup_shortage,
            "documentation_gaps": cfg.krs_weight_documentation_gaps,
            "transfer_deficit": cfg.krs_weight_transfer_deficit,
        },
        "explanation": " ".join(explanation_parts),
    }
