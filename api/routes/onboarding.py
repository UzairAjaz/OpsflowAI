from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from api.auth import Principal, get_principal, require_role
from db.models import Incident, ProjectEnvironmentRoute, RepositoryMapping
from db.session import SessionLocal
from db.tenant_context import set_tenant_context
from ingestion.code_alert_schema import CodeAlertMessage
from ingestion.code_alerts import ingest_code_alert

router = APIRouter(prefix="/api/v1/onboarding", tags=["onboarding"])


class SampleIncidentRead(BaseModel):
    incident_id: str
    thread_id: str
    service: str
    status: str
    analysis_only: bool
    message: str


@router.post("/sample-incident", response_model=SampleIncidentRead, status_code=201)
def create_sample_incident(
    principal: Principal = Depends(get_principal),
) -> SampleIncidentRead:
    """Create a safe, analysis-only incident for first-run exploration.

    No AWS, LLM, or GitHub calls are made. The incident follows the same
    ingestion, dedupe, routing snapshot, and audit path as a real alert.
    """
    require_role(principal, "responder", "approver", "admin")
    set_tenant_context(principal.tenant_id)

    with SessionLocal() as session:
        mapping = session.execute(
            select(RepositoryMapping)
            .where(
                RepositoryMapping.tenant_id == principal.tenant_id,
                RepositoryMapping.enabled.is_(True),
            )
            .order_by(RepositoryMapping.created_at.asc())
            .limit(1)
        ).scalar_one_or_none()
        if mapping is None:
            raise HTTPException(
                status_code=409,
                detail="Connect a project before running a sample incident.",
            )

        route = session.execute(
            select(ProjectEnvironmentRoute)
            .where(
                ProjectEnvironmentRoute.tenant_id == principal.tenant_id,
                ProjectEnvironmentRoute.mapping_id == mapping.mapping_id,
                ProjectEnvironmentRoute.enabled.is_(True),
            )
            .order_by(ProjectEnvironmentRoute.created_at.asc())
            .limit(1)
        ).scalar_one_or_none()

        suffix = uuid.uuid4().hex[:8]
        message = f"Sample incident: simulated pricing failure ({suffix})"
        alert = CodeAlertMessage(
            source="sample",
            tenant_id=principal.tenant_id,
            service=mapping.service,
            environment=(route.environment if route and route.environment else "demo"),
            log_group=(route.source_log_group if route else ""),
            log_stream="opsflow-sample",
            event_id=f"sample-{suffix}",
            commit_sha="sample",
            level="ERROR",
            error_class="RuntimeError",
            message=message,
            stack_trace=(
                "Traceback (most recent call last):\n"
                '  File "/app/app/pricing.py", line 11, in calculate_price\n'
                "    return base / discount\n"
                "RuntimeError: simulated pricing failure"
            ),
            file="app/pricing.py",
            line=11,
            trace_id=f"sample-trace-{suffix}",
            request_id=f"sample-request-{suffix}",
            analysis_only=True,
        )
        try:
            result = ingest_code_alert(session, alert)
            incident = session.get(Incident, result.incident_id)
            status = incident.status if incident is not None else "analysis_only"
        except HTTPException:
            raise
        except Exception as exc:
            session.rollback()
            raise HTTPException(
                status_code=500,
                detail="Could not create the sample incident.",
            ) from exc

        return SampleIncidentRead(
            incident_id=str(result.incident_id),
            thread_id=result.thread_id,
            service=mapping.service,
            status=status,
            analysis_only=bool(result.analysis_only),
            message=message,
        )


__all__ = ["router"]
