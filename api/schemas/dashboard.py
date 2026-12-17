from __future__ import annotations

from pydantic import BaseModel


class DashboardSummary(BaseModel):
    open: int = 0
    resolved: int = 0
    resurfaced: int = 0
    awaiting_approval: int = 0
    awaiting_review: int = 0
    resolved_last_7d: int = 0
    resurfaced_last_7d: int = 0
    dlq_depth: int | None = None


class TrendPoint(BaseModel):
    date: str
    open: int = 0
    resolved: int = 0
    resurfaced: int = 0
    total: int = 0
