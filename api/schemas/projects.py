from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class ProjectCreate(BaseModel):
    tenant_id: str | None = Field(default=None, max_length=64)
    service: str = Field(min_length=1, max_length=128)
    repo_url: str | None = Field(default=None, max_length=512)
    repo_full_name: str | None = Field(default=None, max_length=255)
    repo_path: str = Field(default="", max_length=255)
    base_branch: str = Field(default="main", min_length=1, max_length=64)
    test_command: str | None = Field(default=None, max_length=2000)
    local_repo_root: str | None = Field(default=None, max_length=512)
    language: str = Field(default="python", max_length=32)
    log_group: str | None = Field(default=None, max_length=255)
    enabled: bool = True
    code_fix_enabled: bool = True

    @model_validator(mode="after")
    def _require_repo(self) -> "ProjectCreate":
        if not (self.repo_full_name or self.repo_url):
            raise ValueError("repo_url or repo_full_name is required")
        return self


class ProjectUpdate(BaseModel):
    repo_url: str | None = Field(default=None, max_length=512)
    repo_full_name: str | None = Field(default=None, max_length=255)
    repo_path: str | None = Field(default=None, max_length=255)
    base_branch: str | None = Field(default=None, min_length=1, max_length=64)
    test_command: str | None = Field(default=None, max_length=2000)
    local_repo_root: str | None = Field(default=None, max_length=512)
    language: str | None = Field(default=None, max_length=32)
    log_group: str | None = Field(default=None, max_length=255)
    enabled: bool | None = None
    code_fix_enabled: bool | None = None


class ProjectRead(BaseModel):
    mapping_id: UUID
    tenant_id: str
    service: str
    repo_full_name: str
    repo_url: str
    repo_path: str
    base_branch: str
    test_command: str | None = None
    local_repo_root: str | None = None
    language: str
    log_group: str | None = None
    enabled: bool
    code_fix_enabled: bool
    effective_code_fix_enabled: bool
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
