from __future__ import annotations

from typing import Any

from app.code_fix.kill_switch import is_analysis_only, platform_kill_switch_active
from app.config import settings
from app.system_settings import get_bool
from db.models import RepositoryMapping
from db.session import SessionLocal

HEALTH_GLOBAL_ENABLED_KEY = "health_agent.global_enabled"
HEALTH_TENANT_ENABLED_KEY = "health_agent.enabled"


def global_health_enabled(tenant_id: str | None = None) -> bool:
    """Persistent platform/tenant switch for proactive repository agents.

    Missing rows default to enabled; ``HEALTH_AGENT_ENABLED`` remains the
    environment master switch.
    """
    with SessionLocal() as session:
        key = HEALTH_TENANT_ENABLED_KEY if tenant_id else HEALTH_GLOBAL_ENABLED_KEY
        return get_bool(session, key, True, tenant_id=tenant_id)


def effective_global_health_enabled(tenant_id: str | None = None) -> bool:
    return bool(settings.health_agent_enabled) and global_health_enabled(tenant_id)


def health_platform_kill_switch_active() -> bool:
    """Fail-closed platform check performed before loading tenant data.

    Honors both the platform automation kill switch and the health master
    switch (env + persistent platform setting).
    """
    try:
        if platform_kill_switch_active():
            return True
        return not effective_global_health_enabled()
    except Exception:
        return True


def effective_health_enabled(mapping: RepositoryMapping | None) -> bool:
    if mapping is None:
        return False
    return bool(
        effective_global_health_enabled(mapping.tenant_id) and mapping.enabled
    )


def health_auto_scan_enabled(mapping: RepositoryMapping | None) -> bool:
    if mapping is None:
        return False
    return bool(effective_health_enabled(mapping) and mapping.health_scan_enabled)


def health_auto_fix_enabled(mapping: RepositoryMapping | None) -> bool:
    if mapping is None:
        return False
    return bool(
        effective_health_enabled(mapping)
        and mapping.health_auto_fix_enabled
        and not is_analysis_only(mapping.tenant_id)
    )


def health_status(
    mapping: RepositoryMapping | None = None,
    *,
    tenant_id: str | None = None,
) -> dict[str, Any]:
    effective_tenant = (
        mapping.tenant_id if mapping is not None else tenant_id
    )
    try:
        global_enabled = global_health_enabled(effective_tenant)
        analysis_only = is_analysis_only(effective_tenant)
        platform_paused = platform_kill_switch_active()
    except Exception:
        global_enabled = False
        analysis_only = True
        platform_paused = True
    environment_enabled = bool(settings.health_agent_enabled)
    effective = bool(
        environment_enabled
        and not platform_paused
        and global_enabled
        and (mapping.enabled if mapping is not None else True)
    )
    return {
        "environment_enabled": environment_enabled,
        "global_enabled": global_enabled,
        "global_effective": bool(environment_enabled and not platform_paused and global_enabled),
        "platform_kill_switch_active": platform_paused,
        "analysis_only": analysis_only,
        "project_enabled": bool(mapping.enabled) if mapping is not None else None,
        "project_scan_enabled": (
            bool(mapping.health_scan_enabled) if mapping is not None else None
        ),
        "project_auto_fix_enabled": (
            bool(mapping.health_auto_fix_enabled) if mapping is not None else None
        ),
        "enabled": effective,
    }


__all__ = [
    "HEALTH_GLOBAL_ENABLED_KEY",
    "HEALTH_TENANT_ENABLED_KEY",
    "effective_global_health_enabled",
    "effective_health_enabled",
    "global_health_enabled",
    "health_auto_fix_enabled",
    "health_auto_scan_enabled",
    "health_platform_kill_switch_active",
    "health_status",
]
