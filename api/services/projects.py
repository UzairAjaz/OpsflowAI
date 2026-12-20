from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from api.auth import Principal
from api.schemas.projects import (
    KillSwitchState,
    KillSwitchUpdate,
    ProjectCreate,
    ProjectKillSwitch,
    ProjectRead,
    ProjectRouteInput,
    ProjectRouteRead,
    ProjectUpdate,
)
from api.services.audit import add_audit
from api.services.repo import normalize_repo_full_name, repo_url
from api.services.tenancy import resolve_tenant, tenant_scope
from app.config import settings
from app.system_settings import (
    ANALYSIS_ONLY_KEY,
    GLOBAL_CODE_FIX_KEY,
    get_bool,
    set_bool,
)
from db.models import ProjectEnvironmentRoute, RepositoryMapping, Tenant


def _effective_code_fix(
    mapping: RepositoryMapping,
    *,
    global_enabled: bool,
) -> bool:
    return bool(
        settings.code_fix_enabled
        and global_enabled
        and mapping.enabled
        and mapping.code_fix_enabled
    )


def project_read(mapping: RepositoryMapping, *, global_enabled: bool) -> ProjectRead:
    routes = sorted(mapping.routes, key=lambda route: route.source_log_group)
    return ProjectRead(
        mapping_id=mapping.mapping_id,
        tenant_id=mapping.tenant_id,
        service=mapping.service,
        repo_full_name=mapping.repo_full_name,
        repo_url=repo_url(mapping.repo_full_name),
        repo_path=mapping.repo_path,
        target_branch=mapping.target_branch,
        routing_fallback=mapping.routing_fallback,
        routes=[
            ProjectRouteRead(
                route_id=route.route_id,
                source_log_group=route.source_log_group,
                target_branch=route.target_branch,
                environment=route.environment,
                enabled=route.enabled,
                created_at=route.created_at,
                updated_at=route.updated_at,
            )
            for route in routes
        ],
        github_installation_id=mapping.github_installation_id,
        ingestion_mode=mapping.ingestion_mode,
        ingestion_status=mapping.ingestion_status,
        ingestion_last_error=mapping.ingestion_last_error,
        last_ingested_at=mapping.last_ingested_at,
        test_command=mapping.test_command,
        local_repo_root=mapping.local_repo_root,
        language=mapping.language,
        log_group=mapping.log_group,
        enabled=mapping.enabled,
        code_fix_enabled=mapping.code_fix_enabled,
        effective_code_fix_enabled=_effective_code_fix(
            mapping, global_enabled=global_enabled
        ),
        health_scan_enabled=bool(mapping.health_scan_enabled),
        health_auto_fix_enabled=bool(mapping.health_auto_fix_enabled),
        health_excluded_paths=mapping.health_excluded_paths,
        health_severity_threshold=mapping.health_severity_threshold or "low",
        health_scan_interval_minutes=int(mapping.health_scan_interval_minutes or 1440),
        last_health_scan_at=mapping.last_health_scan_at,
        created_at=mapping.created_at,
        updated_at=mapping.updated_at,
    )


def _replace_routes(
    session: Session,
    mapping: RepositoryMapping,
    routes: list[ProjectRouteInput],
) -> None:
    existing = {
        route.source_log_group: route
        for route in session.execute(
            select(ProjectEnvironmentRoute).where(
                ProjectEnvironmentRoute.mapping_id == mapping.mapping_id
            )
        )
        .scalars()
        .all()
    }

    seen: set[str] = set()
    for route_input in routes:
        if route_input.source_log_group in seen:
            raise HTTPException(
                status_code=422,
                detail=(
                    "source_log_group must be unique per project: "
                    f"{route_input.source_log_group}"
                ),
            )
        seen.add(route_input.source_log_group)

        route = existing.pop(route_input.source_log_group, None)
        if route is None:
            session.add(
                ProjectEnvironmentRoute(
                    mapping_id=mapping.mapping_id,
                    tenant_id=mapping.tenant_id,
                    source_log_group=route_input.source_log_group,
                    target_branch=route_input.target_branch,
                    environment=route_input.environment,
                    enabled=True,
                )
            )
        else:
            route.target_branch = route_input.target_branch
            route.environment = route_input.environment
            route.enabled = True

    for removed in existing.values():
        session.delete(removed)


def list_projects(session: Session, principal: Principal) -> list[ProjectRead]:
    statement = (
        select(RepositoryMapping)
        .options(selectinload(RepositoryMapping.routes))
        .order_by(RepositoryMapping.tenant_id, RepositoryMapping.service)
    )
    scope = tenant_scope(principal)
    if scope:
        statement = statement.where(RepositoryMapping.tenant_id == scope)
    mappings = session.execute(statement).scalars().all()

    global_cache: dict[str, bool] = {}
    for mapping in mappings:
        if mapping.tenant_id not in global_cache:
            global_cache[mapping.tenant_id] = get_bool(
                session,
                GLOBAL_CODE_FIX_KEY,
                True,
                tenant_id=mapping.tenant_id,
            )
    return [
        project_read(mapping, global_enabled=global_cache[mapping.tenant_id])
        for mapping in mappings
    ]


def get_project_or_404(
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


def _normalize_repo(value: str | None) -> str:
    try:
        return normalize_repo_full_name(value or "")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


def _validate_repo_root(value: str | None) -> str | None:
    if not value or not value.strip():
        return None
    root = Path(value.strip()).expanduser()
    if not root.is_dir():
        raise HTTPException(
            status_code=422,
            detail=f"local_repo_root does not exist or is not a directory: {root}",
        )
    return str(root)


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def create_project(
    session: Session,
    principal: Principal,
    body: ProjectCreate,
) -> RepositoryMapping:
    tenant_id = resolve_tenant(principal, body.tenant_id)
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        tenant = Tenant(tenant_id=tenant_id, name=tenant_id)
        session.add(tenant)
        session.flush()

    mapping = RepositoryMapping(
        tenant_id=tenant_id,
        service=body.service.strip(),
        repo_full_name=_normalize_repo(body.repo_full_name or body.repo_url),
        repo_path=(body.repo_path or "").strip(),
        target_branch=body.target_branch.strip(),
        routing_fallback=body.routing_fallback,
        github_installation_id=body.github_installation_id,
        ingestion_mode=body.ingestion_mode,
        test_command=_clean_optional(body.test_command),
        local_repo_root=_validate_repo_root(body.local_repo_root),
        language=(body.language or "python").strip(),
        log_group=_clean_optional(body.log_group),
        enabled=body.enabled,
        code_fix_enabled=body.code_fix_enabled,
        health_scan_enabled=body.health_scan_enabled,
        health_auto_fix_enabled=body.health_auto_fix_enabled,
        health_excluded_paths=_clean_optional(body.health_excluded_paths),
        health_severity_threshold=body.health_severity_threshold,
        health_scan_interval_minutes=body.health_scan_interval_minutes,
    )
    session.add(mapping)
    try:
        session.flush()
        _replace_routes(session, mapping, body.routes)
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="a project or environment route already exists",
        )
    add_audit(
        session,
        tenant_id=tenant_id,
        action="project.created",
        actor=principal.subject,
        details={
            "mapping_id": str(mapping.mapping_id),
            "service": mapping.service,
            "repo_full_name": mapping.repo_full_name,
            "routing_fallback": mapping.routing_fallback,
            "route_count": len(body.routes),
        },
    )
    session.commit()
    session.refresh(mapping)
    return mapping


def update_project(
    session: Session,
    principal: Principal,
    mapping: RepositoryMapping,
    body: ProjectUpdate,
) -> RepositoryMapping:
    changes: list[str] = []
    if body.repo_url is not None or body.repo_full_name is not None:
        mapping.repo_full_name = _normalize_repo(
            body.repo_full_name or body.repo_url
        )
        changes.append("repo_full_name")
    if body.repo_path is not None:
        mapping.repo_path = body.repo_path.strip()
        changes.append("repo_path")
    if body.target_branch is not None:
        mapping.target_branch = body.target_branch.strip()
        changes.append("target_branch")
    if body.routing_fallback is not None:
        mapping.routing_fallback = body.routing_fallback
        changes.append("routing_fallback")
    if body.github_installation_id is not None:
        mapping.github_installation_id = body.github_installation_id
        changes.append("github_installation_id")
    if body.ingestion_mode is not None:
        mapping.ingestion_mode = body.ingestion_mode
        changes.append("ingestion_mode")
    if body.routes is not None:
        _replace_routes(session, mapping, body.routes)
        changes.append("routes")
    if body.test_command is not None:
        mapping.test_command = _clean_optional(body.test_command)
        changes.append("test_command")
    if body.local_repo_root is not None:
        mapping.local_repo_root = _validate_repo_root(body.local_repo_root)
        changes.append("local_repo_root")
    if body.language is not None:
        mapping.language = body.language.strip() or "python"
        changes.append("language")
    if body.log_group is not None:
        mapping.log_group = _clean_optional(body.log_group)
        changes.append("log_group")
    if body.enabled is not None:
        mapping.enabled = body.enabled
        changes.append("enabled")
    if body.code_fix_enabled is not None:
        mapping.code_fix_enabled = body.code_fix_enabled
        changes.append("code_fix_enabled")
    if body.health_scan_enabled is not None:
        mapping.health_scan_enabled = body.health_scan_enabled
        changes.append("health_scan_enabled")
    if body.health_auto_fix_enabled is not None:
        mapping.health_auto_fix_enabled = body.health_auto_fix_enabled
        changes.append("health_auto_fix_enabled")
    if body.health_excluded_paths is not None:
        mapping.health_excluded_paths = _clean_optional(body.health_excluded_paths)
        changes.append("health_excluded_paths")
    if body.health_severity_threshold is not None:
        mapping.health_severity_threshold = body.health_severity_threshold
        changes.append("health_severity_threshold")
    if body.health_scan_interval_minutes is not None:
        mapping.health_scan_interval_minutes = body.health_scan_interval_minutes
        changes.append("health_scan_interval_minutes")

    add_audit(
        session,
        tenant_id=mapping.tenant_id,
        action="project.updated",
        actor=principal.subject,
        details={
            "mapping_id": str(mapping.mapping_id),
            "service": mapping.service,
            "fields": sorted(set(changes)),
            "route_count": (
                len(body.routes) if body.routes is not None else None
            ),
        },
    )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="a project or environment route already exists",
        )
    session.refresh(mapping)
    return mapping


def delete_project(
    session: Session,
    principal: Principal,
    mapping: RepositoryMapping,
) -> None:
    details = {
        "mapping_id": str(mapping.mapping_id),
        "service": mapping.service,
        "repo_full_name": mapping.repo_full_name,
    }
    tenant_id = mapping.tenant_id
    session.delete(mapping)
    session.flush()
    add_audit(
        session,
        tenant_id=tenant_id,
        action="project.deleted",
        actor=principal.subject,
        details=details,
    )
    session.commit()


def kill_switch_state(session: Session, principal: Principal) -> KillSwitchState:
    scope = tenant_scope(principal)
    global_enabled = get_bool(
        session,
        GLOBAL_CODE_FIX_KEY,
        True,
        tenant_id=scope,
    )
    analysis_only = settings.code_fix_analysis_only or get_bool(
        session,
        ANALYSIS_ONLY_KEY,
        False,
        tenant_id=scope,
    )
    statement = select(RepositoryMapping).order_by(
        RepositoryMapping.tenant_id, RepositoryMapping.service
    )
    if scope:
        statement = statement.where(RepositoryMapping.tenant_id == scope)
    mappings = session.execute(statement).scalars().all()
    projects = [
        ProjectKillSwitch(
            mapping_id=mapping.mapping_id,
            tenant_id=mapping.tenant_id,
            service=mapping.service,
            enabled=mapping.enabled,
            code_fix_enabled=mapping.code_fix_enabled,
            effective_enabled=_effective_code_fix(
                mapping, global_enabled=global_enabled
            ),
        )
        for mapping in mappings
    ]
    return KillSwitchState(
        environment_enabled=settings.code_fix_enabled,
        global_enabled=global_enabled,
        global_effective=settings.code_fix_enabled and global_enabled,
        analysis_only=analysis_only,
        projects=projects,
    )


def set_global_kill_switch(
    session: Session,
    principal: Principal,
    body: KillSwitchUpdate,
) -> KillSwitchState:
    set_bool(
        session,
        GLOBAL_CODE_FIX_KEY,
        body.enabled,
        actor=principal.subject,
        reason=body.reason,
        tenant_id=None if principal.tenant_id == "*" else principal.tenant_id,
    )
    if principal.tenant_id != "*":
        add_audit(
            session,
            tenant_id=principal.tenant_id,
            action="settings.kill_switch_updated",
            actor=principal.subject,
            details={
                "global_enabled": body.enabled,
                "reason": body.reason or "",
            },
        )
    session.commit()
    return kill_switch_state(session, principal)


def set_project_kill_switch(
    session: Session,
    principal: Principal,
    mapping: RepositoryMapping,
    body: KillSwitchUpdate,
) -> ProjectRead:
    mapping.code_fix_enabled = body.enabled
    add_audit(
        session,
        tenant_id=mapping.tenant_id,
        action="project.kill_switch_updated",
        actor=principal.subject,
        details={
            "mapping_id": str(mapping.mapping_id),
            "service": mapping.service,
            "code_fix_enabled": body.enabled,
            "reason": body.reason or "",
        },
    )
    session.commit()
    session.refresh(mapping)
    global_enabled = get_bool(
        session,
        GLOBAL_CODE_FIX_KEY,
        True,
        tenant_id=mapping.tenant_id,
    )
    return project_read(mapping, global_enabled=global_enabled)


__all__ = [
    "create_project",
    "delete_project",
    "get_project_or_404",
    "kill_switch_state",
    "list_projects",
    "project_read",
    "set_global_kill_switch",
    "set_project_kill_switch",
    "update_project",
]
