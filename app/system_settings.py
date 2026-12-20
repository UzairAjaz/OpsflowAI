from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from db.models import SystemSetting, TenantSetting

GLOBAL_CODE_FIX_KEY = "code_fix.global_enabled"
ANALYSIS_ONLY_KEY = "code_fix.analysis_only"
HEALTH_GLOBAL_ENABLED_KEY = "health_agent.global_enabled"
HEALTH_TENANT_ENABLED_KEY = "health_agent.enabled"


def get_setting(
    session: Session,
    key: str,
    default: Any = None,
    *,
    tenant_id: str | None = None,
) -> Any:
    """Read a platform or tenant-scoped setting.

    Passing ``tenant_id`` reads the tenant_settings table. Omitting it keeps the
    legacy platform-level system_settings lookup used by local/CLI tooling.
    """
    row: SystemSetting | TenantSetting | None
    if tenant_id:
        row = session.get(TenantSetting, (tenant_id, key))
    else:
        row = session.get(SystemSetting, key)
    if row is None or not isinstance(row.value, dict):
        return default
    if "enabled" in row.value:
        return bool(row.value["enabled"])
    return row.value


def get_bool(
    session: Session,
    key: str,
    default: bool,
    *,
    tenant_id: str | None = None,
) -> bool:
    value = get_setting(session, key, default, tenant_id=tenant_id)
    if value is None:
        return default
    return bool(value)


def set_bool(
    session: Session,
    key: str,
    enabled: bool,
    actor: str | None = None,
    reason: str | None = None,
    *,
    tenant_id: str | None = None,
) -> SystemSetting | TenantSetting:
    payload: dict[str, Any] = {"enabled": bool(enabled)}
    if reason:
        payload["reason"] = reason[:1000]

    if tenant_id:
        row = session.get(TenantSetting, (tenant_id, key))
        if row is None:
            row = TenantSetting(
                tenant_id=tenant_id,
                key=key,
                value=payload,
                updated_by=actor,
            )
            session.add(row)
        else:
            row.value = payload
            row.updated_by = actor
        return row

    row = session.get(SystemSetting, key)
    if row is None:
        row = SystemSetting(key=key, value=payload, updated_by=actor)
        session.add(row)
    else:
        row.value = payload
        row.updated_by = actor
    return row


__all__ = [
    "ANALYSIS_ONLY_KEY",
    "GLOBAL_CODE_FIX_KEY",
    "HEALTH_GLOBAL_ENABLED_KEY",
    "HEALTH_TENANT_ENABLED_KEY",
    "get_bool",
    "get_setting",
    "set_bool",
]
