"""Pydantic schemas for NeuroVault AI API endpoints."""

from __future__ import annotations

from typing import Optional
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
