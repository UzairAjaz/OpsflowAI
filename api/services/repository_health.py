from __future__ import annotations

import re
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from api.auth import Principal, is_platform_admin
from api.schemas.repository_health import (
    HealthAgentRead,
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
    ProjectHealthSummary,
)
from api.services.audit import add_audit
from api.services.tenancy import tenant_scope
from app.agents.health.fixer import open_fix_pr
from app.agents.health.service import (
    MULTI_AGENT_VERSION,
    active_scan_for_mapping,
    create_health_scan,
)
from app.agents.runtime.memory import schedule_health_finding_memory
from app.agents.runtime.kill_switch import (
    HEALTH_GLOBAL_ENABLED_KEY,
    HEALTH_TENANT_ENABLED_KEY,
    effective_health_enabled,
    health_auto_scan_enabled,
    health_platform_kill_switch_active,
    health_status,
)
from app.system_settings import set_bool
from app.agents.runtime.registry import get_registry, resolve_agent_names
from app.code_fix.kill_switch import platform_kill_switch_active
from app.config import settings
from db.models import (
    HealthFinding,
    HealthScan,
    RepositoryMapping,
)
from db.session import SessionLocal
from db.tenant_context import get_tenant_context, set_tenant_context
from observability.logging import get_logger
from worker.queue import enqueue_health_scan

log = get_logger(stage="api.repository_health")

_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
_SEVERITY_ORDER = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}


def _validate_branch(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if (
        not _BRANCH_RE.match(cleaned)
        or ".." in cleaned
        or cleaned.endswith("/")
        or cleaned.endswith(".lock")
    ):
        raise HTTPException(status_code=422, detail="branch must be a valid Git branch name")
    return cleaned


def _mapping_or_404(
    session: Session, principal: Principal, mapping_id: UUID
) -> RepositoryMapping:
    mapping = session.get(RepositoryMapping, mapping_id)
    if mapping is None:
        raise HTTPException(status_code=404, detail="project not found")
    scope = tenant_scope(principal)
    if scope and mapping.tenant_id != scope:
        raise HTTPException(status_code=404, detail="project not found")
    return mapping


def _finding_or_404(
    session: Session, principal: Principal, finding_id: UUID
) -> HealthFinding:
    finding = session.get(HealthFinding, finding_id)
    if finding is None:
        raise HTTPException(status_code=404, detail="finding not found")
    scope = tenant_scope(principal)
    if scope and finding.tenant_id != scope:
        raise HTTPException(status_code=404, detail="finding not found")
    return finding


def _scan_or_404(session: Session, principal: Principal, scan_id: UUID) -> HealthScan:
    scan = session.get(HealthScan, scan_id)
    if scan is None:
        raise HTTPException(status_code=404, detail="scan not found")
    scope = tenant_scope(principal)
    if scope and scan.tenant_id != scope:
        raise HTTPException(status_code=404, detail="scan not found")
    return scan


def scan_read(scan: HealthScan) -> HealthScanRead:
    return HealthScanRead.model_validate(scan)


def finding_read(finding: HealthFinding) -> HealthFindingRead:
    return HealthFindingRead.model_validate(finding)


def list_agents() -> list[HealthAgentRead]:
    registry = get_registry()
    return [HealthAgentRead(**spec.as_dict()) for spec in registry.specs()]


def _principal_health_tenant(principal: Principal) -> str | None:
    if is_platform_admin(principal) or principal.tenant_id == "*":
        return None
    return principal.tenant_id


def get_status(principal: Principal, *, mapping_id: UUID | None = None) -> HealthStatusRead:
    mapping = None
    if mapping_id is not None:
        with SessionLocal() as session:
            mapping = _mapping_or_404(session, principal, mapping_id)
    payload = health_status(
        mapping,
        tenant_id=_principal_health_tenant(principal),
    )
    return HealthStatusRead(**payload, llm_enabled=bool(settings.health_llm_enabled))


def set_health_switch(
    session: Session,
    principal: Principal,
    body: HealthSwitchUpdate,
) -> HealthStatusRead:
    platform_scope = is_platform_admin(principal) or principal.tenant_id == "*"
    tenant_id = None if platform_scope else principal.tenant_id
    key = HEALTH_GLOBAL_ENABLED_KEY if platform_scope else HEALTH_TENANT_ENABLED_KEY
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
            action="settings.health_switch_updated",
            actor=principal.subject,
            details={
                "enabled": body.enabled,
                "reason": body.reason or "",
            },
        )
    session.commit()
    return get_status(principal)


def trigger_scan(
    session: Session, principal: Principal, body: HealthScanCreate
) -> HealthScan:
    mapping = _mapping_or_404(session, principal, body.mapping_id)
    if platform_kill_switch_active() or health_platform_kill_switch_active():
        raise HTTPException(
            status_code=409,
            detail="repository health agent is paused by the platform kill switch",
        )
    if not effective_health_enabled(mapping):
        raise HTTPException(
            status_code=409,
            detail="repository health agent is disabled for this project",
        )
    if not settings.health_agent_enabled:
        raise HTTPException(
            status_code=409,
            detail="repository health agent is disabled",
        )
    try:
        agent_names = resolve_agent_names(body.agents)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    branch = _validate_branch(body.branch)
    existing = active_scan_for_mapping(session, mapping.mapping_id)
    if existing is not None:
        return existing
    scan = create_health_scan(
        session,
        mapping,
        trigger="manual",
        requested_by=principal.subject,
        requested_agents=agent_names,
        use_llm=bool(body.use_llm),
        branch=branch or mapping.target_branch,
    )
    try:
        enqueue_health_scan(str(scan.scan_id), mapping.tenant_id)
    except Exception as exc:
        failed = session.get(HealthScan, scan.scan_id)
        if failed is not None:
            failed.status = "failed"
            failed.error = f"enqueue failed: {exc}"[:4000]
            failed.finished_at = datetime.now(timezone.utc)
            add_audit(
                session,
                tenant_id=mapping.tenant_id,
                action="health.scan_failed",
                actor=principal.subject,
                details={
                    "mapping_id": str(mapping.mapping_id),
                    "scan_id": str(scan.scan_id),
                    "error": str(exc)[:1000],
                },
            )
            session.commit()
        raise HTTPException(
            status_code=503, detail="could not enqueue repository health scan"
        )
    return scan


def list_scans(
    session: Session,
    principal: Principal,
    *,
    mapping_id: UUID | None = None,
    status: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> list[HealthScanRead]:
    statement = select(HealthScan).order_by(HealthScan.created_at.desc())
    scope = tenant_scope(principal)
    if scope:
        statement = statement.where(HealthScan.tenant_id == scope)
    if mapping_id is not None:
        statement = statement.where(HealthScan.mapping_id == mapping_id)
    if status:
        statement = statement.where(HealthScan.status == status)
    rows = (
        session.execute(
            statement.limit(max(1, min(limit, 100))).offset(max(0, offset))
        )
        .scalars()
        .all()
    )
    return [scan_read(row) for row in rows]


def get_scan_detail(
    session: Session, principal: Principal, scan_id: UUID
) -> HealthScanDetail:
    scan = _scan_or_404(session, principal, scan_id)
    findings = (
        session.execute(
            select(HealthFinding)
            .where(
                HealthFinding.mapping_id == scan.mapping_id,
                HealthFinding.last_scan_id == scan.scan_id,
            )
            .order_by(HealthFinding.file_path, HealthFinding.line_start)
        )
        .scalars()
        .all()
    )
    base = scan_read(scan)
    return HealthScanDetail(
        **base.model_dump(),
        findings=[finding_read(row) for row in findings],
    )


def list_findings(
    session: Session,
    principal: Principal,
    *,
    mapping_id: UUID | None = None,
    statuses: list[str] | None = None,
    severities: list[str] | None = None,
    categories: list[str] | None = None,
    agent: str | None = None,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> HealthFindingListResponse:
    conditions = []
    scope = tenant_scope(principal)
    if scope:
        conditions.append(HealthFinding.tenant_id == scope)
    if mapping_id is not None:
        conditions.append(HealthFinding.mapping_id == mapping_id)
    if statuses:
        conditions.append(HealthFinding.status.in_(statuses))
    if severities:
        conditions.append(HealthFinding.severity.in_(severities))
    if categories:
        conditions.append(HealthFinding.category.in_(categories))
    if agent:
        conditions.append(HealthFinding.agent == agent)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        conditions.append(
            or_(
                HealthFinding.title.ilike(pattern),
                HealthFinding.explanation.ilike(pattern),
                HealthFinding.file_path.ilike(pattern),
            )
        )
    total = session.execute(
        select(func.count()).select_from(HealthFinding).where(*conditions)
    ).scalar_one()
    severity_case = case(_SEVERITY_ORDER, value=HealthFinding.severity, else_=9)
    rows = (
        session.execute(
            select(HealthFinding)
            .where(*conditions)
            .order_by(severity_case, HealthFinding.file_path, HealthFinding.line_start)
            .limit(max(1, min(limit, 200)))
            .offset(max(0, offset))
        )
        .scalars()
        .all()
    )
    return HealthFindingListResponse(
        items=[finding_read(row) for row in rows],
        total=int(total),
    )


def ignore_finding(
    session: Session,
    principal: Principal,
    finding_id: UUID,
    reason: str | None = None,
) -> HealthFindingRead:
    finding = _finding_or_404(session, principal, finding_id)
    finding.status = "ignored"
    finding.ignored_at = datetime.now(timezone.utc)
    finding.decision_reason = (reason or "").strip()[:1000] or None
    add_audit(
        session,
        tenant_id=finding.tenant_id,
        action="health.finding_ignored",
        actor=principal.subject,
        details={
            "mapping_id": str(finding.mapping_id),
            "finding_id": str(finding.finding_id),
            "rule_id": finding.rule_id,
            "file_path": finding.file_path,
            "reason": finding.decision_reason or "",
        },
    )
    session.commit()
    session.refresh(finding)
    try:
        schedule_health_finding_memory(finding.tenant_id, finding.finding_id)
    except Exception:
        log.bind(finding_id=str(finding.finding_id)).warning(
            "failed to schedule memory ingestion after ignore"
        )
    return finding_read(finding)


def reopen_finding(
    session: Session, principal: Principal, finding_id: UUID
) -> HealthFindingRead:
    finding = _finding_or_404(session, principal, finding_id)
    finding.status = "open"
    finding.ignored_at = None
    finding.resolved_at = None
    add_audit(
        session,
        tenant_id=finding.tenant_id,
        action="health.finding_reopened",
        actor=principal.subject,
        details={
            "mapping_id": str(finding.mapping_id),
            "finding_id": str(finding.finding_id),
            "rule_id": finding.rule_id,
            "file_path": finding.file_path,
        },
    )
    session.commit()
    session.refresh(finding)
    try:
        schedule_health_finding_memory(finding.tenant_id, finding.finding_id)
    except Exception:
        log.bind(finding_id=str(finding.finding_id)).warning(
            "failed to schedule memory ingestion after reopen"
        )
    return finding_read(finding)


def feedback_finding(
    session: Session,
    principal: Principal,
    finding_id: UUID,
    body: HealthFindingFeedback,
) -> HealthFindingRead:
    finding = _finding_or_404(session, principal, finding_id)
    now = datetime.now(timezone.utc)
    feedback = dict(finding.feedback or {})
    feedback.update(
        {
            "decision": body.decision,
            "note": (body.note or "").strip()[:1000],
            "by": principal.subject,
            "at": now.isoformat(),
        }
    )
    finding.feedback = feedback
    if body.decision == "false_positive":
        finding.status = "ignored"
        finding.ignored_at = now
        finding.decision_reason = (body.note or "").strip()[:1000] or "false_positive"
    add_audit(
        session,
        tenant_id=finding.tenant_id,
        action="health.finding_feedback",
        actor=principal.subject,
        details={
            "mapping_id": str(finding.mapping_id),
            "finding_id": str(finding.finding_id),
            "rule_id": finding.rule_id,
            "decision": body.decision,
            "note": (body.note or "").strip()[:1000],
        },
    )
    session.commit()
    session.refresh(finding)
    try:
        schedule_health_finding_memory(finding.tenant_id, finding.finding_id)
    except Exception:
        log.bind(finding_id=str(finding.finding_id)).warning(
            "failed to schedule memory ingestion after feedback"
        )
    return finding_read(finding)


def create_finding_pr(
    session: Session, principal: Principal, finding_id: UUID
) -> HealthFixResponse:
    finding = _finding_or_404(session, principal, finding_id)
    if finding.status in {"ignored", "resolved"}:
        raise HTTPException(status_code=409, detail="finding is closed")
    if not finding.auto_fixable:
        raise HTTPException(status_code=422, detail="finding is not auto-fixable")
    tenant_id = finding.tenant_id
    result = open_fix_pr(
        finding.finding_id,
        tenant_id,
        actor=principal.subject,
        manual=True,
    )
    if result.get("status") in {"platform_kill_switch", "disabled", "analysis_only"}:
        raise HTTPException(status_code=409, detail=str(result.get("status")))
    if result.get("status") == "finding_missing":
        raise HTTPException(status_code=404, detail="finding not found")
    return HealthFixResponse(**result)


def _sarif_level(severity: str) -> str:
    if severity in {"critical", "high"}:
        return "error"
    if severity == "medium":
        return "warning"
    return "note"


def sarif_for_scan(
    session: Session, principal: Principal, scan_id: UUID
) -> dict[str, Any]:
    detail = get_scan_detail(session, principal, scan_id)
    rules: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []
    for finding in detail.findings:
        rule = rules.setdefault(
            finding.rule_id,
            {
                "id": finding.rule_id,
                "name": finding.rule_id,
                "shortDescription": {"text": finding.title},
                "properties": {
                    "category": finding.category,
                    "agent": finding.agent,
                    "severity": finding.severity,
                },
            },
        )
        rule["shortDescription"]["text"] = rule["shortDescription"]["text"] or finding.title
        line = finding.line_start or 1
        end_line = finding.line_end or line
        results.append(
            {
                "ruleId": finding.rule_id,
                "level": _sarif_level(finding.severity),
                "message": {
                    "text": f"{finding.title}: {finding.explanation}",
                },
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": finding.file_path},
                            "region": {
                                "startLine": max(1, line),
                                "endLine": max(line, end_line),
                            },
                        }
                    }
                ],
                "partialFingerprints": {"opsflow/v1": finding.fingerprint},
                "properties": {
                    "finding_id": str(finding.finding_id),
                    "category": finding.category,
                    "severity": finding.severity,
                    "confidence": finding.confidence,
                    "agent": finding.agent,
                    "source": finding.source,
                    "status": finding.status,
                    "auto_fixable": finding.auto_fixable,
                },
            }
        )
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "OpsFlow Repository Health",
                        "version": detail.scanner_version or MULTI_AGENT_VERSION,
                        "informationUri": "https://github.com/UzairAjaz/OpsflowAI",
                        "rules": [rules[key] for key in sorted(rules)],
                    }
                },
                "automationDetails": {"id": f"opsflow/health/{detail.scan_id}"},
                "properties": {
                    "scan_id": str(detail.scan_id),
                    "mapping_id": str(detail.mapping_id),
                    "base_branch": detail.base_branch,
                    "base_commit_sha": detail.base_commit_sha or "",
                    "completed_at": (
                        detail.finished_at.isoformat() if detail.finished_at else ""
                    ),
                },
                "results": results,
            }
        ],
    }


def health_summary(
    session: Session,
    principal: Principal,
    *,
    mapping_id: UUID | None = None,
) -> HealthSummary:
    scope = tenant_scope(principal)
    if mapping_id is not None:
        mappings = [_mapping_or_404(session, principal, mapping_id)]
    else:
        statement = select(RepositoryMapping).order_by(
            RepositoryMapping.tenant_id, RepositoryMapping.service
        )
        if scope:
            statement = statement.where(RepositoryMapping.tenant_id == scope)
        mappings = list(session.execute(statement).scalars().all())
    mapping_ids = [mapping.mapping_id for mapping in mappings]

    findings_by_status: dict[str, int] = {}
    findings_by_severity: Counter[str] = Counter()
    findings_by_category: Counter[str] = Counter()
    findings_by_agent: Counter[str] = Counter()
    per_mapping_open: Counter[uuid.UUID] = Counter()
    per_mapping_critical: Counter[uuid.UUID] = Counter()
    per_mapping_high: Counter[uuid.UUID] = Counter()
    per_mapping_prs: Counter[uuid.UUID] = Counter()
    latest_scan_by_mapping: dict[uuid.UUID, HealthScan] = {}
    auto_fixable_findings = 0

    if mapping_ids:
        grouped = session.execute(
            select(
                HealthFinding.mapping_id,
                HealthFinding.status,
                HealthFinding.severity,
                HealthFinding.category,
                HealthFinding.agent,
                func.count().label("count"),
            )
            .where(HealthFinding.mapping_id.in_(mapping_ids))
            .group_by(
                HealthFinding.mapping_id,
                HealthFinding.status,
                HealthFinding.severity,
                HealthFinding.category,
                HealthFinding.agent,
            )
        ).all()
        for row in grouped:
            count = int(row.count)
            status_value = row.status
            findings_by_status[status_value] = (
                findings_by_status.get(status_value, 0) + count
            )
            if status_value in {"open", "pr_opened"}:
                findings_by_severity[row.severity] += count
                findings_by_category[row.category] += count
                findings_by_agent[row.agent] += count
                per_mapping_open[row.mapping_id] += count
                if row.severity == "critical":
                    per_mapping_critical[row.mapping_id] += count
                if row.severity == "high":
                    per_mapping_high[row.mapping_id] += count

        auto_fixable_findings = int(
            session.execute(
                select(func.count())
                .select_from(HealthFinding)
                .where(
                    HealthFinding.mapping_id.in_(mapping_ids),
                    HealthFinding.auto_fixable.is_(True),
                    HealthFinding.status == "open",
                )
            ).scalar_one()
        )
        pr_rows = session.execute(
            select(HealthFinding.mapping_id, func.count())
            .where(
                HealthFinding.mapping_id.in_(mapping_ids),
                HealthFinding.status == "pr_opened",
                or_(
                    HealthFinding.pr_state == "open",
                    HealthFinding.pr_state.is_(None),
                ),
            )
            .group_by(HealthFinding.mapping_id)
        ).all()
        for row in pr_rows:
            per_mapping_prs[row[0]] = int(row[1])

        scans = (
            session.execute(
                select(HealthScan)
                .where(HealthScan.mapping_id.in_(mapping_ids))
                .order_by(HealthScan.created_at.desc())
            )
            .scalars()
            .all()
        )
        for scan in scans:
            latest_scan_by_mapping.setdefault(scan.mapping_id, scan)

    project_summaries: list[ProjectHealthSummary] = []
    last_scan_at: datetime | None = None
    for mapping in mappings:
        latest = latest_scan_by_mapping.get(mapping.mapping_id)
        project_last = mapping.last_health_scan_at
        if latest is not None and (
            project_last is None
            or (latest.created_at and latest.created_at > project_last)
        ):
            project_last = latest.created_at
        if project_last is not None and (
            last_scan_at is None or project_last > last_scan_at
        ):
            last_scan_at = project_last
        project_summaries.append(
            ProjectHealthSummary(
                mapping_id=mapping.mapping_id,
                tenant_id=mapping.tenant_id,
                service=mapping.service,
                repo_full_name=mapping.repo_full_name,
                health_scan_enabled=bool(mapping.health_scan_enabled),
                health_auto_fix_enabled=bool(mapping.health_auto_fix_enabled),
                effective_enabled=effective_health_enabled(mapping),
                severity_threshold=mapping.health_severity_threshold or "low",
                last_health_scan_at=mapping.last_health_scan_at,
                open_findings=per_mapping_open[mapping.mapping_id],
                critical_findings=per_mapping_critical[mapping.mapping_id],
                high_findings=per_mapping_high[mapping.mapping_id],
                draft_prs=per_mapping_prs[mapping.mapping_id],
                last_scan_status=latest.status if latest is not None else None,
                last_scan_at=latest.created_at if latest is not None else None,
            )
        )

    status = health_status(tenant_id=_principal_health_tenant(principal))
    return HealthSummary(
        enabled=bool(status.get("global_effective")),
        llm_enabled=bool(settings.health_llm_enabled),
        total_projects=len(project_summaries),
        projects_with_findings=sum(
            1 for item in project_summaries if item.open_findings > 0
        ),
        open_findings=sum(item.open_findings for item in project_summaries),
        auto_fixable_findings=auto_fixable_findings,
        draft_prs_open=sum(item.draft_prs for item in project_summaries),
        findings_by_severity=dict(findings_by_severity),
        findings_by_status=findings_by_status,
        findings_by_category=dict(findings_by_category),
        findings_by_agent=dict(findings_by_agent),
        last_scan_at=last_scan_at,
        projects=project_summaries,
    )


def handle_github_push_event(payload: dict[str, Any]) -> dict[str, Any]:
    """Queue scans for projects matching a GitHub push event."""
    if not isinstance(payload, dict):
        return {"status": "ignored", "reason": "invalid_payload"}
    ref = str(payload.get("ref") or "")
    if not ref.startswith("refs/heads/"):
        return {"status": "ignored", "reason": "not_branch"}
    if payload.get("deleted"):
        return {"status": "ignored", "reason": "branch_deleted"}
    branch = ref[len("refs/heads/") :]
    repository = payload.get("repository")
    full_name = (
        str(repository.get("full_name") or "").strip()
        if isinstance(repository, dict)
        else ""
    )
    if not full_name or not branch:
        return {"status": "ignored", "reason": "missing_repository_or_branch"}
    if health_platform_kill_switch_active():
        return {"status": "ignored", "reason": "platform_kill_switch"}

    previous = get_tenant_context()
    set_tenant_context(None, platform_admin=True)
    try:
        with SessionLocal() as session:
            rows = session.execute(
                select(RepositoryMapping.tenant_id, RepositoryMapping.mapping_id)
                .where(
                    func.lower(RepositoryMapping.repo_full_name)
                    == full_name.lower(),
                    RepositoryMapping.target_branch == branch,
                    RepositoryMapping.enabled.is_(True),
                    RepositoryMapping.health_scan_enabled.is_(True),
                )
                .order_by(RepositoryMapping.tenant_id, RepositoryMapping.mapping_id)
            ).all()
    finally:
        set_tenant_context(previous[0], platform_admin=previous[1])

    dispatched: list[dict[str, Any]] = []
    for tenant_id, mapping_id in rows:
        if health_platform_kill_switch_active():
            break
        set_tenant_context(tenant_id)
        try:
            with SessionLocal() as session:
                mapping = session.get(RepositoryMapping, mapping_id)
                if mapping is None or not health_auto_scan_enabled(mapping):
                    continue
                existing = active_scan_for_mapping(session, mapping.mapping_id)
                if existing is not None:
                    dispatched.append(
                        {
                            "scan_id": str(existing.scan_id),
                            "tenant_id": tenant_id,
                            "status": "deduplicated",
                        }
                    )
                    continue
                scan = create_health_scan(
                    session,
                    mapping,
                    trigger="webhook",
                    requested_by="github-webhook",
                    requested_agents=None,
                    use_llm=bool(settings.health_llm_enabled),
                    branch=branch,
                )
                scan_id = scan.scan_id
                try:
                    enqueue_health_scan(str(scan_id), tenant_id)
                    dispatched.append(
                        {
                            "scan_id": str(scan_id),
                            "tenant_id": tenant_id,
                            "status": "queued",
                        }
                    )
                except Exception as exc:
                    failed = session.get(HealthScan, scan_id)
                    if failed is not None:
                        failed.status = "failed"
                        failed.error = f"enqueue failed: {exc}"[:4000]
                        failed.finished_at = datetime.now(timezone.utc)
                        session.commit()
                    dispatched.append(
                        {
                            "scan_id": str(scan_id),
                            "tenant_id": tenant_id,
                            "status": "enqueue_failed",
                            "error": str(exc)[:300],
                        }
                    )
        except Exception as exc:
            log.bind(
                tenant_id=tenant_id,
                mapping_id=str(mapping_id),
                error=str(exc),
            ).exception("failed to dispatch scan for GitHub push")
            dispatched.append(
                {
                    "tenant_id": tenant_id,
                    "mapping_id": str(mapping_id),
                    "status": "failed",
                    "error": str(exc)[:300],
                }
            )
    return {
        "status": "accepted",
        "repository": full_name,
        "branch": branch,
        "queued": sum(1 for item in dispatched if item.get("status") == "queued"),
        "scans": dispatched,
    }


__all__ = [
    "create_finding_pr",
    "feedback_finding",
    "finding_read",
    "get_scan_detail",
    "get_status",
    "handle_github_push_event",
    "health_summary",
    "ignore_finding",
    "list_agents",
    "list_findings",
    "list_scans",
    "reopen_finding",
    "sarif_for_scan",
    "scan_read",
    "set_health_switch",
    "trigger_scan",
]
