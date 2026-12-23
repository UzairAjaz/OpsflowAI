from __future__ import annotations

import io
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import make_url

from api.auth import create_access_token
from api.main import app
from api.services.auth import hash_password, verify_password
from api.services.avatar_storage import (
    AvatarValidationError,
    process_avatar_image,
    verify_signed_avatar,
)
from api.services.profile import reset_profile_rate_limiter
from app.config import settings
from db.models import (
    AuditLog,
    EmailVerificationToken,
    Membership,
    PasswordResetToken,
    RefreshToken,
    RepositoryMapping,
    Tenant,
    TenantSetting,
    User,
)
from db.session import SessionLocal
from db.tenant_context import set_tenant_context


def _image_bytes(width: int = 64, height: int = 64, *, fmt: str = "PNG") -> bytes:
    image = Image.new("RGB", (width, height), color=(30, 120, 200))
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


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
            session.execute(
                delete(EmailVerificationToken).where(EmailVerificationToken.user_id.in_(user_ids))
            )
            session.execute(delete(User).where(User.user_id.in_(user_ids)))
        session.execute(delete(Tenant).where(Tenant.tenant_id == tenant_id))
        session.commit()


def _create_user(
    session,
    *,
    tenant_id: str,
    email: str,
    password: str = "phase2-password-1234",
    role: str = "owner",
    display_name: str = "Phase Two User",
) -> User:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        session.add(Tenant(tenant_id=tenant_id, name=f"Tenant {tenant_id}", slug=tenant_id))
        session.flush()
    user = User(
        tenant_id=tenant_id,
        email=email,
        password_hash=hash_password(password),
        display_name=display_name,
        role=role,
        is_active=True,
        email_verified_at=datetime.now(timezone.utc),
        token_version=0,
    )
    session.add(user)
    session.flush()
    session.add(Membership(user_id=user.user_id, tenant_id=tenant_id, role=role, status="active"))
    session.commit()
    session.refresh(user)
    return user


def _token(user: User, *, role: str | None = None) -> str:
    membership = None
    with SessionLocal() as session:
        membership = session.execute(
            select(Membership).where(Membership.user_id == user.user_id)
        ).scalar_one()
    return create_access_token(
        tenant_id=user.tenant_id,
        subject=user.email,
        role=(role or membership.role),  # type: ignore[arg-type]
        user_id=user.user_id,
        email=user.email,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        token_version=int(user.token_version or 0),
    )


def check_avatar_processing_units() -> None:
    originals = (
        settings.avatar_storage_backend,
        settings.avatar_upload_dir,
        settings.avatar_max_upload_bytes,
        settings.avatar_max_dimension,
        settings.avatar_thumbnail_size,
    )
    with tempfile.TemporaryDirectory(prefix="opsflow-avatar-unit-") as tmp:
        settings.avatar_storage_backend = "local"
        settings.avatar_upload_dir = tmp
        settings.avatar_max_dimension = 2048
        settings.avatar_thumbnail_size = 128
        try:
            processed, mime = process_avatar_image(_image_bytes(400, 200), "image/png")
            assert mime == "image/png"
            with Image.open(io.BytesIO(processed)) as image:
                assert image.format == "PNG"
                assert max(image.size) <= 128, image.size
            jpeg_processed, _ = process_avatar_image(_image_bytes(64, 64, fmt="JPEG"), "image/jpeg")
            with Image.open(io.BytesIO(jpeg_processed)) as image:
                assert image.format == "PNG"
            with Image.open(io.BytesIO(processed)) as image:
                assert image.getexif() == {}

            settings.avatar_max_upload_bytes = 1024
            for data, ctype in (
                (b"", "image/png"),
                (b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "image/svg+xml"),
                (b"not an image", "image/png"),
                (b"x" * 2048, "image/png"),
            ):
                try:
                    process_avatar_image(data, ctype)
                except AvatarValidationError:
                    pass
                else:
                    raise AssertionError(f"invalid avatar accepted: ctype={ctype} len={len(data)}")
            settings.avatar_max_upload_bytes = 5_000_000
            settings.avatar_max_dimension = 100
            try:
                process_avatar_image(_image_bytes(200, 50), "image/png")
            except AvatarValidationError:
                pass
            else:
                raise AssertionError("oversized dimensions should fail validation")
        finally:
            (
                settings.avatar_storage_backend,
                settings.avatar_upload_dir,
                settings.avatar_max_upload_bytes,
                settings.avatar_max_dimension,
                settings.avatar_thumbnail_size,
            ) = originals
    assert verify_signed_avatar("../escape.png", expires=9999999999, signature="x") is False
    assert verify_signed_avatar("tenant/user.png", expires=1, signature="x") is False
    print("avatar    -> image validation, resize/EXIF strip, signature guards OK")


def check_avatar_upload_and_storage() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_id = f"avatar-qa-{suffix}"
    originals = (
        settings.avatar_storage_backend,
        settings.avatar_upload_dir,
        settings.avatar_max_upload_bytes,
        settings.avatar_max_dimension,
        settings.avatar_signed_url_ttl_seconds,
    )
    with tempfile.TemporaryDirectory(prefix="opsflow-avatar-api-") as tmp:
        settings.avatar_storage_backend = "local"
        settings.avatar_upload_dir = tmp
        settings.avatar_max_upload_bytes = 1_048_576
        settings.avatar_max_dimension = 2048
        settings.avatar_signed_url_ttl_seconds = 3600
        reset_profile_rate_limiter()
        with SessionLocal() as session:
            user = _create_user(
                session,
                tenant_id=tenant_id,
                email=f"avatar-{suffix}@example.com",
                display_name="Avatar User",
            )
            user_id = user.user_id
            token = _token(user)
        headers = {"Authorization": f"Bearer {token}"}
        client = TestClient(app, raise_server_exceptions=False)
        try:
            uploaded = client.post(
                "/api/v1/users/me/avatar",
                headers={**headers, "Content-Type": "image/png"},
                content=_image_bytes(400, 200),
            )
            assert uploaded.status_code == 200, uploaded.text
            body = uploaded.json()
            assert body["avatar_source"] == "upload"
            avatar_url = body["avatar_url"]
            assert avatar_url.startswith("/api/v1/users/avatars/")
            parsed = urlsplit(avatar_url)
            key = parsed.path.split("/api/v1/users/avatars/", 1)[1]
            query = parse_qs(parsed.query)
            assert "expires" in query and "signature" in query
            stored_file = Path(tmp) / key
            assert stored_file.is_file()

            image_response = client.get(parsed.path + "?" + parsed.query)
            assert image_response.status_code == 200, image_response.text
            assert image_response.headers["content-type"].startswith("image/png")
            with Image.open(io.BytesIO(image_response.content)) as image:
                assert max(image.size) <= settings.avatar_thumbnail_size
                assert image.format == "PNG"

            tampered = client.get(parsed.path + "?expires=" + query["expires"][0] + "&signature=deadbeef")
            assert tampered.status_code == 403
            expired = client.get(parsed.path + "?expires=1&signature=bad")
            assert expired.status_code == 403

            with SessionLocal() as session:
                row = session.get(User, user_id)
                first_key = row.avatar_storage_key
                assert first_key == key
                assert row.avatar_url is None

            # Auth Principal (/auth/me) resolves uploaded avatars to signed URLs too.
            me = client.get("/api/v1/auth/me", headers=headers)
            assert me.status_code == 200, me.text
            me_avatar = me.json()["avatar_url"]
            assert me_avatar and me_avatar.startswith("/api/v1/users/avatars/")
            assert key in me_avatar

            # Uploading a replacement removes the old stored object.
            replaced = client.post(
                "/api/v1/users/me/avatar",
                headers={**headers, "Content-Type": "image/png"},
                content=_image_bytes(80, 80),
            )
            assert replaced.status_code == 200, replaced.text
            new_key = replaced.json()["avatar_url"].split("/api/v1/users/avatars/", 1)[1].split("?", 1)[0]
            assert new_key != first_key
            assert not (Path(tmp) / first_key).exists()
            assert (Path(tmp) / new_key).is_file()

            # Setting an external URL replaces the uploaded storage.
            patched = client.patch(
                "/api/v1/users/me",
                headers=headers,
                json={"avatar_url": "https://example.com/avatar.png"},
            )
            assert patched.status_code == 200, patched.text
            assert patched.json()["avatar_source"] == "url"
            assert patched.json()["avatar_url"] == "https://example.com/avatar.png"
            assert not (Path(tmp) / new_key).exists()
            with SessionLocal() as session:
                row = session.get(User, user_id)
                assert row.avatar_storage_key is None

            # Upload again and remove via DELETE.
            reuploaded = client.post(
                "/api/v1/users/me/avatar",
                headers={**headers, "Content-Type": "image/png"},
                content=_image_bytes(48, 48),
            )
            assert reuploaded.status_code == 200
            reuploaded_key = reuploaded.json()["avatar_url"].split("/api/v1/users/avatars/", 1)[1].split("?", 1)[0]
            removed = client.delete("/api/v1/users/me/avatar", headers=headers)
            assert removed.status_code == 200, removed.text
            assert removed.json()["avatar_source"] == "initials"
            assert removed.json()["avatar_url"] is None
            assert not (Path(tmp) / reuploaded_key).exists()

            # Invalid uploads fail without changing the profile.
            invalid_cases = [
                (b"not an image", "image/png", 422),
                (b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "image/svg+xml", 422),
                (b"x" * 1_100_000, "image/png", 422),
            ]
            for payload, content_type, expected in invalid_cases:
                response = client.post(
                    "/api/v1/users/me/avatar",
                    headers={**headers, "Content-Type": content_type},
                    content=payload,
                )
                assert response.status_code == expected, (content_type, response.status_code, response.text)
            with SessionLocal() as session:
                row = session.get(User, user_id)
                assert row.avatar_storage_key is None
                actions = {
                    item.action
                    for item in session.execute(
                        select(AuditLog).where(AuditLog.tenant_id == tenant_id)
                    )
                    .scalars()
                    .all()
                }
                assert "profile.avatar_uploaded" in actions
                assert "profile.avatar_removed" in actions
            print("upload    -> local storage, resize, signed URL, replace/remove, validation OK")
        finally:
            reset_profile_rate_limiter()
            _cleanup_tenant(tenant_id)
            (
                settings.avatar_storage_backend,
                settings.avatar_upload_dir,
                settings.avatar_max_upload_bytes,
                settings.avatar_max_dimension,
                settings.avatar_signed_url_ttl_seconds,
            ) = originals


def check_email_change_flow() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_id = f"email-qa-{suffix}"
    other_tenant = f"email-qa-other-{suffix}"
    originals = (settings.environment, settings.email_change_ttl_hours, settings.auth_dev_mode)
    settings.environment = "local"
    settings.auth_dev_mode = False
    reset_profile_rate_limiter()
    with SessionLocal() as session:
        user = _create_user(
            session,
            tenant_id=tenant_id,
            email=f"email-a-{suffix}@example.com",
            display_name="Email User",
        )
        other_user = _create_user(
            session,
            tenant_id=other_tenant,
            email=f"email-b-{suffix}@example.com",
            display_name="Other User",
        )
        user_id = user.user_id
        old_email = user.email
        token = _token(user)
        # Seed an existing refresh token that must be revoked on verification.
        with SessionLocal() as token_session:
            token_session.add(
                RefreshToken(
                    user_id=user_id,
                    tenant_id=tenant_id,
                    token_hash=f"hash-{uuid.uuid4().hex}",
                    expires_at=datetime.now(timezone.utc) + timedelta(days=1),
                )
            )
            token_session.commit()
    headers = {"Authorization": f"Bearer {token}"}
    client = TestClient(app, raise_server_exceptions=False)
    try:
        with patch("api.services.profile.send_email", return_value=(True, "sent")) as fake_send:
            wrong_password = client.post(
                "/api/v1/users/me/email",
                headers=headers,
                json={"new_email": f"new-{suffix}@example.com", "current_password": "wrong-password"},
            )
            assert wrong_password.status_code == 400, wrong_password.text
            same_email = client.post(
                "/api/v1/users/me/email",
                headers=headers,
                json={"new_email": old_email, "current_password": "phase2-password-1234"},
            )
            assert same_email.status_code == 422, same_email.text
            conflict_email = client.post(
                "/api/v1/users/me/email",
                headers=headers,
                json={
                    "new_email": other_user.email,
                    "current_password": "phase2-password-1234",
                },
            )
            assert conflict_email.status_code == 409, conflict_email.text
            extra_field = client.post(
                "/api/v1/users/me/email",
                headers=headers,
                json={
                    "new_email": f"new-{suffix}@example.com",
                    "current_password": "phase2-password-1234",
                    "role": "admin",
                },
            )
            assert extra_field.status_code == 422, extra_field.text

            new_email = f"New-{suffix}@Example.com"
            requested = client.post(
                "/api/v1/users/me/email",
                headers=headers,
                json={"new_email": new_email, "current_password": "phase2-password-1234"},
            )
            assert requested.status_code == 200, requested.text
            req_body = requested.json()
            normalized_new = new_email.lower()
            assert req_body["pending_email"] == normalized_new
            assert req_body["action_url"], req_body
            assert fake_send.call_count >= 1
            first_call_to = fake_send.call_args_list[0].kwargs["to"]
            assert first_call_to == normalized_new

            profile = client.get("/api/v1/users/me", headers=headers)
            assert profile.status_code == 200
            assert profile.json()["pending_email"] == normalized_new
            assert profile.json()["pending_email_requested_at"] is not None

            token_value = parse_qs(urlsplit(req_body["action_url"]).query)["token"][0]
            verified = client.post(
                "/api/v1/auth/verify-email-change",
                json={"token": token_value},
            )
            assert verified.status_code == 200, verified.text
            assert normalized_new in verified.json()["detail"]

            with SessionLocal() as session:
                row = session.get(User, user_id)
                assert row.email == normalized_new
                assert row.pending_email is None
                assert row.pending_email_requested_at is None
                assert int(row.token_version or 0) == 1
                assert verify_password("phase2-password-1234", row.password_hash)
                refresh_rows = (
                    session.execute(
                        select(RefreshToken).where(RefreshToken.user_id == user_id)
                    )
                    .scalars()
                    .all()
                )
                assert refresh_rows and all(item.revoked_at is not None for item in refresh_rows)
                actions = {
                    item.action
                    for item in session.execute(
                        select(AuditLog).where(AuditLog.tenant_id == tenant_id)
                    )
                    .scalars()
                    .all()
                }
                assert "profile.email_change_requested" in actions
                assert "profile.email_changed" in actions

            # Old session token is invalid after email verification; login with new email works.
            assert client.get("/api/v1/users/me", headers=headers).status_code == 401
            old_login = client.post(
                "/api/v1/auth/login",
                json={"email": old_email, "password": "phase2-password-1234"},
            )
            assert old_login.status_code == 401
            new_login = client.post(
                "/api/v1/auth/login",
                json={"email": normalized_new, "password": "phase2-password-1234"},
            )
            assert new_login.status_code == 200, new_login.text
            new_token = new_login.json()["access_token"]
            new_headers = {"Authorization": f"Bearer {new_token}"}

            # Replay and tampered tokens are rejected.
            assert client.post(
                "/api/v1/auth/verify-email-change", json={"token": token_value}
            ).status_code == 400
            assert client.post(
                "/api/v1/auth/verify-email-change", json={"token": token_value + "x"}
            ).status_code == 400

            # Request, then cancel pending change.
            pending_target = f"pending-{suffix}@example.com"
            second = client.post(
                "/api/v1/users/me/email",
                headers=new_headers,
                json={"new_email": pending_target, "current_password": "phase2-password-1234"},
            )
            assert second.status_code == 200, second.text
            cancelled = client.delete("/api/v1/users/me/email", headers=new_headers)
            assert cancelled.status_code == 200, cancelled.text
            assert cancelled.json()["pending_email"] is None
            second_token = parse_qs(urlsplit(second.json()["action_url"]).query)["token"][0]
            assert client.post(
                "/api/v1/auth/verify-email-change", json={"token": second_token}
            ).status_code == 400
        print("email     -> verification token flow, revocation, replay/cancel/conflict guards OK")
    finally:
        reset_profile_rate_limiter()
        settings.environment, settings.email_change_ttl_hours, settings.auth_dev_mode = originals
        _cleanup_tenant(tenant_id)
        _cleanup_tenant(other_tenant)


def check_password_change_flow() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_id = f"pass-qa-{suffix}"
    originals = (settings.environment, settings.auth_dev_mode)
    settings.environment = "local"
    settings.auth_dev_mode = False
    reset_profile_rate_limiter()
    old_password = "phase2-password-1234"
    new_password = "brand-new-password-5678"
    with SessionLocal() as session:
        user = _create_user(
            session,
            tenant_id=tenant_id,
            email=f"pass-{suffix}@example.com",
            password=old_password,
            display_name="Password User",
        )
        user_id = user.user_id
        initial_token = _token(user)
    headers = {"Authorization": f"Bearer {initial_token}"}
    client = TestClient(app, raise_server_exceptions=False)
    try:
        wrong = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": "wrong-password", "new_password": new_password},
        )
        assert wrong.status_code == 400, wrong.text
        same = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": old_password, "new_password": old_password},
        )
        assert same.status_code == 422, same.text
        short = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": old_password, "new_password": "short"},
        )
        assert short.status_code == 422, short.text

        changed = client.post(
            "/api/v1/users/me/password",
            headers=headers,
            json={"current_password": old_password, "new_password": new_password},
        )
        assert changed.status_code == 200, changed.text
        body = changed.json()
        new_access = body["access_token"]
        assert new_access != initial_token
        assert body["principal"]["user_id"] == str(user_id)

        # Old access token is revoked; new one works.
        assert client.get("/api/v1/users/me", headers=headers).status_code == 401
        new_headers = {"Authorization": f"Bearer {new_access}"}
        assert client.get("/api/v1/users/me", headers=new_headers).status_code == 200

        with SessionLocal() as session:
            row = session.get(User, user_id)
            assert verify_password(new_password, row.password_hash)
            assert not verify_password(old_password, row.password_hash)
            assert int(row.token_version or 0) == 1
            refresh_rows = (
                session.execute(
                    select(RefreshToken).where(RefreshToken.user_id == user_id)
                )
                .scalars()
                .all()
            )
            active = [item for item in refresh_rows if item.revoked_at is None]
            assert len(active) == 1, active
            actions = {
                item.action
                for item in session.execute(
                    select(AuditLog).where(AuditLog.tenant_id == tenant_id)
                )
                .scalars()
                .all()
            }
            assert "profile.password_changed" in actions

        old_login = client.post(
            "/api/v1/auth/login",
            json={"email": f"pass-{suffix}@example.com", "password": old_password},
        )
        assert old_login.status_code == 401
        new_login = client.post(
            "/api/v1/auth/login",
            json={"email": f"pass-{suffix}@example.com", "password": new_password},
        )
        assert new_login.status_code == 200, new_login.text
        print("password  -> current-password check, policy, token_version bump, session rotation OK")
    finally:
        reset_profile_rate_limiter()
        settings.environment, settings.auth_dev_mode = originals
        _cleanup_tenant(tenant_id)


def check_rls_phase2_columns() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_a = f"phase2-rls-a-{suffix}"
    tenant_b = f"phase2-rls-b-{suffix}"
    with SessionLocal() as session:
        user_a = _create_user(
            session,
            tenant_id=tenant_a,
            email=f"phase2-rls-a-{suffix}@example.com",
        )
        user_b = _create_user(
            session,
            tenant_id=tenant_b,
            email=f"phase2-rls-b-{suffix}@example.com",
        )
        user_a.pending_email = f"pending-a-{suffix}@example.com"
        user_a.avatar_storage_key = f"{tenant_a}/a.png"
        session.commit()
    url = make_url(settings.database_url).set(
        username="opsflow_app_user",
        password="opsflow_app_user",
    )
    engine = create_engine(url, future=True)
    try:
        with engine.connect() as connection:
            with connection.begin():
                connection.execute(
                    text("SELECT set_config('app.current_tenant_id', :tenant, true)"),
                    {"tenant": tenant_a},
                )
                own = connection.execute(
                    text(
                        "SELECT count(*) FROM users WHERE tenant_id = :a "
                        "AND pending_email IS NOT NULL AND avatar_storage_key IS NOT NULL"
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
                    text("UPDATE users SET pending_email = 'tampered' WHERE tenant_id = :b"),
                    {"b": tenant_b},
                )
                assert updated.rowcount == 0
    finally:
        engine.dispose()
        _cleanup_tenant(tenant_a)
        _cleanup_tenant(tenant_b)
    print("rls       -> new profile columns remain tenant-isolated under app role")


def main() -> None:
    check_avatar_processing_units()
    check_avatar_upload_and_storage()
    check_email_change_flow()
    check_password_change_flow()
    check_rls_phase2_columns()
    print("profile phase2 checks passed")


if __name__ == "__main__":
    main()
