// =============================================================================
// NeuroVault AI - Neo4j Constraints & Indexes
// Compatible with Neo4j 5.x (Enterprise & Community)
// Every node label enforces uniqueness on `id`, which also creates a backing
// range index for fast MERGE and MATCH lookups.
// =============================================================================

CREATE CONSTRAINT employee_id_unique IF NOT EXISTS
FOR (e:Employee) REQUIRE e.id IS UNIQUE;

CREATE CONSTRAINT department_id_unique IF NOT EXISTS
FOR (d:Department) REQUIRE d.id IS UNIQUE;

CREATE CONSTRAINT project_id_unique IF NOT EXISTS
FOR (p:Project) REQUIRE p.id IS UNIQUE;

CREATE CONSTRAINT skill_id_unique IF NOT EXISTS
FOR (s:Skill) REQUIRE s.id IS UNIQUE;

CREATE CONSTRAINT client_id_unique IF NOT EXISTS
FOR (c:Client) REQUIRE c.id IS UNIQUE;

CREATE CONSTRAINT document_id_unique IF NOT EXISTS
FOR (doc:Document) REQUIRE doc.id IS UNIQUE;

CREATE CONSTRAINT system_id_unique IF NOT EXISTS
FOR (sys:System) REQUIRE sys.id IS UNIQUE;

CREATE CONSTRAINT process_id_unique IF NOT EXISTS
FOR (pr:Process) REQUIRE pr.id IS UNIQUE;

CREATE CONSTRAINT incident_id_unique IF NOT EXISTS
FOR (inc:Incident) REQUIRE inc.id IS UNIQUE;

CREATE CONSTRAINT decision_id_unique IF NOT EXISTS
FOR (dec:Decision) REQUIRE dec.id IS UNIQUE;

CREATE CONSTRAINT chunk_id_unique IF NOT EXISTS
FOR (kc:KnowledgeChunk) REQUIRE kc.id IS UNIQUE;

CREATE CONSTRAINT handover_task_id_unique IF NOT EXISTS
FOR (ht:HandoverTask) REQUIRE ht.id IS UNIQUE;

CREATE CONSTRAINT handover_case_id_unique IF NOT EXISTS
FOR (hc:HandoverCase) REQUIRE hc.id IS UNIQUE;

CREATE CONSTRAINT user_account_username_unique IF NOT EXISTS
FOR (u:UserAccount) REQUIRE u.username IS UNIQUE;

CREATE CONSTRAINT audit_log_id_unique IF NOT EXISTS
FOR (a:AuditLog) REQUIRE a.id IS UNIQUE;

// Secondary indexes for frequent filter and lookup predicates
CREATE INDEX employee_name_idx IF NOT EXISTS
FOR (e:Employee) ON (e.name);

CREATE INDEX employee_status_idx IF NOT EXISTS
FOR (e:Employee) ON (e.status);

CREATE INDEX project_criticality_idx IF NOT EXISTS
FOR (p:Project) ON (p.criticality);

CREATE INDEX skill_name_idx IF NOT EXISTS
FOR (s:Skill) ON (s.name);

CREATE INDEX system_name_idx IF NOT EXISTS
FOR (sys:System) ON (sys.name);
