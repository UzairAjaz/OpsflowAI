from __future__ import annotations

import threading
import time
import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from api.auth import Principal
from api.schemas.profile import UserProfileRead, UserProfileUpdate
from api.services.audit import add_audit
from api.services.auth import load_principal
from app.config import settings
from db.models import User
from observability.logging import get_logger

log = get_logger(stage="api.profile")

_RATE_LOCK = threading.Lock()
_RATE_BUCKETS: dict[str, list[float]] = {}


def reset_profile_rate_limiter() -> None:
    with _RATE_LOCK:
        _RATE_BUCKETS.clear()


def _check_profile_rate_limit(user_id: uuid.UUID) -> None:
    limit = max(1, int(settings.profile_update_rate_limit_per_minute))
    now = time.monotonic()
    key = str(user_id)
    with _RATE_LOCK:
        timestamps = [stamp for stamp in _RATE_BUCKETS.get(key, []) if now - stamp < 60.0]
        if len(timestamps) >= limit:
            _RATE_BUCKETS[key] = timestamps
            raise HTTPException(
                status_code=429,
                detail="Too many profile updates. Please try again in a minute.",
            )
        timestamps.append(now)
        _RATE_BUCKETS[key] = timestamps


def _require_user(principal: Principal) -> uuid.UUID:
    if principal.user_id is None:
        raise HTTPException(
            status_code=400,
            detail="Profile settings are only available for signed-in user accounts.",
        )
    return principal.user_id


def profile_read(session: Session, principal: Principal, user: User) -> UserProfileRead:
    fresh = load_principal(session, user.user_id)
    memberships = fresh.memberships if fresh is not None else principal.memberships
    return UserProfileRead(
        user_id=user.user_id,
        tenant_id=principal.tenant_id,
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        role=principal.role,
        is_platform_admin=bool(user.is_platform_admin),
        memberships=memberships,
        created_at=user.created_at,
    )


def get_profile(session: Session, principal: Principal) -> UserProfileRead:
    user_id = _require_user(principal)
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=404, detail="user not found")
    return profile_read(session, principal, user)


def update_profile(
    session: Session,
    principal: Principal,
    body: UserProfileUpdate,
) -> UserProfileRead:
    user_id = _require_user(principal)
    _check_profile_rate_limit(user_id)
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=404, detail="user not found")

    changed: list[str] = []
    if "display_name" in body.model_fields_set:
        cleaned = body.display_name or ""
        if user.display_name != cleaned:
            user.display_name = cleaned
            changed.append("display_name")
    if "avatar_url" in body.model_fields_set:
        if user.avatar_url != body.avatar_url:
            user.avatar_url = body.avatar_url
            changed.append("avatar_url")

    if changed:
        details: dict[str, Any] = {
            "user_id": str(user.user_id),
            "fields": changed,
        }
        if principal.tenant_id != "*":
            add_audit(
                session,
                tenant_id=principal.tenant_id,
                action="profile.updated",
                actor=principal.subject,
                details=details,
            )
        session.commit()
        session.refresh(user)
        log.bind(
            user_id=str(user.user_id),
            fields=changed,
        ).info("profile updated")
    return profile_read(session, principal, user)


__all__ = [
    "get_profile",
    "profile_read",
    "reset_profile_rate_limiter",
    "update_profile",
]
