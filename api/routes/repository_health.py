from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from api.auth import Principal, get_principal, require_role
from api.schemas.repository_health import (
    HealthAgentRead,
    HealthFindingDecision,
    HealthFindingFeedback,
    HealthFindingListResponse,
    HealthFindingRead,
    HealthFixResponse,
    HealthScanCreate,
    HealthScanDetail,
    HealthScanRead,
    HealthStatusRead,
    HealthSummary,
    HealthSwitchUpdate,
)
from api.services.repository_health import (
    create_finding_pr,
    feedback_finding,
    get_scan_detail,
    get_status,
    health_summary,
    ignore_finding,
    list_agents,
    list_findings,
    list_scans,
    reopen_finding,
    sarif_for_scan,
    scan_read,
    set_health_switch,
    trigger_scan,
)
from db.session import SessionLocal

router = APIRouter(prefix="/api/v1/repository-health", tags=["repository-health"])

_ALL_ROLES = ("viewer", "responder", "approver", "admin")
_RESPONDER_ROLES = ("responder", "admin")


@router.get("/agents", response_model=list[HealthAgentRead])
def agents(
    principal: Principal = Depends(get_principal),
) -> list[HealthAgentRead]:
    require_role(principal, *_ALL_ROLES)
    return list_agents()


@router.get("/status", response_model=HealthStatusRead)
def status_endpoint(
    mapping_id: UUID | None = None,
    principal: Principal = Depends(get_principal),
) -> HealthStatusRead:
    require_role(principal, *_ALL_ROLES)
    return get_status(principal, mapping_id=mapping_id)


@router.put("/settings", response_model=HealthStatusRead)
def update_settings_endpoint(
    body: HealthSwitchUpdate,
    principal: Principal = Depends(get_principal),
) -> HealthStatusRead:
    require_role(principal, "admin")
    with SessionLocal() as session:
        return set_health_switch(session, principal, body)


@router.get("/summary", response_model=HealthSummary)
def summary_endpoint(
    mapping_id: UUID | None = None,
    principal: Principal = Depends(get_principal),
) -> HealthSummary:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return health_summary(session, principal, mapping_id=mapping_id)


@router.get("/scans", response_model=list[HealthScanRead])
def scans_endpoint(
    mapping_id: UUID | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_principal),
) -> list[HealthScanRead]:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return list_scans(
            session,
            principal,
            mapping_id=mapping_id,
            status=status_filter,
            limit=limit,
            offset=offset,
        )


@router.post(
    "/scans",
    response_model=HealthScanRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def trigger_scan_endpoint(
    body: HealthScanCreate,
    principal: Principal = Depends(get_principal),
) -> HealthScanRead:
    require_role(principal, *_RESPONDER_ROLES)
    with SessionLocal() as session:
        scan = trigger_scan(session, principal, body)
        return scan_read(scan)


@router.get("/scans/{scan_id}", response_model=HealthScanDetail)
def scan_detail_endpoint(
    scan_id: UUID,
    principal: Principal = Depends(get_principal),
) -> HealthScanDetail:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return get_scan_detail(session, principal, scan_id)


@router.get("/scans/{scan_id}/sarif")
def scan_sarif_endpoint(
    scan_id: UUID,
    principal: Principal = Depends(get_principal),
) -> dict:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return sarif_for_scan(session, principal, scan_id)


@router.get("/findings", response_model=HealthFindingListResponse)
def findings_endpoint(
    mapping_id: UUID | None = None,
    status_filter: list[str] | None = Query(default=None, alias="status"),
    severity: list[str] | None = Query(default=None),
    category: list[str] | None = Query(default=None),
    agent: str | None = None,
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_principal),
) -> HealthFindingListResponse:
    require_role(principal, *_ALL_ROLES)
    with SessionLocal() as session:
        return list_findings(
            session,
            principal,
            mapping_id=mapping_id,
            statuses=status_filter,
            severities=severity,
            categories=category,
            agent=agent,
            search=q,
            limit=limit,
            offset=offset,
        )


@router.post("/findings/{finding_id}/ignore", response_model=HealthFindingRead)
def ignore_finding_endpoint(
    finding_id: UUID,
    body: HealthFindingDecision | None = None,
    principal: Principal = Depends(get_principal),
) -> HealthFindingRead:
    require_role(principal, *_RESPONDER_ROLES)
    with SessionLocal() as session:
        return ignore_finding(
            session,
            principal,
            finding_id,
            reason=body.reason if body else None,
        )


@router.post("/findings/{finding_id}/reopen", response_model=HealthFindingRead)
def reopen_finding_endpoint(
    finding_id: UUID,
    principal: Principal = Depends(get_principal),
) -> HealthFindingRead:
    require_role(principal, *_RESPONDER_ROLES)
    with SessionLocal() as session:
        return reopen_finding(session, principal, finding_id)


@router.post("/findings/{finding_id}/feedback", response_model=HealthFindingRead)
def feedback_finding_endpoint(
    finding_id: UUID,
    body: HealthFindingFeedback,
    principal: Principal = Depends(get_principal),
) -> HealthFindingRead:
    require_role(principal, *_RESPONDER_ROLES)
    with SessionLocal() as session:
        return feedback_finding(session, principal, finding_id, body)


@router.post("/findings/{finding_id}/draft-pr", response_model=HealthFixResponse)
def draft_pr_endpoint(
    finding_id: UUID,
    principal: Principal = Depends(get_principal),
) -> HealthFixResponse:
    require_role(principal, "admin")
    with SessionLocal() as session:
        return create_finding_pr(session, principal, finding_id)


__all__ = ["router"]
