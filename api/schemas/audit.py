from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class AuditEventRead(BaseModel):
    log_id: UUID
    tenant_id: str
    incident_id: UUID | None = None
    project_id: UUID | None = None
    project_name: str | None = None
    action: str
    actor: str
    actor_user_id: UUID | None = None
    ip: str | None = None
    user_agent: str | None = None
    details: dict = Field(default_factory=dict)
    created_at: datetime


__all__ = ["AuditEventRead"]
