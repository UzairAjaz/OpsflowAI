from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.auth import Principal
from api.schemas.projects import (
    KillSwitchState,
    KillSwitchUpdate,
    ProjectCreate,
    ProjectKillSwitch,
    ProjectRead,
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
from db.models import RepositoryMapping, Tenant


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
    return ProjectRead(
        mapping_id=mapping.mapping_id,
        tenant_id=mapping.tenant_id,
        service=mapping.service,
        repo_full_name=mapping.repo_full_name,
        repo_url=repo_url(mapping.repo_full_name),
        repo_path=mapping.repo_path,
        base_branch=mapping.base_branch,
        test_command=mapping.test_command,
        local_repo_root=mapping.local_repo_root,
        language=mapping.language,
        log_group=mapping.log_group,
        enabled=mapping.enabled,
        code_fix_enabled=mapping.code_fix_enabled,
        effective_code_fix_enabled=_effective_code_fix(
            mapping, global_enabled=global_enabled
        ),
        created_at=mapping.created_at,
        updated_at=mapping.updated_at,
    )


def list_projects(session: Session, principal: Principal) -> list[ProjectRead]:
    global_enabled = get_bool(session, GLOBAL_CODE_FIX_KEY, True)
    statement = select(RepositoryMapping).order_by(
        RepositoryMapping.tenant_id, RepositoryMapping.service
    )
    scope = tenant_scope(principal)
    if scope:
        statement = statement.where(RepositoryMapping.tenant_id == scope)
    mappings = session.execute(statement).scalars().all()
    return [
        project_read(mapping, global_enabled=global_enabled) for mapping in mappings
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
        base_branch=body.base_branch.strip(),
        test_command=_clean_optional(body.test_command),
        local_repo_root=_validate_repo_root(body.local_repo_root),
        language=(body.language or "python").strip(),
        log_group=_clean_optional(body.log_group),
        enabled=body.enabled,
        code_fix_enabled=body.code_fix_enabled,
    )
    session.add(mapping)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="a project with this tenant and service already exists",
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
    if body.base_branch is not None:
        mapping.base_branch = body.base_branch.strip()
        changes.append("base_branch")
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

    add_audit(
        session,
        tenant_id=mapping.tenant_id,
        action="project.updated",
        actor=principal.subject,
        details={
            "mapping_id": str(mapping.mapping_id),
            "service": mapping.service,
            "fields": sorted(set(changes)),
        },
    )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="a project with this tenant and service already exists",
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
    global_enabled = get_bool(session, GLOBAL_CODE_FIX_KEY, True)
    analysis_only = settings.code_fix_analysis_only or get_bool(
        session, ANALYSIS_ONLY_KEY, False
    )
    statement = select(RepositoryMapping).order_by(
        RepositoryMapping.tenant_id, RepositoryMapping.service
    )
    scope = tenant_scope(principal)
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
    global_enabled = get_bool(session, GLOBAL_CODE_FIX_KEY, True)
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
