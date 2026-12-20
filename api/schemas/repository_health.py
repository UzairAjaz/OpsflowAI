from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class HealthAgentRead(BaseModel):
    name: str
    description: str
    version: str
    supports_llm: bool = False
    categories: list[str] = Field(default_factory=list)


class HealthScanCreate(BaseModel):
    mapping_id: UUID
    agents: list[str] | None = Field(default=None, max_length=20)
    use_llm: bool = False
    branch: str | None = Field(default=None, max_length=255)


class HealthScanRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    scan_id: UUID
    tenant_id: str
    mapping_id: UUID
    trigger: str
    status: str
    requested_by: str | None = None
    requested_agents: list[str] = Field(default_factory=list)
    use_llm: bool = False
    base_branch: str
    base_commit_sha: str | None = None
    scanner_version: str | None = None
    model_name: str | None = None
    stats: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


class HealthFindingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    finding_id: UUID
    tenant_id: str
    mapping_id: UUID
    last_scan_id: UUID | None = None
    fingerprint: str
    agent: str
    rule_id: str
    category: str
    severity: str
    confidence: float
    status: str
    source: str
    auto_fixable: bool
    file_path: str
    line_start: int | None = None
    line_end: int | None = None
    title: str
    explanation: str
    evidence: dict[str, Any] = Field(default_factory=dict)
    suggested_fix: str | None = None
    branch_name: str | None = None
    pr_number: int | None = None
    pr_url: str | None = None
    pr_state: str | None = None
    fix_commit_sha: str | None = None
    ci_status: str | None = None
    fix_status: str | None = None
    fix_error: str | None = None
    decision_reason: str | None = None
    feedback: dict[str, Any] = Field(default_factory=dict)
    first_seen_at: datetime
    last_seen_at: datetime
    ignored_at: datetime | None = None
    resolved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class HealthFindingListResponse(BaseModel):
    items: list[HealthFindingRead] = Field(default_factory=list)
    total: int = 0


class HealthScanDetail(HealthScanRead):
    findings: list[HealthFindingRead] = Field(default_factory=list)


class HealthFindingDecision(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class HealthFindingFeedback(BaseModel):
    decision: Literal["accepted", "rejected", "false_positive"]
    note: str | None = Field(default=None, max_length=1000)


class HealthFixResponse(BaseModel):
    status: str
    finding_id: str
    pr_number: int | None = None
    pr_url: str | None = None
    branch: str | None = None
    commit_sha: str | None = None
    ci: dict[str, Any] | None = None
    error: str | None = None
    reason: str | None = None
    errors: list[str] | None = None


class HealthSwitchUpdate(BaseModel):
    enabled: bool
    reason: str | None = Field(default=None, max_length=1000)


class HealthStatusRead(BaseModel):
    environment_enabled: bool
    global_enabled: bool
    global_effective: bool
    platform_kill_switch_active: bool = False
    analysis_only: bool = False
    project_enabled: bool | None = None
    project_scan_enabled: bool | None = None
    project_auto_fix_enabled: bool | None = None
    enabled: bool
    llm_enabled: bool = False


class ProjectHealthSummary(BaseModel):
    mapping_id: UUID
    tenant_id: str
    service: str
    repo_full_name: str
    health_scan_enabled: bool
    health_auto_fix_enabled: bool
    effective_enabled: bool
    severity_threshold: str
    last_health_scan_at: datetime | None = None
    open_findings: int = 0
    critical_findings: int = 0
    high_findings: int = 0
    draft_prs: int = 0
    last_scan_status: str | None = None
    last_scan_at: datetime | None = None


class HealthSummary(BaseModel):
    enabled: bool
    llm_enabled: bool = False
    total_projects: int = 0
    projects_with_findings: int = 0
    open_findings: int = 0
    auto_fixable_findings: int = 0
    draft_prs_open: int = 0
    findings_by_severity: dict[str, int] = Field(default_factory=dict)
    findings_by_status: dict[str, int] = Field(default_factory=dict)
    findings_by_category: dict[str, int] = Field(default_factory=dict)
    findings_by_agent: dict[str, int] = Field(default_factory=dict)
    last_scan_at: datetime | None = None
    projects: list[ProjectHealthSummary] = Field(default_factory=list)


__all__ = [
    "HealthAgentRead",
    "HealthFindingDecision",
    "HealthFindingFeedback",
    "HealthFindingListResponse",
    "HealthFindingRead",
    "HealthFixResponse",
    "HealthScanCreate",
    "HealthScanDetail",
    "HealthScanRead",
    "HealthStatusRead",
    "HealthSummary",
    "HealthSwitchUpdate",
    "ProjectHealthSummary",
]
