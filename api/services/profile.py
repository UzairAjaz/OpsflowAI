from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import jwt
from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.auth import Principal
from api.schemas.profile import (
    EmailChangeRequest,
    EmailChangeResponse,
    UserProfileRead,
    UserProfileUpdate,
)
from api.services.audit import add_audit
from api.services.auth import (
    AuthError,
    load_principal,
    validate_email,
    verify_password,
)
from api.services.avatar_storage import (
    AvatarStorageError,
    AvatarValidationError,
    delete_avatar_key,
    resolve_avatar_url,
    save_avatar_image,
)
from app.config import settings
from db.models import AuditLog, RefreshToken, Tenant, User
from db.tenant_context import get_tenant_context, set_tenant_context
from integrations.email import send_email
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


def _audit_profile(
    session: Session,
    principal: Principal,
    *,
    action: str,
    details: dict[str, Any],
) -> None:
    if principal.tenant_id == "*":
        return
    add_audit(
        session,
        tenant_id=principal.tenant_id,
        action=action,
        actor=principal.subject,
        details={"user_id": str(principal.user_id), **details},
    )


def profile_read(session: Session, principal: Principal, user: User) -> UserProfileRead:
    fresh = load_principal(session, user.user_id)
    memberships = fresh.memberships if fresh is not None else principal.memberships
    display_avatar_url = resolve_avatar_url(user.avatar_url, user.avatar_storage_key)
    if user.avatar_url:
        avatar_source = "url"
    elif user.avatar_storage_key and display_avatar_url:
        avatar_source = "upload"
    else:
        avatar_source = "initials"
    return UserProfileRead(
        user_id=user.user_id,
        tenant_id=principal.tenant_id,
        email=user.email,
        display_name=user.display_name,
        avatar_url=display_avatar_url,
        avatar_source=avatar_source,
        pending_email=user.pending_email,
        pending_email_requested_at=user.pending_email_requested_at,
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
    old_storage_key: str | None = None
    if "display_name" in body.model_fields_set:
        cleaned = body.display_name or ""
        if user.display_name != cleaned:
            user.display_name = cleaned
            changed.append("display_name")
    if "avatar_url" in body.model_fields_set:
        desired_url = body.avatar_url
        if desired_url is not None:
            if user.avatar_url != desired_url or user.avatar_storage_key is not None:
                old_storage_key = user.avatar_storage_key
                user.avatar_url = desired_url
                user.avatar_storage_key = None
                changed.append("avatar_url")
        else:
            if user.avatar_url is not None or user.avatar_storage_key is not None:
                old_storage_key = user.avatar_storage_key
                user.avatar_url = None
                user.avatar_storage_key = None
                changed.append("avatar_url")

    if changed:
        _audit_profile(
            session,
            principal,
            action="profile.updated",
            details={"fields": changed},
        )
        session.commit()
        session.refresh(user)
        if old_storage_key:
            delete_avatar_key(old_storage_key)
        log.bind(user_id=str(user.user_id), fields=changed).info("profile updated")
    return profile_read(session, principal, user)


def upload_avatar(
    session: Session,
    principal: Principal,
    data: bytes,
    content_type: str | None,
) -> UserProfileRead:
    user_id = _require_user(principal)
    _check_profile_rate_limit(user_id)
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=404, detail="user not found")
    try:
        new_key, _mime = save_avatar_image(
            tenant_id=principal.tenant_id,
            user_id=user_id,
            data=data,
            content_type=content_type,
        )
    except AvatarValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AvatarStorageError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    old_key = user.avatar_storage_key
    try:
        user.avatar_storage_key = new_key
        user.avatar_url = None
        _audit_profile(
            session,
            principal,
            action="profile.avatar_uploaded",
            details={"fields": ["avatar_url"], "source": "upload"},
        )
        session.commit()
        session.refresh(user)
    except Exception:
        session.rollback()
        delete_avatar_key(new_key)
        raise
    if old_key and old_key != new_key:
        delete_avatar_key(old_key)
    log.bind(user_id=str(user.user_id)).info("profile avatar uploaded")
    return profile_read(session, principal, user)


def remove_avatar(session: Session, principal: Principal) -> UserProfileRead:
    user_id = _require_user(principal)
    _check_profile_rate_limit(user_id)
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=404, detail="user not found")
    old_key = user.avatar_storage_key
    if user.avatar_url is not None or user.avatar_storage_key is not None:
        user.avatar_url = None
        user.avatar_storage_key = None
        _audit_profile(
            session,
            principal,
            action="profile.avatar_removed",
            details={"fields": ["avatar_url"]},
        )
        session.commit()
        session.refresh(user)
        if old_key:
            delete_avatar_key(old_key)
        log.bind(user_id=str(user.user_id)).info("profile avatar removed")
    return profile_read(session, principal, user)


def _issue_email_change_token(
    *,
    user: User,
    tenant_id: str,
    new_email: str,
    now: datetime,
) -> str:
    expires = now + timedelta(hours=settings.email_change_ttl_hours)
    return jwt.encode(
        {
            "purpose": "email_change",
            "user_id": str(user.user_id),
            "tenant_id": tenant_id,
            "new_email": new_email,
            "iat": int(now.timestamp()),
            "exp": int(expires.timestamp()),
        },
        settings.auth_jwt_secret,
        algorithm=settings.auth_jwt_algorithm,
    )


def request_email_change(
    session: Session,
    principal: Principal,
    body: EmailChangeRequest,
) -> EmailChangeResponse:
    user_id = _require_user(principal)
    _check_profile_rate_limit(user_id)
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=404, detail="user not found")
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    try:
        normalized = validate_email(str(body.new_email))
    except AuthError as exc:
        raise HTTPException(status_code=422, detail=exc.detail) from exc
    if normalized == (user.email or "").strip().lower():
        raise HTTPException(
            status_code=422,
            detail="New email must be different from your current email.",
        )
    conflict = session.execute(
        select(User.user_id).where(
            func.lower(User.email) == normalized,
            User.user_id != user.user_id,
        )
    ).scalar_one_or_none()
    if conflict is not None:
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists.",
        )
    pending_conflict = session.execute(
        select(User.user_id).where(
            func.lower(User.pending_email) == normalized,
            User.user_id != user.user_id,
        )
    ).scalar_one_or_none()
    if pending_conflict is not None:
        raise HTTPException(
            status_code=409,
            detail="This email is already pending verification for another account.",
        )

    now = datetime.now(timezone.utc)
    user.pending_email = normalized
    user.pending_email_requested_at = now
    _audit_profile(
        session,
        principal,
        action="profile.email_change_requested",
        details={"new_email": normalized},
    )
    session.commit()

    tenant_id = principal.tenant_id if principal.tenant_id != "*" else user.tenant_id
    token = _issue_email_change_token(
        user=user,
        tenant_id=tenant_id,
        new_email=normalized,
        now=now,
    )
    action_url = (
        f"{settings.app_public_url.rstrip('/')}/verify-email-change"
        f"?token={quote(token, safe='')}"
    )
    sent, _detail = send_email(
        to=normalized,
        subject="Confirm your new OpsFlow email",
        text=(
            "Confirm this email address for your OpsFlow account.\n\n"
            f"Verify new email: {action_url}\n\n"
            f"This link expires in {settings.email_change_ttl_hours} hours. "
            "Your current email remains active until you confirm."
        ),
    )
    try:
        send_email(
            to=user.email,
            subject="OpsFlow email change requested",
            text=(
                "A request was made to change the email address for your OpsFlow account.\n\n"
                f"Requested new email: {normalized}\n"
                "If you did not request this, change your password and contact your workspace admin."
            ),
        )
    except Exception:
        pass
    detail = (
        f"Verification link sent to {normalized}."
        if sent
        else f"Verification link created for {normalized}. Configure SMTP to deliver email automatically."
    )
    return EmailChangeResponse(
        status="verification_sent",
        detail=detail,
        pending_email=normalized,
        action_url=action_url if settings.environment == "local" else None,
    )


def cancel_email_change(session: Session, principal: Principal) -> UserProfileRead:
    user_id = _require_user(principal)
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=404, detail="user not found")
    if user.pending_email is not None:
        user.pending_email = None
        user.pending_email_requested_at = None
        _audit_profile(
            session,
            principal,
            action="profile.email_change_cancelled",
            details={},
        )
        session.commit()
        session.refresh(user)
    return profile_read(session, principal, user)


def verify_email_change(session: Session, *, raw_token: str) -> str:
    try:
        payload = jwt.decode(
            raw_token,
            settings.auth_jwt_secret,
            algorithms=[settings.auth_jwt_algorithm],
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=400,
            detail="This email change link is invalid or has expired.",
        ) from exc
    if payload.get("purpose") != "email_change":
        raise HTTPException(
            status_code=400,
            detail="This email change link is invalid or has expired.",
        )
    try:
        user_uuid = uuid.UUID(str(payload.get("user_id") or ""))
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=400,
            detail="This email change link is invalid or has expired.",
        ) from exc
    tenant_id = str(payload.get("tenant_id") or "").strip()
    if not tenant_id:
        raise HTTPException(
            status_code=400,
            detail="This email change link is invalid or has expired.",
        )
    try:
        new_email = validate_email(str(payload.get("new_email") or ""))
    except AuthError as exc:
        raise HTTPException(
            status_code=400,
            detail="This email change link is invalid or has expired.",
        ) from exc

    previous = get_tenant_context()
    set_tenant_context(
        tenant_id if tenant_id != "*" else None,
        platform_admin=tenant_id == "*",
    )
    try:
        user = session.get(User, user_uuid)
        if user is None or not user.is_active:
            raise HTTPException(status_code=403, detail="Account is inactive.")
        if not user.pending_email or user.pending_email.strip().lower() != new_email:
            raise HTTPException(
                status_code=400,
                detail="This email change link is invalid or has expired.",
            )
        conflict = session.execute(
            select(User.user_id).where(
                func.lower(User.email) == new_email,
                User.user_id != user.user_id,
            )
        ).scalar_one_or_none()
        if conflict is not None:
            raise HTTPException(
                status_code=409,
                detail="An account with this email already exists.",
            )
        now = datetime.now(timezone.utc)
        old_email = user.email
        user.email = new_email
        user.email_verified_at = now
        user.pending_email = None
        user.pending_email_requested_at = None
        user.token_version = int(user.token_version or 0) + 1
        session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user.user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        if session.get(Tenant, tenant_id) is not None:
            add_audit(
                session,
                tenant_id=tenant_id,
                action="profile.email_changed",
                actor="user",
                details={"user_id": str(user.user_id), "new_email": new_email},
            )
        try:
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail="An account with this email already exists.",
            ) from exc
        log.bind(user_id=str(user.user_id)).info("profile email changed")
        try:
            send_email(
                to=old_email,
                subject="Your OpsFlow email was changed",
                text=(
                    "The email address for your OpsFlow account was changed to "
                    f"{new_email}. All existing sessions have been signed out. "
                    "If you did not make this change, contact your workspace admin."
                ),
            )
        except Exception:
            pass
        return new_email
    finally:
        set_tenant_context(previous[0], platform_admin=previous[1])


__all__ = [
    "cancel_email_change",
    "get_profile",
    "profile_read",
    "remove_avatar",
    "request_email_change",
    "reset_profile_rate_limiter",
    "update_profile",
    "upload_avatar",
    "verify_email_change",
]
