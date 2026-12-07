"""Load the generated Nexora Technologies dataset into Neo4j.

Uses parameterized UNWIND batch queries exclusively (never string concatenation).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from backend.database import Neo4jDatabase
from datasets.generate_data import DATA_DIR, generate_dataset


NODE_MERGE_QUERIES: list[tuple[str, str]] = [
    (
        "departments",
        """
        UNWIND $rows AS row
        MERGE (d:Department {id: row.id})
        SET d.name = row.name
        """,
    ),
    (
        "skills",
        """
        UNWIND $rows AS row
        MERGE (s:Skill {id: row.id})
        SET s.name = row.name,
            s.category = row.category
        """,
    ),
    (
        "employees",
        """
        UNWIND $rows AS row
        MERGE (e:Employee {id: row.id})
        SET e.name = row.name,
            e.role = row.role,
            e.experience = row.experience,
            e.status = row.status,
            e.availability = row.availability,
            e.department_id = row.department_id,
            e.email = row.email
        """,
    ),
    (
        "clients",
        """
        UNWIND $rows AS row
        MERGE (c:Client {id: row.id})
        SET c.name = row.name,
            c.industry = row.industry,
            c.tier = row.tier
        """,
    ),
    (
        "systems",
        """
        UNWIND $rows AS row
        MERGE (sys:System {id: row.id})
        SET sys.name = row.name,
            sys.criticality = row.criticality,
            sys.environment = row.environment,
            sys.category = row.category
        """,
    ),
    (
        "projects",
        """
        UNWIND $rows AS row
        MERGE (p:Project {id: row.id})
        SET p.name = row.name,
            p.criticality = row.criticality,
            p.status = row.status,
            p.description = row.description
        """,
    ),
    (
        "processes",
        """
        UNWIND $rows AS row
        MERGE (pr:Process {id: row.id})
        SET pr.name = row.name,
            pr.criticality = row.criticality,
            pr.documented = row.documented
        """,
    ),
    (
        "documents",
        """
        UNWIND $rows AS row
        MERGE (doc:Document {id: row.id})
        SET doc.title = row.title,
            doc.doc_type = row.doc_type,
            doc.created_at = row.created_at,
            doc.summary = row.summary,
            doc.file_path = row.file_path
        """,
    ),
    (
        "incidents",
        """
        UNWIND $rows AS row
        MERGE (inc:Incident {id: row.id})
        SET inc.title = row.title,
            inc.severity = row.severity,
            inc.resolved_at = row.resolved_at,
            inc.status = row.status
        """,
    ),
    (
        "decisions",
        """
        UNWIND $rows AS row
        MERGE (dec:Decision {id: row.id})
        SET dec.title = row.title,
            dec.date = row.date,
            dec.rationale = row.rationale
        """,
    ),
]


REL_MERGE_QUERIES: list[tuple[str, str]] = [
    (
        "WORKS_IN",
        """
        UNWIND $rows AS row
        MATCH (e:Employee {id: row.from_id}), (d:Department {id: row.to_id})
        MERGE (e)-[:WORKS_IN]->(d)
        """,
    ),
    (
        "HAS_SKILL",
        """
        UNWIND $rows AS row
        MATCH (e:Employee {id: row.from_id}), (s:Skill {id: row.to_id})
        MERGE (e)-[r:HAS_SKILL]->(s)
        SET r.proficiency = row.proficiency,
            r.experience_years = row.experience_years
        """,
    ),
    (
        "MANAGES",
        """
        UNWIND $rows AS row
        MATCH (e:Employee {id: row.from_id}), (p:Project {id: row.to_id})
        MERGE (e)-[:MANAGES]->(p)
        """,
    ),
    (
        "WORKED_ON",
        """
        UNWIND $rows AS row
        MATCH (e:Employee {id: row.from_id}), (p:Project {id: row.to_id})
        MERGE (e)-[:WORKED_ON]->(p)
        """,
    ),
    (
        "MENTORS",
        """
        UNWIND $rows AS row
        MATCH (a:Employee {id: row.from_id}), (b:Employee {id: row.to_id})
        MERGE (a)-[:MENTORS]->(b)
        """,
    ),
    (
        "HANDLES",
        """
        UNWIND $rows AS row
        MATCH (e:Employee {id: row.from_id}), (c:Client {id: row.to_id})
        MERGE (e)-[:HANDLES]->(c)
        """,
    ),
    (
        "AUTHORED",
        """
        UNWIND $rows AS row
        MATCH (e:Employee {id: row.from_id}), (doc:Document {id: row.to_id})
        MERGE (e)-[:AUTHORED]->(doc)
        """,
    ),
    (
        "AUTHORED_DECISION",
        """
        UNWIND $rows AS row
        MATCH (e:Employee {id: row.from_id}), (dec:Decision {id: row.to_id})
        MERGE (e)-[:AUTHORED]->(dec)
        """,
    ),
    (
        "RESOLVED",
        """
        UNWIND $rows AS row
        MATCH (e:Employee {id: row.from_id}), (inc:Incident {id: row.to_id})
        MERGE (e)-[:RESOLVED]->(inc)
        """,
    ),
    (
        "OWNS_PROCESS",
        """
        UNWIND $rows AS row
        MATCH (e:Employee {id: row.from_id}), (pr:Process {id: row.to_id})
        MERGE (e)-[:OWNS_PROCESS]->(pr)
        """,
    ),
    (
        "BACKUP_FOR_PROJECT",
        """
        UNWIND $rows AS row
        MATCH (e:Employee {id: row.from_id}), (p:Project {id: row.to_id})
        MERGE (e)-[:BACKUP_FOR]->(p)
        """,
    ),
    (
        "BACKUP_FOR_PROCESS",
        """
        UNWIND $rows AS row
        MATCH (e:Employee {id: row.from_id}), (pr:Process {id: row.to_id})
        MERGE (e)-[:BACKUP_FOR]->(pr)
        """,
    ),
    (
        "BACKUP_FOR_SYSTEM",
        """
        UNWIND $rows AS row
        MATCH (e:Employee {id: row.from_id}), (sys:System {id: row.to_id})
        MERGE (e)-[:BACKUP_FOR]->(sys)
        """,
    ),
    (
        "REQUIRES_PROJECT",
        """
        UNWIND $rows AS row
        MATCH (p:Project {id: row.from_id}), (s:Skill {id: row.to_id})
        MERGE (p)-[:REQUIRES]->(s)
        """,
    ),
    (
        "REQUIRES_PROCESS",
        """
        UNWIND $rows AS row
        MATCH (pr:Process {id: row.from_id}), (s:Skill {id: row.to_id})
        MERGE (pr)-[:REQUIRES]->(s)
        """,
    ),
    (
        "DEPENDS_ON_PROJECT_SYSTEM",
        """
        UNWIND $rows AS row
        MATCH (p:Project {id: row.from_id}), (sys:System {id: row.to_id})
        MERGE (p)-[:DEPENDS_ON]->(sys)
        """,
    ),
    (
        "DEPENDS_ON_PROCESS_SYSTEM",
        """
        UNWIND $rows AS row
        MATCH (pr:Process {id: row.from_id}), (sys:System {id: row.to_id})
        MERGE (pr)-[:DEPENDS_ON]->(sys)
        """,
    ),
    (
        "DEPENDS_ON_SYSTEM_SYSTEM",
        """
        UNWIND $rows AS row
        MATCH (a:System {id: row.from_id}), (b:System {id: row.to_id})
        MERGE (a)-[:DEPENDS_ON]->(b)
        """,
    ),
    (
        "SERVES",
        """
        UNWIND $rows AS row
        MATCH (p:Project {id: row.from_id}), (c:Client {id: row.to_id})
        MERGE (p)-[:SERVES]->(c)
        """,
    ),
    (
        "DOCUMENTED_IN_PROJECT",
        """
        UNWIND $rows AS row
        MATCH (p:Project {id: row.from_id}), (doc:Document {id: row.to_id})
        MERGE (p)-[:DOCUMENTED_IN]->(doc)
        """,
    ),
    (
        "DOCUMENTED_IN_PROCESS",
        """
        UNWIND $rows AS row
        MATCH (pr:Process {id: row.from_id}), (doc:Document {id: row.to_id})
        MERGE (pr)-[:DOCUMENTED_IN]->(doc)
        """,
    ),
    (
        "DOCUMENTED_IN_SYSTEM",
        """
        UNWIND $rows AS row
        MATCH (sys:System {id: row.from_id}), (doc:Document {id: row.to_id})
        MERGE (sys)-[:DOCUMENTED_IN]->(doc)
        """,
    ),
    (
        "AFFECTS_SYSTEM",
        """
        UNWIND $rows AS row
        MATCH (inc:Incident {id: row.from_id}), (sys:System {id: row.to_id})
        MERGE (inc)-[:AFFECTS]->(sys)
        """,
    ),
    (
        "AFFECTS_PROJECT",
        """
        UNWIND $rows AS row
        MATCH (inc:Incident {id: row.from_id}), (p:Project {id: row.to_id})
        MERGE (inc)-[:AFFECTS]->(p)
        """,
    ),
]


def load_into_neo4j(db: Neo4jDatabase, data_dir: Path = DATA_DIR) -> dict[str, Any]:
    """Load generated JSON nodes and relationships into Neo4j."""
    nodes_file = data_dir / "nodes.json"
    rels_file = data_dir / "relationships.json"
    if not nodes_file.exists() or not rels_file.exists():
        generate_dataset(output_dir=data_dir)

    nodes_data = json.loads(nodes_file.read_text(encoding="utf-8"))
    rels_data = json.loads(rels_file.read_text(encoding="utf-8"))

    db.verify_connectivity()
    db.apply_constraints()

    for key, cypher in NODE_MERGE_QUERIES:
        rows = nodes_data.get(key, [])
        if rows:
            db.run_write(cypher, {"rows": rows})

    for key, cypher in REL_MERGE_QUERIES:
        rows = rels_data.get(key, [])
        if rows:
            db.run_write(cypher, {"rows": rows})

    return {
        "labels": db.get_label_counts(),
        "relationships": db.get_relationship_counts(),
    }


def main() -> int:
    db = Neo4jDatabase()
    try:
        summary = load_into_neo4j(db)
        print("Loaded Nexora Technologies graph successfully.")
        print("Node counts per label:")
        for label, count in summary["labels"].items():
            print(f"  {label}: {count}")
        print("Relationship counts:")
        for rel, count in summary["relationships"].items():
            print(f"  {rel}: {count}")
        return 0
    except Exception as exc:
        print(f"Failed to load data into Neo4j: {exc}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
