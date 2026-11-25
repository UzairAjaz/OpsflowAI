from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ApprovalQueueItem(BaseModel):
    thread_id: str
    approval_type: str
    tenant_id: str
    service: str
    error_class: str | None = None
    error_message: str | None = None
    severity: str
    status: str
    created_at: datetime
    approval_requested_at: datetime | None = None
    pr_number: int | None = None
    pr_url: str | None = None
    ci_status: str | None = None
    fix_status: str | None = None
    occurrences: int = 1


class ApprovalQueueResponse(BaseModel):
    items: list[ApprovalQueueItem] = Field(default_factory=list)
    total: int = 0
