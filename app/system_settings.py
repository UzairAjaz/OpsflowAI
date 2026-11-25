from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from db.models import SystemSetting

GLOBAL_CODE_FIX_KEY = "code_fix.global_enabled"
ANALYSIS_ONLY_KEY = "code_fix.analysis_only"


def get_setting(
    session: Session,
    key: str,
    default: Any = None,
) -> Any:
    row = session.get(SystemSetting, key)
    if row is None or not isinstance(row.value, dict):
        return default
    if "enabled" in row.value:
        return bool(row.value["enabled"])
    return row.value


def get_bool(session: Session, key: str, default: bool) -> bool:
    value = get_setting(session, key, default)
    if value is None:
        return default
    return bool(value)


def set_bool(
    session: Session,
    key: str,
    enabled: bool,
    actor: str | None = None,
    reason: str | None = None,
) -> SystemSetting:
    row = session.get(SystemSetting, key)
    payload: dict[str, Any] = {"enabled": bool(enabled)}
    if reason:
        payload["reason"] = reason[:1000]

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
    "get_bool",
    "get_setting",
    "set_bool",
]
