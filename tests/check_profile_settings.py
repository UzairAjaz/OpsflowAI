from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import make_url

from api.auth import create_access_token
from api.main import app
from api.schemas.profile import UserProfileUpdate
from api.services.auth import hash_password
from app.config import settings
from db.models import (
    AuditLog,
    Membership,
    PasswordResetToken,
    RefreshToken,
    RepositoryMapping,
    Tenant,
    TenantSetting,
    User,
)
from db.session import SessionLocal


def _cleanup_tenant(tenant_id: str) -> None:
    with SessionLocal() as session:
        session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
        session.execute(delete(RefreshToken).where(RefreshToken.tenant_id == tenant_id))
        session.execute(delete(TenantSetting).where(TenantSetting.tenant_id == tenant_id))
        session.execute(delete(RepositoryMapping).where(RepositoryMapping.tenant_id == tenant_id))
        user_ids = [
            row[0]
            for row in session.execute(
                select(Membership.user_id).where(Membership.tenant_id == tenant_id)
            ).all()
        ]
        session.execute(delete(Membership).where(Membership.tenant_id == tenant_id))
        if user_ids:
            session.execute(
                delete(PasswordResetToken).where(PasswordResetToken.user_id.in_(user_ids))
            )
            session.execute(delete(User).where(User.user_id.in_(user_ids)))
        session.execute(delete(Tenant).where(Tenant.tenant_id == tenant_id))
        session.commit()


def _token_for(user: User, *, role: str = "owner", tenant_id: str | None = None) -> str:
    return create_access_token(
        tenant_id=tenant_id or user.tenant_id,
        subject=user.email,
        role=role,  # type: ignore[arg-type]
        user_id=user.user_id,
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        token_version=int(user.token_version or 0),
    )


def check_validation() -> None:
    cleaned = UserProfileUpdate(display_name="  Ada   Lovelace  ")
    assert cleaned.display_name == "Ada Lovelace"
    assert "avatar_url" not in cleaned.model_fields_set

    avatar = UserProfileUpdate(avatar_url="  https://example.com/avatar.png?size=128  ")
    assert avatar.avatar_url == "https://example.com/avatar.png?size=128"
    assert avatar.display_name is None
    assert UserProfileUpdate(avatar_url="").avatar_url is None
    assert UserProfileUpdate(avatar_url=None).avatar_url is None
    assert UserProfileUpdate(avatar_url="").model_fields_set == {"avatar_url"}

    invalid_display_names = [
        "",
        "   ",
        "a" * 129,
        "bad\x00name",
        "bad\nname",
        "<script>alert(1)</script>",
        None,
    ]
    for value in invalid_display_names:
        try:
            UserProfileUpdate(display_name=value)
        except ValidationError:
            pass
        else:
            raise AssertionError(f"display_name accepted invalid value: {value!r}")

    invalid_avatar_urls = [
        "http://example.com/a.png",
        "javascript:alert(1)",
        "data:image/png;base64,abc",
        "file:///etc/passwd",
        "ftp://example.com/a.png",
        "https://user:pass@example.com/a.png",
        "https://example.com/a b.png",
        "https://example.com/" + "a" * 600,
        "not-a-url",
        "https://",
        "https://example.com/a.png\x00",
    ]
    for value in invalid_avatar_urls:
        try:
            UserProfileUpdate(avatar_url=value)
        except ValidationError:
            pass
        else:
            raise AssertionError(f"avatar_url accepted invalid value: {value!r}")

    # Role/email/password/identity fields cannot be self-updated.
    forbidden_fields = [
        {"role": "admin"},
        {"email": "new@example.com"},
        {"password": "new-password-123"},
        {"tenant_id": "other"},
        {"user_id": str(uuid.uuid4())},
        {"is_platform_admin": True},
        {"token_version": 99},
        {"display_name": "Valid", "unknown": "field"},
    ]
    for payload in forbidden_fields:
        try:
            UserProfileUpdate.model_validate(payload)
        except ValidationError:
            pass
        else:
            raise AssertionError(f"profile update accepted forbidden payload: {payload}")

    try:
        UserProfileUpdate.model_validate({})
    except ValidationError:
        pass
    else:
        raise AssertionError("empty profile update should be rejected")
    print("schema    -> name/avatar validation + forbidden fields rejected OK")


def check_api_flow_rbac_and_isolation() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_id = f"profile-test-{suffix}"
    other_tenant = f"profile-other-{suffix}"
    password_hash = hash_password("profile-password-123")
    user_a_id = uuid.uuid4()
    user_b_id = uuid.uuid4()
    other_user_id = uuid.uuid4()
    email_a = f"profile-a-{suffix}@example.com"
    email_b = f"profile-b-{suffix}@example.com"
    other_email = f"profile-other-{suffix}@example.com"
    now = datetime.now(timezone.utc)

    with SessionLocal() as session:
        session.add_all(
            [
                Tenant(tenant_id=tenant_id, name=f"Profile {suffix}", slug=tenant_id),
                Tenant(tenant_id=other_tenant, name=f"Profile Other {suffix}", slug=other_tenant),
            ]
        )
        session.flush()
        session.add_all(
            [
                User(
                    user_id=user_a_id,
                    tenant_id=tenant_id,
                    email=email_a,
                    password_hash=password_hash,
                    display_name="Ada Lovelace",
                    role="owner",
                    is_active=True,
                    email_verified_at=now,
                    token_version=3,
                ),
                User(
                    user_id=user_b_id,
                    tenant_id=tenant_id,
                    email=email_b,
                    password_hash=password_hash,
                    display_name="Grace Hopper",
                    role="viewer",
                    is_active=True,
                    email_verified_at=now,
                    token_version=0,
                ),
                User(
                    user_id=other_user_id,
                    tenant_id=other_tenant,
                    email=other_email,
                    password_hash=password_hash,
                    display_name="Other Tenant User",
                    role="owner",
                    is_active=True,
                    email_verified_at=now,
                    token_version=0,
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                Membership(user_id=user_a_id, tenant_id=tenant_id, role="owner", status="active"),
                Membership(user_id=user_b_id, tenant_id=tenant_id, role="viewer", status="active"),
                Membership(
                    user_id=other_user_id,
                    tenant_id=other_tenant,
                    role="owner",
                    status="active",
                ),
            ]
        )
        session.commit()
        user_a = session.get(User, user_a_id)
        user_b = session.get(User, user_b_id)
        other_user = session.get(User, other_user_id)
        token_a = _token_for(user_a, role="owner")
        token_b = _token_for(user_b, role="viewer")
        token_other = _token_for(other_user, role="owner", tenant_id=other_tenant)
        original_hash_a = user_a.password_hash
        original_token_version_a = user_a.token_version

    client = TestClient(app, raise_server_exceptions=False)
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}
    headers_other = {"Authorization": f"Bearer {token_other}"}

    originals = (settings.auth_dev_mode, settings.profile_update_rate_limit_per_minute)
    try:
        profile = client.get("/api/v1/users/me", headers=headers_a)
        assert profile.status_code == 200, profile.text
        body = profile.json()
        assert body["user_id"] == str(user_a_id)
        assert body["email"] == email_a
        assert body["display_name"] == "Ada Lovelace"
        assert body["avatar_url"] is None
        assert body["role"] == "owner"
        assert body["tenant_id"] == tenant_id
        assert len(body["memberships"]) == 1

        updated = client.patch(
            "/api/v1/users/me",
            headers=headers_a,
            json={
                "display_name": "  Ada   King  ",
                "avatar_url": "https://example.com/avatars/ada.png",
            },
        )
        assert updated.status_code == 200, updated.text
        updated_body = updated.json()
        assert updated_body["display_name"] == "Ada King"
        assert updated_body["avatar_url"] == "https://example.com/avatars/ada.png"
        assert updated_body["role"] == "owner"
        assert updated_body["email"] == email_a

        # /auth/me and existing token see the fresh profile; no session revocation.
        me = client.get("/api/v1/auth/me", headers=headers_a)
        assert me.status_code == 200, me.text
        assert me.json()["display_name"] == "Ada King"
        assert me.json()["avatar_url"] == "https://example.com/avatars/ada.png"

        with SessionLocal() as session:
            stored = session.get(User, user_a_id)
            assert stored.display_name == "Ada King"
            assert stored.avatar_url == "https://example.com/avatars/ada.png"
            assert stored.email == email_a
            assert stored.password_hash == original_hash_a
            assert stored.role == "owner"
            assert stored.token_version == original_token_version_a
            membership = session.execute(
                select(Membership).where(Membership.user_id == user_a_id)
            ).scalar_one()
            assert membership.role == "owner"
            audit = session.execute(
                select(AuditLog).where(
                    AuditLog.tenant_id == tenant_id,
                    AuditLog.action == "profile.updated",
                )
            ).scalar_one_or_none()
            assert audit is not None
            assert set(audit.details.get("fields", [])) == {"display_name", "avatar_url"}
            other = session.get(User, user_b_id)
            assert other.display_name == "Grace Hopper"
            assert other.avatar_url is None

        # Clearing avatar via null, preserving display name; updating name only preserves avatar.
        cleared = client.patch(
            "/api/v1/users/me", headers=headers_a, json={"avatar_url": None}
        )
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["avatar_url"] is None
        assert cleared.json()["display_name"] == "Ada King"

        set_avatar = client.patch(
            "/api/v1/users/me",
            headers=headers_a,
            json={"avatar_url": "https://example.com/avatars/ada2.png"},
        )
        assert set_avatar.status_code == 200
        name_only = client.patch(
            "/api/v1/users/me", headers=headers_a, json={"display_name": "Ada Byron"}
        )
        assert name_only.status_code == 200, name_only.text
        assert name_only.json()["display_name"] == "Ada Byron"
        assert name_only.json()["avatar_url"] == "https://example.com/avatars/ada2.png"

        # Empty body and forbidden fields rejected without mutating the user.
        assert client.patch("/api/v1/users/me", headers=headers_a, json={}).status_code == 422
        for payload in forbidden_fields_payloads():
            response = client.patch(
                "/api/v1/users/me", headers=headers_a, json=payload
            )
            assert response.status_code == 422, (payload, response.text)
        with SessionLocal() as session:
            stored = session.get(User, user_a_id)
            assert stored.display_name == "Ada Byron"
            assert stored.role == "owner"
            assert stored.email == email_a
            assert stored.password_hash == original_hash_a
            assert stored.is_platform_admin is False
        print("profile   -> GET/PATCH, persistence, audit, token continuity, forbidden fields OK")

        # Viewer can edit their own profile; other users/tenants remain untouched.
        viewer = client.patch(
            "/api/v1/users/me",
            headers=headers_b,
            json={"display_name": "Grace B. Hopper", "avatar_url": "https://example.com/grace.png"},
        )
        assert viewer.status_code == 200, viewer.text
        assert viewer.json()["role"] == "viewer"
        assert viewer.json()["display_name"] == "Grace B. Hopper"
        other_profile = client.get("/api/v1/users/me", headers=headers_other)
        assert other_profile.status_code == 200
        assert other_profile.json()["display_name"] == "Other Tenant User"
        assert other_profile.json()["avatar_url"] is None
        with SessionLocal() as session:
            stored_a = session.get(User, user_a_id)
            stored_other = session.get(User, other_user_id)
            assert stored_a.display_name == "Ada Byron"
            assert stored_other.display_name == "Other Tenant User"
            assert stored_other.avatar_url is None
        print("rbac/idor -> all roles edit own profile; other users/tenants untouched")

        # Dev principal without a user record cannot access profile mutations.
        settings.auth_dev_mode = True
        dev_get = client.get("/api/v1/users/me")
        assert dev_get.status_code == 400, dev_get.text
        dev_patch = client.patch("/api/v1/users/me", json={"display_name": "Dev"})
        assert dev_patch.status_code == 400, dev_patch.text
        settings.auth_dev_mode = False
        assert client.get("/api/v1/users/me").status_code == 401
        print("auth      -> dev/API-key sessions rejected; unauthenticated 401")

        # Rate limit.
        settings.profile_update_rate_limit_per_minute = 1
        from api.services.profile import reset_profile_rate_limiter

        reset_profile_rate_limiter()
        first = client.patch(
            "/api/v1/users/me", headers=headers_a, json={"display_name": "Ada Rate One"}
        )
        assert first.status_code == 200, first.text
        second = client.patch(
            "/api/v1/users/me", headers=headers_a, json={"display_name": "Ada Rate Two"}
        )
        assert second.status_code == 429, second.text
        reset_profile_rate_limiter()
        print("rate      -> per-user profile update rate limit enforced")
    finally:
        settings.auth_dev_mode, settings.profile_update_rate_limit_per_minute = originals
        from api.services.profile import reset_profile_rate_limiter

        reset_profile_rate_limiter()
        _cleanup_tenant(tenant_id)
        _cleanup_tenant(other_tenant)


def forbidden_fields_payloads() -> list[dict]:
    return [
        {"role": "admin"},
        {"email": "attacker@example.com"},
        {"password": "new-password-123"},
        {"tenant_id": "other"},
        {"user_id": str(uuid.uuid4())},
        {"is_platform_admin": True},
        {"token_version": 99},
    ]


def check_rls_users_avatar() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_a = f"profile-rls-a-{suffix}"
    tenant_b = f"profile-rls-b-{suffix}"
    user_a = uuid.uuid4()
    user_b = uuid.uuid4()
    with SessionLocal() as session:
        session.add_all(
            [
                Tenant(tenant_id=tenant_a, name=f"RLS A {suffix}", slug=tenant_a),
                Tenant(tenant_id=tenant_b, name=f"RLS B {suffix}", slug=tenant_b),
            ]
        )
        session.flush()
        session.add_all(
            [
                User(
                    user_id=user_a,
                    tenant_id=tenant_a,
                    email=f"profile-rls-a-{suffix}@example.com",
                    password_hash="hash",
                    display_name="RLS A",
                    avatar_url="https://example.com/a.png",
                ),
                User(
                    user_id=user_b,
                    tenant_id=tenant_b,
                    email=f"profile-rls-b-{suffix}@example.com",
                    password_hash="hash",
                    display_name="RLS B",
                    avatar_url="https://example.com/b.png",
                ),
            ]
        )
        session.commit()
    url = make_url(settings.database_url).set(
        username="opsflow_app_user",
        password="opsflow_app_user",
    )
    engine = create_engine(url, future=True)
    try:
        with engine.connect() as connection:
            with connection.begin():
                count = connection.execute(
                    text("SELECT count(*) FROM users WHERE tenant_id IN (:a, :b)"),
                    {"a": tenant_a, "b": tenant_b},
                ).scalar_one()
                assert count == 0, "users leaked without tenant context"
            with connection.begin():
                connection.execute(
                    text("SELECT set_config('app.current_tenant_id', :tenant, true)"),
                    {"tenant": tenant_a},
                )
                own = connection.execute(
                    text(
                        "SELECT count(*) FROM users WHERE tenant_id = :a "
                        "AND avatar_url = 'https://example.com/a.png'"
                    ),
                    {"a": tenant_a},
                ).scalar_one()
                assert own >= 1
                leaked = connection.execute(
                    text("SELECT count(*) FROM users WHERE tenant_id = :b"),
                    {"b": tenant_b},
                ).scalar_one()
                assert leaked == 0
                updated = connection.execute(
                    text("UPDATE users SET display_name = 'tampered' WHERE tenant_id = :b"),
                    {"b": tenant_b},
                )
                assert updated.rowcount == 0
    finally:
        engine.dispose()
        _cleanup_tenant(tenant_a)
        _cleanup_tenant(tenant_b)
    print("rls       -> users.avatar_url readable/updatable only within tenant under app role")


def main() -> None:
    check_validation()
    check_api_flow_rbac_and_isolation()
    check_rls_users_avatar()
    print("profile settings checks passed")


if __name__ == "__main__":
    main()
