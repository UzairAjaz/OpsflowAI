from __future__ import annotations

import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
_RoutingFallback = Literal["project_branch", "manual_review", "analysis_only"]


def _validate_branch(value: str) -> str:
    cleaned = value.strip()
    if (
        not _BRANCH_RE.match(cleaned)
        or ".." in cleaned
        or cleaned.endswith("/")
        or cleaned.endswith(".lock")
    ):
        raise ValueError("target_branch must be a valid Git branch name")
    return cleaned


def _validate_route_uniqueness(routes: list["ProjectRouteInput"]) -> None:
    seen: set[str] = set()
    for route in routes:
        if route.source_log_group in seen:
            raise ValueError(
                f"duplicate route for source_log_group: {route.source_log_group}"
            )
        seen.add(route.source_log_group)


class ProjectRouteInput(BaseModel):
    source_log_group: str = Field(min_length=1, max_length=512)
    target_branch: str = Field(default="main", min_length=1, max_length=255)
    environment: str | None = Field(default=None, max_length=64)

    @field_validator("source_log_group")
    @classmethod
    def _log_group_is_valid(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("source_log_group is required")
        return cleaned

    @field_validator("target_branch")
    @classmethod
    def _branch_is_valid(cls, value: str) -> str:
        return _validate_branch(value)

    @field_validator("environment")
    @classmethod
    def _environment_is_clean(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ProjectRouteRead(BaseModel):
    route_id: UUID
    source_log_group: str
    target_branch: str
    environment: str | None = None
    enabled: bool = True
    created_at: datetime
    updated_at: datetime


class ProjectCreate(BaseModel):
    tenant_id: str | None = Field(default=None, max_length=64)
    service: str = Field(min_length=1, max_length=128)
    repo_url: str | None = Field(default=None, max_length=512)
    repo_full_name: str | None = Field(default=None, max_length=255)
    repo_path: str = Field(default="", max_length=255)
    target_branch: str = Field(default="main", min_length=1, max_length=64)
    routing_fallback: _RoutingFallback = "project_branch"
    routes: list[ProjectRouteInput] = Field(default_factory=list, max_length=50)
    github_installation_id: int | None = Field(default=None, ge=1)
    ingestion_mode: Literal["cloudwatch_poll", "legacy_sqs"] = "cloudwatch_poll"
    test_command: str | None = Field(default=None, max_length=2000)
    local_repo_root: str | None = Field(default=None, max_length=512)
    language: str = Field(default="python", max_length=32)
    log_group: str | None = Field(default=None, max_length=255)
    enabled: bool = True
    code_fix_enabled: bool = True
    health_scan_enabled: bool = False
    health_auto_fix_enabled: bool = False
    health_excluded_paths: str | None = Field(default=None, max_length=4000)
    health_severity_threshold: Literal["low", "medium", "high", "critical"] = "low"
    health_scan_interval_minutes: int = Field(default=1440, ge=1, le=43200)

    @field_validator("target_branch")
    @classmethod
    def _branch_is_valid(cls, value: str) -> str:
        return _validate_branch(value)

    @model_validator(mode="after")
    def _require_repo(self) -> "ProjectCreate":
        if not (self.repo_full_name or self.repo_url):
            raise ValueError("repo_url or repo_full_name is required")
        _validate_route_uniqueness(self.routes)
        return self


class ProjectUpdate(BaseModel):
    repo_url: str | None = Field(default=None, max_length=512)
    repo_full_name: str | None = Field(default=None, max_length=255)
    repo_path: str | None = Field(default=None, max_length=255)
    target_branch: str | None = Field(default=None, min_length=1, max_length=64)
    routing_fallback: _RoutingFallback | None = None
    routes: list[ProjectRouteInput] | None = Field(default=None, max_length=50)
    github_installation_id: int | None = Field(default=None, ge=1)
    ingestion_mode: Literal["cloudwatch_poll", "legacy_sqs"] | None = None
    test_command: str | None = Field(default=None, max_length=2000)
    local_repo_root: str | None = Field(default=None, max_length=512)
    language: str | None = Field(default=None, max_length=32)
    log_group: str | None = Field(default=None, max_length=255)
    enabled: bool | None = None
    code_fix_enabled: bool | None = None
    health_scan_enabled: bool | None = None
    health_auto_fix_enabled: bool | None = None
    health_excluded_paths: str | None = Field(default=None, max_length=4000)
    health_severity_threshold: Literal["low", "medium", "high", "critical"] | None = None
    health_scan_interval_minutes: int | None = Field(default=None, ge=1, le=43200)

    @field_validator("target_branch")
    @classmethod
    def _branch_is_valid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _validate_branch(value)

    @model_validator(mode="after")
    def _routes_are_unique(self) -> "ProjectUpdate":
        if self.routes is not None:
            _validate_route_uniqueness(self.routes)
        return self


class ProjectRead(BaseModel):
    mapping_id: UUID
    tenant_id: str
    service: str
    repo_full_name: str
    repo_url: str
    repo_path: str
    target_branch: str
    routing_fallback: str
    routes: list[ProjectRouteRead] = Field(default_factory=list)
    github_installation_id: int | None = None
    ingestion_mode: str = "cloudwatch_poll"
    ingestion_status: str = "pending"
    ingestion_last_error: str | None = None
    last_ingested_at: datetime | None = None
    test_command: str | None = None
    local_repo_root: str | None = None
    language: str
    log_group: str | None = None
    enabled: bool
    code_fix_enabled: bool
    effective_code_fix_enabled: bool
    health_scan_enabled: bool = False
    health_auto_fix_enabled: bool = False
    health_excluded_paths: str | None = None
    health_severity_threshold: str = "low"
    health_scan_interval_minutes: int = 1440
    last_health_scan_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class KillSwitchUpdate(BaseModel):
    enabled: bool
    reason: str | None = Field(default=None, max_length=1000)


class ProjectKillSwitch(BaseModel):
    mapping_id: UUID
    tenant_id: str
    service: str
    enabled: bool
    code_fix_enabled: bool
    effective_enabled: bool


class KillSwitchState(BaseModel):
    environment_enabled: bool
    global_enabled: bool
    global_effective: bool
    analysis_only: bool
    projects: list[ProjectKillSwitch]
