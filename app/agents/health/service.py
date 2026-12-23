from __future__ import annotations

import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Callable

from sqlalchemy import select

from app.agents.health.fixer import open_fix_pr
from app.agents.health.fixers import AUTO_FIX_RULES
from app.agents.runtime.contracts import AgentContext, FindingDraft, severity_rank
from app.agents.runtime.fingerprints import (
    fingerprint_for_draft,
    sanitize_evidence_payload,
)
from app.agents.runtime.kill_switch import (
    effective_health_enabled,
    health_auto_fix_enabled,
    health_platform_kill_switch_active,
)
from app.agents.runtime.locks import claim_scan, release_scan, scan_exists
from app.agents.runtime.memory import schedule_health_finding_memory
from app.agents.runtime.registry import (
    get_registry,
    resolve_agent_names,
)
from app.agents.runtime.snapshot import build_snapshot, parse_excluded_paths
from app.config import settings
from db.models import (
    AuditLog,
    HealthFinding,
    HealthScan,
    RepositoryMapping,
    Tenant,
)
from db.session import SessionLocal
from db.tenant_context import get_tenant_context, set_tenant_context
from integrations.github_app import GitHubAppClient
from observability.logging import get_logger
from observability.tracing import set_span_attributes, span

log = get_logger(stage="agents.health.service")

MULTI_AGENT_VERSION = "multi-agent-v1"


def _default_client(mapping: RepositoryMapping) -> GitHubAppClient:
    return GitHubAppClient(
        app_id=settings.github_app_id,
        installation_id=(
            mapping.github_installation_id or settings.github_installation_id
        ),
        private_key_path=settings.github_app_private_key_path,
        repo=mapping.repo_full_name,
        api_url=settings.github_api_url,
    )


def _audit(
    session,
    *,
    tenant_id: str,
    mapping_id: uuid.UUID | None,
    action: str,
    actor: str,
    details: dict[str, Any],
) -> None:
    if session.get(Tenant, tenant_id) is None:
        return
    payload = dict(details)
    if mapping_id is not None:
        payload.setdefault("mapping_id", str(mapping_id))
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            action=action,
            actor=actor,
            details=payload,
        )
    )


def active_scan_for_mapping(session, mapping_id: uuid.UUID) -> HealthScan | None:
    return (
        session.execute(
            select(HealthScan)
            .where(
                HealthScan.mapping_id == mapping_id,
                HealthScan.status.in_(("queued", "running")),
            )
            .order_by(HealthScan.created_at.desc())
            .limit(1)
        )
        .scalars()
        .first()
    )


def create_health_scan(
    session,
    mapping: RepositoryMapping,
    *,
    trigger: str = "manual",
    requested_by: str | None = None,
    requested_agents: list[str] | None = None,
    use_llm: bool = False,
    branch: str | None = None,
) -> HealthScan:
    agent_names = resolve_agent_names(requested_agents)
    branch_name = (branch or mapping.target_branch or "main").strip() or "main"
    scan = HealthScan(
        tenant_id=mapping.tenant_id,
        mapping_id=mapping.mapping_id,
        trigger=(trigger or "manual").strip()[:32],
        status="queued",
        requested_by=(requested_by or trigger or "system")[:255],
        requested_agents=agent_names,
        use_llm=bool(use_llm),
        base_branch=branch_name[:255],
        stats={},
    )
    session.add(scan)
    session.flush()
    _audit(
        session,
        tenant_id=mapping.tenant_id,
        mapping_id=mapping.mapping_id,
        action="health.scan_requested",
        actor=(requested_by or "system")[:255],
        details={
            "scan_id": str(scan.scan_id),
            "service": mapping.service,
            "trigger": scan.trigger,
            "agents": agent_names,
            "use_llm": bool(use_llm),
            "base_branch": branch_name,
        },
    )
    session.commit()
    session.refresh(scan)
    return scan


def _evidence_payload(draft: FindingDraft) -> dict[str, Any]:
    payload = sanitize_evidence_payload(draft.evidence_data)
    excerpt = str(draft.evidence or "")[:1000]
    if excerpt:
        payload["excerpt"] = excerpt
    return payload


def _apply_finding_draft(
    *,
    existing: HealthFinding | None,
    draft: FindingDraft,
    mapping: RepositoryMapping,
    scan: HealthScan,
    fingerprint: str,
    now: datetime,
) -> tuple[HealthFinding, bool]:
    auto_fixable = bool(
        draft.auto_fixable and draft.rule_id in AUTO_FIX_RULES and draft.source == "deterministic"
    )
    if existing is None:
        finding = HealthFinding(
            tenant_id=mapping.tenant_id,
            mapping_id=mapping.mapping_id,
            last_scan_id=scan.scan_id,
            fingerprint=fingerprint,
            agent=draft.agent,
            rule_id=draft.rule_id,
            category=draft.category,
            severity=draft.severity,
            confidence=float(max(0.0, min(1.0, draft.confidence))),
            status="open",
            source=draft.source,
            auto_fixable=auto_fixable,
            file_path=draft.file_path,
            line_start=draft.line_start,
            line_end=draft.line_end,
            title=draft.title[:255],
            explanation=draft.explanation,
            evidence=_evidence_payload(draft),
            suggested_fix=draft.suggested_fix,
            first_seen_at=now,
            last_seen_at=now,
        )
        return finding, True

    existing.agent = draft.agent
    existing.rule_id = draft.rule_id
    existing.category = draft.category
    existing.severity = draft.severity
    existing.confidence = float(max(0.0, min(1.0, draft.confidence)))
    existing.source = draft.source
    existing.auto_fixable = auto_fixable
    existing.file_path = draft.file_path
    existing.line_start = draft.line_start
    existing.line_end = draft.line_end
    existing.title = draft.title[:255]
    existing.explanation = draft.explanation
    existing.evidence = _evidence_payload(draft)
    existing.suggested_fix = draft.suggested_fix
    existing.last_seen_at = now
    existing.last_scan_id = scan.scan_id
    if existing.status == "resolved":
        existing.status = "open"
        existing.resolved_at = None
    return existing, False


def _mark_scan_failed(
    *,
    scan_id: uuid.UUID,
    tenant_id: str,
    error: str,
    started: float,
) -> dict:
    try:
        set_tenant_context(tenant_id)
        with SessionLocal() as session:
            scan = session.get(HealthScan, scan_id)
            if scan is not None:
                scan.status = "failed"
                scan.error = error[:4000]
                scan.finished_at = datetime.now(timezone.utc)
                stats = dict(scan.stats or {})
                stats["duration_ms"] = int((time.monotonic() - started) * 1000)
                scan.stats = stats
                _audit(
                    session,
                    tenant_id=scan.tenant_id,
                    mapping_id=scan.mapping_id,
                    action="health.scan_failed",
                    actor="agent",
                    details={"scan_id": str(scan_id), "error": error[:1000]},
                )
                session.commit()
    except Exception:
        log.bind(scan_id=str(scan_id)).exception("failed to mark health scan failed")
    return {"status": "failed", "scan_id": str(scan_id), "error": error}


def run_health_scan(
    scan_id: uuid.UUID,
    *,
    tenant_id: str | None = None,
    client_factory: Callable[[RepositoryMapping], Any] | None = None,
    prefer_local: bool = True,
) -> dict:
    """Execute a queued repository health scan end to end."""
    if health_platform_kill_switch_active():
        log.bind(scan_id=str(scan_id)).info(
            "health scan skipped; platform kill switch is active"
        )
        return {"status": "platform_kill_switch", "scan_id": str(scan_id)}

    if not claim_scan(scan_id):
        if not scan_exists(scan_id):
            return {"status": "scan_missing", "scan_id": str(scan_id)}
        return {"status": "already_processing", "scan_id": str(scan_id)}

    started = time.monotonic()
    resolved_tenant = (tenant_id or "").strip() or None
    try:
        previous = get_tenant_context()
        set_tenant_context(None, platform_admin=True)
        with SessionLocal() as lookup_session:
            scan_row = lookup_session.get(HealthScan, scan_id)
            if scan_row is None:
                return {"status": "scan_missing", "scan_id": str(scan_id)}
            resolved_tenant = resolved_tenant or scan_row.tenant_id
        set_tenant_context(previous[0], platform_admin=previous[1])

        with span(
            "health.scan",
            kind="internal",
            attributes={
                "scan_id": str(scan_id),
                "tenant_id": resolved_tenant,
            },
        ) as scan_span:
            set_tenant_context(resolved_tenant)
            with SessionLocal() as session:
                scan = session.get(HealthScan, scan_id)
                if scan is None:
                    return {"status": "scan_missing", "scan_id": str(scan_id)}
                mapping = session.get(RepositoryMapping, scan.mapping_id)
                if mapping is None:
                    return _mark_scan_failed(
                        scan_id=scan_id,
                        tenant_id=resolved_tenant or scan.tenant_id,
                        error="repository mapping no longer exists",
                        started=started,
                    )
                set_span_attributes(scan_span, {"mapping_id": str(mapping.mapping_id)})
                if not effective_health_enabled(mapping):
                    scan.status = "failed"
                    scan.error = "repository health agent is disabled for this project"
                    scan.finished_at = datetime.now(timezone.utc)
                    _audit(
                        session,
                        tenant_id=scan.tenant_id,
                        mapping_id=mapping.mapping_id,
                        action="health.scan_failed",
                        actor="agent",
                        details={
                            "scan_id": str(scan_id),
                            "error": scan.error,
                        },
                    )
                    session.commit()
                    return {
                        "status": "disabled",
                        "scan_id": str(scan_id),
                        "error": scan.error,
                    }

                try:
                    agent_names = resolve_agent_names(scan.requested_agents or None)
                except ValueError as exc:
                    return _mark_scan_failed(
                        scan_id=scan_id,
                        tenant_id=scan.tenant_id,
                        error=str(exc),
                        started=started,
                    )

                registry = get_registry()
                branch = (scan.base_branch or mapping.target_branch or "main").strip()
                use_llm = bool(scan.use_llm and settings.health_llm_enabled)
                scan.scanner_version = MULTI_AGENT_VERSION
                scan.model_name = settings.ollama_code_model if use_llm else None
                scan.base_branch = branch

                factory = client_factory or _default_client
                try:
                    client = factory(mapping)
                    with span(
                        "health.snapshot",
                        kind="internal",
                        attributes={
                            "repo": mapping.repo_full_name,
                            "branch": branch,
                            "repo_path": mapping.repo_path or "",
                        },
                    ) as snapshot_span:
                        snapshot = build_snapshot(
                            client,
                            repo_full_name=mapping.repo_full_name,
                            repo_path=mapping.repo_path or "",
                            local_repo_root=mapping.local_repo_root,
                            branch=branch,
                            max_files=settings.health_max_files,
                            max_file_bytes=settings.health_max_file_bytes,
                            excluded_paths=parse_excluded_paths(
                                mapping.health_excluded_paths
                            ),
                            prefer_local=prefer_local,
                        )
                        set_span_attributes(
                            snapshot_span,
                            {
                                "snapshot.commit_sha": snapshot.commit_sha,
                                "snapshot.files": len(snapshot.files),
                                "snapshot.skipped": snapshot.skipped,
                                "snapshot.source": snapshot.source,
                            },
                        )
                except Exception as exc:
                    log.bind(
                        scan_id=str(scan_id),
                        repo=mapping.repo_full_name,
                    ).exception("health snapshot failed")
                    return _mark_scan_failed(
                        scan_id=scan_id,
                        tenant_id=scan.tenant_id,
                        error=f"snapshot failed: {exc}",
                        started=started,
                    )

                scan.base_commit_sha = snapshot.commit_sha
                session.commit()

                context = AgentContext(
                    tenant_id=mapping.tenant_id,
                    mapping_id=str(mapping.mapping_id),
                    repo_full_name=mapping.repo_full_name,
                    repo_path=mapping.repo_path or "",
                    branch=snapshot.branch,
                    commit_sha=snapshot.commit_sha,
                    files=snapshot.files,
                    excluded_paths=parse_excluded_paths(mapping.health_excluded_paths),
                    severity_threshold=(mapping.health_severity_threshold or "low"),
                    use_llm=use_llm,
                    model_name=scan.model_name or "",
                    session=session,
                    github_client=client,
                    started_at=started,
                    extra={
                        "scan_id": str(scan_id),
                        "service": mapping.service,
                    },
                )

                drafts: list[FindingDraft] = []
                agent_errors: dict[str, str] = {}
                agent_stats: dict[str, dict[str, Any]] = {}
                completed_agents: list[str] = []
                for name in agent_names:
                    try:
                        result = registry.run(name, context)
                        completed_agents.append(name)
                        agent_stats[name] = dict(result.stats)
                        for draft in result.findings:
                            draft.agent = name
                            drafts.append(draft)
                    except Exception as exc:
                        log.bind(
                            scan_id=str(scan_id),
                            agent=name,
                            error=str(exc),
                        ).exception("health agent failed")
                        agent_errors[name] = str(exc)[:1000]

                now = datetime.now(timezone.utc)
                existing_rows = (
                    session.execute(
                        select(HealthFinding).where(
                            HealthFinding.mapping_id == mapping.mapping_id
                        )
                    )
                    .scalars()
                    .all()
                )
                by_fingerprint = {row.fingerprint: row for row in existing_rows}
                seen_fingerprints: set[str] = set()
                new_count = 0
                updated_count = 0
                seen_findings: list[HealthFinding] = []
                severity_counts: Counter[str] = Counter()
                category_counts: Counter[str] = Counter()
                agent_counts: Counter[str] = Counter()
                for draft in drafts:
                    fingerprint = fingerprint_for_draft(draft)
                    if fingerprint in seen_fingerprints:
                        continue
                    seen_fingerprints.add(fingerprint)
                    existing = by_fingerprint.get(fingerprint)
                    finding, is_new = _apply_finding_draft(
                        existing=existing,
                        draft=draft,
                        mapping=mapping,
                        scan=scan,
                        fingerprint=fingerprint,
                        now=now,
                    )
                    if is_new:
                        session.add(finding)
                        new_count += 1
                    else:
                        updated_count += 1
                    seen_findings.append(finding)
                    severity_counts[draft.severity] += 1
                    category_counts[draft.category] += 1
                    agent_counts[draft.agent] += 1

                resolved_count = 0
                clean_scan = not agent_errors
                if clean_scan:
                    for existing in existing_rows:
                        if existing.fingerprint in seen_fingerprints:
                            continue
                        if existing.status in {"open", "pr_opened"}:
                            existing.status = "resolved"
                            existing.resolved_at = now
                            resolved_count += 1

                llm_stats: dict[str, Any] = {}
                for stats_item in agent_stats.values():
                    for key, value in stats_item.items():
                        if key.startswith("llm"):
                            llm_stats[key] = value

                duration_ms = int((time.monotonic() - started) * 1000)
                stats_payload: dict[str, Any] = {
                    "files_scanned": len(snapshot.files),
                    "files_skipped": snapshot.skipped,
                    "skipped_reasons": snapshot.skipped_reasons,
                    "snapshot_source": snapshot.source,
                    "tree_truncated": snapshot.tree_truncated,
                    "agents_requested": agent_names,
                    "agents_completed": completed_agents,
                    "agent_errors": agent_errors,
                    "agent_stats": agent_stats,
                    "findings_total": len(seen_fingerprints),
                    "findings_new": new_count,
                    "findings_updated": updated_count,
                    "findings_resolved": resolved_count,
                    "by_severity": dict(severity_counts),
                    "by_category": dict(category_counts),
                    "by_agent": dict(agent_counts),
                    "llm": llm_stats,
                    "duration_ms": duration_ms,
                }
                scan.status = "completed"
                scan.finished_at = now
                scan.stats = stats_payload
                scan.error = None
                mapping.last_health_scan_at = now
                _audit(
                    session,
                    tenant_id=scan.tenant_id,
                    mapping_id=mapping.mapping_id,
                    action="health.scan_completed",
                    actor="agent",
                    details={
                        "scan_id": str(scan_id),
                        "service": mapping.service,
                        "base_branch": branch,
                        "base_commit_sha": snapshot.commit_sha,
                        "files_scanned": len(snapshot.files),
                        "findings_total": len(seen_fingerprints),
                        "findings_new": new_count,
                        "findings_updated": updated_count,
                        "findings_resolved": resolved_count,
                        "agents": completed_agents,
                        "agent_errors": len(agent_errors),
                        "duration_ms": duration_ms,
                    },
                )
                session.commit()
                if settings.memory_enabled:
                    for finding in seen_findings[:100]:
                        if finding.finding_id is not None:
                            try:
                                schedule_health_finding_memory(
                                    scan.tenant_id, finding.finding_id
                                )
                            except Exception:
                                log.bind(
                                    finding_id=str(finding.finding_id)
                                ).warning("failed to schedule health finding memory")
                set_span_attributes(
                    scan_span,
                    {
                        "health.scan_status": "completed",
                        "health.findings": len(seen_fingerprints),
                        "health.agents": len(completed_agents),
                        "health.agent_errors": len(agent_errors),
                    },
                )

                auto_fix_results: list[dict[str, Any]] = []
                if health_auto_fix_enabled(mapping) and settings.health_max_prs_per_scan > 0:
                    eligible = sorted(
                        [
                            row
                            for row in seen_findings
                            if row.status == "open"
                            and row.auto_fixable
                            and row.rule_id in AUTO_FIX_RULES
                            and row.finding_id is not None
                        ],
                        key=lambda row: (
                            -severity_rank(row.severity),
                            row.file_path,
                            str(row.finding_id),
                        ),
                    )[: settings.health_max_prs_per_scan]
                    for row in eligible:
                        try:
                            fix_result = open_fix_pr(
                                row.finding_id,
                                scan.tenant_id,
                                actor="agent",
                                manual=False,
                                client_factory=client_factory,
                            )
                        except Exception as exc:
                            log.bind(
                                finding_id=str(row.finding_id),
                                error=str(exc),
                            ).exception("auto health fix failed")
                            fix_result = {
                                "status": "fix_failed",
                                "finding_id": str(row.finding_id),
                                "error": str(exc)[:500],
                            }
                        auto_fix_results.append(fix_result)
                    if auto_fix_results:
                        refreshed_scan = session.get(HealthScan, scan_id)
                        if refreshed_scan is not None:
                            updated_stats = dict(refreshed_scan.stats or {})
                            updated_stats["auto_fix"] = auto_fix_results
                            updated_stats["duration_ms"] = int(
                                (time.monotonic() - started) * 1000
                            )
                            refreshed_scan.stats = updated_stats
                            session.commit()
                            stats_payload = updated_stats

                return {
                    "status": "completed",
                    "scan_id": str(scan_id),
                    "tenant_id": scan.tenant_id,
                    "stats": stats_payload,
                    "auto_fix": auto_fix_results,
                }
    except Exception as exc:
        log.bind(scan_id=str(scan_id), error=str(exc)).exception(
            "health scan failed"
        )
        if resolved_tenant:
            return _mark_scan_failed(
                scan_id=scan_id,
                tenant_id=resolved_tenant,
                error=str(exc),
                started=started,
            )
        return {"status": "failed", "scan_id": str(scan_id), "error": str(exc)}
    finally:
        release_scan(scan_id)


__all__ = [
    "MULTI_AGENT_VERSION",
    "active_scan_for_mapping",
    "create_health_scan",
    "run_health_scan",
]
