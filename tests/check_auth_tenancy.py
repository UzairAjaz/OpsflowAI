from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select, text

from api.main import app
from app.config import settings
from db.models import Tenant, User
from db.session import SessionLocal, engine


def _signup(client: TestClient, *, email: str, company: str) -> dict:
    response = client.post(
        "/api/v1/auth/signup",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "display_name": "Auth Test",
            "company_name": company,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def main() -> None:
    suffix = uuid.uuid4().hex[:8]
    email_a = f"auth-a-{suffix}@example.com"
    email_b = f"auth-b-{suffix}@example.com"
    company_a = f"Auth A {suffix}"
    company_b = f"Auth B {suffix}"
    old_dev_mode = settings.auth_dev_mode
    settings.auth_dev_mode = False
    client_a = TestClient(app, raise_server_exceptions=False)
    client_b = TestClient(app, raise_server_exceptions=False)
    tenant_ids: list[str] = []

    try:
        # --- RLS coverage ----------------------------------------------
        expected_tables = {
            "repository_mappings",
            "project_environment_routes",
            "incidents",
            "processed_alerts",
            "audit_logs",
            "rulebooks",
            "rulebook_chunks",
            "execution_logs",
            "fix_outcomes",
            "approval_token_uses",
            "tenant_settings",
            "project_credentials",
            "ingestion_cursors",
        }
        with engine.connect() as connection:
            protected = {
                row[0]
                for row in connection.execute(
                    text(
                        "SELECT tablename FROM pg_tables "
                        "WHERE schemaname='public' AND rowsecurity=true"
                    )
                )
            }
            policies = {
                row[0]
                for row in connection.execute(
                    text(
                        "SELECT tablename FROM pg_policies "
                        "WHERE schemaname='public' AND policyname='tenant_isolation'"
                    )
                )
            }
        assert expected_tables <= protected, expected_tables - protected
        assert expected_tables <= policies, expected_tables - policies

        # --- signup + session -------------------------------------------
        created_a = _signup(client_a, email=email_a, company=company_a)
        tenant_ids.append(created_a["principal"]["tenant_id"])
        token_a = created_a["access_token"]
        assert created_a["principal"]["role"] == "owner"
        assert created_a["principal"]["tenant_id"]

        me = client_a.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert me.status_code == 200, me.text
        assert me.json()["email"] == email_a
        assert me.json()["memberships"][0]["role"] == "owner"

        unauthenticated = TestClient(app, raise_server_exceptions=False).get(
            "/api/v1/projects"
        )
        assert unauthenticated.status_code == 401, unauthenticated.text

        refreshed = client_a.post("/api/v1/auth/refresh")
        assert refreshed.status_code == 200, refreshed.text
        token_a2 = refreshed.json()["access_token"]
        assert token_a2
        token_a = token_a2

        # --- tenant A project -------------------------------------------
        service_a = f"auth-project-{suffix}"
        create_project = client_a.post(
            "/api/v1/projects",
            headers={"Authorization": f"Bearer {token_a}"},
            json={
                "service": service_a,
                "repo_url": "https://github.com/UzairAjaz/Retriva-AI",
                "target_branch": "main",
                "routing_fallback": "project_branch",
                "routes": [],
            },
        )
        assert create_project.status_code == 201, create_project.text
        project_a = create_project.json()
        assert project_a["tenant_id"] == created_a["principal"]["tenant_id"]

        projects_a = client_a.get(
            "/api/v1/projects",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert projects_a.status_code == 200
        assert any(item["mapping_id"] == project_a["mapping_id"] for item in projects_a.json())

        # --- tenant B signup + isolation --------------------------------
        created_b = _signup(client_b, email=email_b, company=company_b)
        tenant_ids.append(created_b["principal"]["tenant_id"])
        token_b = created_b["access_token"]

        projects_b = client_b.get(
            "/api/v1/projects",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert projects_b.status_code == 200, projects_b.text
        assert all(
            item["mapping_id"] != project_a["mapping_id"]
            for item in projects_b.json()
        )

        incidents_b = client_b.get(
            "/api/v1/incidents",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert incidents_b.status_code == 200
        assert incidents_b.json()["total"] == 0

        approvals_b = client_b.get(
            "/api/v1/approvals/pending",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert approvals_b.status_code == 200
        assert approvals_b.json()["total"] == 0

        cross_update = client_b.put(
            f"/api/v1/projects/{project_a['mapping_id']}",
            headers={"Authorization": f"Bearer {token_b}"},
            json={"target_branch": "dev"},
        )
        assert cross_update.status_code == 404, cross_update.text

        # --- tenant-scoped settings -------------------------------------
        kill_a_before = client_a.get(
            "/api/v1/settings/kill-switch",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert kill_a_before.status_code == 200
        pause_a = client_a.put(
            "/api/v1/settings/kill-switch",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"enabled": False, "reason": "auth tenancy test"},
        )
        assert pause_a.status_code == 200, pause_a.text
        assert pause_a.json()["global_enabled"] is False

        kill_b = client_b.get(
            "/api/v1/settings/kill-switch",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert kill_b.status_code == 200
        assert kill_b.json()["global_enabled"] is True

        # --- duplicate + password validation ---------------------------
        duplicate = client_b.post(
            "/api/v1/auth/signup",
            json={
                "email": email_b,
                "password": "correct-horse-battery-staple",
                "display_name": "Duplicate",
                "company_name": "Duplicate",
            },
        )
        assert duplicate.status_code == 409, duplicate.text

        weak = client_b.post(
            "/api/v1/auth/signup",
            json={
                "email": f"weak-{suffix}@example.com",
                "password": "short",
                "display_name": "Weak",
                "company_name": "Weak",
            },
        )
        assert weak.status_code == 422, weak.text

        # --- logout invalidates the refresh session --------------------
        logout = client_a.post("/api/v1/auth/logout")
        assert logout.status_code == 200, logout.text
        after_logout = client_a.post("/api/v1/auth/refresh")
        assert after_logout.status_code == 401, after_logout.text

        print("[ok] auth signup/login/refresh/logout and tenant isolation checks passed")
    finally:
        settings.auth_dev_mode = old_dev_mode
        with SessionLocal() as session:
            for tenant_id in tenant_ids:
                tenant = session.get(Tenant, tenant_id)
                if tenant is not None:
                    session.delete(tenant)
            session.commit()
        # Remove test users explicitly in case a tenant was already gone.
        with SessionLocal() as session:
            for email in (email_a, email_b, f"weak-{suffix}@example.com"):
                user = session.execute(
                    select(User).where(User.email == email)
                ).scalar_one_or_none()
                if user is not None:
                    session.delete(user)
            session.commit()


if __name__ == "__main__":
    main()
