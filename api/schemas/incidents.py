from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from api.schemas.projects import ProjectRouteRead


class ProjectSummary(BaseModel):
    mapping_id: UUID | None = None
    tenant_id: str
    service: str
    repo_full_name: str | None = None
    repo_url: str | None = None
    target_branch: str | None = None
    routing_fallback: str | None = None
    test_command: str | None = None
    local_repo_root: str | None = None
    log_group: str | None = None
    enabled: bool = True
    code_fix_enabled: bool = True


class IncidentSummary(BaseModel):
    incident_id: UUID
    thread_id: str
    tenant_id: str
    service: str
    environment: str | None = None
    error_class: str | None = None
    error_message: str | None = None
    severity: str
    status: str
    stage: str
    approval_type: str | None = None
    occurrences: int = 1
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    created_at: datetime
    file_path: str | None = None
    line_number: int | None = None
    commit_sha: str | None = None
    fix_status: str | None = None
    ci_status: str | None = None
    pr_number: int | None = None
    pr_url: str | None = None
    pr_state: str | None = None
    verification_status: str | None = None
    analysis_only: bool = False


class IncidentListResponse(BaseModel):
    items: list[IncidentSummary]
    next_cursor: str | None = None
    total: int


class TimelineEvent(BaseModel):
    type: str
    label: str
    timestamp: datetime
    actor: str = "system"
    details: dict[str, Any] = Field(default_factory=dict)


class IncidentDetail(IncidentSummary):
    source: str
    log_group: str | None = None
    log_stream: str | None = None
    error_fingerprint: str | None = None
    trace_id: str | None = None
    request_id: str | None = None
    stack_trace: str | None = None
    fix_error: str | None = None
    branch_name: str | None = None
    patch_diff: str | None = None
    validation_result: dict[str, Any] | None = None
    model_name: str | None = None
    fix_commit_sha: str | None = None
    merged_at: datetime | None = None
    merge_commit_sha: str | None = None
    verification_started_at: datetime | None = None
    verification_deadline: datetime | None = None
    revert_pr_number: int | None = None
    revert_pr_url: str | None = None
    revert_status: str | None = None
    resolved_at: datetime | None = None
    resolved_target_branch: str | None = None
    route_id: UUID | None = None
    routing_source: str | None = None
    routing_route: ProjectRouteRead | None = None
    project: ProjectSummary | None = None
    timeline: list[TimelineEvent] = Field(default_factory=list)


class IncidentActionRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class IncidentActionResponse(BaseModel):
    status: str
    thread_id: str
    detail: dict[str, Any] = Field(default_factory=dict)
