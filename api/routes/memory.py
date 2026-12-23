from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query

from api.auth import Principal, get_principal, require_role
from api.schemas.memory import (
    MemoryRetrievalRead,
    MemorySearchResponse,
    MemoryStatusRead,
    MemorySwitchUpdate,
    PostmortemRead,
)
from api.services.memory import (
    generate_postmortem_for_incident,
    get_memory_status,
    get_postmortem_for_incident,
    retrievals_for_incident,
    search_memory,
    set_memory_switch,
    similar_for_finding,
    similar_for_incident,
)
from db.session import SessionLocal

router = APIRouter(prefix="/api/v1/memory", tags=["memory"])

_ALL_ROLES = ("viewer", "responder", "approver", "admin")
_RESPONDER_ROLES = ("responder", "admin")


@router.get("/status", response_model=MemoryStatusRead)
def memory_status_endpoint(
    principal: Principal = Depends(get_principal),
) -> MemoryStatusRead:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return get_memory_status(principal, session=session)


@router.put("/settings", response_model=MemoryStatusRead)
def memory_settings_endpoint(
    body: MemorySwitchUpdate,
    principal: Principal = Depends(get_principal),
) -> MemoryStatusRead:
    require_role(principal, "admin")
    with SessionLocal() as session:
        return set_memory_switch(session, principal, body)


@router.get("/search", response_model=MemorySearchResponse)
def memory_search_endpoint(
    q: str = Query(min_length=1, max_length=500),
    mapping_id: UUID | None = None,
    source_type: str | None = None,
    tenant_id: str | None = None,
    limit: int = Query(default=10, ge=1, le=20),
    principal: Principal = Depends(get_principal),
) -> MemorySearchResponse:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return search_memory(
            session,
            principal,
            query=q,
            mapping_id=mapping_id,
            source_type=source_type,
            tenant_id=tenant_id,
            limit=limit,
        )


@router.get("/incidents/{thread_id}/similar", response_model=MemorySearchResponse)
def incident_similar_endpoint(
    thread_id: str,
    limit: int = Query(default=5, ge=1, le=10),
    principal: Principal = Depends(get_principal),
) -> MemorySearchResponse:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return similar_for_incident(session, principal, thread_id, limit=limit)


@router.get("/incidents/{thread_id}/retrievals", response_model=list[MemoryRetrievalRead])
def incident_retrievals_endpoint(
    thread_id: str,
    principal: Principal = Depends(get_principal),
) -> list[MemoryRetrievalRead]:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return retrievals_for_incident(session, principal, thread_id)


@router.post("/incidents/{thread_id}/postmortem", response_model=PostmortemRead)
def generate_postmortem_endpoint(
    thread_id: str,
    principal: Principal = Depends(get_principal),
) -> PostmortemRead:
    require_role(principal, *_RESPONDER_ROLES)
    with SessionLocal() as session:
        return generate_postmortem_for_incident(session, principal, thread_id)


@router.get("/incidents/{thread_id}/postmortem", response_model=PostmortemRead)
def get_postmortem_endpoint(
    thread_id: str,
    principal: Principal = Depends(get_principal),
) -> PostmortemRead:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return get_postmortem_for_incident(session, principal, thread_id)


@router.get("/findings/{finding_id}/similar", response_model=MemorySearchResponse)
def finding_similar_endpoint(
    finding_id: UUID,
    limit: int = Query(default=5, ge=1, le=10),
    principal: Principal = Depends(get_principal),
) -> MemorySearchResponse:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return similar_for_finding(session, principal, finding_id, limit=limit)


__all__ = ["router"]
