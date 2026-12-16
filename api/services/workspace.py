from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from api.auth import Principal
from api.services.audit import add_audit, list_audit_logs
from api.services.auth import list_members, normalize_role, slugify
from db.models import (
    Incident,
    Membership,
    RefreshToken,
    RepositoryMapping,
    Tenant,
    User,
)


def _unique_workspace_slug(session: Session, name: str) -> str:
    base = slugify(name)
    candidate = base
    suffix = 1
    while session.execute(
        select(Tenant.slug).where(Tenant.slug == candidate)
    ).scalar_one_or_none():
        suffix += 1
        candidate = f"{base}-{suffix}"[:96]
    return candidate


def create_workspace(
    session: Session,
    principal: Principal,
    *,
    name: str,
    description: str | None = None,
) -> tuple[Tenant, str]:
    """Create a workspace and its owner membership in a single transaction."""
    if principal.user_id is None:
        raise PermissionError("This session cannot create workspaces.")
    cleaned_name = (name or "").strip()
    if not cleaned_name:
        raise ValueError("Workspace name is required.")
    cleaned_description = (description or "").strip() or None

    user = session.get(User, principal.user_id)
    if user is None or not user.is_active:
        raise PermissionError("Account is inactive.")

    tenant_id = uuid.uuid4().hex
    tenant = Tenant(
        tenant_id=tenant_id,
        name=cleaned_name[:128],
        slug=_unique_workspace_slug(session, cleaned_name),
        status="active",
        plan="free",
        settings=({"description": cleaned_description} if cleaned_description else {}),
    )
    membership = Membership(
        membership_id=uuid.uuid4(),
        user_id=user.user_id,
        tenant_id=tenant_id,
        role="owner",
        status="active",
    )
    try:
        session.add(tenant)
        session.flush()
        session.add(membership)
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(tenant)
    return tenant, normalize_role(membership.role)


def export_workspace(session: Session, principal: Principal) -> dict:
    tenant_id = principal.tenant_id
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        raise ValueError("workspace not found")

    mappings = session.execute(
        select(RepositoryMapping)
        .where(RepositoryMapping.tenant_id == tenant_id)
        .order_by(RepositoryMapping.service)
    ).scalars().all()
    projects = []
    for mapping in mappings:
        projects.append(
            {
                "mapping_id": str(mapping.mapping_id),
                "service": mapping.service,
                "repo_full_name": mapping.repo_full_name,
                "repo_path": mapping.repo_path,
                "target_branch": mapping.target_branch,
                "routing_fallback": mapping.routing_fallback,
                "github_installation_id": mapping.github_installation_id,
                "ingestion_mode": mapping.ingestion_mode,
                "ingestion_status": mapping.ingestion_status,
                "test_command": mapping.test_command,
                "local_repo_root": mapping.local_repo_root,
                "enabled": mapping.enabled,
                "code_fix_enabled": mapping.code_fix_enabled,
                "routes": [
                    {
                        "route_id": str(route.route_id),
                        "source_log_group": route.source_log_group,
                        "target_branch": route.target_branch,
                        "environment": route.environment,
                        "enabled": route.enabled,
                    }
                    for route in mapping.routes
                ],
            }
        )

    incidents = session.execute(
        select(Incident)
        .where(Incident.tenant_id == tenant_id)
        .order_by(Incident.created_at.desc())
        .limit(5_000)
    ).scalars().all()
    incident_rows = [
        {
            "incident_id": str(incident.incident_id),
            "thread_id": incident.thread_id,
            "service": incident.service,
            "environment": incident.environment,
            "error_class": incident.error_class,
            "error_message": incident.error_message,
            "severity": incident.severity,
            "status": incident.status,
            "file_path": incident.file_path,
            "line_number": incident.line_number,
            "commit_sha": incident.commit_sha,
            "pr_number": incident.pr_number,
            "pr_url": incident.pr_url,
            "pr_state": incident.pr_state,
            "verification_status": incident.verification_status,
            "created_at": incident.created_at.isoformat()
            if incident.created_at
            else None,
            "resolved_at": incident.resolved_at.isoformat()
            if incident.resolved_at
            else None,
        }
        for incident in incidents
    ]

    audit_rows = [
        {
            "action": row.action,
            "actor": row.actor,
            "incident_id": str(row.incident_id) if row.incident_id else None,
            "details": row.details or {},
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in list_audit_logs(session, principal, limit=1_000)
    ]

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "workspace": {
            "tenant_id": tenant.tenant_id,
            "name": tenant.name,
            "slug": tenant.slug,
            "plan": tenant.plan,
            "status": tenant.status,
            "created_at": tenant.created_at.isoformat()
            if tenant.created_at
            else None,
        },
        "members": list_members(session, tenant_id),
        "projects": projects,
        "incidents": incident_rows,
        "audit": audit_rows,
    }


def delete_workspace(
    session: Session,
    principal: Principal,
    *,
    confirmation: str,
) -> None:
    tenant = session.get(Tenant, principal.tenant_id)
    if tenant is None:
        raise ValueError("workspace not found")
    expected = tenant.slug or tenant.tenant_id
    if confirmation.strip() != expected:
        raise ValueError(f"type '{expected}' to confirm workspace deletion")

    add_audit(
        session,
        tenant_id=tenant.tenant_id,
        action="workspace.deleted",
        actor=principal.subject,
        details={"tenant_id": tenant.tenant_id, "name": tenant.name},
    )
    tenant.status = "deleted"
    member_user_ids = select(Membership.user_id).where(
        Membership.tenant_id == tenant.tenant_id
    )
    session.execute(
        update(User)
        .where(User.user_id.in_(member_user_ids))
        .values(token_version=func.coalesce(User.token_version, 0) + 1)
        .execution_options(synchronize_session=False)
    )
    session.execute(
        update(Membership)
        .where(
            Membership.tenant_id == tenant.tenant_id,
            Membership.status == "active",
        )
        .values(status="disabled")
        .execution_options(synchronize_session=False)
    )
    session.execute(
        update(RefreshToken)
        .where(
            RefreshToken.tenant_id == tenant.tenant_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(timezone.utc))
    )
    session.commit()


__all__ = ["create_workspace", "delete_workspace", "export_workspace"]
