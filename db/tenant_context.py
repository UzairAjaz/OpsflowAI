from __future__ import annotations

from contextvars import ContextVar

_tenant_id: ContextVar[str | None] = ContextVar("opsflow_tenant_id", default=None)
_platform_admin: ContextVar[bool] = ContextVar(
    "opsflow_platform_admin", default=False
)


def set_tenant_context(tenant_id: str | None, *, platform_admin: bool = False) -> None:
    _tenant_id.set(tenant_id)
    _platform_admin.set(platform_admin)


def clear_tenant_context() -> None:
    _tenant_id.set(None)
    _platform_admin.set(False)


def get_tenant_context() -> tuple[str | None, bool]:
    return _tenant_id.get(), _platform_admin.get()


__all__ = [
    "clear_tenant_context",
    "get_tenant_context",
    "set_tenant_context",
]
