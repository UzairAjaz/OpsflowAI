from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

import jwt
from fastapi import Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from api.services.avatar_storage import resolve_avatar_url
from app.config import settings
from db.models import Incident, Membership, Tenant, User
from db.session import SessionLocal
from db.tenant_context import set_tenant_context

Role = Literal["owner", "viewer", "responder", "approver", "admin"]
ROLES: tuple[Role, ...] = ("owner", "viewer", "responder", "approver", "admin")


class MembershipSummary(BaseModel):
    tenant_id: str
    name: str
    slug: str
    role: Role
    status: str = "active"


class Principal(BaseModel):
    user_id: UUID | None = None
    tenant_id: str
    subject: str
    role: Role
    email: str | None = None
    display_name: str | None = None
    avatar_url: str | None = None
    is_platform_admin: bool = False
    memberships: list[MembershipSummary] = Field(default_factory=list)


def _activate_principal(principal: Principal) -> Principal:
    set_tenant_context(
        principal.tenant_id if principal.tenant_id != "*" else None,
        platform_admin=principal.is_platform_admin or principal.tenant_id == "*",
    )
    return principal


def _dev_principal() -> Principal:
    return _activate_principal(
        Principal(
            tenant_id=settings.dev_tenant_id,
            subject="dev-admin",
            role="admin",
            email="dev-admin@localhost",
            display_name="Local developer",
        )
    )


def _parse_api_keys(raw: str) -> dict[str, Principal]:
    principals: dict[str, Principal] = {}
    for pair in raw.split(","):
        pair = pair.strip()
        if not pair:
            continue

        parts = pair.split(":")
        if len(parts) == 2:
            tenant_id, key = parts
            role: Role = "approver"
        elif len(parts) >= 3:
            tenant_id, role_value, *key_parts = parts
            key = ":".join(key_parts)
            role = role_value.strip().lower()  # type: ignore[assignment]
            if role not in ROLES:
                role = "viewer"
        else:
            continue

        tenant_id = tenant_id.strip()
        key = key.strip()
        if tenant_id and key:
            principals[key] = Principal(
                tenant_id=tenant_id,
                subject=f"api-key:{tenant_id}",
                role=role,
                email=None,
                display_name=f"API key ({tenant_id})",
            )
    return principals


def _principal_from_api_key(api_key: str) -> Principal | None:
    principal = _parse_api_keys(settings.tenant_api_keys).get(api_key)
    return _activate_principal(principal) if principal is not None else None


def _normalize_membership_role(value: str | None) -> Role:
    normalized = (value or "viewer").strip().lower()
    if normalized in {"developer", "member"}:
        return "viewer"
    return normalized if normalized in ROLES else "viewer"  # type: ignore[return-value]


def _principal_from_authorization(authorization: str) -> Principal:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="invalid authorization header")

    try:
        payload = jwt.decode(
            token,
            settings.auth_jwt_secret,
            algorithms=[settings.auth_jwt_algorithm],
        )
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="invalid or expired token")

    if payload.get("token_type", "access") != "access":
        raise HTTPException(status_code=401, detail="invalid token type")

    tenant_id = str(payload.get("tenant_id") or payload.get("tenant") or "").strip()
    raw_user_id = payload.get("user_id")
    if not tenant_id or not raw_user_id:
        raise HTTPException(status_code=401, detail="invalid token claims")

    try:
        user_id = UUID(str(raw_user_id))
    except (ValueError, TypeError):
        raise HTTPException(status_code=401, detail="invalid token claims")

    raw_token_version = payload.get("token_version")
    if not isinstance(raw_token_version, int) or isinstance(raw_token_version, bool):
        raise HTTPException(status_code=401, detail="invalid token claims")
    token_version = raw_token_version

    # Scope the DB lookup to the token's workspace before querying RLS tables
    # such as users/memberships. The membership row is still verified against
    # the database below; the signed claim only selects the tenant context.
    set_tenant_context(
        tenant_id if tenant_id != "*" else None,
        platform_admin=tenant_id == "*",
    )

    with SessionLocal() as session:
        user = session.get(User, user_id)
        if user is None or not user.is_active:
            raise HTTPException(status_code=401, detail="account is no longer active")
        if int(user.token_version or 0) != token_version:
            raise HTTPException(
                status_code=401, detail="session has been revoked; please sign in again"
            )

        if tenant_id == "*":
            if not user.is_platform_admin:
                raise HTTPException(status_code=401, detail="invalid token claims")
            return _activate_principal(
                Principal(
                    user_id=user.user_id,
                    tenant_id="*",
                    subject=user.email,
                    role="admin",
                    email=user.email,
                    display_name=user.display_name,
                    avatar_url=resolve_avatar_url(
                        user.avatar_url, user.avatar_storage_key
                    ),
                    is_platform_admin=True,
                )
            )

        membership = session.execute(
            select(Membership).where(
                Membership.user_id == user_id,
                Membership.tenant_id == tenant_id,
                Membership.status == "active",
            )
        ).scalar_one_or_none()
        if membership is None:
            raise HTTPException(
                status_code=401,
                detail="workspace membership is no longer active",
            )

        tenant = session.get(Tenant, tenant_id)
        if tenant is None or tenant.status != "active":
            raise HTTPException(status_code=401, detail="workspace is no longer active")

        return _activate_principal(
            Principal(
                user_id=user.user_id,
                tenant_id=tenant_id,
                subject=user.email,
                role=_normalize_membership_role(membership.role),
                email=user.email,
                display_name=user.display_name,
                avatar_url=resolve_avatar_url(
                    user.avatar_url, user.avatar_storage_key
                ),
                is_platform_admin=bool(user.is_platform_admin),
            )
        )


def create_access_token(
    *,
    tenant_id: str,
    subject: str,
    role: Role = "approver",
    ttl_minutes: int | None = None,
    user_id: UUID | str | None = None,
    email: str | None = None,
    display_name: str | None = None,
    avatar_url: str | None = None,
    is_platform_admin: bool = False,
    session_id: str | None = None,
    token_type: str = "access",
    token_version: int = 0,
) -> str:
    if role not in ROLES:
        raise ValueError(f"invalid role: {role}")

    ttl = ttl_minutes if ttl_minutes is not None else settings.auth_token_ttl_minutes
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "user_id": str(user_id) if user_id else None,
        "tenant_id": tenant_id,
        "role": role,
        "email": email,
        "display_name": display_name,
        "avatar_url": avatar_url,
        "is_platform_admin": is_platform_admin,
        "sid": session_id,
        "token_type": token_type,
        "token_version": int(token_version),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
    }
    return jwt.encode(
        payload,
        settings.auth_jwt_secret,
        algorithm=settings.auth_jwt_algorithm,
    )


async def get_principal(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> Principal:
    """Resolve and DB-validate the caller, then activate tenant context.

    This dependency is async so setting the tenant ContextVar happens in the
    request's event-loop context; sync endpoint threadpool workers inherit it,
    ensuring every DB transaction receives ``app.current_tenant_id``.
    """
    if authorization:
        principal = await run_in_threadpool(
            _principal_from_authorization, authorization
        )
        return _activate_principal(principal)

    if x_api_key:
        principal = await run_in_threadpool(_principal_from_api_key, x_api_key)
        if principal is None:
            raise HTTPException(status_code=401, detail="invalid API key")
        return _activate_principal(principal)

    if settings.auth_dev_mode and settings.environment == "local" and not settings.tenant_api_keys:
        return _dev_principal()

    raise HTTPException(status_code=401, detail="missing credentials")


def is_platform_admin(principal: Principal) -> bool:
    return principal.is_platform_admin or (
        principal.role == "admin" and principal.tenant_id == "*"
    )


def tenant_scope(principal: Principal) -> str | None:
    """Return the tenant filter, or None when the principal sees all tenants."""
    return None if is_platform_admin(principal) else principal.tenant_id


def require_role(principal: Principal, *allowed: Role) -> None:
    if principal.role == "owner":
        return
    if principal.role not in allowed:
        raise HTTPException(status_code=403, detail="insufficient permissions")


def ensure_incident_tenant(thread_id: str, tenant_id: str) -> None:
    with SessionLocal() as session:
        incident = session.execute(
            select(Incident).where(Incident.thread_id == thread_id)
        ).scalar_one_or_none()

    if incident is not None and tenant_id != "*" and incident.tenant_id != tenant_id:
        raise HTTPException(status_code=404, detail="incident not found")


__all__ = [
    "MembershipSummary",
    "Principal",
    "Role",
    "ROLES",
    "create_access_token",
    "ensure_incident_tenant",
    "get_principal",
    "is_platform_admin",
    "require_role",
    "tenant_scope",
]
