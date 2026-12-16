from __future__ import annotations

import uuid
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from api.auth import create_access_token
from api.main import app
from db.models import (
    AuditLog,
    Incident,
    IngestionCursor,
    Membership,
    ProcessedAlert,
    ProjectEnvironmentRoute,
    RepositoryMapping,
    Tenant,
    User,
)
from db.session import SessionLocal


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _cleanup(tenant_id: str) -> None:
    with SessionLocal() as session:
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
            delete(RepositoryMapping).where(
                RepositoryMapping.tenant_id == tenant_id
            )
        )
        session.execute(
            delete(Membership).where(Membership.tenant_id == tenant_id)
        )
        session.execute(delete(User).where(User.tenant_id == tenant_id))
        session.execute(delete(Tenant).where(Tenant.tenant_id == tenant_id))
        session.commit()


def main() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant_id = f"onboarding-test-{suffix}"
    service = f"onboarding-service-{suffix}"
    log_group = f"/opsflow-test/{suffix}/staging"
    client = TestClient(app, raise_server_exceptions=False)

    owner_user_id = uuid.uuid4()
    viewer_user_id = uuid.uuid4()
    owner_headers = _headers(
        create_access_token(
            tenant_id=tenant_id,
            subject=f"owner-{suffix}@example.com",
            role="owner",
            user_id=owner_user_id,
            email=f"owner-{suffix}@example.com",
            display_name="Onboarding Tester",
        )
    )
    viewer_headers = _headers(
        create_access_token(
            tenant_id=tenant_id,
            subject=f"viewer-{suffix}@example.com",
            role="viewer",
            user_id=viewer_user_id,
            email=f"viewer-{suffix}@example.com",
            display_name="Onboarding Viewer",
        )
    )

    with SessionLocal() as session:
        session.add(
            Tenant(
                tenant_id=tenant_id,
                name=f"Onboarding Test {suffix}",
                slug=tenant_id,
            )
        )
        session.flush()
        session.add_all(
            [
                User(
                    user_id=owner_user_id,
                    tenant_id=tenant_id,
                    email=f"owner-{suffix}@example.com",
                    display_name="Onboarding Tester",
                    role="owner",
                    is_active=True,
                ),
                User(
                    user_id=viewer_user_id,
                    tenant_id=tenant_id,
                    email=f"viewer-{suffix}@example.com",
                    display_name="Onboarding Viewer",
                    role="viewer",
                    is_active=True,
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                Membership(
                    membership_id=uuid.uuid4(),
                    user_id=owner_user_id,
                    tenant_id=tenant_id,
                    role="owner",
                    status="active",
                ),
                Membership(
                    membership_id=uuid.uuid4(),
                    user_id=viewer_user_id,
                    tenant_id=tenant_id,
                    role="viewer",
                    status="active",
                ),
            ]
        )
        session.commit()

    try:
        # A workspace without an enabled project cannot run the sample.
        missing = client.post(
            "/api/v1/onboarding/sample-incident", headers=owner_headers
        )
        assert missing.status_code == 409, missing.text

        # Viewers cannot create sample incidents.
        forbidden = client.post(
            "/api/v1/onboarding/sample-incident", headers=viewer_headers
        )
        assert forbidden.status_code == 403, forbidden.text

        created = client.post(
            "/api/v1/projects",
            headers=owner_headers,
            json={
                "service": service,
                "repo_full_name": "example/sample-app",
                "target_branch": "main",
                "routes": [
                    {
                        "source_log_group": log_group,
                        "target_branch": "staging",
                        "environment": "staging",
                    }
                ],
            },
        )
        assert created.status_code == 201, created.text
        project = created.json()
        mapping_id = project["mapping_id"]
        route_id = project["routes"][0]["route_id"]

        sample = client.post(
            "/api/v1/onboarding/sample-incident", headers=owner_headers
        )
        assert sample.status_code == 201, sample.text
        payload = sample.json()
        assert payload["service"] == service
        assert payload["status"] == "analysis_only"
        assert payload["analysis_only"] is True
        assert payload["thread_id"].startswith("inc-")
        assert "Sample incident" in payload["message"]
        incident_id = UUID(payload["incident_id"])

        with SessionLocal() as session:
            incident = session.get(Incident, incident_id)
            assert incident is not None
            assert incident.tenant_id == tenant_id
            assert incident.service == service
            assert incident.source == "sample"
            assert incident.status == "analysis_only"
            assert incident.analysis_only is True
            assert incident.environment == "staging"
            assert incident.log_group == log_group
            assert incident.log_stream == "opsflow-sample"
            assert incident.file_path == "app/pricing.py"
            assert incident.line_number == 11
            assert incident.repository_mapping_id == UUID(mapping_id)
            assert incident.route_id == UUID(route_id)
            assert incident.resolved_target_branch == "staging"
            assert incident.routing_source == "exact_match"
            assert incident.commit_sha == "sample"

            alerts = session.execute(
                select(ProcessedAlert).where(
                    ProcessedAlert.tenant_id == tenant_id
                )
            ).scalars().all()
            assert len(alerts) == 1
            assert alerts[0].incident_id == incident_id

            audit_rows = session.execute(
                select(AuditLog).where(
                    AuditLog.tenant_id == tenant_id,
                    AuditLog.action == "code_alert.received",
                )
            ).scalars().all()
            assert len(audit_rows) == 1
            audit = audit_rows[0]
            assert audit.incident_id == incident_id
            assert audit.actor == "system"
            assert audit.details["analysis_only"] is True
            assert audit.details["mapping_found"] is True
            assert audit.details["environment"] == "staging"
            assert audit.details["route_id"] == route_id

        # Disabling the project blocks further sample incidents.
        disabled = client.put(
            f"/api/v1/projects/{mapping_id}",
            headers=owner_headers,
            json={"enabled": False},
        )
        assert disabled.status_code == 200, disabled.text
        assert disabled.json()["enabled"] is False

        blocked = client.post(
            "/api/v1/onboarding/sample-incident", headers=owner_headers
        )
        assert blocked.status_code == 409, blocked.text

        with SessionLocal() as session:
            incident_count = session.execute(
                select(func.count())
                .select_from(Incident)
                .where(Incident.tenant_id == tenant_id)
            ).scalar_one()
            assert incident_count == 1

        print(
            "[ok] onboarding sample incident checks passed "
            "(project required, role guard, analysis-only, routing, audit)"
        )
    finally:
        _cleanup(tenant_id)
        with SessionLocal() as session:
            remaining = session.execute(
                select(func.count())
                .select_from(Incident)
                .where(Incident.tenant_id == tenant_id)
            ).scalar_one()
            assert remaining == 0


if __name__ == "__main__":
    main()
