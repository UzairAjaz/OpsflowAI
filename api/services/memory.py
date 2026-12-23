from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from api.auth import Principal, is_platform_admin
from api.schemas.memory import (
    MemoryEntryRead,
    MemoryRetrievalRead,
    MemorySearchResponse,
    MemoryStatusRead,
    MemorySwitchUpdate,
    PostmortemRead,
)
from api.services.audit import add_audit
from api.services.incidents import get_incident_model, load_mapping
from api.services.tenancy import tenant_scope
from app.agents.runtime.memory import (
    MEMORY_GLOBAL_ENABLED_KEY,
    MEMORY_TENANT_ENABLED_KEY,
    build_finding_memory_query,
    build_incident_memory_query,
    list_retrievals,
    load_memory_entries,
    memory_status,
    retrieve_memories,
)
from app.agents.runtime.postmortem import (
    MemoryDisabledError,
    generate_postmortem,
    latest_postmortem,
)
from app.config import settings
from app.system_settings import set_bool
from db.models import (
    HealthFinding,
    Incident,
    MemoryEntry,
    RepositoryMapping,
    Tenant,
)
from observability.logging import get_logger

log = get_logger(stage="api.memory")


def _principal_tenant(principal: Principal) -> str | None:
    if is_platform_admin(principal) or principal.tenant_id == "*":
        return None
    return principal.tenant_id


def get_memory_status(
    principal: Principal,
    *,
    session: Session | None = None,
) -> MemoryStatusRead:
    tenant_id = _principal_tenant(principal)
    payload = memory_status(tenant_id=tenant_id, session=session)
    return MemoryStatusRead(**payload)


def set_memory_switch(
    session: Session,
    principal: Principal,
    body: MemorySwitchUpdate,
) -> MemoryStatusRead:
    platform_scope = is_platform_admin(principal) or principal.tenant_id == "*"
    tenant_id = None if platform_scope else principal.tenant_id
    key = MEMORY_GLOBAL_ENABLED_KEY if platform_scope else MEMORY_TENANT_ENABLED_KEY
    set_bool(
        session,
        key,
        body.enabled,
        actor=principal.subject,
        reason=body.reason,
        tenant_id=tenant_id,
    )
    if not platform_scope:
        add_audit(
            session,
            tenant_id=principal.tenant_id,
            action="settings.memory_switch_updated",
            actor=principal.subject,
            details={"enabled": body.enabled, "reason": body.reason or ""},
        )
    session.commit()
    return get_memory_status(principal, session=session)


def entry_read(data: dict) -> MemoryEntryRead:
    return MemoryEntryRead(
        memory_id=data["memory_id"],
        tenant_id=data["tenant_id"],
        mapping_id=data.get("mapping_id"),
        service=data.get("service"),
        source_type=data["source_type"],
        source_id=data["source_id"],
        title=data["title"],
        content=data["content"],
        metadata=dict(data.get("metadata") or {}),
        outcome_score=float(data.get("outcome_score") or 0.0),
        status=data.get("status") or "active",
        similarity=data.get("similarity"),
        score=data.get("score"),
        created_at=data["created_at"],
        updated_at=data["updated_at"],
    )


def _entry_model_read(entry: MemoryEntry) -> MemoryEntryRead:
    return entry_read(
        {
            "memory_id": str(entry.memory_id),
            "tenant_id": entry.tenant_id,
            "mapping_id": str(entry.mapping_id) if entry.mapping_id else None,
            "service": entry.service,
            "source_type": entry.source_type,
            "source_id": entry.source_id,
            "title": entry.title,
            "content": entry.content,
            "metadata": dict(entry.memory_metadata or {}),
            "outcome_score": float(entry.outcome_score or 0.0),
            "status": entry.status,
            "created_at": entry.created_at,
            "updated_at": entry.updated_at,
        }
    )


def _mapping_or_404(
    session: Session,
    principal: Principal,
    mapping_id: UUID,
) -> RepositoryMapping:
    mapping = session.get(RepositoryMapping, mapping_id)
    if mapping is None:
        raise HTTPException(status_code=404, detail="project not found")
    scope = tenant_scope(principal)
    if scope and mapping.tenant_id != scope:
        raise HTTPException(status_code=404, detail="project not found")
    return mapping


def search_memory(
    session: Session,
    principal: Principal,
    *,
    query: str,
    mapping_id: UUID | None = None,
    source_type: str | None = None,
    tenant_id: str | None = None,
    limit: int = 10,
) -> MemorySearchResponse:
    cleaned = (query or "").strip()
    if not cleaned:
        return MemorySearchResponse(items=[], total=0)
    service = None
    mapping = None
    if mapping_id is not None:
        mapping = _mapping_or_404(session, principal, mapping_id)
        resolved_tenant = mapping.tenant_id
        service = mapping.service
    else:
        scope = tenant_scope(principal)
        if scope:
            resolved_tenant = scope
        elif tenant_id:
            if session.get(Tenant, tenant_id) is None:
                raise HTTPException(status_code=404, detail="tenant not found")
            resolved_tenant = tenant_id
        else:
            raise HTTPException(
                status_code=422,
                detail="mapping_id or tenant_id is required for platform admin search",
            )
    source_types = None
    if source_type and source_type.strip():
        source_types = [source_type.strip()]
    memories = retrieve_memories(
        session,
        tenant_id=resolved_tenant,
        query=cleaned,
        mapping_id=mapping_id,
        service=service,
        source_types=source_types,
        limit=max(1, min(int(limit or 10), 20)),
        max_chars=settings.memory_max_context_chars,
        restrict_mapping=mapping_id is not None,
    )
    items = [entry_read(item) for item in memories]
    return MemorySearchResponse(items=items, total=len(items))


def similar_for_incident(
    session: Session,
    principal: Principal,
    thread_id: str,
    *,
    limit: int = 5,
) -> MemorySearchResponse:
    incident = get_incident_model(session, principal, thread_id)
    mapping = load_mapping(session, incident)
    exclude = {
        (kind, str(incident.incident_id))
        for kind in ("incident", "fix", "verification", "revert", "postmortem", "runbook")
    }
    memories = retrieve_memories(
        session,
        tenant_id=incident.tenant_id,
        query=build_incident_memory_query(incident),
        mapping_id=incident.repository_mapping_id,
        service=incident.service,
        exclude=exclude,
        limit=max(1, min(int(limit or 5), 10)),
        max_chars=min(3000, settings.memory_max_context_chars),
    )
    items = [entry_read(item) for item in memories]
    return MemorySearchResponse(items=items, total=len(items))


def similar_for_finding(
    session: Session,
    principal: Principal,
    finding_id: UUID,
    *,
    limit: int = 5,
) -> MemorySearchResponse:
    finding = session.get(HealthFinding, finding_id)
    if finding is None:
        raise HTTPException(status_code=404, detail="finding not found")
    scope = tenant_scope(principal)
    if scope and finding.tenant_id != scope:
        raise HTTPException(status_code=404, detail="finding not found")
    mapping = (
        session.get(RepositoryMapping, finding.mapping_id)
        if finding.mapping_id
        else None
    )
    memories = retrieve_memories(
        session,
        tenant_id=finding.tenant_id,
        query=build_finding_memory_query(finding),
        mapping_id=finding.mapping_id,
        service=mapping.service if mapping is not None else None,
        exclude={("health_finding", str(finding.finding_id))},
        limit=max(1, min(int(limit or 5), 10)),
        max_chars=min(3000, settings.memory_max_context_chars),
    )
    items = [entry_read(item) for item in memories]
    return MemorySearchResponse(items=items, total=len(items))


def retrievals_for_incident(
    session: Session,
    principal: Principal,
    thread_id: str,
) -> list[MemoryRetrievalRead]:
    incident = get_incident_model(session, principal, thread_id)
    rows = list_retrievals(
        session,
        tenant_id=incident.tenant_id,
        target_type="incident",
        target_id=incident.thread_id,
        limit=20,
    )
    all_ids: list[str] = []
    for row in rows:
        for memory_id in row.memory_ids or []:
            if str(memory_id) not in all_ids:
                all_ids.append(str(memory_id))
    entries = load_memory_entries(
        session,
        tenant_id=incident.tenant_id,
        memory_ids=all_ids,
    )
    entry_map = {str(entry.memory_id): entry for entry in entries}
    results: list[MemoryRetrievalRead] = []
    for row in rows:
        items = [
            _entry_model_read(entry_map[memory_id])
            for memory_id in (row.memory_ids or [])
            if str(memory_id) in entry_map
        ]
        results.append(
            MemoryRetrievalRead(
                retrieval_id=row.retrieval_id,
                tenant_id=row.tenant_id,
                mapping_id=row.mapping_id,
                service=row.service,
                target_type=row.target_type,
                target_id=row.target_id,
                query=row.query,
                memory_ids=[str(item) for item in (row.memory_ids or [])],
                used_in_prompt=bool(row.used_in_prompt),
                shadow_mode=bool(row.shadow_mode),
                created_at=row.created_at,
                memories=items,
            )
        )
    return results


def _postmortem_read(incident: Incident, entry: MemoryEntry) -> PostmortemRead:
    return PostmortemRead(
        thread_id=incident.thread_id,
        memory_id=entry.memory_id,
        title=entry.title,
        content=entry.content,
        metadata=dict(entry.memory_metadata or {}),
        generated_at=entry.created_at,
        updated_at=entry.updated_at,
    )


def generate_postmortem_for_incident(
    session: Session,
    principal: Principal,
    thread_id: str,
) -> PostmortemRead:
    incident = get_incident_model(session, principal, thread_id)
    try:
        entry = generate_postmortem(session, incident, actor=principal.subject)
    except MemoryDisabledError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _postmortem_read(incident, entry)


def get_postmortem_for_incident(
    session: Session,
    principal: Principal,
    thread_id: str,
) -> PostmortemRead:
    incident = get_incident_model(session, principal, thread_id)
    entry = latest_postmortem(session, incident)
    if entry is None:
        raise HTTPException(status_code=404, detail="postmortem not generated yet")
    return _postmortem_read(incident, entry)


__all__ = [
    "entry_read",
    "generate_postmortem_for_incident",
    "get_memory_status",
    "get_postmortem_for_incident",
    "retrievals_for_incident",
    "search_memory",
    "set_memory_switch",
    "similar_for_finding",
    "similar_for_incident",
]
