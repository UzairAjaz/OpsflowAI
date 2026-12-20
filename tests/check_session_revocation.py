from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from api.main import app
from api.services.auth import purge_expired_refresh_tokens
from app.config import settings
from db.models import (
    AuditLog,
    EmailVerificationToken,
    Incident,
    Invitation,
    Membership,
    PasswordResetToken,
    ProcessedAlert,
    RefreshToken,
    RepositoryMapping,
    Tenant,
    TenantSetting,
    User,
)
from db.session import SessionLocal


def _signup(client: TestClient, email: str, company: str, password: str) -> dict:
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": password,
            "display_name": "Session Tester",
            "company_name": company,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _token_from_url(url: str, key: str = "token") -> str:
    parsed = urlparse(url)
    values = parse_qs(parsed.query).get(key)
    assert values, url
    return values[0]


def _refresh_cookie_value(client: TestClient) -> str | None:
    for cookie in client.cookies.jar:
        if cookie.name == settings.auth_cookie_name:
            return cookie.value
    return None


def _tenant_token_version(user_id: str) -> int:
    with SessionLocal() as session:
        user = session.get(User, uuid.UUID(user_id))
        assert user is not None
        return int(user.token_version or 0)


def _cleanup(tenant_ids: list[str], emails: list[str]) -> None:
    with SessionLocal() as session:
        for tenant_id in tenant_ids:
            session.execute(
                delete(ProcessedAlert).where(ProcessedAlert.tenant_id == tenant_id)
            )
            session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
            session.execute(delete(Incident).where(Incident.tenant_id == tenant_id))
            session.execute(
                delete(Invitation).where(Invitation.tenant_id == tenant_id)
            )
            session.execute(
                delete(TenantSetting).where(TenantSetting.tenant_id == tenant_id)
            )
            session.execute(
                delete(Membership).where(Membership.tenant_id == tenant_id)
            )
            session.execute(
                delete(RefreshToken).where(RefreshToken.tenant_id == tenant_id)
            )
            session.execute(delete(Tenant).where(Tenant.tenant_id == tenant_id))
        for email in emails:
            user = session.execute(
                select(User).where(User.email == email)
            ).scalar_one_or_none()
            if user is not None:
                session.execute(
                    delete(PasswordResetToken).where(
                        PasswordResetToken.user_id == user.user_id
                    )
                )
                session.execute(
                    delete(EmailVerificationToken).where(
                        EmailVerificationToken.user_id == user.user_id
                    )
                )
                session.delete(user)
        session.commit()


def main() -> None:
    suffix = uuid.uuid4().hex[:8]
    password = "correct-horse-battery-staple"
    new_password = "another-correct-horse-battery"
    owner_email = f"session-owner-{suffix}@example.com"
    member_email = f"session-admin-{suffix}@example.com"
    removed_email = f"session-removed-{suffix}@example.com"
    reset_email = f"session-reset-{suffix}@example.com"
    all_emails = [owner_email, member_email, removed_email, reset_email]
    old_dev_mode = settings.auth_dev_mode
    settings.auth_dev_mode = False
    owner_client = TestClient(app, raise_server_exceptions=False)
    member_client = TestClient(app, raise_server_exceptions=False)
    removed_client = TestClient(app, raise_server_exceptions=False)
    reset_client = TestClient(app, raise_server_exceptions=False)
    tenant_ids: list[str] = []

    try:
        with patch("api.services.auth.send_email", return_value=(True, "sent")):
            owner = _signup(owner_client, owner_email, f"Session Owner {suffix}", password)
            tenant_id = owner["principal"]["tenant_id"]
            owner_user_id = owner["principal"]["user_id"]
            tenant_ids.append(tenant_id)
            owner_token = owner["access_token"]
            owner_headers = _headers(owner_token)

            claim = jwt.decode(
                owner_token,
                settings.auth_jwt_secret,
                algorithms=[settings.auth_jwt_algorithm],
            )
            assert claim["token_version"] == 0
            assert _tenant_token_version(owner_user_id) == 0

            # --- Invite an admin and confirm admin-only endpoint access -----
            invite = owner_client.post(
                "/api/v1/team/invitations",
                headers=owner_headers,
                json={"email": member_email, "role": "admin"},
            )
            assert invite.status_code == 200, invite.text
            invite_token = _token_from_url(invite.json()["invite_url"])
            accepted = member_client.post(
                "/api/v1/auth/accept-invitation",
                json={
                    "token": invite_token,
                    "password": password,
                    "display_name": "Admin Member",
                },
            )
            assert accepted.status_code == 200, accepted.text
            member_token = accepted.json()["access_token"]
            member_headers = _headers(member_token)
            member_user_id = accepted.json()["principal"]["user_id"]
            assert accepted.json()["principal"]["role"] == "admin"

            admin_ok = member_client.get(
                "/api/v1/workspace/export", headers=member_headers
            )
            assert admin_ok.status_code == 200, admin_ok.text

            # --- Role demotion invalidates old JWT immediately -------------
            demoted = owner_client.put(
                f"/api/v1/team/members/{member_user_id}",
                headers=owner_headers,
                json={"role": "viewer"},
            )
            assert demoted.status_code == 200, demoted.text
            assert _tenant_token_version(member_user_id) == 1

            old_admin_token = member_client.get(
                "/api/v1/workspace/export", headers=member_headers
            )
            assert old_admin_token.status_code == 401, old_admin_token.text
            old_regular_call = member_client.get(
                "/api/v1/projects", headers=member_headers
            )
            assert old_regular_call.status_code == 401, old_regular_call.text

            refreshed_member = member_client.post("/api/v1/auth/refresh")
            assert refreshed_member.status_code == 200, refreshed_member.text
            new_member_token = refreshed_member.json()["access_token"]
            assert refreshed_member.json()["principal"]["role"] == "viewer"
            new_member_headers = _headers(new_member_token)
            new_claim = jwt.decode(
                new_member_token,
                settings.auth_jwt_secret,
                algorithms=[settings.auth_jwt_algorithm],
            )
            assert new_claim["token_version"] == 1

            denied = member_client.get(
                "/api/v1/workspace/export", headers=new_member_headers
            )
            assert denied.status_code == 403, denied.text
            denied_kill = member_client.put(
                "/api/v1/settings/kill-switch",
                headers=new_member_headers,
                json={"enabled": False, "reason": "viewer should be blocked"},
            )
            assert denied_kill.status_code == 403, denied_kill.text
            allowed_read = member_client.get(
                "/api/v1/projects", headers=new_member_headers
            )
            assert allowed_read.status_code == 200, allowed_read.text
            print("demote    -> old JWT 401; refreshed viewer gets 403 on admin routes")

            # --- Removed member's existing JWT is immediately revoked ------
            invite = owner_client.post(
                "/api/v1/team/invitations",
                headers=owner_headers,
                json={"email": removed_email, "role": "responder"},
            )
            assert invite.status_code == 200, invite.text
            removed_invite_token = _token_from_url(invite.json()["invite_url"])
            removed_accept = removed_client.post(
                "/api/v1/auth/accept-invitation",
                json={
                    "token": removed_invite_token,
                    "password": password,
                    "display_name": "Removed Member",
                },
            )
            assert removed_accept.status_code == 200, removed_accept.text
            removed_token = removed_accept.json()["access_token"]
            removed_headers = _headers(removed_token)
            removed_user_id = removed_accept.json()["principal"]["user_id"]
            assert removed_client.get(
                "/api/v1/projects", headers=removed_headers
            ).status_code == 200

            removed = owner_client.delete(
                f"/api/v1/team/members/{removed_user_id}",
                headers=owner_headers,
            )
            assert removed.status_code == 200, removed.text
            assert _tenant_token_version(removed_user_id) == 1

            removed_call = removed_client.get(
                "/api/v1/projects", headers=removed_headers
            )
            assert removed_call.status_code == 401, removed_call.text
            removed_me = removed_client.get(
                "/api/v1/auth/me", headers=removed_headers
            )
            assert removed_me.status_code == 401, removed_me.text
            removed_refresh = removed_client.post("/api/v1/auth/refresh")
            assert removed_refresh.status_code in {401, 403}, removed_refresh.text
            print("remove    -> existing JWT returns 401; refresh session revoked")

            # --- Password reset invalidates existing access + refresh ------
            invite = owner_client.post(
                "/api/v1/team/invitations",
                headers=owner_headers,
                json={"email": reset_email, "role": "responder"},
            )
            assert invite.status_code == 200, invite.text
            reset_invite_token = _token_from_url(invite.json()["invite_url"])
            reset_accept = reset_client.post(
                "/api/v1/auth/accept-invitation",
                json={
                    "token": reset_invite_token,
                    "password": password,
                    "display_name": "Reset Member",
                },
            )
            assert reset_accept.status_code == 200, reset_accept.text
            reset_old_token = reset_accept.json()["access_token"]
            reset_old_headers = _headers(reset_old_token)
            reset_user_id = reset_accept.json()["principal"]["user_id"]
            assert reset_client.get(
                "/api/v1/projects", headers=reset_old_headers
            ).status_code == 200

            forgot = TestClient(app, raise_server_exceptions=False).post(
                "/api/v1/auth/forgot-password",
                json={"email": reset_email},
            )
            assert forgot.status_code == 200, forgot.text
            reset_action_url = forgot.json()["action_url"]
            assert reset_action_url, forgot.text
            reset_action_token = _token_from_url(reset_action_url)
            reset_done = TestClient(app, raise_server_exceptions=False).post(
                "/api/v1/auth/reset-password",
                json={"token": reset_action_token, "password": new_password},
            )
            assert reset_done.status_code == 200, reset_done.text
            assert _tenant_token_version(reset_user_id) == 1

            reset_old_call = reset_client.get(
                "/api/v1/projects", headers=reset_old_headers
            )
            assert reset_old_call.status_code == 401, reset_old_call.text
            reset_refresh = reset_client.post("/api/v1/auth/refresh")
            assert reset_refresh.status_code == 401, reset_refresh.text
            login_old = TestClient(app, raise_server_exceptions=False).post(
                "/api/v1/auth/login",
                json={"email": reset_email, "password": password},
            )
            assert login_old.status_code == 401, login_old.text
            login_new = TestClient(app, raise_server_exceptions=False).post(
                "/api/v1/auth/login",
                json={"email": reset_email, "password": new_password},
            )
            assert login_new.status_code == 200, login_new.text
            assert login_new.json()["principal"]["role"] == "responder"
            print("password  -> old JWT/refresh 401; new password login works")

            # --- Refresh token rotation invalidates the old token ----------
            rotate_client = TestClient(app, raise_server_exceptions=False)
            login = rotate_client.post(
                "/api/v1/auth/login",
                json={"email": owner_email, "password": password},
            )
            assert login.status_code == 200, login.text
            old_refresh_raw = _refresh_cookie_value(rotate_client)
            assert old_refresh_raw, "missing refresh cookie after login"
            old_hash = hashlib.sha256(old_refresh_raw.encode()).hexdigest()
            with SessionLocal() as session:
                old_row = session.execute(
                    select(RefreshToken).where(RefreshToken.token_hash == old_hash)
                ).scalar_one()
                old_token_id = old_row.token_id
                assert old_row.revoked_at is None

            rotated = rotate_client.post("/api/v1/auth/refresh")
            assert rotated.status_code == 200, rotated.text
            new_refresh_raw = _refresh_cookie_value(rotate_client)
            assert new_refresh_raw and new_refresh_raw != old_refresh_raw
            new_hash = hashlib.sha256(new_refresh_raw.encode()).hexdigest()
            with SessionLocal() as session:
                old_row = session.get(RefreshToken, old_token_id)
                assert old_row is not None and old_row.revoked_at is not None
                new_row = session.execute(
                    select(RefreshToken).where(RefreshToken.token_hash == new_hash)
                ).scalar_one()
                assert new_row.revoked_at is None

            replay_client = TestClient(app, raise_server_exceptions=False)
            replay = replay_client.post(
                "/api/v1/auth/refresh",
                headers={
                    "Cookie": f"{settings.auth_cookie_name}={old_refresh_raw}"
                },
            )
            assert replay.status_code == 401, replay.text
            print("rotation  -> old refresh token revoked in DB and replay rejected")

            # --- Expired/old revoked refresh tokens are purged -------------
            now = datetime.now(timezone.utc)
            expired_hash = hashlib.sha256(f"expired-{suffix}".encode()).hexdigest()
            stale_revoked_hash = hashlib.sha256(
                f"stale-revoked-{suffix}".encode()
            ).hexdigest()
            with SessionLocal() as session:
                session.add_all(
                    [
                        RefreshToken(
                            user_id=uuid.UUID(owner_user_id),
                            tenant_id=tenant_id,
                            token_hash=expired_hash,
                            expires_at=now - timedelta(days=1),
                        ),
                        RefreshToken(
                            user_id=uuid.UUID(owner_user_id),
                            tenant_id=tenant_id,
                            token_hash=stale_revoked_hash,
                            expires_at=now + timedelta(days=10),
                            revoked_at=now - timedelta(days=2),
                        ),
                    ]
                )
                session.commit()
                purged = purge_expired_refresh_tokens(session, now=now)
                assert purged >= 2
                remaining = session.execute(
                    select(RefreshToken).where(
                        RefreshToken.token_hash.in_(
                            [expired_hash, stale_revoked_hash]
                        )
                    )
                ).scalars().all()
                assert remaining == []
            print("cleanup   -> expired and stale-revoked refresh tokens purged")

            # --- Workspace deletion invalidates active workspace JWT ------
            created_workspace = owner_client.post(
                "/api/v1/workspaces",
                headers=owner_headers,
                json={"name": f"Session Workspace {suffix}"},
            )
            assert created_workspace.status_code == 201, created_workspace.text
            workspace = created_workspace.json()
            tenant_ids.append(workspace["tenant_id"])
            switched = owner_client.post(
                "/api/v1/auth/switch-tenant",
                headers=owner_headers,
                json={"tenant_id": workspace["tenant_id"]},
            )
            assert switched.status_code == 200, switched.text
            workspace_token = switched.json()["access_token"]
            workspace_headers = _headers(workspace_token)
            assert owner_client.get(
                "/api/v1/projects", headers=workspace_headers
            ).status_code == 200

            deleted = owner_client.request(
                "DELETE",
                "/api/v1/workspace",
                headers=workspace_headers,
                json={"confirmation": workspace["slug"]},
            )
            assert deleted.status_code == 200, deleted.text
            assert _tenant_token_version(owner_user_id) == 1

            deleted_call = owner_client.get(
                "/api/v1/projects", headers=workspace_headers
            )
            assert deleted_call.status_code == 401, deleted_call.text
            deleted_me = owner_client.get(
                "/api/v1/auth/me", headers=workspace_headers
            )
            assert deleted_me.status_code == 401, deleted_me.text
            deleted_refresh = owner_client.post("/api/v1/auth/refresh")
            assert deleted_refresh.status_code == 401, deleted_refresh.text
            print("delete WS -> workspace JWT 401 and refresh session revoked")

        print(
            "[ok] session revocation checks passed "
            "(token_version, role demotion, member removal, password reset, "
            "workspace deletion, atomic refresh rotation)"
        )
    finally:
        settings.auth_dev_mode = old_dev_mode
        _cleanup(tenant_ids, all_emails)
        with SessionLocal() as session:
            for tenant_id in tenant_ids:
                remaining = session.execute(
                    select(func.count())
                    .select_from(Tenant)
                    .where(Tenant.tenant_id == tenant_id)
                ).scalar_one()
                assert remaining == 0


if __name__ == "__main__":
    main()
