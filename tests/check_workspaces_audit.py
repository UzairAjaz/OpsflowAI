from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from api.main import app
from app.config import settings
from db.models import (
    AuditLog,
    EmailVerificationToken,
    Incident,
    IngestionCursor,
    Invitation,
    Membership,
    PasswordResetToken,
    ProcessedAlert,
    ProjectCredential,
    ProjectEnvironmentRoute,
    RefreshToken,
    RepositoryMapping,
    Tenant,
    TenantSetting,
    User,
)
from db.session import SessionLocal


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _cleanup(tenant_ids: list[str], emails: list[str]) -> None:
    with SessionLocal() as session:
        for tenant_id in tenant_ids:
            session.execute(
                delete(ProcessedAlert).where(ProcessedAlert.tenant_id == tenant_id)
            )
            session.execute(delete(AuditLog).where(AuditLog.tenant_id == tenant_id))
            session.execute(delete(Incident).where(Incident.tenant_id == tenant_id))
            session.execute(
                delete(IngestionCursor).where(IngestionCursor.tenant_id == tenant_id)
            )
            session.execute(
                delete(ProjectEnvironmentRoute).where(
                    ProjectEnvironmentRoute.tenant_id == tenant_id
                )
            )
            session.execute(
                delete(ProjectCredential).where(
                    ProjectCredential.tenant_id == tenant_id
                )
            )
            session.execute(
                delete(RepositoryMapping).where(
                    RepositoryMapping.tenant_id == tenant_id
                )
            )
            session.execute(delete(Invitation).where(Invitation.tenant_id == tenant_id))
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
    email = f"workspace-audit-{suffix}@example.com"
    password = "correct-horse-battery-staple"
    old_dev_mode = settings.auth_dev_mode
    settings.auth_dev_mode = False
    client = TestClient(app, raise_server_exceptions=False)
    tenant_ids: list[str] = []

    try:
        signup = client.post(
            "/api/v1/auth/signup",
            json={
                "email": email,
                "password": password,
                "display_name": "Workspace Tester",
                "company_name": f"Workspace A {suffix}",
            },
        )
        assert signup.status_code == 201, signup.text
        owner_token = signup.json()["access_token"]
        owner_headers = _headers(owner_token)
        tenant_a = signup.json()["principal"]["tenant_id"]
        user_id = signup.json()["principal"]["user_id"]
        tenant_ids.append(tenant_a)

        # Unauthenticated workspace creation must be rejected.
        with TestClient(app, raise_server_exceptions=False) as anon:
            unauth = anon.post(
                "/api/v1/workspaces",
                json={"name": f"Unauth {suffix}"},
            )
        assert unauth.status_code == 401, unauth.text

        # A project + incident in workspace A for audit project resolution.
        payments_service = f"payments-{suffix}"
        payments = client.post(
            "/api/v1/projects",
            headers=owner_headers,
            json={
                "service": payments_service,
                "repo_full_name": "example/payments",
                "target_branch": "main",
                "routes": [],
            },
        )
        assert payments.status_code == 201, payments.text
        payments_id = payments.json()["mapping_id"]

        sample = client.post(
            "/api/v1/onboarding/sample-incident", headers=owner_headers
        )
        assert sample.status_code == 201, sample.text
        sample_incident_id = sample.json()["incident_id"]

        # Create a second workspace atomically with the caller as owner.
        created = client.post(
            "/api/v1/workspaces",
            headers=owner_headers,
            json={
                "name": f"Workspace B {suffix}",
                "description": "Second workspace for tenant switching checks",
            },
        )
        assert created.status_code == 201, created.text
        workspace_b = created.json()
        assert workspace_b["role"] == "owner"
        assert workspace_b["name"] == f"Workspace B {suffix}"
        assert workspace_b["description"] == (
            "Second workspace for tenant switching checks"
        )
        tenant_b = workspace_b["tenant_id"]
        assert tenant_b != tenant_a
        tenant_ids.append(tenant_b)

        blank = client.post(
            "/api/v1/workspaces",
            headers=owner_headers,
            json={"name": "   "},
        )
        assert blank.status_code == 422, blank.text

        with SessionLocal() as session:
            tenant_row = session.get(Tenant, tenant_b)
            assert tenant_row is not None
            assert tenant_row.status == "active"
            assert tenant_row.settings.get("description") == (
                "Second workspace for tenant switching checks"
            )
            membership = session.execute(
                select(Membership).where(
                    Membership.tenant_id == tenant_b,
                    Membership.user_id == uuid.UUID(user_id),
                )
            ).scalar_one_or_none()
            assert membership is not None
            assert membership.role == "owner"
            assert membership.status == "active"

        # Switch to workspace B. /auth/me must reflect the new active workspace.
        switched_b = client.post(
            "/api/v1/auth/switch-tenant",
            headers=owner_headers,
            json={"tenant_id": tenant_b},
        )
        assert switched_b.status_code == 200, switched_b.text
        token_b = switched_b.json()["access_token"]
        headers_b = _headers(token_b)
        assert switched_b.json()["principal"]["tenant_id"] == tenant_b
        membership_ids = {
            item["tenant_id"] for item in switched_b.json()["principal"]["memberships"]
        }
        assert {tenant_a, tenant_b} <= membership_ids

        me_b = client.get("/api/v1/auth/me", headers=headers_b)
        assert me_b.status_code == 200, me_b.text
        assert me_b.json()["tenant_id"] == tenant_b
        assert me_b.json()["role"] == "owner"

        projects_b = client.get("/api/v1/projects", headers=headers_b)
        assert projects_b.status_code == 200, projects_b.text
        assert projects_b.json() == []

        audit_b = client.get("/api/v1/audit", headers=headers_b)
        assert audit_b.status_code == 200, audit_b.text
        assert audit_b.json() == []

        cross_filter = client.get(
            f"/api/v1/audit?project_id={payments_id}", headers=headers_b
        )
        assert cross_filter.status_code == 200, cross_filter.text
        assert cross_filter.json() == []

        invalid_switch = client.post(
            "/api/v1/auth/switch-tenant",
            headers=headers_b,
            json={"tenant_id": f"missing-{suffix}"},
        )
        assert invalid_switch.status_code == 403, invalid_switch.text

        # Switch back to workspace A and verify the active workspace updates.
        switched_a = client.post(
            "/api/v1/auth/switch-tenant",
            headers=headers_b,
            json={"tenant_id": tenant_a},
        )
        assert switched_a.status_code == 200, switched_a.text
        token_a = switched_a.json()["access_token"]
        headers_a = _headers(token_a)
        me_a = client.get("/api/v1/auth/me", headers=headers_a)
        assert me_a.status_code == 200, me_a.text
        assert me_a.json()["tenant_id"] == tenant_a

        billing_service = f"billing-{suffix}"
        billing = client.post(
            "/api/v1/projects",
            headers=headers_a,
            json={
                "service": billing_service,
                "repo_full_name": "example/billing",
                "target_branch": "main",
                "routes": [],
            },
        )
        assert billing.status_code == 201, billing.text
        billing_id = billing.json()["mapping_id"]

        updated = client.put(
            f"/api/v1/projects/{payments_id}",
            headers=headers_a,
            json={"target_branch": "develop"},
        )
        assert updated.status_code == 200, updated.text

        # A workspace-level audit event (not tied to any project).
        with SessionLocal() as session:
            session.add(
                AuditLog(
                    tenant_id=tenant_a,
                    action="team.invited",
                    actor="workspace-test",
                    details={"email": "teammate@example.com", "role": "viewer"},
                )
            )
            session.commit()

        audit = client.get("/api/v1/audit?limit=100", headers=headers_a)
        assert audit.status_code == 200, audit.text
        events = audit.json()
        assert events

        created_event = next(
            event
            for event in events
            if event["action"] == "project.created"
            and event["details"].get("service") == payments_service
        )
        assert created_event["project_name"] == payments_service
        assert created_event["project_id"] == payments_id

        updated_event = next(
            event
            for event in events
            if event["action"] == "project.updated"
            and event["details"].get("service") == payments_service
        )
        assert updated_event["project_name"] == payments_service
        assert updated_event["project_id"] == payments_id

        alert_event = next(
            event
            for event in events
            if event["action"] == "code_alert.received"
            and event["incident_id"] is not None
        )
        assert alert_event["project_name"] == payments_service
        assert alert_event["project_id"] == payments_id
        assert alert_event["incident_id"] == sample_incident_id

        workspace_event = next(
            event
            for event in events
            if event["action"] == "team.invited"
            and event["actor"] == "workspace-test"
        )
        assert workspace_event["project_name"] is None
        assert workspace_event["project_id"] is None

        filtered_payments = client.get(
            f"/api/v1/audit?project_id={payments_id}&limit=100",
            headers=headers_a,
        )
        assert filtered_payments.status_code == 200, filtered_payments.text
        payments_events = filtered_payments.json()
        assert payments_events
        assert all(event["project_id"] == payments_id for event in payments_events)
        assert all(
            event["project_name"] == payments_service for event in payments_events
        )
        assert not any(
            event["details"].get("service") == billing_service
            for event in payments_events
        )

        filtered_billing = client.get(
            f"/api/v1/audit?project_id={billing_id}&limit=100",
            headers=headers_a,
        )
        assert filtered_billing.status_code == 200, filtered_billing.text
        billing_events = filtered_billing.json()
        assert billing_events
        assert all(event["project_id"] == billing_id for event in billing_events)
        assert all(event["project_name"] == billing_service for event in billing_events)

        # RLS/tenant isolation still holds for the new workspace.
        audit_b_after = client.get("/api/v1/audit?limit=100", headers=headers_b)
        assert audit_b_after.status_code == 200, audit_b_after.text
        assert audit_b_after.json() == []

        print(
            "[ok] workspace create/switch and audit project resolution/filter checks passed"
        )
    finally:
        settings.auth_dev_mode = old_dev_mode
        _cleanup(tenant_ids, [email])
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
