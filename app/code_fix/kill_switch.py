from __future__ import annotations

from typing import Any

from app.config import settings
from app.system_settings import ANALYSIS_ONLY_KEY, GLOBAL_CODE_FIX_KEY, get_bool
from db.models import RepositoryMapping
from db.session import SessionLocal


class CodeFixDisabled(RuntimeError):
    """Raised when a code-fix action is attempted while the kill switch is off."""


def tenant_code_fix_enabled(tenant_settings: dict[str, Any] | None) -> bool:
    """Return True only when the tenant explicitly enables code fixes."""
    if not isinstance(tenant_settings, dict):
        return False
    code_fix = tenant_settings.get("code_fix")
    if not isinstance(code_fix, dict):
        return False
    return bool(code_fix.get("enabled", False))


def global_code_fix_enabled(tenant_id: str | None = None) -> bool:
    """Persistent tenant/global switch controlled through the UI.

    Missing rows default to enabled; the environment master switch still applies
    in ``effective_global_code_fix_enabled``.
    """
    with SessionLocal() as session:
        return get_bool(session, GLOBAL_CODE_FIX_KEY, True, tenant_id=tenant_id)


def effective_global_code_fix_enabled(tenant_id: str | None = None) -> bool:
    return settings.code_fix_enabled and global_code_fix_enabled(tenant_id)


def platform_kill_switch_active() -> bool:
    """Return True when platform-wide worker automation is paused.

    Both the environment master switch (``CODE_FIX_ENABLED``) and the persistent
    platform ``system_settings`` kill switch (``code_fix.global_enabled`` with no
    tenant scope) must be enabled for workers to process tenant runs. Workers
    check this before fetching any tenant data.
    """
    try:
        return not effective_global_code_fix_enabled()
    except Exception:
        # Fail closed: if the platform setting cannot be read, do not run.
        return True


def project_code_fix_enabled(mapping: RepositoryMapping | None) -> bool:
    if mapping is None:
        return False
    return bool(mapping.enabled and mapping.code_fix_enabled)


def effective_code_fix_enabled(mapping: RepositoryMapping | None) -> bool:
    tenant_id = mapping.tenant_id if mapping is not None else None
    return effective_global_code_fix_enabled(tenant_id) and project_code_fix_enabled(mapping)


def is_code_fix_enabled(tenant_settings: dict[str, Any] | None) -> bool:
    """Backward-compatible tenant-level check."""
    return settings.code_fix_enabled and tenant_code_fix_enabled(tenant_settings)


def is_analysis_only(tenant_id: str | None = None) -> bool:
    """When true, generate patches but never create branches or PRs."""
    with SessionLocal() as session:
        return settings.code_fix_analysis_only or get_bool(
            session,
            ANALYSIS_ONLY_KEY,
            False,
            tenant_id=tenant_id,
        )


def require_code_fix_enabled(tenant_settings: dict[str, Any] | None) -> None:
    if not is_code_fix_enabled(tenant_settings):
        raise CodeFixDisabled(
            "code fix is disabled globally or for this tenant "
            "(CODE_FIX_ENABLED / tenant.settings.code_fix.enabled)"
        )


def code_fix_status(
    tenant_settings: dict[str, Any] | None,
    mapping: RepositoryMapping | None = None,
) -> dict[str, Any]:
    tenant_id = mapping.tenant_id if mapping is not None else None
    global_enabled = global_code_fix_enabled(tenant_id)
    analysis_only = is_analysis_only(tenant_id)
    return {
        "environment_enabled": settings.code_fix_enabled,
        "global_enabled": global_enabled,
        "global_effective": settings.code_fix_enabled and global_enabled,
        "tenant_enabled": tenant_code_fix_enabled(tenant_settings),
        "project_enabled": project_code_fix_enabled(mapping) if mapping else None,
        "enabled": (
            settings.code_fix_enabled
            and global_enabled
            and (project_code_fix_enabled(mapping) if mapping else True)
        ),
        "analysis_only": analysis_only,
    }


__all__ = [
    "CodeFixDisabled",
    "code_fix_status",
    "effective_code_fix_enabled",
    "effective_global_code_fix_enabled",
    "global_code_fix_enabled",
    "is_analysis_only",
    "is_code_fix_enabled",
    "platform_kill_switch_active",
    "project_code_fix_enabled",
    "require_code_fix_enabled",
    "tenant_code_fix_enabled",
]
