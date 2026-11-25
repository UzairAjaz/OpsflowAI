from __future__ import annotations

from fastapi import HTTPException

from api.auth import Principal, is_platform_admin


def tenant_scope(principal: Principal) -> str | None:
    return None if is_platform_admin(principal) else principal.tenant_id


def require_tenant(principal: Principal, tenant_id: str | None) -> None:
    if not tenant_id:
        return
    if not is_platform_admin(principal) and principal.tenant_id != tenant_id:
        raise HTTPException(status_code=403, detail="tenant access denied")


def resolve_tenant(principal: Principal, requested: str | None) -> str:
    if requested:
        require_tenant(principal, requested)
        return requested
    if is_platform_admin(principal):
        raise HTTPException(
            status_code=422,
            detail="tenant_id is required when using a platform admin principal",
        )
    return principal.tenant_id


__all__ = ["require_tenant", "resolve_tenant", "tenant_scope"]
