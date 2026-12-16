from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from starlette.concurrency import run_in_threadpool

from api.auth import Principal, get_principal, require_role
from api.schemas.incidents import (
    IncidentActionRequest,
    IncidentActionResponse,
    IncidentDetail,
    IncidentListResponse,
)
from api.services.audit import add_audit
from api.services.incidents import (
    get_incident_detail,
    get_incident_model,
    list_incidents,
)
from app.code_fix.kill_switch import effective_code_fix_enabled
from app.revert.service import create_revert_pr
from app.verification.service import verify_incident
from db.models import Incident, RepositoryMapping
from db.session import SessionLocal
from worker.queue import enqueue_code_fix

router = APIRouter(prefix="/api/v1/incidents", tags=["incidents"])


@router.get("", response_model=IncidentListResponse)
def incidents(
    tenant_id: str | None = None,
    service: str | None = None,
    status: list[str] | None = Query(default=None),
    severity: list[str] | None = Query(default=None),
    environment: str | None = None,
    q: str | None = None,
    created_after: datetime | None = None,
    created_before: datetime | None = None,
    pr_state: str | None = None,
    limit: int = Query(default=25, ge=1, le=100),
    cursor: str | None = None,
    principal: Principal = Depends(get_principal),
) -> IncidentListResponse:
    require_role(principal, "viewer", "responder", "approver", "admin")
    with SessionLocal() as session:
        return list_incidents(
            session,
            principal,
            tenant_id=tenant_id,
            service=service,
            statuses=status,
            severities=severity,
            environment=environment,
            search=q,
            created_after=created_after,
            created_before=created_before,
            pr_state=pr_state,
            limit=limit,
            cursor=cursor,
        )


@router.get("/{thread_id}/timeline")
def incident_timeline(
    thread_id: str,
    principal: Principal = Depends(get_principal),
) -> list[dict]:
    require_role(principal, "viewer", "responder", "approver", "admin")
    with SessionLocal() as session:
        detail = get_incident_detail(session, principal, thread_id)
    return [event.model_dump(mode="json") for event in detail.timeline]


@router.get("/{thread_id}/patch")
def incident_patch(
    thread_id: str,
    principal: Principal = Depends(get_principal),
) -> dict:
    require_role(principal, "viewer", "responder", "approver", "admin")
    with SessionLocal() as session:
        detail = get_incident_detail(session, principal, thread_id)
    return {
        "thread_id": detail.thread_id,
        "file_path": detail.file_path,
        "line_number": detail.line_number,
        "patch_diff": detail.patch_diff,
        "validation_result": detail.validation_result,
        "model_name": detail.model_name,
        "fix_status": detail.fix_status,
        "fix_error": detail.fix_error,
        "pr_number": detail.pr_number,
        "pr_url": detail.pr_url,
        "ci_status": detail.ci_status,
    }


@router.get("/{thread_id}/verification")
def incident_verification(
    thread_id: str,
    principal: Principal = Depends(get_principal),
) -> dict:
    require_role(principal, "viewer", "responder", "approver", "admin")
    with SessionLocal() as session:
        detail = get_incident_detail(session, principal, thread_id)
    return {
        "thread_id": detail.thread_id,
        "pr_number": detail.pr_number,
        "pr_url": detail.pr_url,
        "pr_state": detail.pr_state,
        "merged_at": detail.merged_at,
        "merge_commit_sha": detail.merge_commit_sha,
        "verification_status": detail.verification_status,
        "verification_started_at": detail.verification_started_at,
        "verification_deadline": detail.verification_deadline,
        "error_fingerprint": detail.error_fingerprint,
        "revert_pr_number": detail.revert_pr_number,
        "revert_pr_url": detail.revert_pr_url,
        "revert_status": detail.revert_status,
    }


@router.post("/{thread_id}/acknowledge", response_model=IncidentActionResponse)
def acknowledge_incident(
    thread_id: str,
    body: IncidentActionRequest | None = None,
    principal: Principal = Depends(get_principal),
) -> IncidentActionResponse:
    require_role(principal, "responder", "approver", "admin")
    with SessionLocal() as session:
        incident = get_incident_model(session, principal, thread_id)
        add_audit(
            session,
            tenant_id=incident.tenant_id,
            incident_id=incident.incident_id,
            action="incident.acknowledged",
            actor=principal.subject,
            details={"reason": (body.reason if body else None) or ""},
        )
        session.commit()
    return IncidentActionResponse(
        status="acknowledged",
        thread_id=thread_id,
        detail={"reason": (body.reason if body else None) or ""},
    )


@router.post("/{thread_id}/retry-fix", response_model=IncidentActionResponse)
def retry_code_fix(
    thread_id: str,
    body: IncidentActionRequest | None = None,
    principal: Principal = Depends(get_principal),
) -> IncidentActionResponse:
    require_role(principal, "responder", "approver", "admin")
    with SessionLocal() as session:
        incident = get_incident_model(session, principal, thread_id)
        if incident.status in {"resolved", "resurfaced", "rejected"}:
            raise HTTPException(status_code=409, detail="incident is terminal")
        if incident.analysis_only:
            raise HTTPException(status_code=409, detail="incident is analysis-only")
        if incident.pr_number is not None:
            raise HTTPException(
                status_code=409, detail="a pull request already exists for this incident"
            )
        if not incident.repository_mapping_id:
            raise HTTPException(status_code=409, detail="incident has no project mapping")
        mapping = session.get(RepositoryMapping, incident.repository_mapping_id)
        if mapping is None or not effective_code_fix_enabled(mapping):
            raise HTTPException(status_code=409, detail="code fix is disabled")
        if not incident.commit_sha:
            raise HTTPException(status_code=409, detail="incident has no commit SHA")

        incident.fix_status = "queued"
        incident.fix_error = None
        add_audit(
            session,
            tenant_id=incident.tenant_id,
            incident_id=incident.incident_id,
            action="code_fix.retry_requested",
            actor=principal.subject,
            details={"reason": (body.reason if body else None) or ""},
        )
        session.commit()
        incident_id = incident.incident_id
        tenant_id = incident.tenant_id

    try:
        job = enqueue_code_fix(str(incident_id), tenant_id)
    except Exception as exc:
        with SessionLocal() as session:
            row = session.get(Incident, incident_id)
            if row is not None:
                row.fix_status = "queue_failed"
                row.fix_error = str(exc)[:1000]
                session.commit()
        raise HTTPException(status_code=503, detail="could not enqueue code fix") from exc

    return IncidentActionResponse(
        status="queued",
        thread_id=thread_id,
        detail={"job_id": getattr(job, "id", "")},
    )


@router.post("/{thread_id}/verify", response_model=IncidentActionResponse)
async def verify_incident_endpoint(
    thread_id: str,
    principal: Principal = Depends(get_principal),
) -> IncidentActionResponse:
    require_role(principal, "responder", "approver", "admin")
    with SessionLocal() as session:
        incident = get_incident_model(session, principal, thread_id)
        if not incident.pr_number:
            raise HTTPException(status_code=409, detail="incident has no pull request")
        incident_id = incident.incident_id
        add_audit(
            session,
            tenant_id=incident.tenant_id,
            incident_id=incident.incident_id,
            action="verification.requested",
            actor=principal.subject,
            details={},
        )
        session.commit()
    result = await run_in_threadpool(verify_incident, incident_id)
    return IncidentActionResponse(
        status=str(result.get("status", "unknown")),
        thread_id=thread_id,
        detail=result,
    )


@router.post("/{thread_id}/revert", response_model=IncidentActionResponse)
async def revert_incident(
    thread_id: str,
    body: IncidentActionRequest | None = None,
    principal: Principal = Depends(get_principal),
) -> IncidentActionResponse:
    require_role(principal, "admin")
    with SessionLocal() as session:
        incident = get_incident_model(session, principal, thread_id)
        if incident.revert_pr_url:
            return IncidentActionResponse(
                status="exists",
                thread_id=thread_id,
                detail={
                    "revert_pr_number": incident.revert_pr_number,
                    "revert_pr_url": incident.revert_pr_url,
                },
            )
        if (
            incident.status != "resurfaced"
            and incident.verification_status != "resurfaced"
        ):
            raise HTTPException(
                status_code=409,
                detail="revert is only available for resurfaced incidents",
            )
        if not incident.file_path or not incident.commit_sha:
            raise HTTPException(
                status_code=409,
                detail="incident has no file or commit context for a revert",
            )
        incident_id = incident.incident_id
    result = await run_in_threadpool(
        create_revert_pr,
        incident_id,
        reason=(body.reason if body else None) or "Manual revert requested",
    )
    return IncidentActionResponse(
        status=str(result.get("status", "unknown")),
        thread_id=thread_id,
        detail=result,
    )


@router.get("/{thread_id}", response_model=IncidentDetail)
def incident_detail(
    thread_id: str,
    principal: Principal = Depends(get_principal),
) -> IncidentDetail:
    require_role(principal, "viewer", "responder", "approver", "admin")
    with SessionLocal() as session:
        return get_incident_detail(session, principal, thread_id)
