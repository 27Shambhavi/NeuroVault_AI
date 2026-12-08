"""Pydantic schemas for NeuroVault AI API endpoints."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


class SkillSummary(BaseModel):
    id: str
    name: str
    category: str
    proficiency: int
    experience_years: int


class EmployeeSummary(BaseModel):
    id: str
    name: str
    role: str
    experience: int
    status: str
    availability: int
    department_id: Optional[str] = None
    department_name: Optional[str] = None
    email: Optional[str] = None


class EmployeeDetail(EmployeeSummary):
    skills: list[SkillSummary] = Field(default_factory=list)
    managed_project_count: int = 0
    worked_on_project_count: int = 0
    handled_client_count: int = 0
    owned_process_count: int = 0
    authored_document_count: int = 0
    resolved_incident_count: int = 0


class ImpactedProject(BaseModel):
    id: str
    name: str
    criticality: int
    status: str
    relationship_type: str
    active_backup_count: int
    is_spof: bool


class ImpactedClient(BaseModel):
    id: str
    name: str
    industry: str
    tier: str
    active_handler_count: int
    is_spof: bool


class ImpactedSystem(BaseModel):
    id: str
    name: str
    criticality: int
    environment: str
    category: str
    via: list[str] = Field(default_factory=list)
    active_backup_count: int
    is_spof: bool


class ImpactedProcess(BaseModel):
    id: str
    name: str
    criticality: int
    documented: bool
    active_backup_count: int
    is_spof: bool


class UniqueSkillSPOF(BaseModel):
    id: str
    name: str
    category: str
    proficiency: int
    experience_years: int


class SinglePointsOfFailure(BaseModel):
    projects: list[ImpactedProject] = Field(default_factory=list)
    clients: list[ImpactedClient] = Field(default_factory=list)
    systems: list[ImpactedSystem] = Field(default_factory=list)
    processes: list[ImpactedProcess] = Field(default_factory=list)
    unique_skills: list[UniqueSkillSPOF] = Field(default_factory=list)
    total_spof_count: int = 0


class ImpactSummary(BaseModel):
    affected_projects: int
    affected_clients: int
    affected_systems: int
    affected_processes: int
    spof_projects: int
    spof_clients: int
    spof_systems: int
    spof_processes: int
    undocumented_processes: int
    unique_skills: int


class ImpactReport(BaseModel):
    employee: EmployeeSummary
    already_departed: bool = False
    has_responsibilities: bool = True
    warnings: list[str] = Field(default_factory=list)
    projects: list[ImpactedProject] = Field(default_factory=list)
    clients: list[ImpactedClient] = Field(default_factory=list)
    systems: list[ImpactedSystem] = Field(default_factory=list)
    processes: list[ImpactedProcess] = Field(default_factory=list)
    unique_skills: list[UniqueSkillSPOF] = Field(default_factory=list)
    single_points_of_failure: SinglePointsOfFailure
    summary: ImpactSummary


class SimulateExitResponse(BaseModel):
    simulation_mode: bool = True
    data_mutated: bool = False
    simulated_status: str = "Departed"
    impact: ImpactReport


class RiskFactorBreakdown(BaseModel):
    dependency: float = Field(ge=0.0, le=100.0)
    unique_knowledge: float = Field(ge=0.0, le=100.0)
    backup_shortage: float = Field(ge=0.0, le=100.0)
    documentation_gaps: float = Field(ge=0.0, le=100.0)
    transfer_deficit: float = Field(ge=0.0, le=100.0)


class RiskWeights(BaseModel):
    dependency: float
    unique_knowledge: float
    backup_shortage: float
    documentation_gaps: float
    transfer_deficit: float


class RiskScoreResponse(BaseModel):
    employee: EmployeeSummary
    knowledge_risk_score: float = Field(ge=0.0, le=100.0)
    risk_level: str
    factors: RiskFactorBreakdown
    weights: RiskWeights
    explanation: str


class SuccessorFactorBreakdown(BaseModel):
    skill_similarity: float = Field(ge=0.0, le=100.0)
    project_experience: float = Field(ge=0.0, le=100.0)
    domain_knowledge: float = Field(ge=0.0, le=100.0)
    experience_level: float = Field(ge=0.0, le=100.0)
    availability: float = Field(ge=0.0, le=100.0)
    transfer_readiness: float = Field(ge=0.0, le=100.0)


class SuccessorCandidate(BaseModel):
    employee: EmployeeSummary
    total_score: float = Field(ge=0.0, le=100.0)
    factors: SuccessorFactorBreakdown
    shared_skills: list[str] = Field(default_factory=list)
    shared_projects: list[str] = Field(default_factory=list)
    mentored_by_target: bool = False


class SuccessorWeights(BaseModel):
    skill_similarity: float
    project_experience: float
    domain_knowledge: float
    experience_level: float
    availability: float
    transfer_readiness: float


class SuccessorListResponse(BaseModel):
    target_employee: EmployeeSummary
    k: int
    total_eligible_candidates: int
    weights: SuccessorWeights
    candidates: list[SuccessorCandidate] = Field(default_factory=list)


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    mode: Literal["graphrag", "vector"] = "graphrag"
    top_k: int = Field(default=4, ge=1, le=10)


class CitedSource(BaseModel):
    doc_id: str
    doc_title: str
    doc_type: str
    chunk_id: str
    score: float
    excerpt: str


class ContactPerson(BaseModel):
    id: str
    name: str
    role: str
    status: str


class ChatResponse(BaseModel):
    answer: str
    mode: Literal["graphrag", "vector"]
    grounded: bool
    cited_sources: list[CitedSource] = Field(default_factory=list)
    graph_paths_used: list[str] = Field(default_factory=list)
    recommended_contact: Optional[ContactPerson] = None


class HandoverInitiateRequest(BaseModel):
    employee_id: str
    initiated_by: str = "HR-001"


class ResponsibilityApproval(BaseModel):
    task_id: str
    approved: bool
    successor_id: Optional[str] = None
    reason: Optional[str] = None


class HandoverApproveRequest(BaseModel):
    approver_id: str
    reason: str = Field(min_length=3, max_length=500)
    decisions: list[ResponsibilityApproval] = Field(default_factory=list)


class HandoverRejectRequest(BaseModel):
    approver_id: str
    reason: str = Field(min_length=3, max_length=500)


class HandoverValidateRequest(BaseModel):
    validator_id: str
    completed_task_ids: list[str] = Field(min_length=1)
    notes: str = ""


class HandoverTaskModel(BaseModel):
    id: str
    case_id: str
    title: str
    description: str
    task_type: str
    target_label: str
    target_id: str
    target_name: str
    responsibility_rel: str
    priority: str
    status: str
    proposed_successor_id: Optional[str] = None
    proposed_successor_name: Optional[str] = None
    assigned_successor_id: Optional[str] = None
    due_date: Optional[str] = None
    approval_reason: Optional[str] = None
    approved_by: Optional[str] = None
    approved_at: Optional[str] = None
    validated_by: Optional[str] = None
    validated_at: Optional[str] = None
    validation_notes: Optional[str] = None


class HandoverCaseResponse(BaseModel):
    case_id: str
    employee_id: str
    employee_name: str
    initiated_by: str
    initiated_at: str
    status: str
    no_notice_departure: bool
    checklist_summary: str
    training_suggestions: list[str] = Field(default_factory=list)
    knowledge_gaps: dict = Field(default_factory=dict)
    recovery_bundle: dict = Field(default_factory=dict)
    approved_by: Optional[str] = None
    approved_at: Optional[str] = None
    approval_reason: Optional[str] = None
    rejected_by: Optional[str] = None
    rejected_at: Optional[str] = None
    rejection_reason: Optional[str] = None
    completed_at: Optional[str] = None
    tasks: list[HandoverTaskModel] = Field(default_factory=list)


class AuthenticatedUser(BaseModel):
    username: str
    role: Literal["HR", "Manager", "Employee"]
    department_id: Optional[str] = None
    employee_id: Optional[str] = None


class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=4, max_length=200)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    user: AuthenticatedUser


class AuditLogEntry(BaseModel):
    id: str
    user: str
    role: str
    action: str
    target: str
    timestamp: str
    result: str
    detail: Optional[str] = None


class BackupCoverageItem(BaseModel):
    total: int
    backed: int
    coverage_pct: float


class UndocumentedProcessItem(BaseModel):
    id: str
    name: str
    criticality: int
    owner_id: Optional[str] = None
    owner_name: Optional[str] = None
    department_id: Optional[str] = None


class UniqueSkillOrgItem(BaseModel):
    skill_id: str
    skill_name: str
    category: str
    sole_holder_id: str
    sole_holder_name: str
    department_id: Optional[str] = None


class DepartmentRiskItem(BaseModel):
    department_id: str
    department_name: str
    active_employees: int
    undocumented_processes: int
    unique_skills: int
    avg_krs_score: float


class TopRiskEmployeeItem(BaseModel):
    id: str
    name: str
    role: str
    department_id: Optional[str] = None
    department_name: Optional[str] = None
    knowledge_risk_score: float
    risk_level: str


class OrgResilienceResponse(BaseModel):
    active_employees: int
    departed_employees: int
    overall_backup_coverage_pct: float
    backup_coverage: dict[str, BackupCoverageItem] = Field(default_factory=dict)
    undocumented_processes_count: int
    undocumented_processes: list[UndocumentedProcessItem] = Field(default_factory=list)
    unique_skills_count: int
    unique_skills: list[UniqueSkillOrgItem] = Field(default_factory=list)
    department_risk: list[DepartmentRiskItem] = Field(default_factory=list)
    top_risk_employees: list[TopRiskEmployeeItem] = Field(default_factory=list)


class GraphNodeOption(BaseModel):
    id: str
    name: str
    label: str


class GraphNeighborhoodNode(BaseModel):
    id: str
    name: str
    group: str
    status: Optional[str] = None
    criticality: Optional[int] = None


class GraphNeighborhoodEdge(BaseModel):
    source: str
    target: str
    type: str


class GraphNeighborhoodResponse(BaseModel):
    center_id: str
    node_count: int
    edge_count: int
    nodes: list[GraphNeighborhoodNode] = Field(default_factory=list)
    edges: list[GraphNeighborhoodEdge] = Field(default_factory=list)
