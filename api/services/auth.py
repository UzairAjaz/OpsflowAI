from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from pwdlib import PasswordHash
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from api.auth import (
    MembershipSummary,
    Principal,
    Role,
    create_access_token,
)
from api.services.avatar_storage import resolve_avatar_url
from app.config import settings
from db.models import (
    AuditLog,
    EmailVerificationToken,
    Invitation,
    Membership,
    PasswordResetToken,
    RefreshToken,
    Tenant,
    User,
)
from integrations.email import send_email

_PASSWORD_HASH = PasswordHash.recommended()
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")

VALID_MEMBERSHIP_ROLES: tuple[Role, ...] = (
    "owner",
    "viewer",
    "responder",
    "approver",
    "admin",
)


class AuthError(RuntimeError):
    def __init__(self, detail: str, status_code: int = 400) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def normalize_role(value: str | None) -> Role:
    role = (value or "viewer").strip().lower()
    if role == "developer":
        return "viewer"
    if role == "member":
        return "viewer"
    return role if role in VALID_MEMBERSHIP_ROLES else "viewer"  # type: ignore[return-value]


def normalize_email(value: str) -> str:
    return value.strip().lower()


def validate_email(value: str) -> str:
    email = normalize_email(value)
    if not _EMAIL_RE.match(email):
        raise AuthError("Enter a valid email address.", 422)
    return email


def validate_password(value: str) -> None:
    if len(value) < settings.auth_password_min_length:
        raise AuthError(
            f"Password must be at least {settings.auth_password_min_length} characters.",
            422,
        )
    if len(value) > 128:
        raise AuthError("Password must be 128 characters or fewer.", 422)


def hash_password(value: str) -> str:
    return _PASSWORD_HASH.hash(value)


def verify_password(value: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return _PASSWORD_HASH.verify(value, password_hash)
    except Exception:
        return False


def slugify(value: str) -> str:
    base = _SLUG_RE.sub("-", value.lower()).strip("-")
    return base[:80] or "workspace"


def _unique_slug(session: Session, company_name: str) -> str:
    base = slugify(company_name)
    candidate = base
    suffix = 1
    while session.execute(
        select(Tenant.slug).where(Tenant.slug == candidate)
    ).scalar_one_or_none():
        suffix += 1
        candidate = f"{base}-{suffix}"[:96]
    return candidate


def _hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _issue_refresh_token(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: str,
    user_agent: str | None,
    ip: str | None,
) -> tuple[str, datetime]:
    raw = secrets.token_urlsafe(48)
    expires_at = datetime.now(timezone.utc) + timedelta(
        days=settings.auth_refresh_token_ttl_days
    )
    session.add(
        RefreshToken(
            user_id=user_id,
            tenant_id=tenant_id,
            token_hash=_hash_refresh_token(raw),
            expires_at=expires_at,
            user_agent=(user_agent or "")[:512] or None,
            ip=(ip or "")[:64] or None,
        )
    )
    return raw, expires_at


def _memberships_for(session: Session, user_id: uuid.UUID) -> list[MembershipSummary]:
    rows = session.execute(
        select(Membership, Tenant)
        .join(Tenant, Tenant.tenant_id == Membership.tenant_id)
        .where(
            Membership.user_id == user_id,
            Membership.status == "active",
            Tenant.status == "active",
        )
        .order_by(Membership.created_at.asc())
    ).all()
    return [
        MembershipSummary(
            tenant_id=membership.tenant_id,
            name=tenant.name,
            slug=tenant.slug,
            role=normalize_role(membership.role),
            status=membership.status,
        )
        for membership, tenant in rows
    ]


def _principal(
    session: Session,
    *,
    user: User,
    tenant_id: str,
    role: Role,
) -> Principal:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        raise AuthError("Workspace not found.", 404)
    return Principal(
        user_id=user.user_id,
        tenant_id=tenant_id,
        subject=user.email,
        role=role,
        email=user.email,
        display_name=user.display_name,
        avatar_url=resolve_avatar_url(user.avatar_url, user.avatar_storage_key),
        is_platform_admin=bool(user.is_platform_admin),
        memberships=_memberships_for(session, user.user_id),
    )


def _issue_access(
    *,
    user: User,
    tenant_id: str,
    role: Role,
    membership: Membership,
) -> str:
    return create_access_token(
        tenant_id=tenant_id,
        subject=user.email,
        role=role,
        user_id=user.user_id,
        email=user.email,
        display_name=user.display_name,
        avatar_url=resolve_avatar_url(user.avatar_url, user.avatar_storage_key),
        is_platform_admin=bool(user.is_platform_admin),
        session_id=str(membership.membership_id),
        token_version=int(user.token_version or 0),
    )


def _increment_token_version(user: User) -> None:
    user.token_version = int(user.token_version or 0) + 1


def purge_expired_refresh_tokens(
    session: Session,
    *,
    now: datetime | None = None,
    revoked_grace_hours: int = 24,
    commit: bool = True,
) -> int:
    """Delete expired and long-revoked refresh tokens to bound table growth."""
    current = now or datetime.now(timezone.utc)
    cutoff = current - timedelta(hours=max(0, int(revoked_grace_hours)))
    result = session.execute(
        delete(RefreshToken).where(
            or_(
                RefreshToken.expires_at <= current,
                and_(
                    RefreshToken.revoked_at.is_not(None),
                    RefreshToken.revoked_at <= cutoff,
                ),
            )
        )
    )
    if commit:
        session.commit()
    return int(result.rowcount or 0)


def signup(
    session: Session,
    *,
    email: str,
    password: str,
    display_name: str,
    company_name: str,
    user_agent: str | None = None,
    ip: str | None = None,
) -> tuple[Principal, str, str, datetime]:
    email = validate_email(email)
    validate_password(password)
    display_name = display_name.strip()
    company_name = company_name.strip()
    if not display_name:
        raise AuthError("Your name is required.", 422)
    if not company_name:
        raise AuthError("Company name is required.", 422)

    if session.execute(
        select(User.user_id).where(func.lower(User.email) == email)
    ).scalar_one_or_none():
        raise AuthError("An account with this email already exists.", 409)

    tenant_id = uuid.uuid4().hex
    tenant = Tenant(
        tenant_id=tenant_id,
        name=company_name[:128],
        slug=_unique_slug(session, company_name),
        status="active",
        plan="free",
    )
    session.add(tenant)
    session.flush()

    user = User(
        user_id=uuid.uuid4(),
        tenant_id=tenant_id,
        email=email,
        password_hash=hash_password(password),
        display_name=display_name[:128],
        role="owner",
        is_active=True,
        token_version=0,
        email_verified_at=datetime.now(timezone.utc),
    )
    session.add(user)
    session.flush()

    membership = Membership(
        membership_id=uuid.uuid4(),
        user_id=user.user_id,
        tenant_id=tenant_id,
        role="owner",
        status="active",
    )
    session.add(membership)

    raw_refresh, expires_at = _issue_refresh_token(
        session,
        user_id=user.user_id,
        tenant_id=tenant_id,
        user_agent=user_agent,
        ip=ip,
    )
    access = _issue_access(
        user=user,
        tenant_id=tenant_id,
        role="owner",
        membership=membership,
    )
    principal = _principal(
        session,
        user=user,
        tenant_id=tenant_id,
        role="owner",
    )
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise AuthError("An account or workspace already exists.", 409) from exc
    return principal, access, raw_refresh, expires_at


def login(
    session: Session,
    *,
    email: str,
    password: str,
    user_agent: str | None = None,
    ip: str | None = None,
) -> tuple[Principal, str, str, datetime]:
    email = normalize_email(email)
    user = session.execute(
        select(User).where(func.lower(User.email) == email)
    ).scalar_one_or_none()

    if user is None or not user.is_active:
        raise AuthError("Invalid email or password.", 401)

    now = datetime.now(timezone.utc)
    if user.locked_until and user.locked_until > now:
        raise AuthError("Too many failed attempts. Try again later.", 429)

    if not verify_password(password, user.password_hash):
        user.failed_login_count = int(user.failed_login_count or 0) + 1
        if user.failed_login_count >= settings.auth_max_failed_attempts:
            user.locked_until = now + timedelta(minutes=settings.auth_lockout_minutes)
            user.failed_login_count = 0
        session.commit()
        raise AuthError("Invalid email or password.", 401)

    if settings.auth_require_email_verification and not user.email_verified_at:
        raise AuthError("Verify your email before signing in.", 403)

    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now

    memberships = session.execute(
        select(Membership)
        .join(Tenant, Tenant.tenant_id == Membership.tenant_id)
        .where(
            Membership.user_id == user.user_id,
            Membership.status == "active",
            Tenant.status == "active",
        )
        .order_by(Membership.created_at.asc())
    ).scalars().all()

    if not memberships:
        raise AuthError("No active workspace membership for this account.", 403)

    purge_expired_refresh_tokens(session, now=now, commit=False)

    membership = next(
        (item for item in memberships if item.tenant_id == user.tenant_id),
        memberships[0],
    )
    role = normalize_role(membership.role)
    raw_refresh, expires_at = _issue_refresh_token(
        session,
        user_id=user.user_id,
        tenant_id=membership.tenant_id,
        user_agent=user_agent,
        ip=ip,
    )
    access = _issue_access(
        user=user,
        tenant_id=membership.tenant_id,
        role=role,
        membership=membership,
    )
    principal = _principal(
        session,
        user=user,
        tenant_id=membership.tenant_id,
        role=role,
    )
    session.commit()
    return principal, access, raw_refresh, expires_at


def refresh(
    session: Session,
    *,
    raw_refresh_token: str,
    user_agent: str | None = None,
    ip: str | None = None,
) -> tuple[Principal, str, str, datetime]:
    token_hash = _hash_refresh_token(raw_refresh_token)
    # Row lock makes rotation atomic: concurrent replays of the same refresh
    # token serialize, and the loser sees the token as already revoked.
    row = session.execute(
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise AuthError("Session expired. Please sign in again.", 401)

    now = datetime.now(timezone.utc)
    if row.revoked_at is not None or row.expires_at <= now:
        if row.revoked_at is not None:
            # A revoked token being presented again is treated as possible reuse.
            session.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.user_id == row.user_id,
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
            session.commit()
        raise AuthError("Session expired. Please sign in again.", 401)

    user = session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AuthError("Session expired. Please sign in again.", 401)

    membership = session.execute(
        select(Membership)
        .join(Tenant, Tenant.tenant_id == Membership.tenant_id)
        .where(
            Membership.user_id == user.user_id,
            Membership.tenant_id == row.tenant_id,
            Membership.status == "active",
            Tenant.status == "active",
        )
    ).scalar_one_or_none()
    if membership is None:
        raise AuthError("Workspace access is no longer available.", 403)

    row.revoked_at = now
    row.last_used_at = now
    purge_expired_refresh_tokens(session, now=now, commit=False)
    role = normalize_role(membership.role)
    raw_new, expires_at = _issue_refresh_token(
        session,
        user_id=user.user_id,
        tenant_id=membership.tenant_id,
        user_agent=user_agent,
        ip=ip,
    )
    access = _issue_access(
        user=user,
        tenant_id=membership.tenant_id,
        role=role,
        membership=membership,
    )
    principal = _principal(
        session,
        user=user,
        tenant_id=membership.tenant_id,
        role=role,
    )
    session.commit()
    return principal, access, raw_new, expires_at


def logout(session: Session, *, raw_refresh_token: str) -> None:
    token_hash = _hash_refresh_token(raw_refresh_token)
    row = session.execute(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    ).scalar_one_or_none()
    if row is not None and row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        session.commit()


def switch_tenant(
    session: Session,
    *,
    principal: Principal,
    tenant_id: str,
    user_agent: str | None = None,
    ip: str | None = None,
) -> tuple[Principal, str, str, datetime]:
    if principal.user_id is None:
        raise AuthError("This session cannot switch workspaces.", 403)
    membership = session.execute(
        select(Membership).where(
            Membership.user_id == principal.user_id,
            Membership.tenant_id == tenant_id,
            Membership.status == "active",
        )
    ).scalar_one_or_none()
    if membership is None:
        raise AuthError("You do not have access to this workspace.", 403)
    tenant = session.get(Tenant, tenant_id)
    if tenant is None or tenant.status != "active":
        raise AuthError("This workspace is no longer active.", 403)
    user = session.get(User, principal.user_id)
    if user is None or not user.is_active:
        raise AuthError("Account is inactive.", 403)
    role = normalize_role(membership.role)
    # Keep the user's default workspace aligned with the active session so
    # /auth/me returns the switched workspace on subsequent refreshes.
    user.tenant_id = tenant_id
    raw_refresh, expires_at = _issue_refresh_token(
        session,
        user_id=user.user_id,
        tenant_id=tenant_id,
        user_agent=user_agent,
        ip=ip,
    )
    access = _issue_access(
        user=user,
        tenant_id=tenant_id,
        role=role,
        membership=membership,
    )
    updated = _principal(
        session,
        user=user,
        tenant_id=tenant_id,
        role=role,
    )
    session.commit()
    return updated, access, raw_refresh, expires_at


def change_password(
    session: Session,
    *,
    principal: Principal,
    current_password: str,
    new_password: str,
    user_agent: str | None = None,
    ip: str | None = None,
) -> tuple[Principal, str, str, datetime]:
    if principal.user_id is None:
        raise AuthError("This session cannot change password.", 403)
    user = session.get(User, principal.user_id)
    if user is None or not user.is_active:
        raise AuthError("Account is inactive.", 403)
    if not verify_password(current_password, user.password_hash):
        raise AuthError("Current password is incorrect.", 400)
    validate_password(new_password)
    if verify_password(new_password, user.password_hash):
        raise AuthError(
            "New password must be different from your current password.",
            422,
        )
    now = datetime.now(timezone.utc)
    user.password_hash = hash_password(new_password)
    user.failed_login_count = 0
    user.locked_until = None
    _increment_token_version(user)
    session.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user.user_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    tenant_id = principal.tenant_id if principal.tenant_id != "*" else user.tenant_id
    membership = session.execute(
        select(Membership).where(
            Membership.user_id == user.user_id,
            Membership.tenant_id == tenant_id,
            Membership.status == "active",
        )
    ).scalar_one_or_none()
    if membership is None:
        raise AuthError("Workspace access is no longer available.", 403)
    role = normalize_role(membership.role)
    raw_refresh, expires_at = _issue_refresh_token(
        session,
        user_id=user.user_id,
        tenant_id=tenant_id,
        user_agent=user_agent,
        ip=ip,
    )
    access = _issue_access(
        user=user,
        tenant_id=tenant_id,
        role=role,
        membership=membership,
    )
    updated = _principal(
        session,
        user=user,
        tenant_id=tenant_id,
        role=role,
    )
    if session.get(Tenant, tenant_id) is not None:
        session.add(
            AuditLog(
                tenant_id=tenant_id,
                action="profile.password_changed",
                actor=user.email,
                details={"user_id": str(user.user_id)},
            )
        )
    session.commit()
    return updated, access, raw_refresh, expires_at


def load_principal(session: Session, user_id: uuid.UUID) -> Principal | None:
    user = session.get(User, user_id)
    if user is None or not user.is_active:
        return None
    memberships = _memberships_for(session, user.user_id)
    if not memberships:
        return None
    preferred = next(
        (item for item in memberships if item.tenant_id == user.tenant_id),
        memberships[0],
    )
    return Principal(
        user_id=user.user_id,
        tenant_id=preferred.tenant_id,
        subject=user.email,
        role=preferred.role,
        email=user.email,
        display_name=user.display_name,
        avatar_url=resolve_avatar_url(user.avatar_url, user.avatar_storage_key),
        is_platform_admin=bool(user.is_platform_admin),
        memberships=memberships,
    )


def _hash_raw_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _valid_member_role(value: str) -> Role:
    role = (value or "").strip().lower()
    if role not in VALID_MEMBERSHIP_ROLES:
        raise AuthError("Invalid workspace role.", 422)
    return role  # type: ignore[return-value]


def list_members(session: Session, tenant_id: str) -> list[dict[str, Any]]:
    rows = session.execute(
        select(Membership, User)
        .join(User, User.user_id == Membership.user_id)
        .where(
            Membership.tenant_id == tenant_id,
            Membership.status != "disabled",
        )
        .order_by(Membership.created_at.asc())
    ).all()
    return [
        {
            "user_id": user.user_id,
            "email": user.email,
            "display_name": user.display_name,
            "role": normalize_role(membership.role),
            "status": membership.status,
            "last_login_at": user.last_login_at,
            "joined_at": membership.created_at,
        }
        for membership, user in rows
    ]


def list_invitations(session: Session, tenant_id: str) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    rows = session.execute(
        select(Invitation)
        .where(
            Invitation.tenant_id == tenant_id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > now,
        )
        .order_by(Invitation.created_at.desc())
    ).scalars().all()
    return [
        {
            "invitation_id": invitation.invitation_id,
            "email": invitation.email,
            "role": normalize_role(invitation.role),
            "expires_at": invitation.expires_at,
            "created_at": invitation.created_at,
        }
        for invitation in rows
    ]


def invite_member(
    session: Session,
    *,
    tenant_id: str,
    email: str,
    role: str,
    invited_by: uuid.UUID | None,
    actor: str,
) -> dict[str, Any]:
    normalized_email = validate_email(email)
    selected_role = _valid_member_role(role)
    now = datetime.now(timezone.utc)

    existing_member = session.execute(
        select(Membership)
        .join(User, User.user_id == Membership.user_id)
        .where(
            Membership.tenant_id == tenant_id,
            Membership.status == "active",
            func.lower(User.email) == normalized_email,
        )
    ).scalar_one_or_none()
    if existing_member is not None:
        raise AuthError("This user is already a member of the workspace.", 409)

    # Invalidate older pending invitations for the same email.
    session.execute(
        update(Invitation)
        .where(
            Invitation.tenant_id == tenant_id,
            Invitation.email == normalized_email,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )

    raw_token = secrets.token_urlsafe(32)
    invitation = Invitation(
        tenant_id=tenant_id,
        email=normalized_email,
        role=selected_role,
        token_hash=_hash_raw_token(raw_token),
        invited_by=invited_by,
        expires_at=now + timedelta(hours=settings.auth_invitation_ttl_hours),
    )
    session.add(invitation)
    session.commit()
    session.refresh(invitation)

    invite_url = (
        f"{settings.app_public_url.rstrip('/')}/accept-invite?token={raw_token}"
    )
    sent, detail = send_email(
        to=normalized_email,
        subject="You are invited to an OpsFlow workspace",
        text=(
            "You have been invited to an OpsFlow workspace.\n\n"
            f"Accept the invitation: {invite_url}\n\n"
            f"This link expires in {settings.auth_invitation_ttl_hours} hours."
        ),
    )
    return {
        "invitation_id": invitation.invitation_id,
        "email": invitation.email,
        "role": normalize_role(invitation.role),
        "expires_at": invitation.expires_at,
        "created_at": invitation.created_at,
        "invite_url": invite_url if settings.environment == "local" else None,
        "email_sent": sent,
        "email_detail": detail if not sent else "sent",
        "actor": actor,
    }


def revoke_invitation(session: Session, *, tenant_id: str, invitation_id: uuid.UUID) -> bool:
    invitation = session.get(Invitation, invitation_id)
    if invitation is None or invitation.tenant_id != tenant_id:
        return False
    if invitation.accepted_at is not None or invitation.revoked_at is not None:
        return False
    invitation.revoked_at = datetime.now(timezone.utc)
    session.commit()
    return True


def accept_invitation(
    session: Session,
    *,
    raw_token: str,
    password: str,
    display_name: str,
    user_agent: str | None = None,
    ip: str | None = None,
) -> tuple[Principal, str, str, datetime]:
    token_hash = _hash_raw_token(raw_token)
    invitation = session.execute(
        select(Invitation).where(Invitation.token_hash == token_hash)
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if (
        invitation is None
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at <= now
    ):
        raise AuthError("This invitation is invalid or has expired.", 400)
    tenant = session.get(Tenant, invitation.tenant_id)
    if tenant is None or tenant.status != "active":
        raise AuthError("This workspace is no longer active.", 403)

    email = normalize_email(invitation.email)
    user = session.execute(
        select(User).where(func.lower(User.email) == email)
    ).scalar_one_or_none()

    if user is None:
        validate_password(password)
        user = User(
            user_id=uuid.uuid4(),
            tenant_id=invitation.tenant_id,
            email=email,
            password_hash=hash_password(password),
            display_name=(display_name.strip() or email.split("@")[0])[:128],
            role=invitation.role,
            is_active=True,
            token_version=0,
            email_verified_at=now,
        )
        session.add(user)
        session.flush()
    else:
        if user.password_hash:
            if not verify_password(password, user.password_hash):
                raise AuthError("Invalid password for this existing account.", 401)
        else:
            validate_password(password)
            user.password_hash = hash_password(password)
        user.email_verified_at = user.email_verified_at or now
        if display_name.strip() and not user.display_name:
            user.display_name = display_name.strip()[:128]

    existing = session.execute(
        select(Membership).where(
            Membership.user_id == user.user_id,
            Membership.tenant_id == invitation.tenant_id,
        )
    ).scalar_one_or_none()
    if existing is not None and existing.status == "active":
        raise AuthError("You are already a member of this workspace.", 409)
    if existing is None:
        membership = Membership(
            membership_id=uuid.uuid4(),
            user_id=user.user_id,
            tenant_id=invitation.tenant_id,
            role=invitation.role,
            status="active",
        )
        session.add(membership)
    else:
        existing.role = invitation.role
        existing.status = "active"
        membership = existing
        # Re-activating a previously disabled membership must not revive old
        # access tokens issued before the member was removed.
        _increment_token_version(user)
        session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == user.user_id,
                RefreshToken.tenant_id == invitation.tenant_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

    invitation.accepted_at = now
    role = normalize_role(invitation.role)
    raw_refresh, expires_at = _issue_refresh_token(
        session,
        user_id=user.user_id,
        tenant_id=invitation.tenant_id,
        user_agent=user_agent,
        ip=ip,
    )
    access = _issue_access(
        user=user,
        tenant_id=invitation.tenant_id,
        role=role,
        membership=membership,
    )
    principal = _principal(
        session,
        user=user,
        tenant_id=invitation.tenant_id,
        role=role,
    )
    session.commit()
    return principal, access, raw_refresh, expires_at


def update_member_role(
    session: Session,
    *,
    tenant_id: str,
    user_id: uuid.UUID,
    role: str,
) -> dict[str, Any]:
    selected_role = _valid_member_role(role)
    membership = session.execute(
        select(Membership).where(
            Membership.tenant_id == tenant_id,
            Membership.user_id == user_id,
        )
    ).scalar_one_or_none()
    if membership is None:
        raise AuthError("Member not found.", 404)
    if membership.role == "owner" and selected_role != "owner":
        owners = session.execute(
            select(func.count()).select_from(Membership).where(
                Membership.tenant_id == tenant_id,
                Membership.role == "owner",
                Membership.status == "active",
            )
        ).scalar_one()
        if int(owners) <= 1:
            raise AuthError("A workspace must keep at least one owner.", 409)
    membership.role = selected_role
    user = session.get(User, user_id)
    if user is not None:
        _increment_token_version(user)
    session.commit()
    return {
        "user_id": user_id,
        "email": user.email if user else None,
        "role": selected_role,
    }


def remove_member(session: Session, *, tenant_id: str, user_id: uuid.UUID) -> bool:
    membership = session.execute(
        select(Membership).where(
            Membership.tenant_id == tenant_id,
            Membership.user_id == user_id,
        )
    ).scalar_one_or_none()
    if membership is None:
        return False
    if membership.role == "owner":
        owners = session.execute(
            select(func.count()).select_from(Membership).where(
                Membership.tenant_id == tenant_id,
                Membership.role == "owner",
                Membership.status == "active",
            )
        ).scalar_one()
        if int(owners) <= 1:
            raise AuthError("A workspace must keep at least one owner.", 409)
    session.delete(membership)
    user = session.get(User, user_id)
    if user is not None:
        _increment_token_version(user)
    session.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user_id,
            RefreshToken.tenant_id == tenant_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(timezone.utc))
    )
    session.commit()
    return True


def request_password_reset(
    session: Session,
    *,
    email: str,
) -> tuple[str | None, bool]:
    normalized_email = normalize_email(email)
    user = session.execute(
        select(User).where(func.lower(User.email) == normalized_email)
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        return None, True

    now = datetime.now(timezone.utc)
    session.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user.user_id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw_token = secrets.token_urlsafe(32)
    session.add(
        PasswordResetToken(
            user_id=user.user_id,
            token_hash=_hash_raw_token(raw_token),
            expires_at=now
            + timedelta(minutes=settings.auth_password_reset_ttl_minutes),
        )
    )
    session.commit()
    reset_url = f"{settings.app_public_url.rstrip('/')}/reset-password?token={raw_token}"
    sent, _ = send_email(
        to=user.email,
        subject="Reset your OpsFlow password",
        text=(
            "A password reset was requested for your OpsFlow account.\n\n"
            f"Reset password: {reset_url}\n\n"
            f"This link expires in {settings.auth_password_reset_ttl_minutes} minutes."
        ),
    )
    return (
        reset_url if settings.environment == "local" else None,
        sent,
    )


def reset_password(session: Session, *, raw_token: str, password: str) -> None:
    validate_password(password)
    now = datetime.now(timezone.utc)
    row = session.execute(
        select(PasswordResetToken).where(
            PasswordResetToken.token_hash == _hash_raw_token(raw_token)
        )
    ).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise AuthError("This password reset link is invalid or has expired.", 400)
    user = session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AuthError("Account is inactive.", 403)
    user.password_hash = hash_password(password)
    user.failed_login_count = 0
    user.locked_until = None
    user.email_verified_at = user.email_verified_at or now
    _increment_token_version(user)
    row.used_at = now
    session.execute(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user.user_id,
            RefreshToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    session.commit()


def create_email_verification(session: Session, *, user: User) -> str:
    now = datetime.now(timezone.utc)
    session.execute(
        update(EmailVerificationToken)
        .where(
            EmailVerificationToken.user_id == user.user_id,
            EmailVerificationToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw_token = secrets.token_urlsafe(32)
    session.add(
        EmailVerificationToken(
            user_id=user.user_id,
            token_hash=_hash_raw_token(raw_token),
            expires_at=now + timedelta(hours=settings.auth_email_token_ttl_hours),
        )
    )
    session.commit()
    verify_url = f"{settings.app_public_url.rstrip('/')}/verify-email?token={raw_token}"
    send_email(
        to=user.email,
        subject="Verify your OpsFlow email",
        text=(
            "Verify your OpsFlow email address.\n\n"
            f"Verify email: {verify_url}\n\n"
            f"This link expires in {settings.auth_email_token_ttl_hours} hours."
        ),
    )
    return verify_url


def verify_email(session: Session, *, raw_token: str) -> None:
    now = datetime.now(timezone.utc)
    row = session.execute(
        select(EmailVerificationToken).where(
            EmailVerificationToken.token_hash == _hash_raw_token(raw_token)
        )
    ).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise AuthError("This verification link is invalid or has expired.", 400)
    user = session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AuthError("Account is inactive.", 403)
    user.email_verified_at = now
    row.used_at = now
    session.commit()


def check_login_rate_limit(*, email: str, ip: str | None) -> None:
    """Best-effort Redis rate limit for repeated login attempts."""
    key = hashlib.sha256(
        f"{normalize_email(email)}|{ip or 'unknown'}".encode("utf-8")
    ).hexdigest()
    try:
        import redis

        client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
        redis_key = f"ratelimit:auth:login:{key}"
        count = client.incr(redis_key)
        if count == 1:
            client.expire(redis_key, 60)
        if int(count) > settings.auth_login_rate_limit_per_minute:
            raise AuthError("Too many login attempts. Try again in a minute.", 429)
    except AuthError:
        raise
    except Exception:
        # Redis is optional for local development; never block auth on cache outage.
        return


def set_refresh_cookie(response: Any, raw_token: str) -> None:
    response.set_cookie(
        key=settings.auth_cookie_name,
        value=raw_token,
        max_age=settings.auth_refresh_token_ttl_days * 24 * 60 * 60,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite=settings.auth_cookie_samesite,
        path="/api/v1/auth",
        domain=settings.auth_cookie_domain or None,
    )


def clear_refresh_cookie(response: Any) -> None:
    response.delete_cookie(
        key=settings.auth_cookie_name,
        path="/api/v1/auth",
        domain=settings.auth_cookie_domain or None,
    )


__all__ = [
    "AuthError",
    "accept_invitation",
    "change_password",
    "check_login_rate_limit",
    "clear_refresh_cookie",
    "create_email_verification",
    "hash_password",
    "invite_member",
    "list_invitations",
    "list_members",
    "load_principal",
    "login",
    "logout",
    "normalize_role",
    "purge_expired_refresh_tokens",
    "refresh",
    "remove_member",
    "request_password_reset",
    "reset_password",
    "revoke_invitation",
    "set_refresh_cookie",
    "signup",
    "switch_tenant",
    "update_member_role",
    "verify_email",
    "verify_password",
]
