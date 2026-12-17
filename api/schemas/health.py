from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class IntegrationHealth(BaseModel):
    name: str
    status: str
    latency_ms: int | None = None
    detail: str = ""


class HealthResponse(BaseModel):
    checked_at: datetime
    integrations: list[IntegrationHealth] = Field(default_factory=list)
