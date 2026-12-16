from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import String, cast, or_, select
from sqlalchemy.orm import Session

from api.auth import Principal, tenant_scope
from db.models import AuditLog, Incident, RepositoryMapping, Tenant


@dataclass
class AuditEventRecord:
    row: AuditLog
    project_id: UUID | None = None
    project_name: str | None = None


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


def _as_uuid(value: Any) -> UUID | None:
    if isinstance(value, UUID):
        return value
    if not isinstance(value, str):
        return None
    try:
        return UUID(value)
    except (ValueError, AttributeError):
        return None


def _detail_project_id(details: dict[str, Any]) -> UUID | None:
    for key in ("mapping_id", "project_id", "repository_mapping_id"):
        parsed = _as_uuid(details.get(key))
        if parsed is not None:
            return parsed
    return None


def list_audit_logs(
    session: Session,
    principal: Principal,
    *,
    limit: int = 100,
    offset: int = 0,
    action: str | None = None,
    search: str | None = None,
    incident_id: UUID | None = None,
    project_id: UUID | None = None,
) -> list[AuditLog]:
    statement = select(AuditLog).order_by(AuditLog.created_at.desc())
    scope = tenant_scope(principal)
    if scope:
        statement = statement.where(AuditLog.tenant_id == scope)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                AuditLog.actor.ilike(pattern),
                AuditLog.action.ilike(pattern),
                cast(AuditLog.details, String).ilike(pattern),
            )
        )
    if action:
        statement = statement.where(AuditLog.action == action)
    if incident_id:
        statement = statement.where(AuditLog.incident_id == incident_id)
    if project_id:
        if scope:
            owned_project = session.execute(
                select(RepositoryMapping.mapping_id).where(
                    RepositoryMapping.tenant_id == scope,
                    RepositoryMapping.mapping_id == project_id,
                )
            ).scalar_one_or_none()
            if owned_project is None:
                return []
        project_incident = (
            select(Incident.incident_id)
            .where(
                Incident.incident_id == AuditLog.incident_id,
                Incident.tenant_id == AuditLog.tenant_id,
                Incident.repository_mapping_id == project_id,
            )
            .exists()
        )
        project_details = or_(
            AuditLog.details["mapping_id"].astext == str(project_id),
            AuditLog.details["project_id"].astext == str(project_id),
            AuditLog.details["repository_mapping_id"].astext == str(project_id),
        )
        statement = statement.where(or_(project_incident, project_details))
    return (
        session.execute(
            statement.limit(max(1, min(limit, 500))).offset(max(0, offset))
        )
        .scalars()
        .all()
    )


def _resolve_audit_projects(
    session: Session,
    rows: list[AuditLog],
) -> list[AuditEventRecord]:
    if not rows:
        return []
    tenant_ids = {row.tenant_id for row in rows}
    incident_ids = {row.incident_id for row in rows if row.incident_id}
    incidents: dict[UUID, Incident] = {}
    if incident_ids:
        for incident in session.execute(
            select(Incident).where(
                Incident.incident_id.in_(incident_ids),
                Incident.tenant_id.in_(tenant_ids),
            )
        ).scalars():
            incidents[incident.incident_id] = incident

    mapping_ids: set[UUID] = {
        incident.repository_mapping_id
        for incident in incidents.values()
        if incident.repository_mapping_id is not None
    }
    for row in rows:
        details = row.details if isinstance(row.details, dict) else {}
        detail_id = _detail_project_id(details)
        if detail_id is not None:
            mapping_ids.add(detail_id)

    mappings: dict[tuple[str, UUID], RepositoryMapping] = {}
    if mapping_ids:
        for mapping in session.execute(
            select(RepositoryMapping).where(
                RepositoryMapping.mapping_id.in_(mapping_ids),
                RepositoryMapping.tenant_id.in_(tenant_ids),
            )
        ).scalars():
            mappings[(mapping.tenant_id, mapping.mapping_id)] = mapping

    records: list[AuditEventRecord] = []
    for row in rows:
        details = row.details if isinstance(row.details, dict) else {}
        project_id: UUID | None = None
        project_name: str | None = None

        incident = incidents.get(row.incident_id) if row.incident_id else None
        if incident is not None and incident.tenant_id == row.tenant_id:
            project_id = incident.repository_mapping_id
            mapping = (
                mappings.get((row.tenant_id, project_id))
                if project_id is not None
                else None
            )
            project_name = (
                mapping.service
                if mapping is not None
                else (incident.service or None)
            )

        if project_name is None:
            detail_id = _detail_project_id(details)
            mapping = (
                mappings.get((row.tenant_id, detail_id))
                if detail_id is not None
                else None
            )
            if mapping is not None:
                project_id = mapping.mapping_id
                project_name = mapping.service
            elif detail_id is not None and (row.action or "").startswith("project."):
                project_id = detail_id
                service = details.get("service")
                if isinstance(service, str) and service.strip():
                    project_name = service.strip()
            elif (row.action or "").startswith("project."):
                service = details.get("service")
                if isinstance(service, str) and service.strip():
                    project_name = service.strip()

        records.append(
            AuditEventRecord(
                row=row,
                project_id=project_id,
                project_name=project_name,
            )
        )
    return records


def list_audit_events(
    session: Session,
    principal: Principal,
    *,
    limit: int = 100,
    offset: int = 0,
    action: str | None = None,
    search: str | None = None,
    incident_id: UUID | None = None,
    project_id: UUID | None = None,
) -> list[AuditEventRecord]:
    rows = list_audit_logs(
        session,
        principal,
        limit=limit,
        offset=offset,
        action=action,
        search=search,
        incident_id=incident_id,
        project_id=project_id,
    )
    return _resolve_audit_projects(session, rows)


__all__ = [
    "AuditEventRecord",
    "add_audit",
    "list_audit_events",
    "list_audit_logs",
]
