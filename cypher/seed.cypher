// =============================================================================
// NeuroVault AI - Reference Cypher Seed (Core Planted Showcase Subgraph)
// Note: Full 150-employee Nexora Technologies dataset is loaded via
//       `python -m datasets.load_neo4j` using parameterized UNWIND queries.
// This script is safe and idempotent (MERGE) for quick inspection in Neo4j Browser.
// =============================================================================

MERGE (d1:Department {id: "DEPT-001"})
SET d1.name = "Payments & Core Banking";

MERGE (rajesh:Employee {id: "EMP-001"})
SET rajesh.name = "Rajesh Sharma",
    rajesh.role = "Principal Payment Architect",
    rajesh.experience = 8,
    rajesh.status = "Active",
    rajesh.availability = 20,
    rajesh.department_id = "DEPT-001",
    rajesh.email = "rajesh.sharma@nexora.tech";

MERGE (rajesh)-[:WORKS_IN]->(d1);

MERGE (priya:Employee {id: "EMP-002"})
SET priya.name = "Priya Nair",
    priya.role = "Staff Payment Architect",
    priya.experience = 7,
    priya.status = "Active",
    priya.availability = 75,
    priya.department_id = "DEPT-001",
    priya.email = "priya.nair@nexora.tech";

MERGE (priya)-[:WORKS_IN]->(d1);
MERGE (rajesh)-[:MENTORS]->(priya);
