from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from db.models import AuditLog, Tenant


def add_audit(
    session: Session,
    *,
    tenant_id: str,
    action: str,
    actor: str,
    incident_id: UUID | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog | None:
    """Write an audit row when the tenant exists; global settings may have none."""
    if session.get(Tenant, tenant_id) is None:
        return None
    row = AuditLog(
        tenant_id=tenant_id,
        incident_id=incident_id,
        action=action,
        actor=actor,
        details=details or {},
    )
    session.add(row)
    return row


__all__ = ["add_audit"]
