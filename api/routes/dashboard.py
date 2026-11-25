from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from api.auth import Principal, get_principal, require_role
from api.schemas.dashboard import DashboardSummary, TrendPoint
from api.services.dashboard import summary, trend
from db.session import SessionLocal

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummary)
def dashboard_summary(
    principal: Principal = Depends(get_principal),
) -> DashboardSummary:
    require_role(principal, "viewer", "responder", "approver", "admin")
    with SessionLocal() as session:
        return summary(session, principal)


@router.get("/trend", response_model=list[TrendPoint])
def dashboard_trend(
    days: int = Query(default=7, ge=1, le=30),
    principal: Principal = Depends(get_principal),
) -> list[TrendPoint]:
    require_role(principal, "viewer", "responder", "approver", "admin")
    with SessionLocal() as session:
        return trend(session, principal, days=days)
