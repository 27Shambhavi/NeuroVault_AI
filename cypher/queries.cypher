// =============================================================================
// NeuroVault AI - Phase 1 Verification & Inspection Cypher Queries
// =============================================================================

// 1. Verify node counts per label
MATCH (n)
UNWIND labels(n) AS label
RETURN label, count(*) AS count
ORDER BY label;

// 2. Verify relationship counts per type
MATCH ()-[r]->()
RETURN type(r) AS relationship_type, count(*) AS count
ORDER BY relationship_type;

// 3. Show Rajesh Sharma's dependency graph (run in Neo4j Browser for visual graph)
MATCH (e:Employee {id: "EMP-001"})-[r]-(neighbor)
RETURN e, r, neighbor
LIMIT 150;

// 4. Tabular summary of Rajesh Sharma's key dependencies
MATCH (e:Employee {id: "EMP-001"})
OPTIONAL MATCH (e)-[:MANAGES]->(p:Project)
OPTIONAL MATCH (e)-[:HANDLES]->(c:Client)
OPTIONAL MATCH (e)-[:OWNS_PROCESS]->(pr:Process)
OPTIONAL MATCH (pr)-[:DEPENDS_ON]->(sys:System)
OPTIONAL MATCH (e)-[:HAS_SKILL]->(sk:Skill)
RETURN e.name AS employee,
       count(DISTINCT p) AS managed_projects,
       count(DISTINCT c) AS handled_clients,
       count(DISTINCT pr) AS owned_processes,
       count(DISTINCT sys) AS payment_systems,
       count(DISTINCT sk) AS skills;

// 5. Find projects with NO active backup manager
MATCH (p:Project)
WHERE NOT EXISTS {
  MATCH (b:Employee)-[:BACKUP_FOR]->(p)
  WHERE b.status = "Active"
}
RETURN p.id AS project_id, p.name AS project_name, p.criticality AS criticality
ORDER BY p.criticality DESC, p.id;

// 6. Find single-holder skills (skills held by only ONE active employee)
MATCH (e:Employee)-[:HAS_SKILL]->(s:Skill)
WHERE e.status = "Active"
WITH s, collect(e) AS holders
WHERE size(holders) = 1
RETURN s.id AS skill_id, s.name AS skill_name, holders[0].id AS sole_holder_id, holders[0].name AS sole_holder_name
ORDER BY s.id;

// 7. Find undocumented processes
MATCH (pr:Process)
WHERE NOT (pr)-[:DOCUMENTED_IN]->(:Document)
RETURN pr.id AS process_id, pr.name AS process_name, pr.criticality AS criticality
ORDER BY pr.criticality DESC, pr.id;

// 8. Verify departed employee nodes are preserved with history
MATCH (e:Employee {status: "Departed"})
OPTIONAL MATCH (e)-[r]->(target)
RETURN e.id AS employee_id, e.name AS name, e.status AS status, type(r) AS relation, count(target) AS count
ORDER BY relation;
