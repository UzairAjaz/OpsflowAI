from __future__ import annotations

import uuid
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from api.main import app
from app.config import settings
from db.models import (
    AuditLog,
    Incident,
    Invitation,
    Membership,
    PasswordResetToken,
    ProcessedAlert,
    RefreshToken,
    Tenant,
    User,
)
from db.session import SessionLocal


def _signup(client: TestClient, email: str, company: str, password: str) -> dict:
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": password,
            "display_name": "Team Tester",
            "company_name": company,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _token_from_url(url: str, key: str = "token") -> str:
    parsed = urlparse(url)
    values = parse_qs(parsed.query).get(key)
    assert values, url
    return values[0]


def main() -> None:
    suffix = uuid.uuid4().hex[:8]
    email_a = f"team-owner-{suffix}@example.com"
    email_b = f"team-other-{suffix}@example.com"
    invite_email = f"team-invite-{suffix}@example.com"
    password = "correct-horse-battery-staple"
    new_password = "another-correct-horse-battery"
    old_dev_mode = settings.auth_dev_mode
    settings.auth_dev_mode = False
    owner_client = TestClient(app, raise_server_exceptions=False)
    invited_client = TestClient(app, raise_server_exceptions=False)
    other_client = TestClient(app, raise_server_exceptions=False)
    tenant_ids: list[str] = []

    try:
        with patch(
            "api.services.auth.send_email",
            return_value=(True, "sent"),
        ):
            owner = _signup(owner_client, email_a, f"Team Owner {suffix}", password)
            other = _signup(other_client, email_b, f"Team Other {suffix}", password)
            tenant_ids.extend(
                [owner["principal"]["tenant_id"], other["principal"]["tenant_id"]]
            )
            owner_token = owner["access_token"]
            owner_headers = {"Authorization": f"Bearer {owner_token}"}
            owner_user_id = owner["principal"]["user_id"]
            other_token = other["access_token"]
            other_headers = {"Authorization": f"Bearer {other_token}"}

            invite = owner_client.post(
                "/api/v1/team/invitations",
                headers=owner_headers,
                json={"email": invite_email, "role": "responder"},
            )
            assert invite.status_code == 200, invite.text
            invite_data = invite.json()
            assert invite_data["invite_url"], invite_data
            invite_token = _token_from_url(invite_data["invite_url"])

            pending = owner_client.get(
                "/api/v1/team/invitations", headers=owner_headers
            )
            assert pending.status_code == 200, pending.text
            assert any(item["email"] == invite_email for item in pending.json())

            accepted = invited_client.post(
                "/api/v1/auth/accept-invitation",
                json={
                    "token": invite_token,
                    "password": password,
                    "display_name": "Invited Tester",
                },
            )
            assert accepted.status_code == 200, accepted.text
            invited_token = accepted.json()["access_token"]
            invited_user_id = accepted.json()["principal"]["user_id"]
            invited_headers = {"Authorization": f"Bearer {invited_token}"}

            members = owner_client.get("/api/v1/team/members", headers=owner_headers)
            assert members.status_code == 200, members.text
            invited_member = next(
                (item for item in members.json() if item["email"] == invite_email),
                None,
            )
            assert invited_member is not None
            assert invited_member["role"] == "responder"

            # Cross-tenant role changes must not find the member.
            cross = other_client.put(
                f"/api/v1/team/members/{invited_user_id}",
                headers=other_headers,
                json={"role": "admin"},
            )
            assert cross.status_code == 404, cross.text

            changed = owner_client.put(
                f"/api/v1/team/members/{invited_user_id}",
                headers=owner_headers,
                json={"role": "approver"},
            )
            assert changed.status_code == 200, changed.text
            assert changed.json()["role"] == "approver"

            demote_owner = owner_client.put(
                f"/api/v1/team/members/{owner_user_id}",
                headers=owner_headers,
                json={"role": "viewer"},
            )
            assert demote_owner.status_code == 409, demote_owner.text

            removed = owner_client.delete(
                f"/api/v1/team/members/{invited_user_id}",
                headers=owner_headers,
            )
            assert removed.status_code == 200, removed.text

            forgot = TestClient(app, raise_server_exceptions=False).post(
                "/api/v1/auth/forgot-password",
                json={"email": email_a},
            )
            assert forgot.status_code == 200, forgot.text
            reset_url = forgot.json()["action_url"]
            assert reset_url, forgot.text
            reset_token = _token_from_url(reset_url)
            reset = TestClient(app, raise_server_exceptions=False).post(
                "/api/v1/auth/reset-password",
                json={"token": reset_token, "password": new_password},
            )
            assert reset.status_code == 200, reset.text

            old_login = owner_client.post(
                "/api/v1/auth/login",
                json={"email": email_a, "password": password},
            )
            assert old_login.status_code == 401, old_login.text
            new_login = owner_client.post(
                "/api/v1/auth/login",
                json={"email": email_a, "password": new_password},
            )
            assert new_login.status_code == 200, new_login.text
            owner_token = new_login.json()["access_token"]
            owner_headers = {"Authorization": f"Bearer {owner_token}"}

            audit = owner_client.get("/api/v1/audit", headers=owner_headers)
            assert audit.status_code == 200, audit.text
            actions = {item["action"] for item in audit.json()}
            assert "team.invited" in actions

            export = owner_client.get(
                "/api/v1/workspace/export", headers=owner_headers
            )
            assert export.status_code == 200, export.text
            assert "secret_access_key" not in export.text
            assert export.json()["workspace"]["tenant_id"] == owner["principal"]["tenant_id"]

            wrong_delete = owner_client.request(
                "DELETE",
                "/api/v1/workspace",
                headers=owner_headers,
                json={"confirmation": "wrong"},
            )
            assert wrong_delete.status_code == 409, wrong_delete.text

            workspace = export.json()["workspace"]
            confirmed = owner_client.request(
                "DELETE",
                "/api/v1/workspace",
                headers=owner_headers,
                json={"confirmation": workspace["slug"]},
            )
            assert confirmed.status_code == 200, confirmed.text
            after_delete = owner_client.get(
                "/api/v1/auth/me", headers=owner_headers
            )
            assert after_delete.status_code in {401, 403}, after_delete.text

            print("[ok] team invitations, roles, password reset, audit, export, and workspace deletion checks passed")
    finally:
        settings.auth_dev_mode = old_dev_mode
        with SessionLocal() as session:
            for tenant_id in tenant_ids:
                session.execute(
                    delete(ProcessedAlert).where(
                        ProcessedAlert.tenant_id == tenant_id
                    )
                )
                session.execute(
                    delete(Incident).where(Incident.tenant_id == tenant_id)
                )
                session.execute(
                    delete(AuditLog).where(AuditLog.tenant_id == tenant_id)
                )
                session.execute(
                    delete(Invitation).where(Invitation.tenant_id == tenant_id)
                )
                session.execute(
                    delete(Membership).where(Membership.tenant_id == tenant_id)
                )
                session.execute(
                    delete(RefreshToken).where(
                        RefreshToken.tenant_id == tenant_id
                    )
                )
                tenant = session.get(Tenant, tenant_id)
                if tenant is not None:
                    session.delete(tenant)
            session.commit()
        with SessionLocal() as session:
            for email in (email_a, email_b, invite_email):
                user = session.execute(
                    select(User).where(User.email == email)
                ).scalar_one_or_none()
                if user is not None:
                    session.execute(
                        delete(PasswordResetToken).where(
                            PasswordResetToken.user_id == user.user_id
                        )
                    )
                    session.delete(user)
            session.commit()


if __name__ == "__main__":
    main()
