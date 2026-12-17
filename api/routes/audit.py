from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query

from api.auth import Principal, get_principal, require_role
from api.schemas.audit import AuditEventRead
from api.services.audit import list_audit_events
from db.session import SessionLocal

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


@router.get("", response_model=list[AuditEventRead])
def audit_events(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    action: str | None = None,
    search: str | None = Query(default=None, max_length=200),
    incident_id: UUID | None = None,
    project_id: UUID | None = None,
    principal: Principal = Depends(get_principal),
) -> list[AuditEventRead]:
    require_role(principal, "viewer", "responder", "approver", "admin")
    with SessionLocal() as session:
        records = list_audit_events(
            session,
            principal,
            limit=limit,
            offset=offset,
            action=action,
            search=search,
            incident_id=incident_id,
            project_id=project_id,
        )
        return [
            AuditEventRead(
                log_id=record.row.log_id,
                tenant_id=record.row.tenant_id,
                incident_id=record.row.incident_id,
                project_id=record.project_id,
                project_name=record.project_name,
                action=record.row.action,
                actor=record.row.actor,
                actor_user_id=record.row.actor_user_id,
                ip=record.row.ip,
                user_agent=record.row.user_agent,
                details=record.row.details or {},
                created_at=record.row.created_at,
            )
            for record in records
        ]


__all__ = ["router"]
