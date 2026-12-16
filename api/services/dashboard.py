from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.auth import Principal
from api.schemas.dashboard import DashboardSummary, TrendPoint
from api.services.aws import dlq_depth
from api.services.tenancy import tenant_scope
from db.models import Incident

TERMINAL_STATUSES = {"resolved", "resurfaced", "rejected"}
_DLQ_CACHE_SECONDS = 15
_dlq_cache: tuple[float, int | None] | None = None


def _count(session: Session, *conditions) -> int:
    return session.execute(
        select(func.count()).select_from(Incident).where(*conditions)
    ).scalar_one()


def _cached_dlq_depth() -> int | None:
    global _dlq_cache
    now = time.monotonic()
    if _dlq_cache is not None and now < _dlq_cache[0]:
        return _dlq_cache[1]
    try:
        value = dlq_depth()
    except Exception:
        value = None
    _dlq_cache = (now + _DLQ_CACHE_SECONDS, value)
    return value


def summary(session: Session, principal: Principal) -> DashboardSummary:
    scope = tenant_scope(principal)
    base = [Incident.tenant_id == scope] if scope else []
    now = datetime.now(timezone.utc)
    week_start = now - timedelta(days=7)

    return DashboardSummary(
        open=_count(session, *base, Incident.status.notin_(TERMINAL_STATUSES)),
        resolved=_count(session, *base, Incident.status == "resolved"),
        resurfaced=_count(session, *base, Incident.status == "resurfaced"),
        awaiting_approval=_count(
            session, *base, Incident.status == "awaiting_approval"
        ),
        awaiting_review=_count(session, *base, Incident.status == "awaiting_review"),
        resolved_last_7d=_count(
            session,
            *base,
            Incident.status == "resolved",
            Incident.resolved_at >= week_start,
        ),
        resurfaced_last_7d=_count(
            session,
            *base,
            Incident.status == "resurfaced",
            func.coalesce(
                Incident.verification_started_at, Incident.created_at
            )
            >= week_start,
        ),
        dlq_depth=_cached_dlq_depth(),
    )


def trend(session: Session, principal: Principal, *, days: int = 7) -> list[TrendPoint]:
    days = max(1, min(days, 30))
    now = datetime.now(timezone.utc)
    start_day = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=days - 1
    )
    scope = tenant_scope(principal)
    conditions = [Incident.created_at >= start_day]
    if scope:
        conditions.append(Incident.tenant_id == scope)

    rows = session.execute(
        select(
            func.date_trunc("day", Incident.created_at).label("day"),
            Incident.status,
            func.count().label("count"),
        )
        .where(*conditions)
        .group_by("day", Incident.status)
    ).all()

    buckets: dict[str, dict[str, int]] = {}
    for offset in range(days):
        day = (start_day + timedelta(days=offset)).date().isoformat()
        buckets[day] = {"open": 0, "resolved": 0, "resurfaced": 0, "total": 0}

    for day, status, count in rows:
        key = day.date().isoformat() if hasattr(day, "date") else str(day)[:10]
        if key not in buckets:
            continue
        category = status if status in {"resolved", "resurfaced"} else "open"
        buckets[key][category] += int(count)
        buckets[key]["total"] += int(count)

    return [
        TrendPoint(date=day, **values) for day, values in sorted(buckets.items())
    ]


__all__ = ["summary", "trend"]
