from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import String, and_, cast, func, or_, select
from sqlalchemy.orm import Session

from api.auth import Principal
from api.schemas.incidents import (
    IncidentDetail,
    IncidentListResponse,
    IncidentSummary,
    ProjectSummary,
    TimelineEvent,
)
from api.schemas.projects import ProjectRouteRead
from api.services.tenancy import tenant_scope
from db.models import (
    AuditLog,
    Incident,
    ProcessedAlert,
    ProjectEnvironmentRoute,
    RepositoryMapping,
)

TERMINAL_STATUSES = {"resolved", "resurfaced", "rejected"}
APPROVAL_LABELS = {
    "awaiting_approval": "remediation",
    "awaiting_review": "draft_pr",
}
ACTION_LABELS = {
    "code_alert.received": "Alert ingested",
    "approval.approve": "Approved",
    "approval.reject": "Rejected",
    "incident.acknowledged": "Acknowledged",
    "code_fix.retry_requested": "Code fix retry requested",
    "code_fix.patch_invalid": "Patch validation failed",
    "code_fix.tests_failed": "Project tests failed",
    "code_fix.failed": "Code fix failed",
    "code_fix.pr_opened": "Draft PR opened",
    "code_fix.ci_passed": "CI passed",
    "code_fix.ci_failed": "CI failed",
    "verification.requested": "Verification requested",
    "verification.started": "Verification started",
    "verification.resolved": "Verification resolved",
    "verification.resurfaced": "Issue resurfaced",
    "revert.pr_opened": "Draft revert PR opened",
}


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def derive_stage(incident: Incident) -> str:
    if incident.status == "rejected":
        return "rejected"
    if incident.status in {"resolved", "resurfaced"} or incident.verification_status in {
        "verified",
        "resurfaced",
    }:
        return "verified"
    if incident.merged_at or incident.pr_state == "merged":
        return "merged"
    if incident.pr_number:
        return "pr"
    if incident.patch_diff:
        return "patch"
    if incident.error_class or incident.stack_trace or incident.analysis_only:
        return "analyzed"
    return "ingested"


def approval_type(incident: Incident) -> str | None:
    return APPROVAL_LABELS.get(incident.status)


def occurrence_subquery():
    return (
        select(
            ProcessedAlert.incident_id.label("incident_id"),
            func.coalesce(func.sum(ProcessedAlert.count), 1).label("occurrences"),
            func.min(ProcessedAlert.first_seen).label("first_seen"),
            func.max(ProcessedAlert.last_seen).label("last_seen"),
        )
        .where(ProcessedAlert.incident_id.is_not(None))
        .group_by(ProcessedAlert.incident_id)
        .subquery()
    )


def serialize_project(mapping: RepositoryMapping | None) -> ProjectSummary | None:
    if mapping is None:
        return None
    return ProjectSummary(
        mapping_id=mapping.mapping_id,
        tenant_id=mapping.tenant_id,
        service=mapping.service,
        repo_full_name=mapping.repo_full_name,
        repo_url=f"https://github.com/{mapping.repo_full_name}",
        target_branch=mapping.target_branch,
        routing_fallback=mapping.routing_fallback,
        test_command=mapping.test_command,
        local_repo_root=mapping.local_repo_root,
        log_group=mapping.log_group,
        enabled=mapping.enabled,
        code_fix_enabled=mapping.code_fix_enabled,
    )


def serialize_route(
    route: ProjectEnvironmentRoute | None,
) -> ProjectRouteRead | None:
    if route is None:
        return None
    return ProjectRouteRead(
        route_id=route.route_id,
        source_log_group=route.source_log_group,
        target_branch=route.target_branch,
        environment=route.environment,
        enabled=route.enabled,
        created_at=route.created_at,
        updated_at=route.updated_at,
    )


def serialize_summary(
    incident: Incident,
    *,
    occurrences: int | None = None,
    first_seen: datetime | None = None,
    last_seen: datetime | None = None,
) -> IncidentSummary:
    created_at = incident.created_at
    return IncidentSummary(
        incident_id=incident.incident_id,
        thread_id=incident.thread_id,
        tenant_id=incident.tenant_id,
        service=incident.service,
        environment=incident.environment,
        error_class=incident.error_class,
        error_message=incident.error_message,
        severity=incident.severity,
        status=incident.status,
        stage=derive_stage(incident),
        approval_type=approval_type(incident),
        occurrences=max(1, int(occurrences or 1)),
        first_seen=_aware(first_seen) or created_at,
        last_seen=_aware(last_seen) or created_at,
        created_at=created_at,
        file_path=incident.file_path,
        line_number=incident.line_number,
        commit_sha=incident.commit_sha,
        fix_status=incident.fix_status,
        ci_status=incident.ci_status,
        pr_number=incident.pr_number,
        pr_url=incident.pr_url,
        pr_state=incident.pr_state,
        verification_status=incident.verification_status,
        analysis_only=incident.analysis_only,
    )


def _encode_cursor(incident: Incident) -> str:
    payload = {
        "created_at": incident.created_at.isoformat(),
        "incident_id": str(incident.incident_id),
    }
    return base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        payload = json.loads(
            base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        )
        created_at = datetime.fromisoformat(str(payload["created_at"]))
        incident_id = UUID(str(payload["incident_id"]))
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="invalid cursor")
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    return created_at, incident_id


def _conditions(
    principal: Principal,
    *,
    tenant_id: str | None,
    service: str | None,
    statuses: list[str] | None,
    severities: list[str] | None,
    environment: str | None,
    search: str | None,
    created_after: datetime | None,
    created_before: datetime | None,
    pr_state: str | None,
) -> list:
    scope = tenant_scope(principal)
    if tenant_id and scope and tenant_id != scope:
        raise HTTPException(status_code=403, detail="tenant access denied")
    effective_tenant = tenant_id or scope

    conditions = []
    if effective_tenant:
        conditions.append(Incident.tenant_id == effective_tenant)
    if service:
        conditions.append(Incident.service == service)
    if statuses:
        conditions.append(Incident.status.in_(statuses))
    if severities:
        conditions.append(Incident.severity.in_(severities))
    if environment:
        conditions.append(Incident.environment == environment)
    if pr_state:
        conditions.append(Incident.pr_state == pr_state)
    if created_after:
        conditions.append(Incident.created_at >= created_after)
    if created_before:
        conditions.append(Incident.created_at <= created_before)
    if search:
        like = f"%{search.strip()}%"
        conditions.append(
            or_(
                Incident.error_class.ilike(like),
                Incident.error_message.ilike(like),
                Incident.file_path.ilike(like),
                Incident.thread_id.ilike(like),
                cast(Incident.pr_number, String).ilike(like),
            )
        )
    return conditions


def list_incidents(
    session: Session,
    principal: Principal,
    *,
    tenant_id: str | None = None,
    service: str | None = None,
    statuses: list[str] | None = None,
    severities: list[str] | None = None,
    environment: str | None = None,
    search: str | None = None,
    created_after: datetime | None = None,
    created_before: datetime | None = None,
    pr_state: str | None = None,
    limit: int = 25,
    cursor: str | None = None,
) -> IncidentListResponse:
    limit = max(1, min(limit, 100))
    conditions = _conditions(
        principal,
        tenant_id=tenant_id,
        service=service,
        statuses=statuses,
        severities=severities,
        environment=environment,
        search=search,
        created_after=created_after,
        created_before=created_before,
        pr_state=pr_state,
    )
    occurrences = occurrence_subquery()
    statement = (
        select(
            Incident,
            occurrences.c.occurrences,
            occurrences.c.first_seen,
            occurrences.c.last_seen,
        )
        .outerjoin(occurrences, occurrences.c.incident_id == Incident.incident_id)
        .where(*conditions)
    )
    count = session.execute(
        select(func.count()).select_from(Incident).where(*conditions)
    ).scalar_one()

    if cursor:
        cursor_created_at, cursor_id = _decode_cursor(cursor)
        statement = statement.where(
            or_(
                Incident.created_at < cursor_created_at,
                and_(
                    Incident.created_at == cursor_created_at,
                    Incident.incident_id < cursor_id,
                ),
            )
        )

    rows = session.execute(
        statement.order_by(
            Incident.created_at.desc(), Incident.incident_id.desc()
        ).limit(limit + 1)
    ).all()
    has_more = len(rows) > limit
    rows = rows[:limit]
    items = [
        serialize_summary(
            incident,
            occurrences=occurrences_value,
            first_seen=first_seen,
            last_seen=last_seen,
        )
        for incident, occurrences_value, first_seen, last_seen in rows
    ]
    next_cursor = _encode_cursor(rows[-1][0]) if has_more and rows else None
    return IncidentListResponse(items=items, next_cursor=next_cursor, total=count)


def load_mapping(session: Session, incident: Incident) -> RepositoryMapping | None:
    if not incident.repository_mapping_id:
        return None
    return session.get(RepositoryMapping, incident.repository_mapping_id)


def get_incident_model(
    session: Session,
    principal: Principal,
    thread_id: str,
) -> Incident:
    incident = session.execute(
        select(Incident).where(Incident.thread_id == thread_id)
    ).scalar_one_or_none()
    if incident is None:
        raise HTTPException(status_code=404, detail="incident not found")
    scope = tenant_scope(principal)
    if scope and incident.tenant_id != scope:
        raise HTTPException(status_code=404, detail="incident not found")
    return incident


def _occurrence_values(
    session: Session, incident_id: UUID
) -> tuple[int, datetime | None, datetime | None]:
    rows = session.execute(
        select(ProcessedAlert).where(ProcessedAlert.incident_id == incident_id)
    ).scalars().all()
    if not rows:
        return 1, None, None
    occurrences = sum(max(1, row.count or 1) for row in rows)
    first_seen = min((row.first_seen for row in rows if row.first_seen), default=None)
    last_seen = max((row.last_seen for row in rows if row.last_seen), default=None)
    return occurrences, first_seen, last_seen


def build_timeline(incident: Incident, audit_logs: list[AuditLog]) -> list[TimelineEvent]:
    events: list[TimelineEvent] = []
    seen: set[tuple[str, datetime]] = set()
    for row in audit_logs:
        timestamp = _aware(row.created_at)
        if timestamp is None:
            continue
        key = (row.action, timestamp)
        if key in seen:
            continue
        seen.add(key)
        events.append(
            TimelineEvent(
                type=row.action,
                label=ACTION_LABELS.get(row.action, row.action.replace("_", " ").title()),
                timestamp=timestamp,
                actor=row.actor,
                details=row.details or {},
            )
        )

    if not any(event.type == "code_alert.received" for event in events):
        events.append(
            TimelineEvent(
                type="incident.created",
                label="Alert ingested",
                timestamp=incident.created_at,
                actor="system",
            )
        )
    if incident.approval_requested_at:
        events.append(
            TimelineEvent(
                type="approval.requested",
                label="Approval requested",
                timestamp=_aware(incident.approval_requested_at) or incident.created_at,
                actor="system",
            )
        )
    if incident.merged_at:
        events.append(
            TimelineEvent(
                type="pr.merged",
                label="Pull request merged",
                timestamp=_aware(incident.merged_at) or incident.created_at,
                actor="reviewer",
                details={"merge_commit_sha": incident.merge_commit_sha or ""},
            )
        )
    if incident.verification_started_at:
        events.append(
            TimelineEvent(
                type="verification.started",
                label="Verification started",
                timestamp=_aware(incident.verification_started_at) or incident.created_at,
                actor="system",
            )
        )
    if incident.resolved_at:
        events.append(
            TimelineEvent(
                type="incident.resolved",
                label="Resolved",
                timestamp=_aware(incident.resolved_at) or incident.created_at,
                actor="system",
            )
        )

    deduped: dict[tuple[str, datetime], TimelineEvent] = {}
    for event in events:
        deduped[(event.type, event.timestamp)] = event
    return sorted(deduped.values(), key=lambda event: event.timestamp)


def get_incident_detail(
    session: Session,
    principal: Principal,
    thread_id: str,
) -> IncidentDetail:
    incident = get_incident_model(session, principal, thread_id)
    occurrences, first_seen, last_seen = _occurrence_values(session, incident.incident_id)
    mapping = load_mapping(session, incident)
    routing_route = (
        session.get(ProjectEnvironmentRoute, incident.route_id)
        if incident.route_id
        else None
    )
    audit_logs = session.execute(
        select(AuditLog)
        .where(AuditLog.incident_id == incident.incident_id)
        .order_by(AuditLog.created_at.asc())
    ).scalars().all()
    summary = serialize_summary(
        incident,
        occurrences=occurrences,
        first_seen=first_seen,
        last_seen=last_seen,
    )
    return IncidentDetail(
        **summary.model_dump(),
        source=incident.source,
        log_group=incident.log_group,
        log_stream=incident.log_stream,
        error_fingerprint=incident.error_fingerprint,
        trace_id=incident.trace_id,
        request_id=incident.request_id,
        stack_trace=incident.stack_trace,
        fix_error=incident.fix_error,
        branch_name=incident.branch_name,
        patch_diff=incident.patch_diff,
        validation_result=incident.validation_result,
        model_name=incident.model_name,
        fix_commit_sha=incident.fix_commit_sha,
        merged_at=incident.merged_at,
        merge_commit_sha=incident.merge_commit_sha,
        verification_started_at=incident.verification_started_at,
        verification_deadline=incident.verification_deadline,
        revert_pr_number=incident.revert_pr_number,
        revert_pr_url=incident.revert_pr_url,
        revert_status=incident.revert_status,
        resolved_at=incident.resolved_at,
        resolved_target_branch=incident.resolved_target_branch,
        route_id=incident.route_id,
        routing_source=incident.routing_source,
        routing_route=serialize_route(routing_route),
        project=serialize_project(mapping),
        timeline=build_timeline(incident, list(audit_logs)),
    )


__all__ = [
    "APPROVAL_LABELS",
    "TERMINAL_STATUSES",
    "approval_type",
    "build_timeline",
    "derive_stage",
    "get_incident_detail",
    "get_incident_model",
    "list_incidents",
    "load_mapping",
    "occurrence_subquery",
    "serialize_project",
    "serialize_summary",
]
